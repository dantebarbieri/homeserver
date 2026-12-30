"""Send a US Hyundai's Bluelink battery state to A Better Routeplanner (ABRP).

Normally reads the state the car last reported to Hyundai, which doesn't wake it.
An iPhone automation announces drives through ntfy; only then is the car, which is
already on, asked for a fresh reading. Without ABRP keys it just records readings.
See docs/ABRP.md.
"""

from datetime import datetime, timezone
from functools import partial
import json
import os
from pathlib import Path
import queue
import sys
import threading
import time

from hyundai_kia_connect_api import VehicleManager
from hyundai_kia_connect_api.exceptions import (
    AuthenticationBlockedError,
    AuthenticationError,
    AuthenticationInvalidCredentialsError,
)
from hyundai_kia_connect_api.utils import parse_datetime
import requests

USERNAME = os.environ.get("BLUELINK_USERNAME", "")
PASSWORD = os.environ.get("BLUELINK_PASSWORD", "")
VIN = os.environ.get("BLUELINK_VIN", "")
ABRP_API_KEY = os.environ.get("ABRP_API_KEY", "")
ABRP_TOKEN = os.environ.get("ABRP_TOKEN", "")
PARKED_INTERVAL = int(os.environ.get("PARKED_INTERVAL", "900"))
ACTIVE_INTERVAL = int(os.environ.get("ACTIVE_INTERVAL", "300"))
MAX_BACKOFF = 6 * 3600
STATE = Path(os.environ.get("STATE_DIR", "/state"))
NTFY_URL = os.environ.get("NTFY_URL", "")
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "")
NTFY_TOKEN_FILE = Path(os.environ.get("NTFY_TOKEN_FILE", STATE / "ntfy-token"))
# Fresh readings count against Hyundai's daily limits.
MAX_FORCED_PER_DAY = 4
MIN_FORCED_GAP = 1800
MAX_EVENT_AGE = 600
EVENT_INTERVAL = 30
MAX_DRIVE = 6 * 3600
# The car reports when it is switched off; give that time to reach Hyundai.
ARRIVE_DELAY = 120
ABRP_URL = "https://api.iternio.com/1/tlm/send"
REGION_USA, BRAND_HYUNDAI = 3, 2
KM_PER_UNIT = {1: 1.0, 2: 1.609344, 3: 1.609344}
# AC charging tops out near 11 kW, and Bluelink's plug type codes vary by region.
DC_MIN_KW = 20


def log(message):
    print(f"{datetime.now().astimezone():%Y-%m-%d %H:%M:%S} {message}", flush=True)


def describe(error):
    text = f"{type(error).__name__}: {error}"
    for secret in (USERNAME, PASSWORD, VIN, ABRP_API_KEY, ABRP_TOKEN):
        if secret:
            text = text.replace(secret, "***")
    return text[:300]


def number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def telemetry(status):
    """Convert a Bluelink vehicleStatus to ABRP's fields, leaving out unknown ones."""
    ev = status.get("evStatus") or {}
    soc = number(ev.get("batteryStatus"))
    reported = parse_datetime(status.get("dateTime"), timezone.utc)
    if not soc or reported is None:
        return None
    result = {"utc": int(reported.timestamp()), "soc": soc}
    if status.get("engine") is not None:
        result["is_parked"] = int(not status["engine"])
    if ev.get("batteryCharge") is not None:
        charging = bool(ev["batteryCharge"])
        result["is_charging"] = int(charging)
        power = number(ev.get("realTimePower"))
        if charging and power:
            result["power"] = -abs(power)
            result["is_dcfc"] = int(abs(power) >= DC_MIN_KW)
    try:
        distance = ev["drvDistance"][0]["rangeByFuel"]
        distance = distance.get("evModeRange") or distance["totalAvailableRange"]
        result["est_battery_range"] = round(float(distance["value"]) * KM_PER_UNIT[distance["unit"]], 1)
    except (KeyError, IndexError, TypeError, ValueError):
        pass
    odometer = number(status.get("odometer"))
    if odometer:
        result["odometer"] = round(odometer * KM_PER_UNIT[3], 1)
    return result


