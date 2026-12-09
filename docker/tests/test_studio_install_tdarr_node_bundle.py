import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import unittest
import uuid
import zipfile


ROOT = Path(__file__).resolve().parents[2]
INSTALLER = ROOT / "macos/install/install-tdarr-node-bundle.sh"
BASH = shutil.which("bash")
LABEL = "com.danteb.studio-tdarr"
PINNED = {
    "3.12.00": "60c0372a2d721f56e87258888e66d28dbf3de795ae1b4022d0721f4d8c0f78b9",
    "3.08.00": "571c935dffcb05e12b66e5c28cea9479577a01d3bdc01ac39c41e86105668488",
}
STAMP = "20261209T220000Z"

# Stand-ins for the macOS tools the script calls, so its own logic runs
# unchanged. Flags are files in the state directory because the worker side
# runs under `env -i`, which drops the environment.
STUBS = {
    "uname": "echo Darwin",
    "id": r"""
case "$*" in
    -u) echo 0 ;;
    "-u _studio") [[ -e @STATE@/studio-root ]] && echo 0 || echo 499 ;;
    -un) [[ -e @STATE@/wrong-user ]] && echo root || echo _studio ;;
    *) exec @REAL_ID@ "$@" ;;
esac
""",
    "sudo": r"""
while [[ $1 == -n || $1 == -H ]]; do shift; done
if [[ $1 == -u ]]; then
    echo "sudo-as $2" >>@STATE@/log
    for arg in "$@"; do
        [[ $arg == -c ]] && echo "sudo-script-as $2" >>@STATE@/log
    done
    shift 2
fi
args=()
for arg in "$@"; do
    [[ $arg == PATH=* ]] && arg="PATH=@BIN@:${arg#PATH=}:$PATH"
    args+=("$arg")
done
exec "${args[@]}"
""",
    "launchctl": r"""
echo "launchctl $*" >>@STATE@/log
case $1 in
    print) [[ -e @STATE@/loaded ]] ;;
    print-disabled)
        [[ -e @STATE@/enabled ]] && state=enabled || state=disabled
        printf 'disabled services = {\n\t"%s" => %s\n}\n' @LABEL@ "$state" ;;
    *) exit 1 ;;
esac
""",
    "pgrep": r"""
echo "pgrep $*" >>@STATE@/log
[[ -s @STATE@/workers ]] && cat @STATE@/workers
""",
    "date": "cat @STATE@/stamp",
    "shasum": r"""
[[ $1 == -a && $2 == 256 ]] || exit 2
exec @PY@ -c 'import hashlib, sys; print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest() + "  " + sys.argv[1])' "$3"
""",
    "stat": r"""
[[ $1 == -f && $2 == %Lp ]] || exit 2
exec @PY@ -c 'import os, stat, sys; print(format(stat.S_IMODE(os.stat(sys.argv[1]).st_mode), "o"))' "$3"
""",
    "codesign": r"""
echo "codesign $*" >>@STATE@/log
[[ ! -e @STATE@/codesign-fails ]] || { echo "${@: -1}: invalid signature" >&2; exit 1; }
""",
    # Unpacks over existing files and keeps the archived modes, as ditto -x -k does.
    "ditto": r"""
echo "ditto $*" >>@STATE@/log
if [[ $1 == -x ]]; then
    [[ ! -e @STATE@/unpack-fails ]] || { echo "ditto: unpacking failed" >&2; exit 1; }
    exec @PY@ -c '
import os, sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as bundle:
    for info in bundle.infolist():
        path = bundle.extract(info, sys.argv[2])
        if info.external_attr >> 16:
            os.chmod(path, info.external_attr >> 16 & 0o7777)
' "${@: -2:1}" "${@: -1}"
fi
[[ $1 == --clone ]] || exit 2
# Like ditto, a link given as the source is followed; links inside are kept.
[[ ! -L $2 ]] || exec cp -pLR "$2" "$3"
exec cp -pPR "$2" "$3"
""",
}

