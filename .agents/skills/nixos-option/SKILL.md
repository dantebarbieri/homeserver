---
name: nixos-option
description: Verify new or changed NixOS and Home Manager options, types, defaults and deprecations against this repository's pinned inputs before editing nixos/**/*.nix.
---

# Verify an option

Use the option path supplied by the user or identified in the proposed change.
Resolve paths below from the repository root, not this skill's directory.

1. Read `nixos/flake.lock` for the locked nixpkgs or Home Manager revision and
   `nixos/AGENTS.md` for the repository's evaluation constraints.
2. Locate the option in that input's source. Use repository/code search or the
   upstream source tree, then read the defining module at the **locked revision**:
   `https://github.com/NixOS/nixpkgs/blob/<rev>/nixos/modules/...` or
   `https://github.com/nix-community/home-manager/blob/<rev>/modules/...`.
   A raw directory URL is not a directory listing. Fetch an actual module file.
3. Check the exact option path, type, default, description/example, renamed or
   removed options, and any assertions or required companion options.
   The NixOS options search (`https://search.nixos.org/options`) and
   `https://home-manager-options.extranix.com` help locate definitions, but their
   current versions are not proof for this lock file.
4. Report the definition and source reference. If it is absent or renamed,
   explain the valid alternative and any behavior change. If lookup is blocked,
   say it is unverified rather than inventing an option.
5. When Nix is available, use the repository's documented targeted evaluation
   or tests to verify the resulting configuration. New files must be tracked
   before flake evaluation. Never put secrets in Nix files or the Nix store.
