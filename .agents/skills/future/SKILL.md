---
name: future
description: Select low-risk incomplete work from FUTURE.md, fact-check a plan, implement after approval, guide validation, and mark it done with user checkpoints.
---

# FUTURE.md workflow

Resolve repository paths from the repository root, not this skill's directory.
Use any task selector or arguments supplied by the user. Each phase ends with
a user checkpoint: stop and wait before advancing. Use the harness's question
tool when available; do not assume Claude-only plan-mode tools exist.

## 1. Analyze and select

Read `FUTURE.md` in full. Find tasks without struck-through headings or Done
markers. Rank by low effort, low risk and additive changes, using the summary
table as a starting point, not verified evidence. Filter by the user's selector,
or present the three easiest candidates with dependencies and blockers. Ask
which task to tackle and wait.

## 2. Plan and fact-check

Stay read-only. Use native plan mode if available; otherwise present the plan
in the conversation. Do not create a repository plan file unless requested.

Read the referenced code and current scoped `AGENTS.md` files. Verify:

- Image names/tags in the upstream registry.
- NixOS and Home Manager options, types, defaults and required companion options
  using the `nixos-option` skill. Verify omissions as well as additions.
- Paths, ports and firewall rules, endpoints, and variables in `docker/sample.env`.
- Claims in the backlog against current code; identify stale assumptions.

Present context, fact-check results, exact changes and their order, and
verification steps. Ask for approval and wait.

## 3. Implement and provide validation

Implement the approved scope and run the applicable local checks. Commit and
push before asking the user to pull or run anything requiring the changes.

Provide one pasteable ZSH block for server validation. Use `z`, not `cd`;
comments for explanations and expected output; `&&` between dependent commands.
Deploy Compose services through the main index, never a category-only `up`.
Do not rebuild, restart, deploy or merge without the required authorization.

Ask the user to run the validation and provide results, then wait.

## 4. Assess results

Compare each result with its expected behavior and report PASS, FAIL or WARN
with reasons. Check for side effects, service errors and failing health checks.
If changes are needed, propose them and return to the approved implementation
phase. If all checks pass, ask for confirmation to mark the task done and wait.

## 5. Finalize

Follow `FUTURE.md`'s existing completed-task convention in the heading, table of
contents and summary table: strikethrough plus its Done/checkmark marker.
Commit and push that update, then summarize the result.
