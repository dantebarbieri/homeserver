import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch


SOURCE = Path(__file__).parents[1] / "rclone-stream-guard.py"
spec = importlib.util.spec_from_file_location("rclone_stream_guard", SOURCE)
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


class PlaybackStatusTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "streaming.json"
        self.status = app.PlaybackStatus(self.path)

    def test_only_fresh_explicit_idle_status_allows_unlimited_upload(self):
        for protect, expected in ((True, app.LIMITED), (False, app.UNLIMITED)):
            self.path.write_text(json.dumps({"updated_at": 1000, "protect": protect}))
            self.assertEqual(self.status.rate(1060), expected)
            self.assertEqual(self.status.rate(1060.1), app.LIMITED)
            self.assertEqual(self.status.rate(999), app.LIMITED)

    def test_missing_corrupt_and_wrong_type_status_are_logged_and_capped(self):
        with self.assertLogs(app.LOG, level="WARNING"):
            self.assertEqual(self.status.rate(1000), app.LIMITED)
        for text in ("invalid json", "[]", '{"updated_at":1000,"protect":"false"}',
                     '{"updated_at":true,"protect":false}'):
            self.path.write_text(text)
            self.status = app.PlaybackStatus(self.path)
            with self.assertLogs(app.LOG, level="WARNING"):
                self.assertEqual(self.status.rate(1000), app.LIMITED)
        self.path.write_text('{"updated_at":1000,"protect":false}')
        self.assertEqual(self.status.rate(1000), app.UNLIMITED)


class WrapperTests(unittest.TestCase):
    def test_limits_change_without_restarting_rclone(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "streaming.json"
            path.write_text(json.dumps({"updated_at": time.time(), "protect": True}))
            child = Mock()
            child.returncode = None
            child.poll.side_effect = lambda: child.returncode

            def wait(timeout):
                if child.wait.call_count == 1:
                    path.write_text(json.dumps({"updated_at": time.time(), "protect": False}))
                    raise subprocess.TimeoutExpired("rclone", timeout)
                child.returncode = 0
                return 0

            child.wait.side_effect = wait
            with patch.object(app.subprocess, "Popen", return_value=child) as popen, \
                    patch.object(app, "set_limit") as set_limit:
                self.assertEqual(app.run(["sync", "/source", "remote:target"], path), 0)
            self.assertEqual([call.args[1] for call in set_limit.call_args_list],
                             [app.LIMITED, app.UNLIMITED])
            popen.assert_called_once()
            command = popen.call_args.args[0]
            self.assertIn("sync", command)
            self.assertEqual(command[command.index("--bwlimit") + 1], app.LIMITED)
            self.assertTrue(command[command.index("--rc-addr") + 1].startswith("unix:///"))
            child.terminate.assert_not_called()

    def test_control_failure_stops_transfer_instead_of_leaving_it_uncapped(self):
        child = Mock()
        child.poll.return_value = None
        with patch.object(app.subprocess, "Popen", return_value=child), \
                patch.object(app, "set_limit", side_effect=RuntimeError("limit rejected")):
            with self.assertRaises(RuntimeError):
                app.run(["sync", "/source", "remote:target"], "/missing/streaming.json")
        child.terminate.assert_called_once()
        child.wait.assert_called_once_with(timeout=10)

    def test_control_response_must_confirm_upload_only_limit(self):
        connection = Mock()
        response = connection.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"bytesPerSecondTx":131072,"bytesPerSecondRx":131072}'
        with patch.object(app, "UnixConnection", return_value=connection):
            with self.assertRaises(RuntimeError):
                app.set_limit("/unused.sock", app.LIMITED)
        connection.close.assert_called_once()

    @unittest.skipUnless(shutil.which("rclone"), "rclone is not installed")
    def test_real_rclone_private_socket_can_limit_and_release_uploads(self):
        with tempfile.TemporaryDirectory(prefix="rclone-guard-test-") as directory:
            socket = Path(directory) / "rc.sock"
            child = subprocess.Popen([
                "rclone", "rcd", "--rc-addr", "unix://" + str(socket),
                "--rc-no-auth", "--bwlimit", "off",
            ], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            try:
                deadline = time.monotonic() + 10
                while not socket.exists():
                    if child.poll() is not None:
                        self.fail(child.stderr.read())
                    if time.monotonic() > deadline:
                        self.fail("rclone control socket did not become ready")
                    time.sleep(0.05)
                app.set_limit(socket, app.LIMITED)
                app.set_limit(socket, app.UNLIMITED)
            finally:
                if child.poll() is None:
                    child.terminate()
                child.communicate(timeout=10)

    @unittest.skipUnless(shutil.which("rclone"), "rclone is not installed")
    def test_real_wrapper_tracks_status_and_cleans_up_on_termination(self):
        with tempfile.TemporaryDirectory(prefix="rclone-guard-e2e-") as directory:
            root = Path(directory)
            status = root / "streaming.json"
            source = root / "source"
            source.mkdir()

            def publish(protect):
                temporary = status.with_suffix(".tmp")
                temporary.write_text(json.dumps({"updated_at": time.time(), "protect": protect}))
                temporary.replace(status)

            publish(False)
            child = subprocess.Popen(
                [sys.executable, str(SOURCE), "serve", "http", str(source),
                 "--addr", "127.0.0.1:0"],
                env={**app.os.environ, "PLAYBACK_STATUS_FILE": str(status), "TMPDIR": directory},
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
            )
            try:
                def await_rate(expected):
                    deadline = time.monotonic() + 12
                    while time.monotonic() < deadline:
                        if child.poll() is not None:
                            self.fail(child.stderr.read())
                        sockets = list(root.glob("rclone-stream-guard-*/rc.sock"))
                        if sockets:
                            connection = app.UnixConnection(sockets[0])
                            try:
                                connection.request("POST", "/core/bwlimit", "{}",
                                                   {"Content-Type": "application/json"})
                                response = connection.getresponse()
                                rate = json.loads(response.read())
                                if rate.get("bytesPerSecondTx") == expected:
                                    self.assertEqual(rate["bytesPerSecondRx"], -1)
                                    self.assertEqual(sockets[0].parent.stat().st_mode & 0o777,
                                                     0o700)
                                    return
                            except (ConnectionRefusedError, FileNotFoundError):
                                time.sleep(0.05)
                            finally:
                                connection.close()
                        time.sleep(0.1)
                    self.fail(f"rclone never reached upload rate {expected}")

                await_rate(-1)
                publish(True)
                await_rate(131072)
                publish(False)
                await_rate(-1)
            finally:
                if child.poll() is None:
                    child.terminate()
                child.communicate(timeout=15)
            self.assertEqual(child.returncode, 143)
            self.assertEqual(list(root.glob("rclone-stream-guard-*")), [])


if __name__ == "__main__":
    unittest.main()
