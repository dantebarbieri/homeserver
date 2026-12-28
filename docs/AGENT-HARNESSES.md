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
  "instructions": ["~/.copilot/portable/AGENTS.md", "~/.memory/INDEX.md"]
}
```

`~/.memory/INDEX.md` is Dante's private, OpenCode-only
[personal memory](../macos/DECISIONS.md#personal-memory). Never copy its
contents into a repository.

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

No-Face also has native `~/.config/opencode/AGENTS.md` for the
[phone-started editing workflow](#phone-started-editing-tasks) below. It is
OpenCode-only: do not copy its native tool instructions into the shared
Python guidance or the repository's `AGENTS.md`, which other harnesses read.

## Desktop clients

TOTORO and **Okkoto** (Dante's MacBook Pro) use OpenCode Desktop **2.5.1**
paired to the existing No-Face server. Dante confirmed Okkoto is connected.
Okkoto accepts no inbound SSH and needs none: it is an outbound client.
Desktop starts its own local helper, but sessions selected on No-Face execute
on No-Face, not on the client.

To pair from TOTORO PowerShell, quote the entire remote command and use the
absolute Mac path; an unquoted `~` was expanded locally to the Windows home:

```powershell
ssh -t no-face '/Users/dantebarbieri/.opencode/bin/opencode pair --url http://no-face.home.arpa:49374'
```

In the desktop app, use **Add server > Pairing link**. The private, single-use
link expires in five minutes; do not post it in chat or open it in a browser.
Connect Tailscale before using No-Face away from home.

Recommended client-local settings: **Preferences > Default environment >
New worktree** and **Experimental > Media in the timeline** on. Set these on
each desktop separately; they do not move existing sessions.

## No-Face projects and native worktrees

The canonical homeserver clone is `/Users/dantebarbieri/src/homeserver`.
Keep editable clones in a stable, user-owned local directory, outside synced
Desktop/Documents, cloud-placeholder storage and OpenCode's reference caches.
`~/src` and `~/Developer` both meet that requirement; OpenCode does not require
either name. Reusing the existing clone avoids needless relocation once those
properties are satisfied, rather than being the reason the location is suitable.

On 2026-12-10, the home, `src` and clone directories resolved without symlinks,
were writable by the user, and had no dataless directory flags. The clone is on
the local macOS Data volume. With no sessions associated with the clone, no
process using it as its working directory, and a clean `main`, it was fetched
and fast-forwarded from `0b53fd0` to `7c6620c`
(`origin/main` at that check). Its existing HTTPS origin was retained; no
unmerged PR was checked out. OpenCode's native location API registered it as a
Git project. Select that server-side folder when adding/opening the project
in a client; project discovery does not necessarily pin it in every client.

### Project icons

Homeserver uses the approved A2 Big flame artwork in repository-root
[`icon.svg`](../icon.svg), discovered from No-Face's canonical clone with no
override. For the non-Git home project, use `/Users/dantebarbieri/icon.png`
on No-Face for Dante's GitHub avatar; keep that personal image outside Git.
OpenCode serves the discovered icons to its clients, so the files need not be
copied to TOTORO, Okkoto or the phone.

The [pinned 2.5.1 discovery code](https://github.com/anomalyco/opencode/blob/v2.5.1/packages/core/src/project/icon.ts)
accepts root `icon.svg` and `icon.png`, **not** root `app-icon.svg`. Use genuine
image bytes matching the extension; both the file and its full base64 data URL
must fit within 64 KiB. Discovery also works for non-Git projects (except the
special `global` project), and refreshes asynchronously when a local project
is resolved. If a client shows an old icon, reopen the project in that client;
do not restart or reload the shared server.

### Desktop and iPhone defaults are different

On Windows desktop, **Settings > Preferences > Default environment >
New worktree** is the native setting; Dante confirmed selecting it. In 2.5.1,
it is a client preference, not an `opencode.json` property. The desktop/web
implementation persists `settings.v3` locally and uses a `BroadcastChannel`
for local synchronization, not the shared Mac server. An existing session or
an explicitly placed draft keeps its location; the preference does not move it.

The supplied native iPhone **1.0.2 (769)** screenshots have different controls:
**Settings > Sessions > Start In** offers **Default Directory** or
**Recent Project**, not a new-worktree default. Default Directory points at the
server's starting directory, `/Users/dantebarbieri`; Recent Project is not a
guarantee of an isolated checkout. **Open at Launch > Last Session** controls
which screen opens, not where new work runs. No iPhone setting was changed.

Desktop-created worktree sessions can still be continued on the phone.
Phone-started tasks are also supported through the agent-facing rule below,
without pretending that the native iPhone app inherits the desktop preference.
Recheck the client's own worktree controls after an update.

### Phone-started editing tasks

Keep both **homeserver** for repository work and **dantebarbieri** (the home
directory) for general chats. On the phone, select **homeserver** before
starting a coding session; Default Directory otherwise starts in the home
directory, not the repository.

No-Face's native OpenCode `AGENTS.md` tells the agent to leave read-only questions
where they are. Before editing in a Git project's canonical checkout it must:

1. Inspect status and project/worktree metadata, fetch `origin`, and discover
   the remote default branch without pulling/resetting a dirty or busy checkout.
2. Create a native worktree and move this same session into it. In Code Mode,
   the verified tools are `tools.opencode.worktree_create` and
   `tools.opencode.session.move`. The move ends that tool call; a later call
   confirms the new directory before doing destination-dependent work.
3. In the clean new worktree, use
   `git switch --no-track -c <topic> origin/<default>` before editing. The agent
   tool accepts a name, not a base ref, so creation alone still uses the source
   `HEAD`. An explicit user-selected base takes precedence.

Failure to fetch, resolve the default branch, create/move, or obtain a clean
new checkout is a stop-and-ask condition, not permission to edit the canonical
checkout. Existing task worktrees keep their branches and changes. At completion
or after merging, the agent offers non-forced removal of a clean, unused
worktree and session archival, waits for approval, and preserves unpushed work.
This is agent guidance, not a filesystem sandbox or a new automatic sync job.

One bounded default-model check started a fresh session in the canonical
homeserver checkout. Its recorded calls fetched `origin`, discovered `main`,
created `phone-flow-probe`, moved the session at a separate location-change
boundary, confirmed `pwd`, and created a branch from `origin/main` before
writing/verifying/removing the probe file. The canonical working files and HEAD
remained unchanged. The final `--no-track` refinement was checked directly with
Git; fresh native contexts loaded it and the shared Python guidance once each.
The test worktree and both test branches were removed, and validation sessions
archived. This tested the server-side phone-start condition, not a tap sequence
on the physical iPhone.

### Normal Git workflow

Before a new task, fetch without changing any working files:

```sh
git -C ~/src/homeserver fetch origin
git -C ~/src/homeserver status --short --branch
```

Only when the canonical checkout is clean, idle and still on `main`, advance it
with `git -C ~/src/homeserver merge --ff-only origin/main`. If it is in use, leave
its files alone and select the intended fetched ref for the new worktree.
Never periodically pull/reset active task worktrees; there is no custom sync
service. OpenCode's separately refreshed reference cache is not an editable
project checkout.

Native worktree creation uses the requested ref or the source checkout's
`HEAD`; it does **not** fetch first. The default destination remains
`~/.local/share/opencode/worktree/<project-prefix>/`. The 2.5.1 Git backend
initially creates a detached checkout: check the task's branch before committing
or pushing, and create a feature branch if it is still detached. Isolation and
a named branch are separate things.

The initial, separate API smoke check created one disposable checkout at
the freshly updated HEAD, created a zero-cost session associated with it,
archived that session, and removed only that clean worktree through the native API
(`force: false`). The final Git and OpenCode inventories contain only the
canonical clone. That API-only check used no model. Neither check required a
service restart, moving any pre-existing user session, a custom worktree
directory, or a direct app-database edit.

### Cleaning temporary projects

Seven idle test chats from `opencode-client-check.NMpWvo` were archived through
the native API, not deleted. After checking both stub repositories were clean
and contained only their committed README files, the exact disposable folder
`/private/tmp/opencode-client-check.NMpWvo` was removed with `repo-a` and
`repo-b`. Dante explicitly chose to delete its `capability-comparison.md`
report too. The home and homeserver projects and general conversations remain.

Do not delete `~/.config/opencode`, private harness backups, or the macOS
per-user `.../T` temporary root just to remove a project row. Those are real
configuration/system directories, not disposable clone folders.

In desktop 2.5.1, **Home > project More options (...) > Close** closes that
project's tabs and hides it from that client's used projects until opened again.
It does not delete the server project or its files, and does not change the
phone's project list. Native iPhone manual project-hiding controls have not
been verified; do not transpose the desktop action onto iOS.

The supported server project API lists/updates projects but exposes no manual
delete/archive action. Its own hourly sweep archives projects whose known
directories are all gone, after at least an hour of inactivity; a later sweep
may therefore be needed. Missing test-project rows were still present at the
final immediate check. Refresh the clients' project lists after that sweep;
do not restart the server or edit its database to force it. Configuration and
system-temp projects whose directories still exist will not be swept.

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

The later OpenCode-only phone rule has its own private manifest under
`~/.agent-harness-backups/20261210-phone-workflow/` on No-Face (directory 0700,
files 0600). The native `~/.config/opencode/AGENTS.md` did not exist beforehand.
To undo it, remove only that file after comparing its current hash with the
manifest's installed hash; preserve concurrent edits. No provider settings,
authentication data or shared personal instructions changed for this rule.
Archived chats remain recoverable through the normal client history.

No service restart was used. Fresh contexts see the files; active conversations
retain their normal client-specific reload/compaction behavior. Do not run
`opencode reload` or restart the shared server just for verification: reloading
can cancel pending forms and permissions in other sessions.

## References

- [OpenCode instructions](https://opencode.ai/docs/instructions/),
  [skills and precedence](https://opencode.ai/docs/skills/),
  [MCP V2 schema](https://opencode.ai/docs/mcp-servers/),
  [worktree configuration](https://opencode.ai/docs/config/#worktrees)
- OpenCode 2.5.1 sources: [client settings](https://github.com/anomalyco/opencode/blob/v2.5.1/packages/app/src/settings/model.tsx),
  [local persistence](https://github.com/anomalyco/opencode/blob/v2.5.1/packages/app/src/runtime/persistence/storage.ts),
  [new-session selection](https://github.com/anomalyco/opencode/blob/v2.5.1/packages/app/src/new-session/workspace/controller.ts),
  [Git worktree creation](https://github.com/anomalyco/opencode/blob/v2.5.1/packages/core/src/git.ts#L1399-L1417),
  [agent worktree/move tools](https://github.com/anomalyco/opencode/blob/v2.5.1/packages/core/src/tool/plugin/opencode.ts),
  [client-only Close](https://github.com/anomalyco/opencode/blob/v2.5.1/packages/app/src/shell/tabs/project-sessions.ts),
  [missing-project sweep](https://github.com/anomalyco/opencode/blob/v2.5.1/packages/core/src/project.ts#L484-L558)
- [Copilot CLI instructions/import boundaries](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-custom-instructions),
  [skills](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills)
- [Claude memory/imports](https://code.claude.com/docs/en/memory),
  [skills](https://code.claude.com/docs/en/skills)
