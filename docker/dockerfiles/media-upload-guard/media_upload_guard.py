import argparse
from collections import OrderedDict
import io
import ipaddress
import json
import logging
import os
from pathlib import Path
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError


LOG = logging.getLogger("media-upload-guard")
API_ERRORS = (OSError, ValueError, RuntimeError, ET.ParseError)
POLL_SECONDS = 5
STARTUP_SECONDS = 180
GRACE_SECONDS = 120
# Playback levels: remote video needs strict caps; remote music needs ~1 Mbps
# (original FLAC) and only gentle caps.
IDLE, MUSIC, VIDEO = 0, 1, 2
# Plex's request log labels some LAN clients as WAN; its bandwidth accounting
# honours the LAN networks setting, so only "WAN bandwidth" sessions count.
VIDEO_REQUEST = re.compile(
    r"Request: \[[^\]]*\] (?:GET|POST|PUT) /video/:/transcode/universal/"
    r"(?:decision|start)\b.*?\(\d+ live\) #([0-9a-f]+)\b")
WAN_SESSION = re.compile(
    r"\[Req#([0-9a-f]+)/Transcode\] Streaming Resource: (?:Adding session \S+ which "
    r"is using \d+kbps|Session \S+ changed from using \d+kbps to \d+kbps) of WAN bandwidth")


def request(url, *, method="GET", headers=None, data=None):
    req = urllib.request.Request(url, method=method, headers=headers or {}, data=data)
    with urllib.request.urlopen(req, timeout=10) as response:
        return response.read()


def remote_playback_level(xml):
    root = ET.fromstring(xml)
    if root.tag != "MediaContainer" or root.get("size") is None:
        raise ValueError("Invalid Plex sessions response")
    if int(root.get("size")) != len(root):
        raise ValueError("Incomplete Plex sessions response")
    level = IDLE
    for item in root:
        if item.tag not in {"Video", "Track", "Photo"}:
            raise ValueError("Unexpected Plex session type")
        if item.tag == "Photo":
            continue
        player, session = item.find("Player"), item.find("Session")
        if item.tag == "Track":
            # Without a location, assume remote: music caps are mild.
            if session is None or session.get("location") != "lan":
                level = max(level, MUSIC)
            continue
        if player is None or session is None:
            raise ValueError("Plex video session has no player or location")
        location = session.get("location")
        if location not in {"lan", "wan"}:
            raise ValueError("Unknown Plex session location")
        if location == "wan":
            return VIDEO
    return level


class Plex:
    def active(self):
        prefs = ET.parse(os.environ.get("PLEX_PREFERENCES", "/plex/Preferences.xml"))
        token = prefs.getroot().get("PlexOnlineToken")
        if not token:
            raise ValueError("Plex server token is missing")
        return remote_playback_level(request(
            os.environ.get("PLEX_URL", "http://plex:32400") + "/status/sessions",
            headers={"X-Plex-Token": token},
        ))


class PlexStartDetector:
    """Spots remote video playback decisions before clients report a session.

    Direct Play stays out of /status/sessions until the client's first timeline
    report, which can take many seconds while it buffers under upload contention.
    """

    def __init__(self, limit=256):
        self.video_requests = OrderedDict()
        self.limit = limit

    def feed(self, line):
        match = VIDEO_REQUEST.search(line)
        if match:
            self.video_requests[match.group(1)] = None
            while len(self.video_requests) > self.limit:
                self.video_requests.popitem(last=False)
            return False
        match = WAN_SESSION.search(line)
        return bool(match and match.group(1) in self.video_requests)


