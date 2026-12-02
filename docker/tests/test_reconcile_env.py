import argparse
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    "reconcile_env", Path(__file__).parents[1] / "scripts/reconcile-env.py",
)
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


class ParserTests(unittest.TestCase):
    def test_values_quotes_multiline_and_comments(self):
        text = (
            "# not an assignment\n"
            "A='literal$! # value' # private comment\n"
            'B="double\\"quote\\\\slash"\n'
            "C=unquoted#literal # comment\n"
            "EMPTY=  # deliberately empty\n"
            "export MULTI='first\nKEY=not-a-key\nlast'\n"
            "APOSTROPHE='it\\'s literal'\n"
        )
        entries = migration.assignments(text)
        self.assertEqual(list(entries), ["A", "B", "C", "EMPTY", "MULTI", "APOSTROPHE"])
        self.assertEqual(text[entries["C"].start:entries["C"].end], "unquoted#literal")
        self.assertEqual(text[entries["EMPTY"].start:entries["EMPTY"].end], "")
        self.assertEqual(text[entries["MULTI"].start:entries["MULTI"].end], "'first\nKEY=not-a-key\nlast'")

    def test_reorder_preserves_literals_but_not_private_comments(self):
        original = "A='first\nsecond' # private comment\nB=  raw#text  # old\nEMPTY=\n"
        template = "# canonical\nEMPTY=''\nB='' # public note\nA=''\n"
        result, added = migration.render(template, original, set())
        self.assertEqual(result, "# canonical\nEMPTY=\nB=raw#text # public note\nA='first\nsecond'\n")
        self.assertEqual(added, set())
        self.assertEqual(migration.render(template, result, set())[0], result)

    def test_new_values_require_exact_explicit_opt_in(self):
        with self.assertRaisesRegex(migration.ReconcileError, "allow-new"):
            migration.render("A=''\nB=info\n", "A=old\n", set())
        self.assertEqual(
            migration.render("A=''\nB=info\n", "A=old\n", {"B"}),
            ("A=old\nB=info\n", {"B"}),
        )
        with self.assertRaises(migration.ReconcileError):
            migration.render("A=''\n", "A=old\n", {"A"})

    def test_unknown_keys_are_never_dropped(self):
        with self.assertRaisesRegex(migration.ReconcileError, "Production-only"):
            migration.render("A=''\n", "A=one\nLEGACY=two\n", set())

    def test_host_id_rename_preserves_literals_without_defaulting(self):
        original = "UID='1234'\nGID=5678\nA='private$token'\n"
        template = "HOST_UID=1000\nHOST_GID=1000\nA=''\n"
        renames = migration.active_renames(migration.assignments(original), migration.HOST_ID_RENAMES)
        result, added = migration.render(template, original, set(), renames)
        self.assertEqual(result, "HOST_UID='1234'\nHOST_GID=5678\nA='private$token'\n")
        self.assertEqual(added, set())
        migration.verify_values(
            {"UID": "1234", "GID": "5678", "A": "token"},
            {"HOST_UID": "1234", "HOST_GID": "5678", "A": "token"},
            set(), renames,
        )

    def test_host_id_collisions_and_missing_values_are_refused(self):
        for text in ("UID=1\nHOST_UID=1\nGID=2\n", "UID=1\nGID=2\nHOST_GID=3\n", "UID=1\n"):
            with self.subTest(keys=list(migration.assignments(text))), \
                    self.assertRaises(migration.ReconcileError):
                migration.active_renames(migration.assignments(text), migration.HOST_ID_RENAMES)
        self.assertEqual(
            migration.active_renames({"HOST_UID": "1", "HOST_GID": "2"}, migration.HOST_ID_RENAMES), {},
        )

    def test_generic_rename_moves_literal_and_aliases_baseline(self):
        original = "OLD_USER=me\nOLD_PASS='multi\nline # literal'  # private note\nA=kept"
        renames = {"OLD_USER": "USER", "OLD_PASS": "PASS"}
        result, added = migration.render("A=''\nUSER=danteb\nPASS=''\n", original, set(), renames)
        self.assertEqual(result, "A=kept\nUSER=me\nPASS='multi\nline # literal'\n")
        self.assertEqual(added, set())
        alias = migration.aliased(original, renames)
        self.assertTrue(alias.startswith(original + "\n"))
        entries = migration.assignments(alias)
        self.assertEqual(list(entries), ["OLD_USER", "OLD_PASS", "A", "USER", "PASS"])
        self.assertEqual(alias[entries["PASS"].start:entries["PASS"].end], "'multi\nline # literal'")

    def test_unsupported_syntax_and_duplicates_fail_without_values(self):
        for text in ("A=private\nA=private\n", "INVALID private\n", "A='private\n", "A='private' trailing\n"):
            with self.subTest(case=text[:2]), self.assertRaises(migration.ReconcileError) as error:
                migration.assignments(text)
            self.assertNotIn("private", str(error.exception))

    def test_effective_value_changes_and_removals_are_blocked(self):
        for candidate in ({"A": "changed"}, {}, {"A": "same", "UNEXPECTED": ""}):
            with self.assertRaises(migration.ReconcileError):
                migration.verify_values({"A": "same"}, candidate, set())
        migration.verify_values({"A": "same"}, {"A": "same", "NEW": ""}, {"NEW"})

    def test_only_whole_file_imports_accept_added_keys(self):
        before = {"services": {
            "whole": {"environment": {"A": "one", "B": "two"}},
            "narrow": {"environment": {"A": "one"}},
        }}
        after = migration.expected_model(
            before, {"A": "one", "B": "two"}, {"A": "one", "B": "two", "NEW": ""}, {"NEW"},
        )
        self.assertEqual(after["services"]["whole"]["environment"]["NEW"], "")
        self.assertNotIn("NEW", after["services"]["narrow"]["environment"])
        self.assertNotIn("NEW", before["services"]["whole"]["environment"])

    def test_only_whole_file_imports_rename_host_settings(self):
        before = {"services": {
            "whole": {"environment": {"UID": "1234", "GID": "5678", "A": "token"}},
            "narrow": {"environment": {"PUID": "1234", "PGID": "5678"}, "user": "1234:5678"},
        }}
        after = migration.expected_model(
            before, {"UID": "1234", "GID": "5678", "A": "token"},
            {"HOST_UID": "1234", "HOST_GID": "5678", "A": "token"}, set(), migration.HOST_ID_RENAMES,
        )
        self.assertEqual(
            after["services"]["whole"]["environment"],
            {"HOST_UID": "1234", "HOST_GID": "5678", "A": "token"},
        )
        self.assertEqual(before["services"]["narrow"], after["services"]["narrow"])

    def test_compose_failure_diagnostics_never_escape(self):
        result = subprocess.CompletedProcess([], 1, stdout="private", stderr="private")
        with patch.object(migration.subprocess, "run", return_value=result), \
                self.assertRaises(migration.ReconcileError) as error:
            migration.compose(Path("/example"), Path("/example/.env"))
        self.assertNotIn("private", str(error.exception))

    def test_canonical_template_covers_all_compose_references(self):
        directory = Path(__file__).parents[1]
        keys = migration.assignments((directory / "sample.env").read_text(encoding="utf-8")).keys()
        references = set()
        for path in directory.glob("*.yml"):
            references.update(migration.re.findall(r"\$\{([A-Za-z_][A-Za-z0-9_]*)", path.read_text(encoding="utf-8")))
        self.assertEqual(references - keys, set())
        self.assertNotIn("UID", keys)
        self.assertNotIn("GID", keys)
        self.assertEqual(references & migration.HOST_ID_RENAMES.keys(), set())


class BackupPruningTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)

    def backup(self, name, *extra):
        path = self.directory / name
        path.mkdir()
        for entry in (".env", *extra):
            (path / entry).write_text("private")
        return path

    def test_prunes_only_own_expired_backups(self):
        now = migration.datetime(2026, 12, 20, tzinfo=migration.timezone.utc)
        expired = self.backup("20261205T235959Z.abc_1234")
        recent = self.backup("20261206T000000Z.def_5678")
        newest = self.backup("20261101T000000Z.newest00")
        unexpected = self.backup("20261101T000000Z.extra000", "notes")
        foreign = [self.backup("arr-ai-20261101T000000Z.abcd1234"), self.backup("20261101T000000Z.manual")]
        (self.directory / "reconcile.lock").write_text("")
        if os.name == "posix":
            (expired / ".env").chmod(0)  # Pruning must never need to read a backup.
            target = self.backup("outside")
            (self.directory / "20261101T000000Z.symlink0").symlink_to(target)
        with patch("sys.stderr", new_callable=io.StringIO) as errors:
            pruned = migration.prune_backups(self.directory, newest, now)
        self.assertEqual(pruned, ["20261205T235959Z.abc_1234"])
        self.assertFalse(expired.exists())
        for path in (recent, newest, unexpected, *foreign, self.directory / "reconcile.lock"):
            self.assertTrue(path.exists(), path.name)
        self.assertIn("20261101T000000Z.extra000", errors.getvalue())
        self.assertNotIn("private", errors.getvalue())
        if os.name == "posix":
            self.assertTrue((target / ".env").exists())


