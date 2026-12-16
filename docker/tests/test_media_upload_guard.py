import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import urllib.error
import urllib.parse


SOURCE = (Path(__file__).parents[1] / "dockerfiles" / "media-upload-guard"
          / "media_upload_guard.py")
spec = importlib.util.spec_from_file_location("media_upload_guard", SOURCE)
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


def sessions(*items):
    return f'<MediaContainer size="{len(items)}">{"".join(items)}</MediaContainer>'


def video(location="wan", state="playing"):
    return (f'<Video><Player state="{state}"/>'
            f'<Session location="{location}"/></Video>')


TRACK = '<Track><Player state="playing"/><Session location="wan"/></Track>'


class SessionTests(unittest.TestCase):
    def test_remote_video_including_buffering_and_pause_is_protected(self):
        for state in ("playing", "buffering", "paused"):
            self.assertEqual(app.remote_playback_level(sessions(video(state=state))), app.VIDEO)
        self.assertEqual(app.remote_playback_level(sessions(video("lan"), video())), app.VIDEO)
        self.assertEqual(app.remote_playback_level(sessions(TRACK, video())), app.VIDEO)

    def test_remote_music_is_music_level_and_lan_is_idle(self):
        for xml in (sessions(), sessions(video("lan")),
                    sessions('<Track><Session location="lan"/></Track>')):
            self.assertEqual(app.remote_playback_level(xml), app.IDLE)
        for xml in (sessions(TRACK), sessions("<Track/>"), sessions(video("lan"), TRACK)):
            self.assertEqual(app.remote_playback_level(xml), app.MUSIC)

    def test_malformed_or_incomplete_sessions_are_not_treated_as_idle(self):
        for xml in ('<html/>', '<MediaContainer/>',
                    '<MediaContainer size="1"/>', sessions('<Video/>'),
                    sessions(video("unknown"))):
            with self.assertRaises(ValueError):
                app.remote_playback_level(xml)

    def test_jellyfin_video_on_remote_ipv4_ipv6_and_mapped_ipv4(self):
        for endpoint in ("70.123.34.69", "2001:db8::1", "::ffff:70.123.34.69"):
            self.assertEqual(app.VIDEO, app.jellyfin_remote_playback_level([{
                "RemoteEndPoint": endpoint, "NowPlayingItem": {"MediaType": "Video"},
                "PlayState": {"IsPaused": True},
            }]))

    def test_jellyfin_remote_audio_is_music_level(self):
        self.assertEqual(app.jellyfin_remote_playback_level([{
            "RemoteEndPoint": "70.123.34.69", "NowPlayingItem": {"MediaType": "Audio"}}]),
            app.MUSIC)

    def test_jellyfin_lan_and_idle_are_not_remote(self):
        for session in ({}, {"RemoteEndPoint": "192.168.50.21",
                             "NowPlayingItem": {"MediaType": "Audio"}},
                        {"RemoteEndPoint": "192.168.50.21",
                         "NowPlayingItem": {"MediaType": "Video"}},
                        {"RemoteEndPoint": "::ffff:192.168.50.21",
                         "NowPlayingItem": {"MediaType": "Video"}}):
            self.assertEqual(app.jellyfin_remote_playback_level([session]), app.IDLE)

    def test_jellyfin_missing_endpoint_or_bad_shape_is_not_idle(self):
        for data in ({}, [None], [{"NowPlayingItem": {"MediaType": "Video"}}]):
            with self.assertRaises(ValueError):
                app.jellyfin_remote_playback_level(data)

    def test_either_server_can_trigger_protection_and_outages_are_unknown(self):
        plex, jellyfin = Mock(), Mock()
        plex.active.return_value = app.MUSIC
        jellyfin.active.return_value = app.VIDEO
        self.assertEqual(app.activity([plex, jellyfin]), (app.VIDEO, True))
        jellyfin.active.return_value = app.IDLE
        self.assertEqual(app.activity([plex, jellyfin]), (app.MUSIC, True))
        plex.active.side_effect = urllib.error.URLError("offline")
        self.assertEqual(app.activity([plex, jellyfin]), (None, False))
        jellyfin.active.return_value = app.VIDEO
        self.assertEqual(app.activity([plex, jellyfin]), (app.VIDEO, False))


