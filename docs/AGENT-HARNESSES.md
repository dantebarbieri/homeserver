# Agent harness maintenance

Shared repository guidance lives in `AGENTS.md`; reusable development skills
live in `.agents/skills/`. These are portable sources, **not** a new universal
configuration format. Keep native integration files where their clients
actually load them.

## Repository sources and adapters

| Source | Consumers / maintenance |
|---|---|
| Root `AGENTS.md` | OpenCode and Copilot discover it natively. Root `CLAUDE.md` imports it with `@AGENTS.md`, including on older Claude Code. |
| `docker/`, `nixos/`, `homepage/`, `recyclarr-configs/AGENTS.md` | Scoped guidance. Each directory's `CLAUDE.md` is an import adapter, not another copy. |
| `.github/copilot-instructions.md` | Thin reference to the shared root for Copilot surfaces. CLI import expansion was verified; other Copilot surfaces may treat the reference as guidance to read the file. |
| `.agents/skills/{future,nixos-option}/SKILL.md` | Canonical workflows. Uppercase `SKILL.md` matters on case-sensitive hosts. |
| `.claude/skills/*/SKILL.md` | Claude discovery adapters that read the canonical skill. Keep frontmatter in sync; do not copy the procedure. |
| `.claude/settings.json` | Native Claude permissions and PostToolUse hook registration; not an OpenCode permission manifest. Existing allow/deny rules are retained. |
| `.claude/hooks/nixos-verify.py` | Claude-only reminder using `uv`, without a `jq` dependency; handles Windows and POSIX paths and resolves from `CLAUDE_PROJECT_DIR`. Shared option-verification policy also lives in `nixos/AGENTS.md`. |

OpenCode selects `.agents` over `.claude` for a duplicate skill ID. The installed
Copilot CLIs also selected the canonical `.agents` definitions, once each.
Claude selected its adapters, then read the canonical procedure. This is
intentional compatibility shadowing, not two competing implementations.

Do not replace these adapters with Git symlinks: TOTORO's checkout has
`core.symlinks=false`, and an unprivileged symlink creation failed. A plain-text
symlink target checked out on Windows is not an import.

### Scope and trust

Start Claude Code at the **repository/worktree root**, then work in subdirectories.
Root guidance loads immediately; nested guidance loads when the area is read.
When starting Claude directly inside a subdirectory, an ancestor adapter's
`AGENTS.md` import is outside that working directory and can require Claude's
external-import approval. In the noninteractive nested-start checks, the root
adapter was listed but its imported root guidance was absent. Do not equate
"CLAUDE.md listed" with "its import loaded", or bypass that approval.

For interactive nested starts, approve only the expected repository imports
and check `/context` (or `/context all` on clients that offer it). Otherwise
launch at the root. Copilot and OpenCode native root-plus-nested discovery was
verified from a nested working directory.

OpenCode gives `AGENTS.md` precedence over `CLAUDE.md` in the same directory.
Do not also add all scoped instruction files to its `instructions` array:
that would flatten their scope and load duplicates. Start a fresh context
after changing nested guidance; already-loaded nested instructions may remain
cached. Copilot also needs a fresh context to pick up instruction edits.

## Personal configuration: TOTORO and No-Face

Each host has its own single shared personal source:

```text
~/.copilot/portable/AGENTS.md          shared Python/uv preference
~/.copilot/copilot-instructions.md    @portable/AGENTS.md
~/.claude/CLAUDE.md                   @../.copilot/portable/AGENTS.md
```

The source is under Copilot's instruction directory deliberately: Copilot's
native user imports cannot escape that directory, and Windows symlinks are
unavailable without changing machine privileges. Its **content** is portable;
the filename's parent does not make it Copilot-only. This avoids duplicate
copies, a synchronization service, or new environment variables requiring an
app restart. Edit the shared file, not the import adapters.

On No-Face, `~/.config/opencode/opencode.json` additionally contains:

```json
{
  "instructions": ["~/.copilot/portable/AGENTS.md"]
}
```

This is a fragment, **not a replacement config**. Preserve all other fields.
The installed model remains `github-copilot/claude-opus-5.5`; Claude Agent keeps
its native Claude login; General and Explore keep their question permission
overrides, and Explore keeps its read-only role. Provider/auth stores, existing
web-search behavior, the mobile notifications plugin, and service configuration
are not migrated. TOTORO's OpenCode desktop uses the No-Face server; installing
server guidance in its local client directory would not configure that server.

The personal source distinguishes the Windows-only absence of bare Python
from the cross-platform preference for `uv`. It does not rewrite documented
system/service Python commands on managed hosts. These are local files, not
tracked personal settings or an automatic cross-host sync.

## Audit inventory (2026-12-10)

