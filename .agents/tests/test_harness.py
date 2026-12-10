import json
from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / ".claude" / "hooks" / "nixos-verify.py"


class HarnessTests(unittest.TestCase):
    def test_instruction_adapters_resolve_in_their_own_scope(self):
        for directory in ("", "docker", "nixos", "homepage", "recyclarr-configs"):
            with self.subTest(directory=directory):
                adapter = ROOT / directory / "CLAUDE.md"
                reference = adapter.read_text(encoding="utf-8").strip()
                self.assertEqual(reference, "@AGENTS.md")
                self.assertEqual(
                    (adapter.parent / reference[1:]).resolve(),
                    ROOT / directory / "AGENTS.md",
                )
        copilot = ROOT / ".github" / "copilot-instructions.md"
        reference = copilot.read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual((copilot.parent / reference[1:]).resolve(), ROOT / "AGENTS.md")

    def test_skill_adapters_match_canonical_metadata_and_reference(self):
        canonical = ROOT / ".agents" / "skills"
        adapters = ROOT / ".claude" / "skills"
        self.assertEqual(
            {p.name for p in canonical.iterdir()},
            {p.name for p in adapters.iterdir()},
        )
        for source in canonical.glob("*/SKILL.md"):
            with self.subTest(skill=source.parent.name):
                target = adapters / source.parent.name / "SKILL.md"
                shared = source.read_text(encoding="utf-8")
                adapter = target.read_text(encoding="utf-8")
                self.assertEqual(shared.split("---")[1], adapter.split("---")[1])
                self.assertIn(source.relative_to(ROOT).as_posix(), adapter)
                self.assertNotIn("allowed-tools:", shared)

    def run_hook(self, payload):
        return subprocess.run(
            [sys.executable, str(HOOK)], input=payload, text=True, capture_output=True
        )

    def test_reminder_handles_windows_posix_and_relative_paths(self):
        for path in (
            r"C:\work tree\nixos\modules\docker.nix",
            "/Users/example/work tree/nixos/home/user.nix",
            "nixos/configuration.nix",
        ):
            with self.subTest(path=path):
                result = self.run_hook(json.dumps({"tool_input": {"file_path": path}}))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("locked source", result.stdout)
                self.assertIn("nixos-option", result.stdout)

    def test_reminder_ignores_other_edits(self):
        for path in ("docker/compose.yml", "nixos/README.md", "not-nixos/file.nix"):
            with self.subTest(path=path):
                result = self.run_hook(json.dumps({"tool_input": {"file_path": path}}))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, "")

    def test_invalid_hook_payload_is_reported(self):
        for payload in (
            "not json", "[]", "{}", '{"tool_input":{}}',
            '{"tool_input":{"file_path":null}}', '{"tool_input":{"file_path":""}}',
        ):
            with self.subTest(payload=payload):
                result = self.run_hook(payload)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("nixos-verify:", result.stderr)


if __name__ == "__main__":
    unittest.main()