PREFIX = "Dec 08, 2026 20:20:57.400 [140406792325944] DEBUG - "


def request_line(path, req="17bc0f", client="172.59.192.191:55595 (WAN)"):
    return (f"{PREFIX}Request: [{client}] GET {path}?directPlay=1&session=abc "
            f"(13 live) #{req} TLS GZIP Signed-in Token (user)\n")


def wan_line(req="17bc0f", text="Adding session 0x7f:A9C1 which is using 7479kbps"):
    return (f"{PREFIX}[Req#{req}/Transcode] Streaming Resource: {text} of WAN "
            "bandwidth.  Used is now 7479kbps\n")


class PlexStartDetectorTests(unittest.TestCase):
    def test_remote_video_decision_and_quality_change_trigger(self):
        detector = app.PlexStartDetector()
        self.assertFalse(detector.feed(request_line("/video/:/transcode/universal/decision")))
        self.assertTrue(detector.feed(wan_line()))
        self.assertTrue(detector.feed(wan_line(
            text="Session 0x7f:A9C1 changed from using 1987kbps to 7479kbps")))

    def test_music_lan_and_unrelated_requests_do_not_trigger(self):
        detector = app.PlexStartDetector()
        detector.feed(request_line("/music/:/transcode/universal/decision", req="a1"))
        detector.feed(request_line("/video/:/transcode/universal/decision", req="b2"))
        for line in (wan_line("a1"), wan_line("c3"),
                     wan_line("b2").replace("WAN bandwidth", "LAN bandwidth"),
                     wan_line("b2").replace("Adding", "Terminating")):
            self.assertFalse(detector.feed(line))

    def test_follow_starts_at_end_and_survives_rotation(self):
        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp) / "Plex Media Server.log"
            log.write_text("old\n")

            def append(text):
                with log.open("a") as output:
                    output.write(text)

            def rotate():
                log.rename(log.with_name("Plex Media Server.1.log"))
                log.write_text("rotated\n")

            # Each idle poll performs the next write, as Plex would meanwhile.
            writes = [lambda: append("new\npart"), lambda: append("ial\n"), rotate]
            lines = app.follow(log, sleep=lambda _: writes.pop(0)())
            self.assertEqual([next(lines) for _ in range(3)],
                             ["new\n", "partial\n", "rotated\n"])
            lines.close()

    def test_startup_signal_holds_protection_for_window(self):
        signal = app.StartupSignal()
        self.assertFalse(signal.active(1000))
        signal.trigger(1000)
        self.assertTrue(signal.event.is_set())
        self.assertTrue(signal.active(1000 + app.STARTUP_SECONDS - 1))
        self.assertFalse(signal.active(1000 + app.STARTUP_SECONDS))