# The live node tree: program files plus the state the upgrade must keep.
LIVE = {
    "Tdarr_Node": ("node 3.08.00\n", 0o755),
    "runtime/Tdarr_Node_Runtime": ("runtime\n", 0o755),
    "public/static/app-3.08.js": ("old static file\n", 0o644),
    "configs/Tdarr_Node_Config.json": ('{"nodeName": "Studio-Native"}\n', 0o644),
    "logs/Tdarr_Node_Log.txt": ("old log\n", 0o644),
    "Custom/hevc-offload-v2.cjs": ("// module\n", 0o644),
    "assets/app/plugins/FlowPlugins/plugin.js": ("// downloaded plugin\n", 0o644),
    ".node-state": ("hidden state\n", 0o600),
    "Custom.superseded.20261101000000/hevc-offload-v1.cjs": ("// root-owned leftover\n", 0o644),
}
# Links in the live tree, at the top level and inside a directory: name -> target.
LIVE_LINKS = {
    "node-config.json": "configs/Tdarr_Node_Config.json",
    "Custom/current.cjs": "hevc-offload-v2.cjs",
}


def mode_of(path):
    return stat.S_IMODE(path.lstat().st_mode)


def describe(path):
    if path.is_symlink():
        return ("-> " + os.readlink(path), None)
    return (None if path.is_dir() else path.read_bytes(), mode_of(path))


def snapshot(path):
    """Every entry under path, including the root's own mode, with contents and modes."""
    entries = {str(p.relative_to(path)): describe(p) for p in sorted(path.rglob("*"))}
    entries["."] = (None, mode_of(path))
    return entries