def follow(path, *, sleep=time.sleep, interval=0.25):
    """Yield lines appended to path, reopening it when Plex rotates the log."""
    handle, inode, start_at_end, missing = None, None, True, False
    try:
        while True:
            if handle is None:
                try:
                    handle = open(path, "rb")
                except FileNotFoundError:
                    if not missing:
                        LOG.warning("Plex log %s is missing; startup detection paused", path)
                        missing = True
                    sleep(5)
                    continue
                if missing:
                    LOG.info("Plex log %s found; startup detection resumed", path)
                    missing = False
                inode = os.fstat(handle.fileno()).st_ino
                if start_at_end:
                    handle.seek(0, os.SEEK_END)
                    start_at_end = False
            position = handle.tell()
            line = handle.readline()
            if line.endswith(b"\n"):
                yield line.decode("utf-8", "replace")
                continue
            handle.seek(position)
            try:
                current = os.stat(path)
            except FileNotFoundError:
                current = None
            if current is None or current.st_ino != inode or current.st_size < position:
                handle.close()
                handle = None
                continue
            sleep(interval)
    finally:
        if handle is not None:
            handle.close()


class StartupSignal:
    def __init__(self):
        self.until = 0
        self.event = threading.Event()

    def trigger(self, now):
        self.until = now + STARTUP_SECONDS
        self.event.set()

    def active(self, now):
        return now < self.until

    def wait(self, timeout):
        self.event.wait(timeout)
        self.event.clear()


def watch_plex_log(path, signal):
    detector = PlexStartDetector()
    while True:
        try:
            for line in follow(path):
                if detector.feed(line):
                    LOG.info("Remote Plex video starting; protecting uploads for %d s",
                             STARTUP_SECONDS)
                    signal.trigger(time.time())
        except OSError as error:
            LOG.error("Plex log watch failed: %s", error)
            time.sleep(5)


def jellyfin_remote_playback_level(sessions):
    if not isinstance(sessions, list):
        raise ValueError("Invalid Jellyfin sessions response")
    lan = ipaddress.ip_network("192.168.50.0/24")
    level = IDLE
    for session in sessions:
        if not isinstance(session, dict):
            raise ValueError("Invalid Jellyfin session")
        item = session.get("NowPlayingItem")
        if item is None:
            continue
        if not isinstance(item, dict) or item.get("MediaType") not in {"Video", "Audio"}:
            raise ValueError("Unknown Jellyfin media type")
        address = ipaddress.ip_address(session.get("RemoteEndPoint", ""))
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        if not address.is_loopback and address not in lan:
            if item["MediaType"] == "Video":
                return VIDEO
            level = MUSIC
    return level


class Jellyfin:
    def active(self):
        key = os.environ.get("JELLYFIN_API_KEY")
        if not key:
            raise ValueError("Jellyfin API key is missing")
        data = request(os.environ.get("JELLYFIN_URL", "http://jellyfin:8096") + "/Sessions",
                       headers={"Authorization": f'MediaBrowser Token="{key}"'})
        return jellyfin_remote_playback_level(json.loads(data))


def activity(sources):
    results = []
    healthy = True
    for source in sources:
        try:
            results.append(source.active())
        except API_ERRORS as error:
            LOG.error("%s playback check failed: %s", type(source).__name__, error)
            results.append(None)
            healthy = False
    if VIDEO in results:
        return VIDEO, healthy
    if None in results:
        return None, healthy
    return max(results, default=IDLE), healthy


class Qbit:
    name = "qbittorrent"
    cap = 128 * 1024  # qBittorrent uses bytes/s; zero means unlimited.
    music_cap = 2 * 1024 * 1024

    def __init__(self):
        self.url = os.environ.get("QBIT_URL", "http://127.0.0.1:8080") + "/api/v2"

    def get(self):
        prefs = json.loads(request(self.url + "/app/preferences"))
        keys = ("up_limit", "alt_up_limit")
        if not isinstance(prefs, dict) or not all(key in prefs for key in keys):
            raise ValueError("Invalid qBittorrent preferences response")
        return {key: prefs[key] for key in keys}

    def set(self, limits):
        request(self.url + "/app/setPreferences", method="POST",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                data=urllib.parse.urlencode({"json": json.dumps(limits)}).encode())