class FakeTarget:
    name = "qbittorrent"
    cap = 131072
    music_cap = 2097152

    def __init__(self, **limits):
        self.limits = limits
        self.set = Mock(side_effect=self.apply)

    def get(self):
        return dict(self.limits)

    def apply(self, changes):
        self.limits.update(changes)


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "limits.json"
        self.qbit = FakeTarget(up_limit=6291456, alt_up_limit=1572864)
        self.guard = app.Guard(self.path, [self.qbit])

    def test_caps_both_modes_and_restores_exact_limits_after_grace(self):
        self.assertTrue(self.guard.step(app.VIDEO, 1000))
        self.assertEqual(self.qbit.limits, {"up_limit": 131072, "alt_up_limit": 131072})
        self.guard.step(app.IDLE, 1119)
        self.assertEqual(self.qbit.set.call_count, 1)
        self.guard.step(app.IDLE, 1120)
        self.assertEqual(self.qbit.limits, {"up_limit": 6291456, "alt_up_limit": 1572864})
        self.guard.step(app.IDLE, 1121)
        self.assertEqual(self.qbit.set.call_count, 2)

    def test_music_caps_gently_and_switches_with_video_keeping_originals(self):
        self.guard.step(app.MUSIC, 1000)
        self.assertEqual(self.qbit.limits, {"up_limit": 2097152, "alt_up_limit": 1572864})
        self.guard.step(app.VIDEO, 1010)
        self.assertEqual(self.qbit.limits, {"up_limit": 131072, "alt_up_limit": 131072})
        self.guard.step(app.MUSIC, 1100)
        self.assertEqual(self.qbit.limits["up_limit"], 131072)  # video grace
        self.guard.step(app.MUSIC, 1130)
        self.assertEqual(self.qbit.limits, {"up_limit": 2097152, "alt_up_limit": 1572864})
        self.guard.step(app.IDLE, 1249)
        self.assertEqual(self.qbit.limits, {"up_limit": 2097152, "alt_up_limit": 1572864})
        self.guard.step(app.IDLE, 1250)
        self.assertEqual(self.qbit.limits, {"up_limit": 6291456, "alt_up_limit": 1572864})
        self.assertEqual(self.guard.state["targets"]["qbittorrent"], {})

    def test_old_state_without_music_timestamp_still_loads(self):
        self.path.write_text('{"last_active": 0, "targets": {}}')
        self.assertEqual(app.Guard(self.path, [self.qbit]).state["last_music"], 0)

    def test_zero_is_unlimited_and_lower_existing_limit_is_preserved(self):
        self.qbit.limits = {"up_limit": 0, "alt_up_limit": 4096}
        self.guard.step(app.VIDEO, 1000)
        self.assertEqual(self.qbit.limits, {"up_limit": 131072, "alt_up_limit": 4096})
        self.guard.step(app.IDLE, 1120)
        self.assertEqual(self.qbit.limits, {"up_limit": 0, "alt_up_limit": 4096})

    def test_restart_preserves_originals_and_cooldown(self):
        self.guard.step(app.VIDEO, 1000)
        restarted = app.Guard(self.path, [self.qbit])
        restarted.step(app.VIDEO, 1010)
        restarted = app.Guard(self.path, [self.qbit])
        restarted.step(app.IDLE, 1129)
        self.assertEqual(self.qbit.limits["up_limit"], 131072)
        restarted.step(app.IDLE, 1130)
        self.assertEqual(self.qbit.limits["up_limit"], 6291456)

    def test_manual_changes_while_capped_become_new_restore_values(self):
        self.guard.step(app.VIDEO, 1000)
        self.qbit.limits = {"up_limit": 524288, "alt_up_limit": 8192}
        self.guard.step(app.VIDEO, 1010)
        self.assertEqual(self.qbit.limits, {"up_limit": 131072, "alt_up_limit": 8192})
        self.guard.step(app.IDLE, 1130)
        self.assertEqual(self.qbit.limits, {"up_limit": 524288, "alt_up_limit": 8192})

    def test_manual_change_before_restore_is_not_overwritten(self):
        self.guard.step(app.VIDEO, 1000)
        self.qbit.limits["up_limit"] = 999999
        self.guard.step(app.IDLE, 1120)
        self.assertEqual(self.qbit.limits, {"up_limit": 999999, "alt_up_limit": 1572864})

    def test_failed_cap_is_journaled_and_other_target_still_protected(self):
        other = FakeTarget(speedLimit=2147483647)
        other.name, other.cap = "slskd", 128
        self.guard.targets.append(other)
        self.qbit.set.side_effect = urllib.error.URLError("unavailable")
        self.assertFalse(self.guard.step(app.VIDEO, 1000))
        saved = json.loads(self.path.read_text())
        self.assertEqual(saved["targets"]["qbittorrent"]["up_limit"]["original"], 6291456)
        self.assertEqual(other.limits["speedLimit"], 128)
        self.qbit.set.side_effect = self.qbit.apply
        self.guard.step(app.VIDEO, 1015)
        self.guard.step(app.IDLE, 1135)
        self.assertEqual(self.qbit.limits["up_limit"], 6291456)
        self.assertEqual(other.limits["speedLimit"], 2147483647)

    def test_unconfirmed_api_write_does_not_discard_restore_state(self):
        self.guard.step(app.VIDEO, 1000)
        self.qbit.set.side_effect = None
        self.assertFalse(self.guard.step(app.IDLE, 1120))
        self.assertIn("up_limit", json.loads(self.path.read_text())["targets"]["qbittorrent"])
        self.qbit.set.side_effect = self.qbit.apply
        self.guard.step(app.IDLE, 1135)
        self.assertEqual(self.qbit.limits["up_limit"], 6291456)

    def test_crash_after_restore_write_is_recovered_idempotently(self):
        self.guard.step(app.VIDEO, 1000)
        self.qbit.limits = {"up_limit": 6291456, "alt_up_limit": 1572864}
        restarted = app.Guard(self.path, [self.qbit])
        restarted.step(app.IDLE, 1120)
        self.assertEqual(self.qbit.set.call_count, 1)
        self.assertEqual(restarted.state["targets"]["qbittorrent"], {})

    def test_dry_run_changes_neither_api_nor_state_file(self):
        status = self.path.parent / "streaming.json"
        guard = app.Guard(self.path, [self.qbit], dry_run=True, status_path=status)
        self.assertTrue(guard.step(app.VIDEO, 1000))
        self.qbit.set.assert_not_called()
        self.assertFalse(self.path.exists())
        self.assertFalse(status.exists())

    def test_backup_status_covers_cooldown_and_unknown_playback(self):
        status = self.path.parent / "streaming.json"
        guard = app.Guard(self.path, [self.qbit], status_path=status)
        for active, now, protected in ((app.VIDEO, 1000, True), (app.IDLE, 1119, True),
                                       (app.IDLE, 1120, False), (None, 1200, True),
                                       (app.MUSIC, 1400, False)):
            guard.step(active, now)
            self.assertEqual(json.loads(status.read_text()),
                             {"updated_at": now, "protect": protected})

    def test_corrupt_state_is_not_silently_discarded(self):
        self.path.write_text('{"targets": {}}')
        with self.assertRaises(ValueError):
            app.Guard(self.path, [self.qbit])


