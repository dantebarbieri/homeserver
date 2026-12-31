"""The scripts that make the single-origin cutover possible without root: the
lock holder, the backup, and deploy-games.sh under a lock someone else holds.

Uses production's lock path and container names, so it runs only when asked
(GAMES_CUTOVER_DOCKER=1), never on Calcifer.
"""
import gzip
import os
import sqlite3
import subprocess
import tarfile
import tempfile
import time
import unittest
from pathlib import Path

DOCKER = Path(__file__).resolve().parents[1]
SCRIPTS = DOCKER / "scripts"
LOCK = "/run/lock/homeserver-compose.lock"
LABEL = "test=games-cutover"
STATE = {"pandemic": "/data", "stratego": "/var/lib/field-tactics", "sorry": "/data", "fivecrowns": "/data",
         "flip7": "/data", "rage": "/data", "skyjo": "/var/lib/skyjo"}
# Keeps a WAL database open and writes to it all the time, as a game does.
WRITER = """
import sqlite3, time
db = sqlite3.connect("/state/game.db", isolation_level=None)
db.execute("PRAGMA journal_mode=WAL")
db.execute("CREATE TABLE IF NOT EXISTS pairs (a INTEGER, b INTEGER)")
i = 0
while True:
    i += 1
    db.execute("BEGIN"); db.execute("INSERT INTO pairs VALUES (?, 0)", (i,)); db.execute("UPDATE pairs SET b = a WHERE a = ?", (i,)); db.execute("COMMIT")
    time.sleep(0.001)
"""


def run(*args, ok=True, **env):
    result = subprocess.run([str(a) for a in args], capture_output=True, text=True, env={**os.environ, **env})
    if ok and result.returncode:
        raise AssertionError(f"{args}\n{result.stdout}{result.stderr}")
    return result


@unittest.skipUnless(os.environ.get("GAMES_CUTOVER_DOCKER") == "1", "needs GAMES_CUTOVER_DOCKER=1")
class LockTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.env = {"GAMES_ORIGIN_DIR": str(self.dir / "state")}
        self.addCleanup(self.lock, "release", ok=False)
        # A docker that only writes down what it was asked.
        self.calls = self.dir / "calls"
        fake = self.dir / "docker"
        fake.write_text(f'#!/bin/sh\necho "$*" >> {self.calls}\n')
        fake.chmod(0o755)
        self.path = f"{self.dir}:{os.environ['PATH']}"

    def lock(self, action, ok=True):
        return run(SCRIPTS / "hold-compose-lock.sh", action, ok=ok, **self.env)

    def free(self):
        return run("sh", "-c", f"exec 9<{LOCK}; flock -n -x 9", ok=False).returncode == 0

    def test_hold_outlives_its_shell_until_released(self):
        self.assertTrue(self.free())
        self.assertNotEqual(self.lock("status", ok=False).returncode, 0)
        self.lock("hold")
        self.assertFalse(self.free())
        self.lock("status")
        self.assertNotEqual(self.lock("hold", ok=False).returncode, 0)
        self.lock("release")
        self.assertTrue(self.free())

    def test_hold_fails_while_a_deploy_runs(self):
        deploy = subprocess.Popen(["bash", "-c", 'exec 9<"$0"; flock -x 9; exec sleep 60', LOCK])
        time.sleep(0.5)
        self.assertIn("NOT locked", self.lock("hold", ok=False).stderr)
        deploy.kill()
        deploy.wait()

    def test_a_dead_holder_is_noticed(self):
        self.lock("hold")
        run("kill", "-9", (self.dir / "state/lock.pid").read_text().strip())
        time.sleep(0.2)
        self.assertIn("NOT locked", self.lock("status", ok=False).stderr)
        self.lock("hold")

    def test_deploy_games_uses_the_held_lock(self):
        self.lock("hold")
        deploy = [SCRIPTS / "deploy-games.sh", "--build-only"]
        # Without the variable it waits. `timeout` also ends its flock.
        self.assertEqual(run("timeout", "3", *deploy, ok=False, PATH=self.path).returncode, 124)
        self.assertFalse(self.calls.exists())
        run(*deploy, PATH=self.path, HOMESERVER_COMPOSE_LOCK_HELD="1")
        self.lock("status")
        builds = [line for line in self.calls.read_text().splitlines() if line.startswith("build ")]
        self.assertEqual(len(builds), 15)  # Two per game, and Pandemic's replay check.
        skyjo, = [line for line in builds if "-t skyjo-server:candidate" in line]
        self.assertIn("--build-arg VITE_ACCOUNTS=1 ", skyjo)
        self.assertNotIn("VITE_ACCOUNTS_URL", skyjo)