class Slskd:
    name = "slskd"
    cap = 128  # slskd's options API uses KiB/s, not bytes/s.
    music_cap = 512

    def __init__(self):
        self.url = os.environ.get("SLSKD_URL", "http://slskd:5030") + "/api/v0/options"
        self.headers = {"X-API-Key": os.environ["SLSKD_API_KEY"]}

    def get(self):
        prefs = json.loads(request(self.url, headers=self.headers))
        try:
            return {"speedLimit": prefs["transfers"]["upload"]["speedLimit"]}
        except (KeyError, TypeError):
            raise ValueError("Invalid slskd options response") from None

    def set(self, limits):
        username = os.environ.get("SLSKD_USERNAME")
        password = os.environ.get("SLSKD_PASSWORD")
        if not username or not password:
            raise ValueError("slskd administrator credentials are missing")
        session = json.loads(request(
            self.url.removesuffix("/options") + "/session", method="POST",
            headers={"Content-Type": "application/json"},
            data=json.dumps({"username": username, "password": password}).encode(),
        ))
        if (not isinstance(session, dict) or not isinstance(session.get("token"), str)
                or not session["token"]):
            raise ValueError("Invalid slskd session response")
        headers = {"Authorization": "Bearer " + session["token"],
                   "Content-Type": "application/json"}
        text = json.loads(request(self.url + "/yaml", headers=headers))
        if not isinstance(text, str):
            raise ValueError("Invalid slskd YAML response")
        yaml = YAML()
        yaml.preserve_quotes = True
        try:
            config = yaml.load(text)
        except YAMLError:
            raise ValueError("Invalid slskd YAML configuration") from None
        if config is None:
            config = {}
        if not isinstance(config, dict):
            raise ValueError("Invalid slskd YAML configuration")
        transfers = config.setdefault("transfers", {})
        if not isinstance(transfers, dict):
            raise ValueError("Invalid slskd transfers configuration")
        upload = transfers.setdefault("upload", {})
        if not isinstance(upload, dict):
            raise ValueError("Invalid slskd upload configuration")
        upload["speed_limit"] = limits["speedLimit"]
        output = io.StringIO()
        yaml.dump(config, output)
        # PATCH /options accepts only Soulseek listen settings, not transfer limits.
        request(self.url + "/yaml", method="PUT", headers=headers,
                data=json.dumps(output.getvalue()).encode())
        deadline = time.monotonic() + 10
        while self.get() != limits:
            if time.monotonic() >= deadline:
                raise RuntimeError("slskd did not reload the requested upload limit")
            time.sleep(0.2)


def valid_limit(value):
    return type(value) is int and value >= 0


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    with temporary.open("w") as output:
        json.dump(data, output)
        output.flush()
        os.fsync(output.fileno())
    temporary.replace(path)


