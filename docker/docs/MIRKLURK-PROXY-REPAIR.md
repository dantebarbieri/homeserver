# Bounded proxy-trust prerequisite repair

## Current tracked-source privacy route (10 December 2026)

The wiki's ONE nonsecret `MW_TRUSTED_PROXY_CIDRS` setting is now authoritative
in tracked `compose.websites.yml`, not interpolated from the legacy
`MIRKLURK_TRUSTED_PROXY_CIDRS` dotenv assignment. Existing real `.env` files
are neither read, copied nor edited by this repair. Normal Compose consumption
is permitted; never export its resolved model or container environment.
Every other environment setting and the wiki image are unchanged.

The reviewed values are NPM's independently observed exact current
`compose_proxy` hosts `192.168.128.48/32` and `fd2b:92df:1a5b:1::30/128`.
The map's two existing `set_real_ip_from` directives use the same hosts.
The prior hosts `.66` and `::42` were observed to belong to `lk-jwt-service`;
the cause of NPM's changed allocation is not established. These literals are
not permanent ownership guarantees: recheck exclusive daemon/network ownership
immediately before loading either application's configuration.

This route deliberately does **not** follow the older private-dotenv/raw-model
recipe below: its dotenv copies, raw inspections, resolved-model exports and
archive-payload processing conflict with the current privacy restrictions.
The old procedure and failed evidence remain historical, not clearance.
The old image pins, page counts, IP addresses and lock/boot identities must
not be reused as today's runtime assertions.

Use the normal narrow source PR, checks and review. Before activation, freeze
the actual current source, exact two running frontend image IDs, native Compose
hashes, selected nonsecret runtime contracts, exclusive NPM peer ownership,
effective rights, complete SQL row/text/history fingerprints, physical art,
public Files/credits and storage/proxy boundaries. Preserve unrelated writers'
ability to deploy; serialize only concrete canonical/lock conflicts. No real
ENV read, inspect Env, raw model, mixed-secret capture or backup archive payload
is part of this proof; known authorized backups may be size/digest checked
opaquely. Fresh current evidence is prospective, not historical continuity.

With the existing common lock and separately approved exact canonical
fast-forward, apply only the wiki frontend and then map web, retaining their
actual immutable images through a tiny image-ID override and using the main
entry point, `--no-deps --no-build --pull never --force-recreate` and bounded
healthy waits. No DB/uploads/NPM lifecycle, image/software upgrade, schema
change or broad subnet trust is permitted. Record actual availability.
Persist before, immediate actual-after, failure-before-recovery and unconditional
final nonsecret projections. Reverify exclusive peer ownership at each boundary.

Before any lifecycle, prepare a bounded same-image recovery using the exact
predecessor wiki proxy value (nonsecret effective application config), the
original public map config bytes and source/Git state. Recovery changes only
the affected frontend setting/source and its retained image; it does not
restore SQL, shares or real dotenv bytes. Returning to the stale trust is
explicitly a failed repair, not success. Do not recover across unknown ownership,
content, source, protection or in-flight command state.

Verify actual effective wiki trust, ordinary IPv4/IPv6 anonymous identity and
correlated real-client/spoof resistance, the map's actually loaded exact-peer
policy and unchanged output/security contract, plus full protected-data and
storage preservation. CONTENT publication remains held until this repair and
a **fresh** full current CONTENT boundary pass. Preparation or merge is not
deployment, and a config-only frontend restart is not zero downtime by assertion.

## Historical private-dotenv route (not permitted for the current repair)

This is a preparation/acceptance plan, **not permission to activate it**.
Wiki content publication stays held until the coordinated host guard passes.
Do not invoke the generic wiki release/updater, build an image, run a schema
update, broaden trust to a subnet, or execute/relax the historical
`mirklurk-map-isolated.py` runtime guard.

The map's dynamic NPM addresses changed after the December 8 reboot. Its two
trusted peers therefore became another container's addresses. The wiki has a
separate, pre-existing environment mismatch; it must not be described as a new
reboot regression. Public HTTP200 alone does not establish correct identity.

## Preparation and decision gates

1. Review the normal PR's exact two map directives, this plan, and focused
   offline checks/tests. `scripts/mirklurk-proxy-plan.py` has no activation
   entrypoint: import its pure checks from the private reviewed operation
   script. Keep raw inspections, resolved Compose, dotenv candidates and
   recovery evidence private, never in the PR.
2. Before **each** mutation, exclusively acquire the existing
   `/run/lock/homeserver-compose.lock` through its read-only descriptor.
   Verify path/descriptor identity, owner/mode, boot, current canonical
   HEAD/clean index/worktree, no deployment holds, competing publishers,
   backup/snapshot/updater/reboot jobs, or concrete peer writers. Preserve the
   separately accepted failed wiki1.43.13 upgrade and historical failed guards;
   do not reset them or label maintenance successful.