@unittest.skipUnless(
    BASH and shutil.which("cp") and shutil.which("id") and os.name == "posix" and os.geteuid() != 0,
    "needs bash, cp and a non-root POSIX user",
)
class StudioInstallTdarrNodeBundleTests(unittest.TestCase):
    def setUp(self):
        self.workspace = ROOT / "docker/tests" / (".studio-bundle-test-" + uuid.uuid4().hex)
        self.addCleanup(shutil.rmtree, self.workspace, True)
        self.build()

    def build(self):
        """A fresh fake Studio: a stopped node, its live tree, two reviewed bundles and stubs."""
        ws = self.workspace
        shutil.rmtree(ws, ignore_errors=True)
        for path in ("state", "bin", "tmp", "bundles", "home/tdarr", "macos/install"):
            (ws / path).mkdir(parents=True)
        self.home = ws / "home"
        self.live = self.home / "tdarr"
        for name, (text, mode) in LIVE.items():
            path = self.live / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            path.chmod(mode)
        for name, target in LIVE_LINKS.items():
            (self.live / name).symlink_to(target)
        self.live.chmod(0o750)
        (self.home / "tdarr-start-paused").write_text("false\n")
        (self.home / "tdarr-api-key").write_text("not-a-real-key\n")
        self.flag("stamp", STAMP + "\n")
        self.pins = {
            "3.12.00": self.make_bundle("3.12.00"),
            "3.08.00": self.make_bundle("3.08.00"),
        }
        self.script = ws / "macos/install/install-tdarr-node-bundle.sh"
        self.write_script()
        for name, body in STUBS.items():
            stub = ws / "bin" / name
            body = (
                body.replace("@STATE@", str(ws / "state"))
                .replace("@BIN@", str(ws / "bin"))
                .replace("@LABEL@", LABEL)
                .replace("@PY@", sys.executable)
                .replace("@REAL_ID@", shutil.which("id"))
            )
            stub.write_text("#!/bin/bash\n" + body + "\n")
            stub.chmod(0o755)

    def make_bundle(self, version, name=None, reports=None, node_mode=0o755):
        """A small Tdarr_Node.zip laid out like the official darwin_arm64 bundle."""
        path = self.workspace / "bundles" / (name or f"Tdarr_Node-{version}.zip")
        files = {
            "Tdarr_Node": (f"node {reports or version}\n", node_mode),
            "runtime/Tdarr_Node_Runtime": ("runtime\n", 0o755),
            f"public/static/app-{version}.js": ("new static file\n", 0o644),
            "node_modules/example/index.js": (f"// {version}\n", 0o644),
            "tools/tdarr-cli": ("cli\n", 0o755),
        }
        with zipfile.ZipFile(path, "w") as bundle:
            for member, (text, mode) in files.items():
                info = zipfile.ZipInfo(member)
                info.external_attr = (stat.S_IFREG | mode) << 16
                bundle.writestr(info, text)
        return path

    def write_script(self):
        """The real script, pointed at the fake Studio, bare tool names and the test bundles' digests."""
        ws = self.workspace
        text = re.sub(r"(?<![\w./-])/(?:usr/)?s?bin/([a-z][\w-]*)", r"\1", INSTALLER.read_text())
        replacements = [
            ("home=/var/lib/studio-worker", f"home={ws}/home"),
            ("/private/tmp/studio-tdarr-bundle", f"{ws}/tmp/studio-tdarr-bundle"),
        ]
        for version, bundle in self.pins.items():
            digest = hashlib.sha256(bundle.read_bytes()).hexdigest()
            replacements.append((f'"{version} {PINNED[version]}"', f'"{version} {digest}"'))
        for old, new in replacements:
            assert old in text, f"{old} is missing from {INSTALLER.name}"
            text = text.replace(old, new)
        self.script.write_text(text)

    def run_script(self, *args):
        return subprocess.run(
            [BASH, str(self.script), *args],
            env={**os.environ, "PATH": f"{self.workspace / 'bin'}:{os.environ['PATH']}"},
            capture_output=True,
            text=True,
            timeout=60,
        )

    def install(self, version="3.12.00"):
        return self.run_script("--bundle", str(self.pins[version]))

    def flag(self, name, value=""):
        (self.workspace / "state" / name).write_text(value)

    def log(self):
        path = self.workspace / "state/log"
        return path.read_text().splitlines() if path.exists() else []

    def leftovers(self, pattern):
        return sorted(p.name for p in self.home.glob(pattern))

    def assert_untouched(self, before):
        self.assertEqual(snapshot(self.live), before)
        self.assertEqual(self.leftovers(".tdarr-next.*"), [])
        self.assertEqual(list((self.workspace / "tmp").iterdir()), [])

    def test_install_unpacks_the_bundle_over_a_clone_and_keeps_the_old_tree(self):
        before = snapshot(self.live)
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Verified", result.stdout)
        self.assertIn("Installed Tdarr node 3.12.00", result.stdout)
        self.assertIn("still stopped and disabled", result.stdout)

        node = self.live / "Tdarr_Node"
        self.assertEqual(node.read_text(), "node 3.12.00\n")
        self.assertEqual(mode_of(node), 0o755)
        self.assertTrue((self.live / "tools/tdarr-cli").is_file())
        self.assertTrue((self.live / "public/static/app-3.12.00.js").is_file())
        # Like Tdarr's own updater, files the new release dropped are left alone.
        self.assertTrue((self.live / "public/static/app-3.08.js").is_file())
        for name in (
            "configs/Tdarr_Node_Config.json",
            "logs/Tdarr_Node_Log.txt",
            "Custom/hevc-offload-v2.cjs",
            "assets/app/plugins/FlowPlugins/plugin.js",
            ".node-state",
            *LIVE_LINKS,
        ):
            with self.subTest(name):
                self.assertEqual(describe(self.live / name), before[name])
        self.assertEqual(mode_of(self.live), 0o750)
        self.assertFalse(any(self.live.glob("Custom.superseded.*")))

        self.assertEqual(snapshot(self.home / f"tdarr.previous-{STAMP}"), before)
        self.assertEqual(self.leftovers(".tdarr-next.*"), [])
        self.assertEqual(list((self.workspace / "tmp").iterdir()), [])
        self.assertEqual((self.home / "tdarr-start-paused").read_text(), "false\n")
        self.assertEqual((self.home / "tdarr-api-key").read_text(), "not-a-real-key\n")

        log = self.log()
        self.assertIn("sudo-script-as _studio", log)
        dittos = [line for line in log if line.startswith("ditto ")]
        self.assertTrue(dittos[-1].startswith("ditto -x -k --noqtn "), dittos)
        self.assertTrue(all(line.startswith("ditto --clone ") for line in dittos[:-1]), dittos)
        self.assertFalse(any("Custom.superseded" in line for line in dittos), dittos)
        codesigned = [line.split()[-1] for line in log if line.startswith("codesign --verify --strict")]
        self.assertEqual([Path(p).name for p in codesigned], ["Tdarr_Node", "Tdarr_Node_Runtime"])
        launchctl = [line for line in log if line.startswith("launchctl")]
        self.assertEqual(launchctl, [f"launchctl print system/{LABEL}", "launchctl print-disabled system"])

    def test_refuses_unless_the_node_is_stopped_and_disabled(self):
        for name, value in (("loaded", ""), ("enabled", ""), ("workers", "4242\n")):
            for args in (("--bundle", str(self.pins["3.12.00"])), ("--rollback",)):
                with self.subTest(name=name, args=args[0]):
                    self.build()
                    self.flag(name, value)
                    before = snapshot(self.live)
                    result = self.run_script(*args)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("must be stopped and disabled", result.stderr)
                    self.assertIn("install-tdarr-node.sh --stop", result.stderr)
                    if name == "workers":
                        self.assertIn("4242", result.stderr)
                    self.assertNotIn("sudo-as _studio", self.log())
                    self.assert_untouched(before)

    def test_refuses_a_bundle_that_is_not_pinned(self):
        unknown = self.make_bundle("3.12.00", name="Tdarr_Node-other.zip", reports="3.12.00 rebuilt")
        before = snapshot(self.live)
        result = self.run_script("--bundle", str(unknown))
        self.assertEqual(result.returncode, 1)
        self.assertIn("not a reviewed Tdarr node bundle", result.stderr)
        self.assertIn(hashlib.sha256(unknown.read_bytes()).hexdigest(), result.stderr)
        self.assertNotIn("sudo-script-as _studio", self.log())
        self.assert_untouched(before)

    def test_a_failure_before_the_swap_leaves_the_live_tree_as_it_was(self):
        def mislabelled():
            self.pins["3.12.00"] = self.make_bundle("3.12.00", reports="3.08.00")
            self.write_script()

        def not_executable():
            self.pins["3.12.00"] = self.make_bundle("3.12.00", node_mode=0o644)
            self.write_script()

        cases = {
            "unpacking fails": (lambda: self.flag("unpack-fails"), "unpacking failed"),
            "signature check fails": (lambda: self.flag("codesign-fails"), "invalid signature"),
            "node reports another version": (mislabelled, "does not report 3.12.00"),
            "node is not executable": (not_executable, "no executable Tdarr_Node"),
            "previous name is taken": (
                lambda: (self.home / f"tdarr.previous-{STAMP}").mkdir(),
                "already exists",
            ),
        }
        for name, (break_it, message) in cases.items():
            with self.subTest(name):
                self.build()
                break_it()
                before = snapshot(self.live)
                result = self.install()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
                self.assert_untouched(before)
                expected = [f"tdarr.previous-{STAMP}"] if name == "previous name is taken" else []
                self.assertEqual(self.leftovers("tdarr.previous-*"), expected)

    def test_rollback_restores_the_newest_previous_tree(self):
        older = self.home / "tdarr.previous-20260101T000000Z"
        older.mkdir()
        (older / "Tdarr_Node").write_text("node 3.06.00\n")
        (older / "Tdarr_Node").chmod(0o755)
        before = snapshot(self.live)
        self.assertEqual(self.install().returncode, 0)
        upgraded = snapshot(self.live)

        self.flag("stamp", "20261209T230000Z\n")
        result = self.run_script("--rollback")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Tdarr node 3.08.00", result.stdout)
        self.assertEqual(snapshot(self.live), before)
        self.assertEqual(snapshot(self.home / "tdarr.failed-20261209T230000Z"), upgraded)
        self.assertEqual(self.leftovers("tdarr.previous-*"), [older.name])
        self.assertIn("sudo-script-as _studio", self.log())

    def test_rollback_refuses_without_a_previous_tree(self):
        before = snapshot(self.live)
        result = self.run_script("--rollback")
        self.assertEqual(result.returncode, 1)
        self.assertIn("There is no", result.stderr)
        self.assertIn("tdarr.previous-*", result.stderr)
        self.assert_untouched(before)
        self.assertEqual(self.leftovers("tdarr.failed-*"), [])

    def test_rejects_bad_arguments_before_touching_anything(self):
        for args, message in (
            ((), "Usage"),
            (("--rollback", "--bundle", "x.zip"), "either"),
            (("--bundle", "x.zip", "--rollback"), "either"),
            (("--start",), "Unknown option"),
        ):
            with self.subTest(args):
                result = self.run_script(*args)
                self.assertEqual(result.returncode, 2)
                self.assertIn(message, result.stderr)
                self.assertEqual(self.log(), [])

    def test_refuses_an_unusable_worker_account(self):
        for name, message in (
            ("studio-root", "privileged compute worker"),
            ("wrong-user", "Cannot run commands as _studio"),
        ):
            with self.subTest(name):
                self.build()
                self.flag(name)
                before = snapshot(self.live)
                result = self.install()
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stderr)
                self.assertNotIn("sudo-script-as _studio", self.log())
                self.assert_untouched(before)


if __name__ == "__main__":
    unittest.main()