class Guard:
    def __init__(self, path, targets, *, dry_run=False, status_path=None):
        self.path = Path(path)
        self.status_path = Path(status_path) if status_path else None
        self.targets = targets
        self.dry_run = dry_run
        self.state = {"last_active": 0, "targets": {}}
        if self.path.exists():
            self.state = json.loads(self.path.read_text())
        self.validate_state()
        self.state.setdefault("last_music", 0)

    def validate_state(self):
        if (not isinstance(self.state, dict)
                or not {"last_active", "targets"} <= set(self.state)
                <= {"last_active", "last_music", "targets"}
                or any(type(self.state.get(key, 0)) not in (int, float)
                       or not 0 <= self.state.get(key, 0) < float("inf")
                       for key in ("last_active", "last_music"))
                or not isinstance(self.state["targets"], dict)):
            raise ValueError("Invalid guard state; refusing to discard saved limits")
        keys = {"qbittorrent": {"up_limit", "alt_up_limit"}, "slskd": {"speedLimit"}}
        for name, records in self.state["targets"].items():
            if name not in keys or not isinstance(records, dict):
                raise ValueError("Invalid saved upload target")
            for key, record in records.items():
                if (key not in keys[name] or not isinstance(record, dict)
                        or set(record) != {"original", "applied"}
                        or not all(valid_limit(v) for v in record.values())
                        or record["applied"] == 0):
                    raise ValueError("Invalid saved upload limit")

    def save(self):
        if not self.dry_run:
            write_json(self.path, self.state)

    def update(self, target, cap):
        """Apply cap (None restores saved limits) without losing originals."""
        protect = cap is not None
        current = target.get()
        if not current or not all(valid_limit(v) for v in current.values()):
            raise ValueError("Invalid upload limits from " + target.name)
        records = self.state["targets"].setdefault(target.name, {})
        changes = {}
        for key, value in current.items():
            record = records.get(key)
            if protect:
                if record and value != record["applied"]:
                    LOG.warning("%s %s changed externally; adopting new limit",
                                target.name, key)
                    del records[key]
                    record = None
                original = record["original"] if record else value
                limit = min(original, cap) if original else cap
                if limit != original:
                    records[key] = {"original": original, "applied": limit}
                elif record:
                    # Switching to a looser cap that no longer limits this key.
                    del records[key]
                if value != limit:
                    changes[key] = limit
            elif record:
                if value == record["applied"]:
                    changes[key] = record["original"]
                else:
                    if value != record["original"]:
                        LOG.warning("%s %s changed externally; leaving it unchanged",
                                    target.name, key)
                    del records[key]
        # Journal before the API write so a crash cannot lose the restore values.
        self.save()
        if changes:
            LOG.info("%s %s: %s", "Cap" if protect else "Restore", target.name, changes)
            if self.dry_run:
                return
            target.set(changes)
            actual = target.get()
            if any(actual.get(key) != value for key, value in changes.items()):
                raise RuntimeError(target.name + " did not apply requested upload limits")
            if not protect:
                for key in changes:
                    del records[key]
                self.save()

    def step(self, level, now):
        """level is IDLE, MUSIC, VIDEO, or None when playback is unknown."""
        if level is None or level == VIDEO:
            self.state["last_active"] = now
            self.save()
        elif level == MUSIC:
            self.state["last_music"] = now
            self.save()
        if now - self.state["last_active"] < GRACE_SECONDS:
            mode = VIDEO
        elif now - self.state["last_music"] < GRACE_SECONDS:
            mode = MUSIC
        else:
            mode = IDLE
        # Offsite backups are already modest; only video holds them back.
        if self.status_path and not self.dry_run:
            write_json(self.status_path, {"updated_at": now, "protect": mode == VIDEO})
        success = True
        for target in self.targets:
            cap = {VIDEO: target.cap, MUSIC: target.music_cap, IDLE: None}[mode]
            try:
                self.update(target, cap)
            except API_ERRORS as error:
                LOG.error("%s: %s", target.name, error)
                success = False
        return success


def main():
    parser = argparse.ArgumentParser(
        description="Reserve upload bandwidth for remote Plex and Jellyfin playback")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--restore", action="store_true",
                        help="Restore saved limits and exit; stop the regular guard first")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    os.umask(0o077)
    guard = Guard(os.environ.get("STATE_FILE", "/state/limits.json"),
                  [Qbit(), Slskd()], dry_run=args.dry_run,
                  status_path=os.environ.get("STATUS_FILE", "/backup-state/streaming.json"))
    sources = [Plex(), Jellyfin()]
    startup = StartupSignal()
    if not (args.once or args.restore):
        threading.Thread(target=watch_plex_log, daemon=True, args=(
            os.environ.get("PLEX_LOG", "/plex/Logs/Plex Media Server.log"), startup,
        )).start()
    while True:
        try:
            if args.restore:
                guard.state["last_active"] = guard.state["last_music"] = 0
                success = guard.step(IDLE, time.time())
            else:
                active, healthy = activity(sources)
                now = time.time()
                if startup.active(now):
                    active = VIDEO
                success = guard.step(active, now) and healthy
        except API_ERRORS as error:
            LOG.error("State update failed; retaining saved limits: %s", error)
            success = False
        if args.once or args.restore:
            return 0 if success else 1
        startup.wait(POLL_SECONDS)


if __name__ == "__main__":
    raise SystemExit(main())