@unittest.skipUnless(os.environ.get("GAMES_CUTOVER_DOCKER") == "1", "needs GAMES_CUTOVER_DOCKER=1")
class BackupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.dir = Path(temp.name)
        cls.addClassCleanup(cls.remove)
        for name in ["accounts", "skyjo"]:
            run("docker", "run", "-d", "--label", LABEL, "--name", f"{name}_postgres", "-e", "POSTGRES_PASSWORD=only-for-this-test",
                "-e", f"POSTGRES_USER={name}", "postgres:17-alpine")
        for game, path in STATE.items():
            run("docker", "volume", "create", "--label", LABEL, f"cutover-{game}")
            # Skyjo keeps only plain files there.
            command = ["sh", "-c", "echo '{}' > /state/model.json; sleep 1800"] if game == "skyjo" else ["python", "-c", WRITER]
            run("docker", "run", "-d", "--label", LABEL, "--name", f"{game}_server", "-v", f"cutover-{game}:{path}",
                "-v", f"cutover-{game}:/state", "python:3.13-alpine", *command)
        for name in ["accounts", "skyjo"]:
            for _ in range(60):
                made = run("docker", "exec", f"{name}_postgres", "psql", "-h", "127.0.0.1", "-U", name, "-c",
                           "CREATE TABLE IF NOT EXISTS kept AS SELECT 'row-to-keep' AS value", ok=False)
                if made.returncode == 0:
                    break
                time.sleep(1)

    @classmethod
    def remove(cls):
        for kind, args in [("container", ["rm", "-f", "-v"]), ("volume", ["volume", "rm"])]:
            listing = ["ps", "-aq"] if kind == "container" else ["volume", "ls", "-q"]
            names = run("docker", *listing, "--filter", f"label={LABEL}").stdout.split()
            if names:
                run("docker", *args, *names)

    def backup(self, name, ok=True):
        return run(SCRIPTS / "backup-games.sh", self.dir / name, ok=ok)

    def check(self, name):
        out = self.dir / name
        self.assertEqual(out.stat().st_mode & 0o777, 0o700)
        files = sorted(p.name for p in out.iterdir())
        self.assertEqual(files, sorted([f"{g}_server.tar.gz" for g in STATE] + ["accounts_postgres.sql.gz", "skyjo_postgres.sql.gz"]))
        self.assertEqual({p.stat().st_mode & 0o777 for p in out.iterdir()}, {0o600})
        for database in ["accounts", "skyjo"]:
            self.assertIn(b"row-to-keep", gzip.decompress((out / f"{database}_postgres.sql.gz").read_bytes()))
        for game in STATE:
            with tarfile.open(out / f"{game}_server.tar.gz") as archive:
                if game == "skyjo":
                    self.assertEqual(archive.extractfile("./model.json").read(), b"{}\n")
                    continue
                self.assertEqual([m for m in archive.getnames() if "-wal" in m or "-shm" in m], [])
                copy = self.dir / f"{name}-{game}.db"
                copy.write_bytes(archive.extractfile("./game.db").read())
            db = sqlite3.connect(copy)
            count, last, torn = db.execute("SELECT count(*), max(a), sum(a <> b) FROM pairs").fetchone()
            db.close()
            self.assertGreater(count, 0)
            self.assertEqual((count, torn), (last, 0), "the copy misses or splits a write")

    def test_live_then_stopped(self):
        report = self.backup("live").stdout
        self.assertEqual(report.count("\nok ") + report.startswith("ok "), 9)
        self.check("live")
        self.assertNotEqual(self.backup("live", ok=False).returncode, 0, "never writes over a backup")
        # The writers carry on, and can still open their database.
        rows = lambda: int(run("docker", "exec", "rage_server", "python", "-c",
                               "import sqlite3; print(sqlite3.connect('/state/game.db').execute('SELECT count(*) FROM pairs').fetchone()[0])").stdout)
        before = rows()
        time.sleep(1)
        self.assertGreater(rows(), before)
        # Killed servers leave a -wal behind; one that closed cleanly does not.
        run("docker", "kill", *[f"{g}_server" for g in STATE])
        run("docker", "run", "--rm", "-v", "cutover-rage:/state", "python:3.13-alpine", "python", "-c",
            "import sqlite3; db = sqlite3.connect('/state/game.db'); db.execute('SELECT count(*) FROM pairs').fetchone(); db.close()")
        left = run("docker", "run", "--rm", "-v", "cutover-rage:/state:ro", "alpine:3", "ls", "/state").stdout.split()
        self.assertEqual(left, ["game.db"])
        self.backup("stopped")
        self.check("stopped")

    def test_zz_failures_are_reported(self):
        run("docker", "stop", "accounts_postgres")
        self.assertNotEqual(self.backup("no-database", ok=False).returncode, 0)
        run("docker", "start", "accounts_postgres")


if __name__ == "__main__":
    unittest.main()