@unittest.skipUnless(os.name == "posix", "Server file ownership and permission semantics")
class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.directory = self.root / "repository" / "docker"
        self.directory.mkdir(parents=True)
        self.source = self.directory / ".env"
        self.original = b"A='unchanged$value'\nB=\n"
        self.source.write_bytes(self.original)
        self.source.chmod(0o600)
        (self.directory / "sample.env").write_text("# canonical\nB=''\nA=''\n")
        self.args = argparse.Namespace(
            directory=self.directory, template=None, backup_dir=self.root / "backups",
            inventory=False, apply=False, allow_new=[], rename_host_ids=False, renames={},
        )
        self.model = {"services": {"probe": {"environment": {"A": "unchanged$value", "B": ""}}}}

    def fake_compose(self, directory, path, probe=False):
        return {"A": "unchanged$value", "B": ""} if probe else self.model

    def run_migration(self):
        with patch("sys.stdout", new_callable=io.StringIO) as output:
            migration.reconcile(self.args)
        self.assertNotIn("unchanged$value", output.getvalue())

    def test_dry_run_does_not_replace_and_cleans_candidates(self):
        with patch.object(migration, "compose", side_effect=self.fake_compose):
            self.run_migration()
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertEqual(list(self.directory.glob(".env.reconcile-*")), [])
        self.assertEqual(list(self.args.backup_dir.glob("*/.env")), [])

    def test_apply_makes_private_exact_backup_and_preserves_owner(self):
        self.args.apply = True
        metadata = self.source.stat()
        expired = self.args.backup_dir / "20200101T000000Z.expired0"
        expired.mkdir(parents=True)
        (expired / ".env").write_bytes(self.original)
        with patch.object(migration, "compose", side_effect=self.fake_compose):
            self.run_migration()
        self.assertFalse(expired.exists())
        self.assertEqual(self.source.read_text(), "# canonical\nB=\nA='unchanged$value'\n")
        backups = list(self.args.backup_dir.glob("*/.env"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), self.original)
        self.assertEqual(stat.S_IMODE(backups[0].stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(backups[0].parent.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.source.stat().st_mode), 0o600)
        self.assertEqual((self.source.stat().st_uid, self.source.stat().st_gid), (metadata.st_uid, metadata.st_gid))
        self.assertEqual(list(self.directory.glob(".env.reconcile-*")), [])

    def test_post_apply_failure_restores_original(self):
        self.args.apply = True
        expired = self.args.backup_dir / "20200101T000000Z.expired0"
        expired.mkdir(parents=True)
        (expired / ".env").write_bytes(self.original)
        calls = 0

        def failing_compose(directory, path, probe=False):
            nonlocal calls
            calls += 1
            if calls == 5:
                raise migration.ReconcileError("Synthetic validation failure")
            return self.fake_compose(directory, path, probe)

        with patch.object(migration, "compose", side_effect=failing_compose), \
                self.assertRaisesRegex(migration.ReconcileError, "original .env restored"):
            self.run_migration()
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertEqual(len(list(self.args.backup_dir.glob("*/.env"))), 2)
        self.assertTrue(expired.exists())
        self.assertEqual(list(self.directory.glob(".env.reconcile-*")), [])

    def test_changed_preview_never_replaces(self):
        calls = 0

        def changed_compose(directory, path, probe=False):
            nonlocal calls
            calls += 1
            return {"services": {}} if calls == 4 else self.fake_compose(directory, path, probe)

        self.args.apply = True
        with patch.object(migration, "compose", side_effect=changed_compose), \
                self.assertRaisesRegex(migration.ReconcileError, "settings would change"):
            self.run_migration()
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_concurrent_edit_is_not_overwritten(self):
        def concurrent_compose(directory, path, probe=False):
            self.source.write_text("A=external-edit\nB=\n")
            return self.fake_compose(directory, path, probe)

        with patch.object(migration, "compose", side_effect=concurrent_compose), \
                self.assertRaisesRegex(migration.ReconcileError, "concurrently"):
            self.run_migration()
        self.assertEqual(self.source.read_text(), "A=external-edit\nB=\n")

    def test_insecure_permissions_and_symlinks_are_refused(self):
        self.source.chmod(0o644)
        with self.assertRaisesRegex(migration.ReconcileError, "group or others"):
            self.run_migration()
        self.source.unlink()
        self.source.symlink_to(self.directory / "sample.env")
        with self.assertRaisesRegex(migration.ReconcileError, "symlink"):
            self.run_migration()

    @unittest.skipUnless(os.environ.get("RUN_COMPOSE_ENV_TESTS") == "1", "Opt-in real Compose integration")
    def test_real_compose_preserves_quoted_multiline_and_new_defaults(self):
        self.source.write_text(
            "A='literal$ # token'\nMULTI='one\ntwo'\nDOUBLE=\"back\\\\slash\\\"quote\"\nEMPTY=\n"
        )
        (self.directory / "sample.env").write_text(
            "# canonical\nEMPTY=''\nMULTI=''\nDOUBLE=''\nA=''\nLOG_LEVEL=info\n"
        )
        (self.directory / "docker-compose.yml").write_text(json.dumps({
            "name": "env-reconcile-test",
            "services": {
                "whole": {"image": "busybox", "env_file": [".env"]},
                "narrow": {"image": "busybox", "environment": {"LOG_LEVEL": "${LOG_LEVEL:-info}"}},
            },
        }))
        before = migration.compose(self.directory, self.source, probe=True)
        self.args.allow_new = ["LOG_LEVEL"]
        self.args.apply = True
        self.run_migration()
        after = migration.compose(self.directory, self.source, probe=True)
        migration.verify_values(before, after, {"LOG_LEVEL"})
        self.assertEqual(list(migration.assignments(self.source.read_text())), ["EMPTY", "MULTI", "DOUBLE", "A", "LOG_LEVEL"])

    @unittest.skipUnless(os.environ.get("RUN_COMPOSE_ENV_TESTS") == "1", "Opt-in real Compose integration")
    def test_real_compose_host_id_rollout_preserves_container_identity(self):
        self.source.write_text("UID='1234'\nGID=5678\nA='literal$ # token'\n")
        (self.directory / "sample.env").write_text("# canonical\nHOST_UID=1000\nHOST_GID=1000\nA=''\n")
        configuration = {
            "name": "env-reconcile-test",
            "services": {
                "whole": {"image": "busybox", "env_file": [".env"]},
                "narrow": {
                    "image": "busybox",
                    "user": "${HOST_UID:-${UID}}:${HOST_GID:-${GID}}",
                    "environment": {"PUID": "${HOST_UID:-${UID}}", "PGID": "${HOST_GID:-${GID}}"},
                },
            },
        }
        compose_file = self.directory / "docker-compose.yml"
        compose_file.write_text(json.dumps(configuration))
        before = migration.compose(self.directory, self.source)
        self.args.renames = dict(migration.HOST_ID_RENAMES)
        self.args.apply = True
        self.run_migration()
        after = migration.compose(self.directory, self.source)
        self.assertEqual(after["services"]["narrow"], before["services"]["narrow"])
        environment = after["services"]["whole"]["environment"]
        self.assertEqual((environment["HOST_UID"], environment["HOST_GID"]), ("1234", "5678"))
        self.assertNotIn("UID", environment)
        self.assertNotIn("GID", environment)
        # Remove the rollout fallback only after both new names are installed.
        compose_file.write_text(
            json.dumps(configuration).replace("${HOST_UID:-${UID}}", "${HOST_UID}")
            .replace("${HOST_GID:-${GID}}", "${HOST_GID}")
        )
        self.assertEqual(migration.compose(self.directory, self.source), after)

    @unittest.skipUnless(os.environ.get("RUN_COMPOSE_ENV_TESTS") == "1", "Opt-in real Compose integration")
    def test_real_compose_rename_changes_only_new_name_references(self):
        self.source.write_text("OLD_PASS='literal # token'\nA=kept\n")
        (self.directory / "sample.env").write_text("# canonical\nA=''\nPASS=''\n")
        configuration = {
            "name": "env-reconcile-test",
            "services": {
                "whole": {"image": "busybox", "env_file": [".env"]},
                "consumer": {"image": "busybox", "environment": {"PASS": "${PASS:-}", "A": "${A}"}},
            },
        }
        compose_file = self.directory / "docker-compose.yml"
        compose_file.write_text(json.dumps(configuration))
        before = migration.compose(self.directory, self.source)
        self.args.renames = {"OLD_PASS": "PASS"}
        self.args.apply = True
        self.run_migration()
        after = migration.compose(self.directory, self.source)
        self.assertEqual(after["services"]["consumer"]["environment"], {"PASS": "literal # token", "A": "kept"})
        self.assertEqual(before["services"]["consumer"]["environment"]["PASS"], "")
        self.assertEqual(after["services"]["whole"]["environment"], {"A": "kept", "PASS": "literal # token"})

        # A Compose reference to the old name would silently lose its value: refuse it.
        self.source.write_text("OLD_PASS=token\nA=kept\n")
        configuration["services"]["consumer"]["environment"]["LEGACY"] = "${OLD_PASS:-}"
        compose_file.write_text(json.dumps(configuration))
        with self.assertRaisesRegex(migration.ReconcileError, "settings would change"):
            self.run_migration()
        self.assertEqual(self.source.read_text(), "OLD_PASS=token\nA=kept\n")


if __name__ == "__main__":
    unittest.main()
