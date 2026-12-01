"""Run one offsite rclone command with playback-aware upload throttling."""

import http.client
import json
import logging
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time


LOG = logging.getLogger("rclone-stream-guard")
LIMITED = "128Ki:off"
UNLIMITED = "off"


class PlaybackStatus:
    def __init__(self, path):
        self.path = Path(path)
        self.issue = None

    def rate(self, now):
        try:
            data = json.loads(self.path.read_text())
            if (not isinstance(data, dict) or type(data.get("protect")) is not bool
                    or type(data.get("updated_at")) not in (int, float)
                    or not 0 <= now - data["updated_at"] <= 60):
                raise ValueError("invalid or stale playback status")
        except (OSError, ValueError) as error:
            issue = str(error)
            if issue != self.issue:
                LOG.warning("Playback status unavailable; limiting backup uploads: %s", error)
            self.issue = issue
            return LIMITED
        if self.issue:
            LOG.info("Playback status recovered")
            self.issue = None
        return LIMITED if data["protect"] else UNLIMITED


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=2)
        self.path = str(path)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


def set_limit(path, rate):
    connection = UnixConnection(path)
    try:
        connection.request("POST", "/core/bwlimit", json.dumps({"rate": rate}),
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError(f"rclone bandwidth API returned HTTP {response.status}")
        applied = json.loads(response.read())
        expected = 131072 if rate == LIMITED else -1
        if (not isinstance(applied, dict) or applied.get("bytesPerSecondTx") != expected
                or applied.get("bytesPerSecondRx") != -1):
            raise RuntimeError("rclone did not confirm the requested upload-only limit")
    finally:
        connection.close()


def run(args, status_path):
    status = PlaybackStatus(status_path)
    with tempfile.TemporaryDirectory(prefix="rclone-stream-guard-") as directory:
        # Only this process's user can reach RC; no TCP port or credentials exposed.
        control = Path(directory) / "rc.sock"
        child = subprocess.Popen([
            "rclone", *args, "--rc", "--rc-addr", "unix://" + str(control),
            "--rc-no-auth", "--bwlimit", status.rate(time.time()),
        ])
        try:
            startup_deadline = time.monotonic() + 15
            current = None
            while child.poll() is None:
                desired = status.rate(time.time())
                if desired != current:
                    try:
                        set_limit(control, desired)
                    except (OSError, http.client.HTTPException):
                        if current is not None or time.monotonic() >= startup_deadline:
                            raise
                        time.sleep(0.2)
                        continue
                    current = desired
                    LOG.info("Backup upload limit: %s", desired)
                try:
                    return child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    continue
            return child.returncode
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


def terminated(signum, frame):
    raise SystemExit(128 + signum)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    signal.signal(signal.SIGTERM, terminated)
    if not sys.argv[1:]:
        LOG.error("An rclone command is required")
        return 2
    try:
        return run(sys.argv[1:], os.environ.get(
            "PLAYBACK_STATUS_FILE", "/run/media-upload-guard/streaming.json"))
    except (OSError, ValueError, RuntimeError, http.client.HTTPException) as error:
        LOG.error("Backup upload control failed; transfer stopped: %s", error)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