class ApiTests(unittest.TestCase):
    def test_qbit_write_changes_only_upload_fields(self):
        with patch.object(app, "request") as request:
            app.Qbit().set({"up_limit": 131072, "alt_up_limit": 131072})
        call = request.call_args
        fields = urllib.parse.parse_qs(call.kwargs["data"].decode())
        self.assertEqual(json.loads(fields["json"][0]),
                         {"up_limit": 131072, "alt_up_limit": 131072})
        self.assertEqual(call.kwargs["method"], "POST")

    def test_slskd_reads_kib_per_second(self):
        with patch.dict(app.os.environ, {"SLSKD_API_KEY": "test-key"}):
            slskd = app.Slskd()
        with patch.object(app, "request", return_value=json.dumps({
                "transfers": {"upload": {"speedLimit": 2147483647}}}).encode()) as request:
            self.assertEqual(slskd.get(), {"speedLimit": 2147483647})

    def test_slskd_updates_yaml_and_waits_for_reload_without_changing_other_options(self):
        config = ('# preserve this comment\nsoulseek:\n  listen_port: 50001\n'
                  'transfers:\n  download:\n    speed_limit: 500\n'
                  '  upload:\n    slots: 10\n    speed_limit: 2147483647 # upload only\n'
                  'web:\n  authentication:\n    password: "example: quoted"\n')
        with patch.dict(app.os.environ, {
                "SLSKD_API_KEY": "test-key", "SLSKD_USERNAME": "admin",
                "SLSKD_PASSWORD": "test-password"}):
            slskd = app.Slskd()
            with patch.object(app, "request", side_effect=[
                    b'{"token":"test-token"}', json.dumps(config).encode(), b'',
                    b'{"transfers":{"upload":{"speedLimit":2147483647}}}',
                    b'{"transfers":{"upload":{"speedLimit":128}}}',
            ]) as request, patch.object(app.time, "sleep") as sleep:
                slskd.set({"speedLimit": slskd.cap})
        calls = request.call_args_list
        self.assertTrue(calls[0].args[0].endswith("/session"))
        self.assertEqual(json.loads(calls[0].kwargs["data"]),
                         {"username": "admin", "password": "test-password"})
        self.assertEqual(calls[1].kwargs["headers"]["Authorization"], "Bearer test-token")
        self.assertTrue(calls[2].args[0].endswith("/options/yaml"))
        self.assertEqual(calls[2].kwargs["method"], "PUT")
        self.assertEqual(json.loads(calls[2].kwargs["data"]),
                         config.replace("2147483647", "128".ljust(10)))
        sleep.assert_called_once_with(0.2)

    def test_slskd_can_cap_an_empty_configuration(self):
        with patch.dict(app.os.environ, {
                "SLSKD_API_KEY": "test-key", "SLSKD_USERNAME": "admin",
                "SLSKD_PASSWORD": "test-password"}):
            slskd = app.Slskd()
            with patch.object(app, "request", side_effect=[
                    b'{"token":"test-token"}', b'""', b'',
                    b'{"transfers":{"upload":{"speedLimit":128}}}',
            ]) as request:
                slskd.set({"speedLimit": slskd.cap})
        self.assertEqual(json.loads(request.call_args_list[2].kwargs["data"]),
                         "transfers:\n  upload:\n    speed_limit: 128\n")

    def test_slskd_rejects_bad_configurations_without_writing_or_logging_their_contents(self):
        for config in ("[invalid", "[]", "transfers: null", "transfers:\n  upload: []",
                       "transfers: {}\ntransfers: {}"):
            with self.subTest(config=config), patch.dict(app.os.environ, {
                    "SLSKD_API_KEY": "test-key", "SLSKD_USERNAME": "admin",
                    "SLSKD_PASSWORD": "test-password"}):
                slskd = app.Slskd()
                with patch.object(app, "request", side_effect=[
                        b'{"token":"test-token"}', json.dumps(config).encode(),
                ]) as request:
                    with self.assertRaisesRegex(ValueError, "Invalid slskd"):
                        slskd.set({"speedLimit": 128})
                self.assertEqual(request.call_count, 2)

    def test_slskd_unconfirmed_reload_is_an_error_not_an_accepted_cap(self):
        with patch.dict(app.os.environ, {
                "SLSKD_API_KEY": "test-key", "SLSKD_USERNAME": "admin",
                "SLSKD_PASSWORD": "test-password"}):
            slskd = app.Slskd()
            with patch.object(app, "request", side_effect=[
                    b'{"token":"test-token"}', b'""', b'',
                    b'{"transfers":{"upload":{"speedLimit":2147483647}}}',
            ]), patch.object(app.time, "monotonic", side_effect=[100, 111]):
                with self.assertRaisesRegex(RuntimeError, "did not reload"):
                    slskd.set({"speedLimit": 128})

    def test_incomplete_api_preferences_are_explicit_errors(self):
        with patch.dict(app.os.environ, {"SLSKD_API_KEY": "test-key"}):
            clients = [app.Qbit(), app.Slskd()]
        with patch.object(app, "request", return_value=b'{}'):
            for client in clients:
                with self.assertRaises(ValueError):
                    client.get()

    def test_jellyfin_uses_current_authorization_not_disabled_legacy_headers(self):
        with patch.dict(app.os.environ, {"JELLYFIN_API_KEY": "test-key"}), \
                patch.object(app, "request", return_value=b'[]') as request:
            self.assertEqual(app.Jellyfin().active(), app.IDLE)
        self.assertEqual(request.call_args.kwargs["headers"],
                         {"Authorization": 'MediaBrowser Token="test-key"'})

    def test_plex_failure_does_not_restore_when_other_server_is_idle(self):
        with patch.object(app, "Guard") as guard, patch.object(app, "Slskd"), \
                patch.object(app, "Plex") as plex, patch.object(app, "Jellyfin") as jellyfin, \
                patch("sys.argv", ["guard", "--once"]):
            plex.return_value.active.side_effect = urllib.error.URLError("offline")
            jellyfin.return_value.active.return_value = app.IDLE
            self.assertEqual(app.main(), 1)
            self.assertIsNone(guard.return_value.step.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