3. Freshly inspect NPM plus `compose_proxy`; call `exact_peers` with those raw
   objects. Both exact hosts must be exclusively NPM-owned and agree in both
   inspections. Recheck immediately before file replacement/config load and
   after every frontend change. Stop if current ownership differs from the
   reviewed two hosts; do not silently discover/adopt a different pair.
4. Preserve full raw inspections of **all** containers, immutable target image
   inspections, the complete resolved model, network objects, file bytes,
   modes/owners, Git/index state and actual source revisions, with hashes.
   `pinned_overrides` rejects changes from the specifically retained wiki1.43.11
   and map1.0.2.5 image IDs; the uploads backend is never a target.
5. Check an existing stopped-consistent SQL/images/branding snapshot against
   all accepted text/history/File metadata and every current physical file.
   Validate its manifest/quiescence, SQL row/slot/content fingerprints and
   current snapshot age. An online SQL dump plus a live file copy is not enough.
   If anything required is uncovered, require a fresh **existing** root
   `mirklurk-release.py snapshot` operation before proceeding. That operation
   has its own exclusive lock: never nest it under this lock. Do not invent a
   Docker-based privilege workaround if existing noninteractive root access
   is absent; wait for the scheduled snapshot or report the concrete blocker.

The existing account owns the canonical files and private dotenv and has
Docker access; this procedure does not grant sudo or change authentication.
Use that existing path only. A fresh privileged snapshot has its own separate
authorization/capability gate.

## Canonical drift is an explicit decision, not an implicit pull

The production checkout may be behind the PR's base. Capture the full exact
canonical-to-reviewed-merge diff first, including dependency changes already
on main. Do **not** silently pull those unrelated paths, force/reset the
checkout, cherry-pick into an invented production history, or bypass a clean
tree check.

Two supported boundaries must be distinguished: preparing reviewed source in
an isolated clean worktree needs no production checkout change; activating
the canonical bind file requires a separately approved exact-main
fast-forward. The coordinator must approve that complete, enumerated
source-only fast-forward before it runs; otherwise this plan stops there.
Even when approved, it authorizes **no** unrelated container update.
Re-resolve the model afterward and reject any unexpected target difference.

## Private candidates and exact target-only commands

After approval, use a mode0700 recovery directory and mode0600 raw/candidate
files. Preserve the private dotenv's original bytes, uid/gid/mode and index
state; `dotenv_delta` prepares a candidate changing exactly the existing
`MIRKLURK_TRUSTED_PROXY_CIDRS` assignment. It rejects duplicate or unexpected
assignments. Derive the new value through `exact_peers`, not a subnet or a
stale runbook literal. Recheck original byte hash and metadata before atomic
replacement in the same directory; preserve uid/gid/mode and fsync the file
and containing directory. Do not print other environment values.

Create a private JSON override using `pinned_overrides` from the freshly
checked containers/network. It contains only the two exact existing image
IDs, `pull_policy: never`, and the one wiki proxy environment override. Keep
the original images available; no retag is needed.

Use the **main** entry point, existing project and existing networks:

```bash
compose=(docker compose --project-name compose \
  --project-directory /srv/homeserver/docker \
  --env-file /srv/homeserver/docker/.env \
  --file /srv/homeserver/docker/docker-compose.yml \
  --file "$PRIVATE/pinned-proxy.json" --profile mirklurk-release)
"${compose[@]}" config --format json > "$PRIVATE/candidate-model.json"
"${compose[@]}" config --hash mirklurk > "$PRIVATE/wiki-candidate-hash"
"${compose[@]}" config --hash mirklurk-map > "$PRIVATE/map-candidate-hash"
docker compose version --short > "$PRIVATE/compose-version"
"${compose[@]}" --dry-run up -d --no-deps --force-recreate \
  --pull never --no-build mirklurk
```

Compare resolved before/candidate models: only target images/pull policies and
the wiki proxy environment may differ. The exact live local image IDs must
remain available. Validate nginx syntax without reloading/restarting NPM.
The map candidate is an HTTP-context include, not a complete nginx main file.
Git can replace a single-file bind source's inode, so the existing container
may still see the predecessor even after canonical fast-forward. Neither an
old-container `nginx -t` nor `nginx -c /dev/stdin` on a pipe proves that the
candidate was parsed. Read the actual `/etc/nginx/nginx.conf`, then use
`native_candidate` to replace its one default include with the reviewed
fragment. After separate activation-plan approval, check that complete
candidate through one temporary regular file, **before** either frontend
changes:

```bash
docker exec -i mirklurk-map sh -ec '
  umask 077
  check=$(mktemp /tmp/mirklurk-proxy-check.XXXXXX)
  trap '\''rm -f -- "$check"'\'' EXIT HUP INT TERM
  cat > "$check"
  nginx -t -c "$check"
' < "$PRIVATE/candidate-main.conf"
```

