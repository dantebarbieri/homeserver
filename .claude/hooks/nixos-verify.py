"""Claude PostToolUse reminder; shared policy lives in nixos/AGENTS.md."""

import json
import re
import sys


def main():
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError as error:
        print(f"nixos-verify: invalid hook JSON: {error}", file=sys.stderr)
        return 1
    if not isinstance(payload, dict) or not isinstance(payload.get("tool_input"), dict):
        print("nixos-verify: expected an object with tool_input", file=sys.stderr)
        return 1
    path = payload["tool_input"].get("file_path")
    if not isinstance(path, str) or not path:
        print("nixos-verify: file_path must be a non-empty string", file=sys.stderr)
        return 1
    if re.search(r"(^|/)nixos/.*\.nix$", path.replace("\\", "/")):
        print(
            "Verify NEW or CHANGED NixOS/Home Manager options with the "
            "nixos-option skill (.agents/skills/nixos-option/SKILL.md at the "
            "repository root): check the locked source, type, default, "
            "deprecations and required companion options. Follow nixos/AGENTS.md. "
            "Never put secrets in Nix files; git add new files before evaluation."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