def context(status):
    """Local-only details that may explain why the car reported."""
    plug = (status.get("evStatus") or {}).get("batteryPlugin")
    doors = status.get("doorOpen")
    result = {
        "plug": plug,  # 0 is unplugged; other codes are plug types
        "locked": status.get("doorLock"),
        "door_open": any(doors.values()) if doors else None,
    }
    return {key: value for key, value in result.items() if value is not None}


class Bluelink:
    def __init__(self):
        # No PIN: it is only needed for commands, which this never sends.
        self.manager = VehicleManager(
            region=REGION_USA, brand=BRAND_HYUNDAI, username=USERNAME, password=PASSWORD, pin=None
        )
        # The library sets no timeout, so a stalled request would hang the bridge.
        session = self.manager.api.session
        session.request = partial(session.request, timeout=90)

    def status(self, force=False):
        self.manager.check_and_refresh_token()
        vehicles = [v for v in self.manager.vehicles.values() if v.enabled and VIN in ("", v.VIN)]
        if len(vehicles) != 1:
            raise RuntimeError(f"{len(vehicles)} matching vehicles on the account; set BLUELINK_VIN")
        # The public update also requests trips and location, which count against
        # Hyundai's daily limits. False reads the saved state without waking the car.
        read = partial(self.manager.api._get_vehicle_status, self.manager.token, vehicles[0])
        if force:
            try:
                return read(True)
            except AuthenticationError:
                raise
            except Exception as error:
                log(f"fresh reading failed, using the saved one: {describe(error)}")
        return read(False)


def send(tlm):
    response = requests.post(
        ABRP_URL,
        headers={"Authorization": f"APIKEY {ABRP_API_KEY}"},
        data={"token": ABRP_TOKEN, "tlm": json.dumps(tlm)},
        timeout=30,
    )
    response.raise_for_status()
    body = response.json()
    # ABRP reports most failures, such as a bad token, with HTTP 200.
    if body.get("status") != "ok":
        raise RuntimeError(f"ABRP refused the reading: {body}")


def load_state():
    try:
        return json.loads((STATE / "state.json").read_text())
    except (FileNotFoundError, ValueError):
        return {}


def save_state(state):
    temporary = STATE / "state.json.tmp"
    temporary.write_text(json.dumps(state))
    temporary.replace(STATE / "state.json")


def append(name, entry):
    with (STATE / name).open("a") as history:
        history.write(json.dumps(entry) + "\n")


def fetch_events(since):
    # Not a stream: Nginx Proxy Manager buffers ntfy's streams over HTTP/1.1.
    response = requests.get(
        f"{NTFY_URL}/{NTFY_TOPIC}/json",
        headers={"Authorization": f"Bearer {NTFY_TOKEN_FILE.read_text().strip()}"},
        params={"poll": 1, "since": since},
        timeout=30,
    )
    response.raise_for_status()
    events = [json.loads(line) for line in response.text.splitlines() if line]
    return [event for event in events if event.get("event") == "message"]


def listen(events, since):
    """Queue drive announcements from ntfy, including any missed while disconnected."""
    working, seen = None, set()
    while True:
        try:
            for event in fetch_events(since):
                # "since" includes messages from that same second, and CarPlay can
                # drop and reconnect within one.
                if event["id"] not in seen:
                    since = event["time"]
                    seen.add(event["id"])
                    events.put(event)
            if not working:
                log("listening for CarPlay events")
            working = True
        except Exception as error:
            if working is not False:
                log(f"CarPlay events unavailable, retrying: {type(error).__name__}")
            working = False
        time.sleep(EVENT_INTERVAL)