Only that uniquely created temporary file is written/removed; no effective
configuration is loaded, persistent file replaced or nginx reloaded.
This temporary-file operation has **not** been performed during preparation.
Require syntax success before proceeding; after map recreation also check
the new container's actual bound config bytes and parsed nginx configuration.
Prepare both forward and reverse two-peer patches with `map_delta`. Prepare
the private forward candidate with `dotenv_delta`, which reuses the
repository's quote-aware dotenv parser. Preserve the original bytes for
rollback; `restore_dotenv` returns them only when the current bytes still
equal the frozen forward candidate. Do not feed a legacy single-peer
predecessor back through the strict two-peer forward validator.

**First change wiki only**, after replacing its approved private dotenv:

```bash
"${compose[@]}" up -d --no-deps --force-recreate --pull never --no-build mirklurk
```

Measure public availability continuously, stop on a bounded readiness timeout,
and record actual interruption rather than asserting zero downtime. This is
one brief configuration-only frontend recreation, not a backup, image release
or schema operation. No `update.php`, sitemap refresh, job runner, dependency
start, image pull/build, live-tag move or uploads-backend command belongs here.

Before touching the map, require healthy wiki1.43.11, exact retained image,
expected runtime proxy setting, all695 accepted texts/28 Files/10013 history
and physical originals/history/credits/branding/cache preserved, plus
IPv4/IPv6 normal anonymous userinfo showing the independently observed visitor
address rather than NPM. Use ordinary requests only: no forged identity
headers, identity lifecycle, sharing workflow or account creation.

Then activate the reviewed map config and **map frontend only**:

```bash
"${compose[@]}" up -d --no-deps --force-recreate --pull never --no-build mirklurk-map
```

Require healthy map, same exact image and420 physical files, matching public
bytes/headers over IPv4 and IPv6, parsed exact-peer nginx configuration, and
normal existing keyless API responses. No uploads backend recreation or
data writes are needed.

After each change, keep full private raw before/after objects and generated
deltas. Capture the full post-command inventory immediately, and capture it
again before verification, including when readiness or verification fails.
Do not roll back first and try to reconstruct the failed frontend's raw state.
`preserved_contract` checks the single allowed wiki environment
change, exact image retention, same HostConfig/mounts/network membership, and
all other Config fields. Separately freeze the rendered Compose config hash,
exact config-file paths and installed Compose version as the **only** allowed
label changes; require Docker's hostname to match the new container ID.
Retain raw environment order differences explicitly even though key/value
equivalence is checked. Verify actual healthy/running state, network
addresses and the map private network separately; recreation can allocate
new frontend addresses. All unrelated containers, especially NPM, uploads,
databases and proxy owners, must retain their exact full runtime contracts.

The December 9 attempt stopped on generated DNS empty-array/null and bind-list
order differences; its first post-recreation inspect was not retained before
rollback. That evidence gap is permanent. The default contract check stays
strict. Only a separate reviewed disposition may enable
`approved_generated_fields`: exact empty-array/null representations for the
three DNS fields, and `HostConfig.Mounts` permutations of the eight identical,
unique, disjoint wiki bind mounts. The top-level `Mounts` array remains exact.
Every source, destination, read/write flag and option must match; nested or
duplicate mount destinations remain rejected. The helper returns each exact
raw before/after pair rather than silently sorting lists or normalizing fields.
Validate effective DNS from the actual daemon/model/resolver independently.

NPM mounts the canonical nginx directory read-only at `/data/custom`.
Consequently an approved map source update also changes its unused
`/data/custom/mirklurk-map.conf` directory view without a reload. Attribute that
one file to the exact approved Git blob pair and verify the actual NPM include
graph excludes it. Do not waive other NPM file changes or claim every mounted
file stayed byte-identical.

## Controlled rollback and final release

If wiki acceptance fails, stop before map activation. Under the same fresh
guards, restore only the original dotenv bytes/metadata and use a reverse
override with the **same retained wiki image** and original proxy setting.
Recreate only wiki once and verify predecessor health and full preservation.
This restores the known pre-existing trust defect; never call it repaired.

If map acceptance fails, restore only the original reviewed config bytes/mode
and recreate only map with its same image/reverse override. Do not revert
other canonical paths or the already accepted wiki correction. Record any
resulting tracked config difference as a held failed rollout, not a clean
completed deployment; coordinate the normal source follow-up. Neither
rollback restores a database or runs a migration.

Preserve all original failures and evidence even after recovery. If target
recovery fails, report it and keep the logical publication hold; never clear
someone else's marker. A successful repair still needs the full fresh host
CONTENT guard and the wiki owner's immediate source/publisher boundary.
Release the actual descriptor lock and logical window explicitly. Preparation,
a merged PR or successful dry-run is not evidence that either site was fixed.