| Disposition | What and why |
|---|---|
| Moved / consolidated | Five root/scoped instruction bodies into `AGENTS.md`; replaced the duplicated Copilot overview with a native reference. Preserved operational safety rules and nested scope. |
| Updated | Removed contradictory standalone-Compose deployment advice, the retired mail-timer claim, stale Node 18 guidance, and the inconsistent root-clone owner claim. The actual Dockerfile and system configuration remain authoritative. |
| Pruned | Repeated root service/image inventories; retained the Compose index, scoped Docker guidance and service runbooks as the sources. Removed the old Bash/`jq` reminder implementation after replacing it. |
| Made portable | `future` no longer requires Claude-only tool names or a particular plan-file mechanism; all five user checkpoints remain. `nixos-option` checks locked input revisions and actual source files, not an unfetchable raw directory or current unstable docs as proof. Removed Claude-only `allowed-tools` grants from shared skills. |
| Kept native | GitHub workflows/Dependabot, Claude permissions and hook registration, OpenCode provider/helper configuration, app-managed plugins/skills/extensions, Project profiles, and authentication/session/history stores. |
| Kept Windows/Copilot-only | Personal `mirklurk-game-update` and its bundled analysis scripts. Its instructions now declare the Windows/app dependencies, use current orchestration discovery instead of obsolete `list_projects`/creation arguments, and propagate only authorized PR/merge/deployment actions. No Steam files or other repositories were changed or copied to No-Face. |
| Kept service-owned | `pi/openclaw-workspace/skills`, Pi MCP client templates, and Docker MCP/identity-provider code are service workloads, not development-harness configuration. No active services were reconfigured. |
| Kept MCP | TOTORO's Copilot MediaWiki stdio manifest and its private `CONFIG` file remain in place. Its `npx.cmd` launcher exists; the live tool returned six reachable wikis. GitHub remains the native Copilot integration; authenticated `gh` access succeeded. |
| Not invented / copied | No neutral `.agents/mcp.json`, token migration, new paid integration, or macOS copy of Windows launch commands. No user-authored MCP manifest was present in the audited No-Face config at baseline. Any later user-added Browse entry belongs to that native configuration and must be retained. |

The four UUID-named files under TOTORO's `.copilot/agents/` are Copilot Project
preference profiles, **not** portable `.agent.md` subagent definitions. Their
project scope would be lost if promoted to global OpenCode instructions. They
were inspected and preserved, as were shipped/synced skills and extensions.
The ignored Recyclarr local permission file was left alone.

## Verification and limits

Checked with OpenCode **2.5.1** on No-Face, Copilot CLI **1.0.124** on TOTORO
and **1.0.115-8** on No-Face, Claude Code **2.1.119** on TOTORO and **2.1.332**
on No-Face. Recheck discovery after upgrades; docs can describe a newer client.

- Copilot: `copilot instruction list --json` from root and scoped directories;
  `copilot skill list --json` selected exactly the two `.agents` skills.
  A fresh TOTORO prompt confirmed the imported personal Python preference and
  main-index-only Compose rule.
- Claude: native `/context` diagnostics identified the personal source,
  root adapter/import and the two skill registrations on both hosts.
  A read-only No-Face model run read the NixOS area, invoked the skill adapter
  and read the canonical skill successfully. The nested-start limitation
  above is intentional to document, not a parity claim.
- OpenCode: isolated committed Git fixture; native skill API selected the two
  canonical `.agents` files. Assembled root and nested contexts each contained
  the applicable root/global/scoped guidance exactly once. A small archived
  validation session used the read and skill tools, with the actual model
  reported as GitHub Copilot `claude-opus-5.5`.
- Hook/adapters: five stdlib regression tests cover import targets, skill
  metadata/reference drift, Windows/POSIX path handling, unrelated files and
  malformed hook input. The actual configured hook also ran from a nested
  Windows working directory.

**TOTORO native Claude's model request returned an OAuth 401 (invalid access
token).** Offline discovery worked, but its model execution is not validated.
No credentials were changed or copied to fix it; native Claude sign-in is a
separate user action. No claim is made for Copilot cloud/code-review import
expansion, or for equal enforcement of permissions across harnesses.

Repeat the small local checks from the repository root:

```powershell
uv run --no-project python -B -m unittest discover -s .agents\tests -v
copilot instruction list --json
copilot skill list --json
claude -p /context --output-format json --no-session-persistence --strict-mcp-config --mcp-config '{"mcpServers":{}}'
```

On POSIX, use `.agents/tests` for the test path. Native `/context` is a
diagnostic, not a model prompt. OpenCode's `api GET` raw-path mode needs a URL
query for location scoping; the checked version ignored a bracketed
`--param location[directory]=...`. Always check the **returned location** and
loaded contents, and allow a new location to finish initialization before
interpreting an empty catalog. Never dump a live context or secrets to prove
discovery; use a disposable context and report source paths/counts.

## Private backups and rollback

Live global edits are separate from this PR. Exact pre-change files and a
manifest of original/new paths are under
`~/.agent-harness-backups/20261210-portable/` on **each** host. Windows backup
ACL inheritance is disabled (current user and SYSTEM only); the Mac backup
directory is mode 0700 and copied files/manifest are 0600. Existing file
permissions were preserved; the manifest records before/installed hashes.
Backups contain no copied auth stores and must never be committed or shared.

To roll back, first compare each current file with its installed hash. Restore
the corresponding backup only if no concurrent edit would be lost, and remove
only the specific files marked newly created in that host's manifest. On the
Mac, normally remove just our shared `instructions` entry from the current
OpenCode JSON and retain all newer fields, especially a user-added Browse MCP
entry. Restore the full JSON only if it still exactly matches the installed
hash. Restore original modes/ACLs; do not delete whole harness directories.

No service restart was used. Fresh contexts see the files; active conversations
retain their normal client-specific reload/compaction behavior. Do not run
`opencode reload` or restart the shared server just for verification: reloading
can cancel pending forms and permissions in other sessions.

## References

- [OpenCode instructions](https://opencode.ai/docs/instructions/),
  [skills and precedence](https://opencode.ai/docs/skills/),
  [MCP V2 schema](https://opencode.ai/docs/mcp-servers/)
- [Copilot CLI instructions/import boundaries](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-custom-instructions),
  [skills](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills)
- [Claude memory/imports](https://code.claude.com/docs/en/memory),
  [skills](https://code.claude.com/docs/en/skills)