def handle_event(event, state):
    """Record a drive event. Return (seconds until the next poll, ask the car), or None to ignore it."""
    kind, when, now = event.get("message"), event["time"], int(time.time())
    # A restart replays messages from the same second as the last one.
    handled = state.get("event_ids", [])
    if kind not in ("depart", "arrive") or event["id"] in handled or when < state.get("event_time", 0):
        return None
    append("events.jsonl", {"event": kind, "time": when})
    log(f"{kind} at {datetime.fromtimestamp(when).astimezone():%H:%M:%S}")
    state.update(event_ids=[*handled, event["id"]][-20:], event_time=when, departed=when if kind == "depart" else 0)
    forced = [t for t in state.get("forced", []) if t > now - 86400]
    force = (
        kind == "depart"
        and now - when < MAX_EVENT_AGE
        and len(forced) < MAX_FORCED_PER_DAY
        and now - max(forced, default=0) > MIN_FORCED_GAP
    )
    state["forced"] = forced + [now] * force
    save_state(state)
    return (0 if kind == "depart" else ARRIVE_DELAY), force


def poll(bluelink, state, force=False):
    """Handle one reading and return the seconds until the next."""
    status = bluelink.status(force)
    tlm = telemetry(status)
    if tlm is None:
        raise RuntimeError("Bluelink returned no battery level or timestamp")
    now = int(time.time())
    reading = {**tlm, **context(status)}
    if reading != state.get("recorded"):
        append("readings.jsonl", {"polled": now, **reading, **({"asked": True} if force else {})})
        state["recorded"] = reading
        log(f"new reading, {max(0, now - tlm['utc']) // 60} min old: {json.dumps(reading)}")
    if ABRP_API_KEY and ABRP_TOKEN and tlm != state.get("sent"):
        send(tlm)
        state["sent"] = tlm
        log("sent to ABRP")
    state["success"] = now
    save_state(state)
    driving = now - state.get("departed", 0) < MAX_DRIVE
    active = driving or tlm.get("is_charging") or tlm.get("is_parked") == 0
    return ACTIVE_INTERVAL if active else PARKED_INTERVAL


def healthcheck():
    if not (USERNAME and PASSWORD):
        return 0
    return int(time.time() - load_state().get("success", 0) > MAX_BACKOFF + PARKED_INTERVAL)


def idle(reason):
    log(reason)
    while True:
        time.sleep(86400)


def main():
    if not (USERNAME and PASSWORD):
        idle("idle: BLUELINK_USERNAME and BLUELINK_PASSWORD are not set")
    log("sending to ABRP" if ABRP_API_KEY and ABRP_TOKEN else "log only: ABRP keys are not set")
    bluelink, state, failures = Bluelink(), load_state(), 0
    events = queue.Queue()
    if NTFY_URL and NTFY_TOPIC and NTFY_TOKEN_FILE.exists():
        since = state.get("event_time", int(time.time()))
        threading.Thread(target=listen, args=(events, since), daemon=True).start()
    next_poll, force = time.monotonic(), False
    while True:
        try:
            event = events.get(timeout=max(0, next_poll - time.monotonic()))
        except queue.Empty:
            pass
        else:
            if result := handle_event(event, state):
                delay, force = result
                next_poll = time.monotonic() + delay
            continue
        try:
            delay = poll(bluelink, state, force)
            failures = 0
        except (AuthenticationInvalidCredentialsError, AuthenticationBlockedError) as error:
            # Retrying a rejected login could lock the Bluelink account.
            idle(f"stopped until restarted: {describe(error)}")
        except Exception as error:
            delay = min(PARKED_INTERVAL * 2**failures, MAX_BACKOFF)
            failures += 1
            log(f"failed, retrying in {delay // 60} min: {describe(error)}")
        next_poll, force = time.monotonic() + delay, False


if __name__ == "__main__":
    sys.exit(healthcheck() if sys.argv[1:] == ["healthcheck"] else main())
