"""Run with: uv run --no-project --python 3.13 --with-requirements docker/dockerfiles/abrp-bridge/requirements.txt python -m unittest docker/tests/test_abrp_bridge.py"""

import importlib.util
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

try:
    import hyundai_kia_connect_api  # noqa: F401
except ImportError as error:
    raise unittest.SkipTest("hyundai_kia_connect_api is not installed") from error

ROOT = Path(__file__).parents[1] / "dockerfiles" / "abrp-bridge"
spec = importlib.util.spec_from_file_location("abrp_bridge", ROOT / "abrp_bridge.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


def status(soc=72, engine=False, charging=False, power=0, **extra):
    return {
        "dateTime": "2026-12-29T18:30:00Z",
        "engine": engine,
        "odometer": "1000",
        "evStatus": {
            "batteryStatus": soc,
            "batteryCharge": charging,
            "realTimePower": power,
            "drvDistance": [{"rangeByFuel": {"evModeRange": {"value": 200, "unit": 3}}}],
        },
        **extra,
    }


def response(body):
    return Mock(json=Mock(return_value=body), headers={})


class TelemetryTests(unittest.TestCase):
    def test_parked(self):
        self.assertEqual(bridge.telemetry(status()), {
            "utc": 1798569000, "soc": 72.0, "is_parked": 1, "is_charging": 0,
            "est_battery_range": 321.9, "odometer": 1609.3,
        })

    def test_charging_power_is_negative_and_tells_dc_from_ac(self):
        dc = bridge.telemetry(status(charging=True, power=180.5))
        self.assertEqual((dc["power"], dc["is_dcfc"]), (-180.5, 1))
        self.assertEqual(bridge.telemetry(status(charging=True, power=10.8))["is_dcfc"], 0)

    def test_unknown_values_are_left_out(self):
        sparse = {"dateTime": "20261229183000", "evStatus": {"batteryStatus": 50}}
        self.assertEqual(bridge.telemetry(sparse), {"utc": 1798569000, "soc": 50.0})

    def test_no_battery_level_or_time_is_not_a_reading(self):
        self.assertIsNone(bridge.telemetry({"dateTime": "20261229183000"}))
        self.assertIsNone(bridge.telemetry(status(dateTime=None)))


class PollTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state_dir = Path(directory.name)
        self.enterContext(patch.object(bridge, "STATE", self.state_dir))
        self.enterContext(patch.object(bridge, "log"))
        self.send = self.enterContext(patch.object(bridge, "send"))
        self.bluelink = Mock()
        self.bluelink.status.return_value = status()

    def keys(self):
        return patch.multiple(bridge, ABRP_API_KEY="key", ABRP_TOKEN="token")

    def test_log_only_without_keys(self):
        self.assertEqual(bridge.poll(self.bluelink, {}), bridge.PARKED_INTERVAL)
        self.send.assert_not_called()
        self.assertEqual(json.loads((self.state_dir / "readings.jsonl").read_text())["soc"], 72)

    def test_same_reading_is_recorded_and_sent_once(self):
        with self.keys():
            bridge.poll(self.bluelink, {})
            bridge.poll(self.bluelink, bridge.load_state())
        self.send.assert_called_once()
        self.assertEqual(len((self.state_dir / "readings.jsonl").read_text().splitlines()), 1)

    def test_context_is_recorded_but_not_sent(self):
        reading = status(doorLock=True, doorOpen={"frontLeft": 0, "backRight": 1})
        reading["evStatus"]["batteryPlugin"] = 2
        self.bluelink.status.return_value = reading
        with self.keys():
            bridge.poll(self.bluelink, {})
        saved = json.loads((self.state_dir / "readings.jsonl").read_text())
        self.assertEqual((saved["plug"], saved["locked"], saved["door_open"]), (2, True, True))
        self.assertEqual(self.send.call_args.args[0], bridge.telemetry(reading))

    def test_failed_send_is_retried(self):
        state = {}
        with self.keys():
            self.send.side_effect = RuntimeError
            with self.assertRaises(RuntimeError):
                bridge.poll(self.bluelink, state)
            self.send.side_effect = None
            bridge.poll(self.bluelink, state)
        self.assertEqual(self.send.call_count, 2)

    def test_polls_faster_while_driving_or_charging(self):
        for active in (status(engine=True), status(charging=True)):
            self.bluelink.status.return_value = active
            self.assertEqual(bridge.poll(self.bluelink, {}), bridge.ACTIVE_INTERVAL)

    def test_healthcheck(self):
        self.assertEqual(bridge.healthcheck(), 0)
        with patch.multiple(bridge, USERNAME="u", PASSWORD="p"):
            self.assertEqual(bridge.healthcheck(), 1)
            bridge.save_state({"success": time.time()})
            self.assertEqual(bridge.healthcheck(), 0)


    def test_polls_faster_after_departure_until_arrival(self):
        now = int(time.time())
        self.assertEqual(bridge.poll(self.bluelink, {"departed": now - 60}), bridge.ACTIVE_INTERVAL)
        self.assertEqual(bridge.poll(self.bluelink, {"departed": 0}), bridge.PARKED_INTERVAL)
        old = {"departed": now - bridge.MAX_DRIVE - 1}
        self.assertEqual(bridge.poll(self.bluelink, old), bridge.PARKED_INTERVAL)

    def event(self, message="depart", age=0, event_id="a"):
        return {"id": event_id, "time": int(time.time()) - age, "message": message}

    def test_departure_asks_the_car_and_arrival_waits_for_its_report(self):
        state = {}
        self.assertEqual(bridge.handle_event(self.event(), state), (0, True))
        self.assertEqual(bridge.handle_event(self.event("arrive", event_id="b"), state), (bridge.ARRIVE_DELAY, False))
        self.assertEqual(state["departed"], 0)
        saved = [json.loads(line)["event"] for line in (self.state_dir / "events.jsonl").read_text().splitlines()]
        self.assertEqual(saved, ["depart", "arrive"])

    def test_replayed_and_unknown_events_are_ignored(self):
        state = {}
        bridge.handle_event(self.event(), state)
        self.assertIsNone(bridge.handle_event(self.event(), state))
        self.assertIsNone(bridge.handle_event(self.event(age=60, event_id="old"), state))
        self.assertIsNone(bridge.handle_event(self.event("hello", event_id="c"), state))

    def test_events_in_the_same_second_are_handled_once_each(self):
        state, blip = {}, [self.event("arrive", event_id="a"), self.event("depart", event_id="b")]
        self.assertEqual([bridge.handle_event(e, state) is None for e in blip * 2], [False, False, True, True])
        self.assertTrue(state["departed"])

    def test_late_departure_is_recorded_without_asking_the_car(self):
        self.assertEqual(bridge.handle_event(self.event(age=bridge.MAX_EVENT_AGE + 5), {}), (0, False))

    def test_asking_the_car_is_limited(self):
        now = int(time.time())
        self.assertEqual(bridge.handle_event(self.event(), {"forced": [now - 60]}), (0, False))
        busy = {"forced": [now - 7200 * n for n in range(1, bridge.MAX_FORCED_PER_DAY + 1)]}
        self.assertEqual(bridge.handle_event(self.event(), busy), (0, False))
        stale = {"forced": [now - 90000] * bridge.MAX_FORCED_PER_DAY}
        self.assertEqual(bridge.handle_event(self.event(), stale), (0, True))


class LibraryTests(unittest.TestCase):
    def test_reads_saved_state_without_waking_the_car(self):
        bluelink = bridge.Bluelink()
        session = bluelink.manager.api.session = Mock()
        session.post.return_value = response(
            {"access_token": "a", "refresh_token": "r", "expires_in": "1799"})
        vehicle = {"evStatus": "E", "regid": "id", "nickName": "Car", "vin": "VIN", "modelCode": "IONIQ 5",
                   "enrollmentStatus": "ACTIVE", "vehicleGeneration": "3"}

        def get(url, headers=None, **_):
            if url.endswith("vehicleStatus"):
                return response({"vehicleStatus": status()})
            return response({"enrolledVehicleDetails": [{"vehicleDetails": vehicle}]})

        session.get.side_effect = get
        self.assertEqual(bridge.telemetry(bluelink.status())["utc"], 1798569000)
        bluelink.status()
        self.assertEqual(session.post.call_count, 1)
        calls = [c for c in session.get.call_args_list if c.args[0].endswith("vehicleStatus")]
        self.assertEqual(len(calls), 2)
        for call in calls:
            self.assertNotIn("REFRESH", call.kwargs["headers"])
        self.assertFalse([c for c in session.get.call_args_list if "findMyCar" in c.args[0]])


    def test_failed_fresh_reading_falls_back_to_the_saved_one(self):
        bluelink = bridge.Bluelink()
        manager = bluelink.manager = Mock()
        manager.vehicles = {"id": Mock(enabled=True, VIN="VIN")}
        manager.api._get_vehicle_status.side_effect = [RuntimeError("busy"), status()]
        with patch.object(bridge, "log"):
            self.assertEqual(bluelink.status(force=True), status())
        self.assertEqual([c.args[2] for c in manager.api._get_vehicle_status.call_args_list], [True, False])

    def test_requests_time_out(self):
        session = bridge.Bluelink().manager.api.session
        with patch.object(bridge.requests.Session, "send", side_effect=RuntimeError) as sent:
            with self.assertRaises(RuntimeError):
                session.get("https://example.com")
        self.assertEqual(sent.call_args.kwargs["timeout"], 90)


class ListenTests(unittest.TestCase):
    def test_queues_each_event_once_and_survives_errors(self):
        class Stopped(Exception):
            pass

        first, second = ({"id": i, "time": t, "message": "depart"} for i, t in (("a", 100), ("b", 200)))
        events = bridge.queue.Queue()
        with patch.object(bridge, "fetch_events", side_effect=[[first], RuntimeError, [first, second], [second]]) as fetch, \
                patch.object(bridge, "log"), \
                patch.object(bridge.time, "sleep", side_effect=[None, None, None, Stopped]):
            with self.assertRaises(Stopped):
                bridge.listen(events, 50)
        self.assertEqual([events.get_nowait()["id"] for _ in range(events.qsize())], ["a", "b"])
        self.assertEqual([c.args[0] for c in fetch.call_args_list], [50, 100, 100, 200])


    def test_events_in_the_same_second_are_queued_once_each(self):
        class Stopped(Exception):
            pass

        blip = [{"id": i, "time": 100, "message": m} for i, m in (("a", "arrive"), ("b", "depart"))]
        events = bridge.queue.Queue()
        with patch.object(bridge, "fetch_events", return_value=blip), patch.object(bridge, "log"), \
                patch.object(bridge.time, "sleep", side_effect=[None, None, Stopped]):
            with self.assertRaises(Stopped):
                bridge.listen(events, 50)
        self.assertEqual([events.get_nowait()["id"] for _ in range(events.qsize())], ["a", "b"])


class SafetyTests(unittest.TestCase):
    def test_abrp_errors_with_http_200_are_failures(self):
        with patch.object(bridge.requests, "post", return_value=response({"status": "error"})):
            with self.assertRaises(RuntimeError):
                bridge.send({"soc": 50})

    def test_rejected_login_is_not_retried(self):
        class Stopped(Exception):
            pass

        bluelink = Mock()
        bluelink.status.side_effect = bridge.AuthenticationInvalidCredentialsError("no")
        with patch.multiple(bridge, USERNAME="u", PASSWORD="p"), patch.object(bridge, "log"), \
                patch.object(bridge, "load_state", return_value={}), \
                patch.object(bridge, "Bluelink", return_value=bluelink), \
                patch.object(bridge, "idle", side_effect=Stopped):
            with self.assertRaises(Stopped):
                bridge.main()
        bluelink.status.assert_called_once()

    def test_errors_hide_credentials(self):
        with patch.multiple(bridge, USERNAME="me@example.com", PASSWORD="hunter2"):
            text = bridge.describe(ValueError("me@example.com hunter2"))
        self.assertEqual(text, "ValueError: *** ***")


if __name__ == "__main__":
    unittest.main()
