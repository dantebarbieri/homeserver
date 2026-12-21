# MirkMap · Mirklurk World Viewer

<https://map.mirklurk.danteb.com> (**MirkMap**) is intentionally public without Authelia.
Opening a save folder/ZIP and desktop **Live saves** remain browser-local:
**nothing uploads by default**. Under **My worlds & sync**, a browser keeps a
private synced **library** (its sync key is never shown); **Add to my worlds**
uploads only the selected character, and re-adding the same character name and
zone layout updates that world instead of copying it. A sync link/QR code joins
another of the owner's devices to the same library with full access; so does a
**one-time sync code** (8 characters, single use, 10 minutes), the way into a
Home Screen app with its own storage. The browser encrypts the sync key with a
key derived from the code; the server holds only that ciphertext, in memory,
under the code's SHA-256 hash, and never sees the code or key. **Share...**
gives one world a separate read-only key derived one-way from the sync key;
**Reset link** revokes it. Followers poll every 30 seconds with ETags; opt-in
desktop live publishing sends settled snapshots, not unsaved game movement.
Links from the earlier seven-day share system no longer work. The full-screen
map, floating legend and wiki pictures are same-origin static assets. Mobile
controls and midpoint pinch zoom are included. Realistic rendering remains
default-off. Inspecting a creature or NPC shows its saved hit-point grid
(armor shields; burned, lost, poison and bleed), attack pattern with a
damage-class badge and a Melee/Ranged toggle; merchants list wares and prices.
The clickable player marker shows hit points, armor to distribute, wellbeing,
stats, conditions and inventory (equipped badges, True/Minimum coins). These
panels read only the locally opened save or a synced world already loaded.
A touch tap that misses every small marker picks the nearest one within 22 px.
On a narrow full-screen map (a phone held upright) details open in a draggable
bottom sheet and the map glides to keep the marker in sight; Back closes an
open card or sheet before leaving full screen (client-side history only).
Map markers show a pointer cursor. The map also has gatherables layers,
creature icons and the saved time and weather; a **C** (Cheated) or **S**
(From Share) badge follows a world's name; and **Download** builds a playable
world ZIP in the browser from the existing data endpoints. The **Save editor**
at `/edit/` (linked from the map) changes a character's save files locally
through the File System Access API (desktop Chrome/Edge) and uploads nothing
unless the owner saves to My worlds (since f7257fc, below);
saving any edit writes a permanent Cheated mark (a `cheated` entry in
MirkMap's notes file `MirkMap.json` beside `Player.save`). Since 0a38974 that
file is JSON (`fromShare`, `shareDownloaded`, `cheated: {since, edits}`)
rather than `MirkMap.ini`, because Chrome/Edge on Windows refuse `.ini` names
in that API and could not save at all. The editor has an **Editor** /
**Full map** switch (MirkMap's own map of the save with unsaved edits; move
yourself from it), per-change **Undo**, and a list of worn and carried items
with **Remove**; the editor and the map's sharing panel ask in in-page
dialogs instead of the browser's `confirm()`. Since 911dc35 the editor also
equips items by the game's slot rules: **Wear it** puts a new item on in a free
equipment slot (so a character with no bag can put on a backpack), worn items
have **Take off** (into the other bags) and carried items that fit a free slot
have **Wear**. Since 006f096 the map, editor and upload server read a bag kept
inside another bag the way the game loads it (below), so such saves open
instead of failing with "Invalid inventory cell"; the editor's items get a
**Move to…** menu (between worn containers, only where an item fits, upright
or turned sideways), worn containers show their size and free cells, and
adding an item can turn it sideways. Since a70f513 the editor (in edit mode)
has **Reload save**, so the page can stay open while the owner plays: after
saving and quitting to the game's menu it rereads the save folder and replays
the unsaved changes on the newest save, dropping (and naming) any that now do
nothing or no longer apply; stats/wellbeing and time/weather edits write only
the values changed. This is browser-only; nothing new is uploaded.
Since d2ad2d4 **Where you stand** no longer refuses water: moving onto water
or off a raft asks first, giving the water's depth, and offers to bring your
raft, make one there, go without, leave it, or dock it at that shore (written
to the zone's `Stations.save` as a finished raft, station 171). Every carryable
item can be added (Campfire, Raft Base, quest items, seeds); spawned creatures
go only on tiles the game lets them live on; and the map gains a **Rafts**
layer (under Items) with raft symbols, whose inspection shows the game's raft
picture from the already-bundled `spr_placed_16x16_wider` strip. The parsed
`Player.save` gains an `onRaft` flag (`ensureRaft`); nothing new is uploaded.
Since f7257fc the map's crosshair button (under **World**) locates the
character, opening the interior or zone they are in; neighbouring zones also
draw their ground overlays, and a zoomed-out survey hides the zone outline.
Inventories show each item's condition as the game's tooltip does (durability
out of its maximum, _Portions left_, _Oil left_, a torch's or lantern's fuel,
wetness), and a **Journal** (under the map, in the player inspection and in
the editor) rebuilds the journal from the saved main-quest stage in the game's
own words, linking its people and places to the map. The editor adds
**Repair all** / **Refuel all** / **Dry all** and a per-item **Condition…**,
sets poison, bleeding and stun on picked hit points, edits sickness and the
warm/fed/rested/stamina-boost timers (`Player.save` also parses `fedTime` and
`staminaBoostTime`), and moves you inside caves, ruin cellars, quest rooms and
Scaal's depths. The map and the editor now share one opened save: **Save
editor** / **Back to MirkMap** hand it over (a Live saves folder handle kept in
this browser's IndexedDB `mirkmap-open`, a My worlds world, or a copy of the
character's files). The editor can open and save **My worlds** library worlds
through the existing `GET /api/library` and `GET`/`PUT
/api/library/worlds/:id[/data]` routes (one upload of the whole character, the
usual 30-second throttle) or download an edited ZIP, so editing no longer needs
the File System Access API. Shared packages are now gzip-compressed (sharing
limits, below).
Since a4220ad the character preview becomes directly editable after entering
edit mode: vital bars, hit points and conditions apply immediately, with
undo rather than a separate Apply button. Repeated edits to the same control
replace the pending change. Malformed saved object lists now produce a
warning instead of silently disappearing; an unreadable creature or station
list disables movement and creature changes only in that area, identifies
the file and preserves pending edits. Reader/editor equipment-copy detection
and armor durability metadata are shared, along with numeric, formatting,
hashing and build helpers; development path validation and the map timer are
also corrected. Library updates with a stale exact ETag, or any supplied
`If-Match` for a deleted world, return 412 before the update throttle is
considered. Nothing new is uploaded automatically.
Since a4671a4 MirkMap and the save editor also know Mirklurk 0.8.9.9, the
Steam beta (`next_version_tester`): its new beings, items and merchants, the
Survivors' camp (Wilda and Grand Mother's hut), the Magus realm and its rule changes,
with regenerated game data and art. Each save's `VERSION` (in `Player.save`)
picks the rules, and a **Latest** / **Beta** switch shows 0.8.1.5's or
0.8.9.9's instead; the editor refuses to write items or creatures the chosen
version lacks. This is browser code and art; the upload server only reads the
new 0.8.9.9 keys additively, and nothing new is uploaded.
Since 407e030 The Terror (being 40) has its own `terror` creature icon instead
of the Mirkfangs' bat, and Magus Clay's `magus` icon is redrawn from his sprite
as a hooded robe with folded arms and no staff. This is browser code only.
Since a83056c a later unsaved change in the save editor drops earlier changes
it leaves with nothing to do, and names them on its card: setting a field
again, or **Heal all wounds** after poisoning hit points, keeps one change
where there were several (and none when it only puts back what the save had).
This is editor code only; nothing new is uploaded.
Since 5ce1c5f the bundled mirklurk.wiki pictures are refreshed for 0.8.9.9:
24 new pictures (items 171, 258-262 and 264-275; beings 36-41) with
regenerated wiki art and data, and Magus Clay in his realm (being 41) shows
his own picture and links to the wiki page `Magus Clay (boss)`. This is
browser code and art only; nothing new is uploaded.
Since 3fb50b1 Mirklurk 0.9.0.0, the full release of the 0.8.9.9 beta, is
**Latest** (with 0.8.9.9's rules; Steam no longer has a beta), and the Beta
switch is hidden: the version switch shows only for a save whose version's
rules differ from Latest's (an 0.8.1.5 save). The art data's version stamp
reads 0.9.0.0; no art changes. This is browser code only; nothing new is
uploaded.
Since a38013f the wiki art data records the wiki's renamed, page-titled
picture files (for example `Finish_Raft_sprite_(cropped).png`) as sources, and
the wiki title list picks up its new pages (including `Version 0.9.0.0`, areas
and terrain). Every bundled picture is byte-identical. This is browser code
and data only; nothing new is uploaded.
Since e499f3b Mirklurk 0.9.0.2 (Steam's current release) is **Latest**, with
0.9.0.1's rules: orbs (items 267-274) have durability 30 and show their
condition, Magus Clay (being 41) has armour 49, Poison Arrow II at Wilda's
costs 0.25, and the hood is named `Clay's Magus Hood`. 0.9.0.0 and 0.8.9.9
saves now get a version switch; 0.9.0.1 and 0.9.0.2 saves get none. Item and
game data and the wiki data are regenerated; no art changes. This is browser
code and data only; nothing new is uploaded.
Since 00b3872 Mirklurk 0.9.1.0 (Steam's current release) is **Latest**, with
its own rules: it adds Flint (Large) (item 276, stacks to 5) and the Flint
Dagger (item 277, durability 20), which is also a chopping tool (×1.2), so
tree harvest costs and **Chop with** list it only under 0.9.1.0's rules.
0.9.0.1 and 0.9.0.2 saves now get a version switch; 0.9.1.0 saves get none,
and the editor offers and saves the two items only under Latest. Item and game
data are regenerated and the art data's version stamp reads 0.9.1.0; no art
changes. This is browser code and data only; nothing new is uploaded.
Since 5dbd86a the wiki data covers the 0.9.1.0 pages: Flint (Large) and the
Flint Dagger (items 276-277) show their mirklurk.wiki pictures
(`assets/wiki/item_276.a7eb5c2fd3.png`, `item_277.b27dd464e2.png`) and link
to their pages, and the wiki title list adds `Version 0.9.0.2` and
`Version 0.9.1.0`. No existing picture changes. This is browser code and data
only; nothing new is uploaded.
Since 278950d Mirklurk 0.9.1.2 (Steam's current release) is **Latest**, with
0.9.1.0's rules (it changed no more than bugs in 0.9.1.0): 0.9.1.0 and 0.9.1.2
saves get no version switch, and the switch's Latest label reads
`Latest (0.9.1.2)`. The art data's version stamp reads 0.9.1.2; no item, game, wiki or art data
changes. This is browser code only; nothing new is uploaded.
Since 5515978 the wiki title list adds the wiki's new `Version 0.9.1.2`,
`Versions`, `Version history` and `Patch notes` pages, and the wiki data's
verified date is refreshed. Every bundled picture is byte-identical. This is
browser data only; nothing new is uploaded.
Since 7370c9c Mirklurk 0.9.2.0 is **Latest**, with its own rules: the three
torches stack to three, shields show versioned base/effective off-hand block
(including saved Shield Savant ranks), eight creatures gain block chances
and Scaalmyr Warrior's dodge becomes 10%. Earlier saves retain their old
rules and offer a Latest switch. Optional ground-container `alpha` survives
editor save/export. Item data and art version stamps are regenerated, with
no map-art changes. No API, container, migration or proxy change is needed;
nothing new is uploaded automatically.
Since b2d6538 the bundled wiki catalog includes `Version 0.9.2.0` among
512 titles and both wiki-data verification dates read 2026-10-30. All 308
wiki images are byte-identical; offline version-link coverage is added.
This is browser data only, with no backend, save, rules or proxy change.
Since e1979ae Mirklurk 0.9.5.0 is **Latest**, with independent version rules,
Snail Shell Shard/Intact Snail Shell, Toadkin Shaman/Giant Snail and the
Wooden Buckler name. Wellbeing uses saved Survivor ranks and versioned
rounding; missing ranks are unavailable, not guessed. Carried torches keep
stacks of three while equipping one torch preserves the remainder's
condition and identity. Optional death-choice fields round-trip unchanged.
The server-reachable player parser adds two optional finite Survivor ranks,
but sharing still uses its unchanged world grid. Upload validation, limits,
authentication, storage and API policy are unchanged. Art bytes are unchanged;
wiki catalog/art refresh follows publication separately.
Since b3deb6a that follow-up is complete: 520 verified wiki titles and 312
bundled pictures, including four new cropped images, Version 0.9.5.0 and
canonical Wooden Buckler links/source naming. All previous 308 picture bytes
are unchanged. Verification dates read 2026-11-05. No game rules, save parser,
backend runtime, API, container, migration or proxy behavior changes.
Since 8999d9a Mirklurk 0.9.5.3 is **Latest**, sharing 0.9.5.0's modeled
rules: both versions hide the redundant switch, while earlier saves retain
their own rules. Version detection, optional death-choice preservation and
torch-limit regressions cover the new version. Game fixes outside modeled
surfaces are not simulated. Game/wiki image bytes are unchanged. The wiki
catalog still reflects November 5; a separate catalog refresh is mandatory
after confirmed 0.9.5.3 wiki publication. No upload API, storage, deployment,
proxy or migration change is needed; nothing new uploads automatically.
Since 66a4bae the post-publication catalog refresh is complete: 521 titles
include `Version 0.9.5.3`, and both wiki verification dates read 2026-11-07.
All 312 bundled pictures and both CSS files are byte-identical. No runtime
logic, game rules, save fields, server-reachable modules, sharing or
deployment policy changes.
Since 672918c Mirklurk 0.9.5.5 is **Latest**, retaining the shared modeled
0.9.5.0 rules and older-save compatibility. Saved terrain remains authoritative;
the game's changed pit generation, fort exclusion and explicit natural
placement are not simulated by MirkMap. Focused edit/export/reload tests retain
saved pits, plants and unknown fields. Server-reachable release metadata changes,
but no API, schema, sharing policy, deployment or PNG bytes change. The wiki
catalog intentionally remains dated 2026-11-07; a separate refresh is mandatory
after confirmed 0.9.5.5 wiki publication.
Since 2322d41 that separate refresh is complete: 522 titles include
`Version 0.9.5.5`, with wiki verification dates 2026-11-12. All 312 PNGs
and both CSS files are unchanged. Only bundled title/date metadata and the
existing version-link regression change; no API, server, save or game-rule
change.
Since 7c60d37 Mirklurk 0.9.5.6 is **Latest**, retaining the shared modeled
0.9.5.0 rules and older-save compatibility. Release metadata is transitively
reachable by uploads, so both exact targets are rebuilt and rolled out,
uploads first; no API, schema, calculation, sharing policy or PNG bytes change.
The 522-title wiki catalog remains dated 2026-11-12 and includes
`Version 0.9.5.5`; a separate refresh is mandatory after verified 0.9.5.6
wiki publication.
Since 21abd3a that final refresh is complete: the 523-title catalog adds
`Version 0.9.5.6` after its verified wiki publication. Verification dates
remain 2026-11-12; all 312 PNGs and both CSS files are unchanged. No API,
schema, server-reachable logic, modeled rules or sharing behavior changes.
MirkMap is installable (web app manifest,
service worker): after the first visit it keeps the page, the save editor's
page, scripts, stylesheets, manifest, icons and all bundled art (417 files) so
local saves open offline.
It never caches `/api/`; pages are fetched network-first (up to 3 seconds) so
an online visit gets the newest release.

The application, Dockerfile and base nginx configuration live in
[dantebarbieri/mirklurk-map](https://github.com/dantebarbieri/mirklurk-map).
This repository owns pinned Compose services, the narrow nginx integration,
Homepage entry and operational runbook. No game binaries or user saves ship
in either image; 74 manifest-listed game-art PNGs and 330 manifest-listed
mirklurk.wiki pictures (`assets/wiki/`) are used with permission, as are the
six MirkMap icons drawn from the game's "Map of area" item and (since f7257fc)
the journal's text copied from the game's `UI.ini`. The web image also
serves `/manifest.webmanifest` (as `application/manifest+json`), `/sw.js` and
`/icons/`; like `index.html` they revalidate (`no-cache`). The editor page
`/edit/` (`/edit` too, via the existing `try_files`) uses `<base href="../">`
to load its hashed `edit.*.js` / `editor.*.css` from the site root; they are
cached immutable like `app.*.js` / `style.*.css`.

| Item | Value |
|---|---|
| Source (both targets) | `0a9f288b466f2db49169328daa45c129d81fd0e5`, merged main; [exact-source CI](https://github.com/dantebarbieri/mirklurk-map/actions/runs/48392442408) passed `test` and `docker-smoke`; [catalog review](https://github.com/dantebarbieri/mirklurk-map/pull/86) has no open issues. Pin readiness is not deployment acceptance. |
| Web | `mirklurk-map:0a9f288`, target `web`, `nginx/nginx-unprivileged:1.30-alpine` (at least 1.30.8), non-root UID 101, private IPv4/IPv6 :8080 |
| Uploads | `mirklurk-map-uploads:0a9f288`, target `uploads`, Deno non-root UID/GID **1993**, private :8081 |
| Networks | Web joins `proxy` and internal `mirklurk-map-uploads`; backend joins only the internal network with alias `uploads` |
| Storage | Named volume `compose_mirklurk-map-shares` at `/data`; Docker initializes ownership from the image, not host UID 1000 |
| Hardening | Both read-only, 16 MiB `/tmp`, cap-drop ALL, no-new-privileges; backend 768 MiB RAM, 1 CPU, 64 PIDs, unless-stopped |
| Exposure | No host ports, no router/firewall changes, no public file listing, no outbound backend network |
| Health | Each container's `/healthz`; web depends on healthy uploads |

The earlier 0.9.6.5 core pin added version-gated Spider Silk, Grilled Spider Meat,
Spider Meat, Mirk Lurker and Deathlob definitions, revised Geomancer
stats, and rendering of saved spider caves and webbed treasure. It does not
rewrite authoritative saved positions, terrain or health grids. There are
74 environment PNGs (including the special cave and updated web/treasure art)
and 312 unchanged wiki PNGs. The 523-title wiki catalog and its 2026-11-12
verification date intentionally remain old until the separate verified wiki
publication and final catalog refresh.

Although no server, Dockerfile, schema or sharing behavior changed, the
uploads Docker target copies all of `src`, which changed. Build both pinned
targets and use the normal serialized uploads-then-web dependency rollout;
do not silently retain the old uploads source label. A pin is not a live
publication claim. Recheck ordinary clean-tree, source/image, owner,
exclusive proxy, mounts, timers and protection guards before activation.
The one-time November 21 peer-repair acceptance exception for the existing
Studio SSH restart loops does not authorize an exception for this core
rollout. If unrelated start-time preservation fails, stop and report it;
do not reuse that exception, redefine the baseline or alter restart policies.

The separately reviewed 0.9.9.7 core adds opt-in **Beta (0.9.9.7)** rules while
**Latest (0.9.6.5)** and no-version defaults remain stable. Saved terrain and
unknown fields remain authoritative; no seed regeneration or game simulation
is introduced. That core retained the 536-title November 23 catalog and all 391
assets (317 wiki PNGs, 74 game PNGs).

The final beta wiki refresh follows accepted wiki PR85 publication
`cc0ebd50509c57c7283d57bd3f7fefe198616666` (685 texts, 26 imported Files).
It adds exactly fourteen titles and thirteen canonical cropped item icons:
catalog 550, 330 wiki PNGs and 74 game PNGs, still dated November 23.
Every prior asset's bytes and metadata remain unchanged. No API, schema,
model or channel rules change; Latest/default remains 0.9.6.5 and Beta is
opt-in 0.9.9.7. Artwork does not bypass stable item-picker gates.
Acceptance uses `0997-wiki-bundle.json`, SHA-256
`16a32395e9f66a90b7967a9e50288583daf2dc6bb22c4bced10679216ddacfd7`,
418 distribution files plus unchanged `50x.html` (419 physical files).

Build both pinned targets: uploads copies the changed `src`. Use the normal
serialized uploads-then-web rollout, exact canonical nginx bind source,
exclusive current NPM peers and all original privacy/runtime guards. Preserve
the separately accepted BMC recreation and current wiki post-snapshot runtime;
do not reuse an old failed updater or legacy mount override. This pin is not
a live-deployment claim.

### Public 1.0 core pin

The reviewed public-release core promotes **Latest/default to 1.0.0.0** and
removes the active Beta channel. Historical 0.9.6.5 and 0.9.9.7 rules remain
selectable; saved state stays authoritative. It introduces the audited
release-only area-13 underground exposure rule, not a save migration or
game simulation. Review records that the public reviewer could not inspect
the private binary audit and no real 1.0 save fixture was available; synthetic
checks are not real-release gameplay evidence.

Catalog 550 and its November 23 verification date remain unchanged pending
the separate accepted 1.0 wiki publication/catalog refresh. All 404 PNGs
(330 wiki, 74 game) retain their preceding bytes. No new File import is
needed for this core. API, server, Docker and sharing contracts are unchanged,
but build both pinned targets because uploads copies the changed `src`.

Acceptance uses `1000-core-bundle.json`, SHA-256
`e4cbeb6cbc62f1c94e2dd7cd7e9bb7af3c64b3427f1f1e6b06673dfe4da38822`:
418 distribution files plus unchanged nginx `50x.html` (419 physical files),
417 precache entries and cache `25702a6135`.

| Asset | SHA-256 |
|---|---|
| `app.be7f603f22.js` | `be7f603f225e09751e589cdd9a07be323242090bd31bc4aa08d0aec1a2b850b1` |
| `edit.07c9d94c50.js` | `07c9d94c50352e5999350bef20a640c7f2d101fb622eb2a8b36e3c628c5d10d1` |
| `sw.js` | `95566648e48b8a2b2f244d7d58cb7247a9676808d6baa0d8a9a4bea9f1d4876e` |

This pin is not a live-deployment claim or a health waiver. Resolve current
exact-source review/CI clearance and any unresolved service-health guard
before activation; do not repair unrelated services as part of this release.
Recheck current canonical/origin cleanliness, exclusive NPM trust, full
mounts/hardening, runtime identities, timers, locks and rollback. Preserve
the accepted 61884a78 predecessor and all earlier failure records.
Use a separate normal uploads-then-web window with full IPv4/IPv6
size/SHA checks, one new sharing/identity lifecycle and independent acceptance.
Wiki publication and the final catalog refresh remain separate operations.

### Final public 1.0 catalog and spider pin

Following accepted wiki PR86 publication
`5dcb056f10abc2538d79cb26c37522f5b77d8bc4` (689 texts, no new File imports),
the reviewed map PR73 refresh adds exactly four verified titles:
Achievements, Chestplate, Shortbow and Version 1.0.0.0. Catalog 554 is dated
November 25. The legacy Version 0.9.9.7 title remains an accepted redirect
allowlist entry, not current beta navigation.

The shared spider SVG uses the user-selected two-segment design in both
browser bundles. Other marker SVG/CSS/mappings, version rules, saved-state
data and all 404 artwork PNGs remain unchanged. Latest/default remains
1.0.0.0, with no active Beta. API, server, auth and proxy contracts do not change.

Acceptance uses `1000-final-bundle.json`, SHA-256
`f5fccc410b28329a0cd758ddfcc392f7651bec78052c4ecb92fe58dfe115f487`:
418 distribution files plus unchanged nginx `50x.html` (419 physical files),
417 precache entries and cache `259cb1e1de`. `1000-final-contract.json`
records the exact selected spider body, detail and eye paths for checks
in both bundles.

| Asset | SHA-256 |
|---|---|
| `app.2d28d1318e.js` | `2d28d1318e99ff2324dfef31f3ea3876a5231b63a5cfe6f1fa94734e61108e17` |
| `edit.75aece3064.js` | `75aece3064bb9cf751ebad42a66e401e13536942f9c9875a0dbbc89bcba0d00e` |
| `sw.js` | `e1844f60f23a6790e029665255de21f1fc9fd5da156e57e6c0fc98a5de3bf2bf` |

Build both targets because uploads copies the changed `src`. This pin is
not a live claim: use a separate serialized uploads-then-web window after
normal exact-source review/CI and fresh canonical/origin, writer, jobs,
health, timer, exact NPM ownership/trust and full mount/hardening guards.
Verify legitimate intervening maintenance separately; never silently waive
external recreations. Preserve the actual accepted 44a8c4c core images as
rollback, its initial failed comparator/rollback evidence, and all current
unrelated runtime contracts. Require full IPv4/IPv6 size/SHA checks,
independent catalog/spider acceptance, one new sharing/identity lifecycle
and unchanged published wiki revisions before releasing the window.
No File imports, backups or unrelated repair belong to this follow-up.

### Public 1.0.1 core pin

The reviewed core promotes **Latest/default to 1.0.1.0**, with no active Beta.
Shield blocking for items 280, 282 and 283 is now explicitly gated to 1.0.1;
their incorrectly modeled effective block in historical 0.9.9.7/1.0 is
corrected to zero. Iron Chestplate 281 is excluded. Item availability,
saved armor/durability, other shields and skill rules remain unchanged.
This is a version-rule correction, not a save migration or game simulation.

Catalog 554 and its November 25 verification date remain unchanged until
the separately accepted 1.0.1 wiki publication and mandatory final refresh.
All 404 PNGs (330 wiki, 74 game), attribution/mappings and the selected
spider geometry in both bundles are unchanged. No File import, API/config,
Docker, schema, auth or proxy change is required, but build both targets:
uploads copies the changed `src`.

Acceptance uses `1010-core-bundle.json`, SHA-256
`925ea446fbd7d67435521b10b04b1416b5cefc12b5881078d165fbd35c4b541c`:
418 distribution files plus unchanged nginx `50x.html` (419 physical files),
417 precache entries and cache `e4197e3c71`. `1010-core-contract.json` and
`1010-rule-contract.json` record exact historical/new shield gates and
unchanged geometry. No real 1.0.1 gameplay fixture is claimed.

| Asset | SHA-256 |
|---|---|
| `app.d7433ac588.js` | `d7433ac58819bf1ada698d0f62860421cee5635b67016a8cfcca1d14d3c322d9` |
| `edit.a4eb5a5336.js` | `a4eb5a5336b97267bde69df30a19737dba6299176af0fe5871b85254c10129b9` |
| `sw.js` | `648f2c2ab5fc6c89ac33d6ff2be5efb0fcc929a78672e6659a6060d8016433a7` |

This pin is not a live claim or guard waiver. Use normal exact candidate
review/CI and merged-main CI, fresh canonical/origin cleanliness, exclusive
NPM trust, intended mounts/hardening, current runtime/jobs/timers and sole
serialized uploads-then-web window. Account legitimate scheduled recreations
with fresh evidence; preserve the accepted b2b04c7 images as rollback and
all earlier failure records. Require full IPv4/IPv6 size/SHA verification,
independent shield-gate acceptance, one new sharing/identity lifecycle and
unchanged published wiki revisions before explicit window release.
No backups, denied authentication retries or unrelated repairs belong to
this rollout. Fetch no unpublished wiki/catalog inputs.

### Final public 1.0.1 catalog pin

Following accepted wiki PR87 publication
`d972a6eb83071b2d551d007c14540c2fd934d6dc` (690 texts, 31 required parses,
26 existing Files/history preserved), map PR75 adds only Version 1.0.1.0
to the catalog and advances verification metadata to November 26.
Catalog 555 removes no titles; legacy Version 0.9.9.7 still redirects
to Version 1.0.0.0, not to the new release. The accepted new page revision
is 9485; legacy redirect revision 9263 remains unchanged.

Latest/default stays 1.0.1.0 with no active Beta. The versioned shield
predicate, area-13 rules, old-save compatibility, selected spider geometry,
all 404 PNGs, mappings and attribution remain unchanged. No API/config,
server, Docker, migration, File import or proxy change is required.
Both targets must rebuild because uploads copies the updated `src`.

Acceptance uses `1010-final-bundle.json`, SHA-256
`cdb25ab7f25765ba23fccb8ba3588c8fd53bc63364ab15f822898d2fe93d7a62`:
418 distribution files plus unchanged nginx `50x.html` (419 physical files),
417 precache entries and cache `78f752dcc7`. `1010-final-contract.json`
records the exact catalog, source, historical shield predicate and selected
spider geometry in both bundles.

| Asset | SHA-256 |
|---|---|
| `app.3db69a5623.js` | `3db69a562394f8c6a5d9804ac4fc6d8d32f914902b0890ee39651ed6abee2131` |
| `edit.b2a40bc002.js` | `b2a40bc0029e900de82b62ef1cff346a3cded92ed7dd4fa39e4c05811adbc297` |
| `sw.js` | `d63ca081d9dee028d17a57b1450c83e2527366b008f7f711087148df9d573416` |

This pin is not a live claim or guard waiver. Require normal exact candidate
review/CI and merged-main CI, freshly verified canonical/origin cleanliness,
jobs/writers/timers, exact exclusive NPM ownership/trust, intended mounts,
hardening and current runtime provenance. Use a sole uploads-then-web window;
preserve accepted e352e3d core images as rollback and all prior failure
records. Require full IPv4/IPv6 size/SHA checks, independent catalog/gate/
geometry acceptance, one new sharing/identity lifecycle and unchanged
690 published wiki revisions plus 26 Files before explicit release.
Scheduled read-only checks must be accounted separately from immutable
prior baselines; no silent timer/runtime exception, unrelated repair,
snapshot trigger or denied authentication retry belongs to this follow-up.

### nginx 1.30 security base pin

Map PR76 (merge `3b0c3b8`) is security-only. The `web` target moves from
`nginxinc/nginx-unprivileged:1.29-alpine` (nginx 1.29.8 was running on
2026-11-26; the 1.31 mainline has superseded that branch) to the maintained
stable branch `nginx/nginx-unprivileged:1.30-alpine`, NGINX's current
publishing repository. Its `tools/smoke.sh` now fails below 1.30.8, the
release fixing the 2026-11-18 advisories (resolver, alias/try_files) and
CVE-2026-132779. `src`, `server`, assets, both Deno 2.9.7 stages and
`deploy/nginx.conf` are unchanged, so the bind-mounted
`nginx/mirklurk-map.conf` still matches its 66a4bae source and needs no edit.

Catalog 555, Latest 1.0.1.0 with no Beta, the versioned shield gate, the
selected spider geometry and all 404 PNGs are unchanged: the 1010-final
identifiers above (418 distribution files plus `50x.html`, 417 precache
entries, cache `78f752dcc7`, the three asset hashes) still apply byte for
byte. Rebuild both targets anyway so the paired tags, Git contexts and
revision labels stay consistent, with `--pull` so the floating stable tag
resolves to its newest patch. No API, storage, proxy or NPM change is needed.

This pin is not a live claim. Acceptance requires `nginx -v` of at least
1.30.8 and a passing `nginx -t` in the running web container, unchanged UID
101/1993, hardening and mounts, healthy containers, full IPv4/IPv6 size/SHA
checks against the identifiers above, `/api/config` 200 and keyless
`GET /api/library` / `POST /api/library/pair` 401. Preserve the accepted
1dd155d images (web `sha256:18f6b08eec6c…`, uploads `sha256:7243a9774f79…`)
as rollback under `rollback-1dd155d-20261126-3b0c3b8`.

### Public 1.0.1.5 core pin

Map PR77 source `f9632de326262c4ede4b3ab0d146cfe63272b8f4` advances
Latest to 1.0.1.5, with no active Beta. It is not a rules alias: under
selected 1.0.1.5 rules, area-13 Vile Bulb inspection no longer promises
revisit replenishment. Exterior and interior inspection pass the saved
area type; earlier versions and other/unknown contexts retain the old
advice. Existing plants and mixed occupants are shown as saved, never
purged, replaced or regrown. A 1.0.1.0 save offers the Latest switch.
No real 1.0.1.5 revisit/gameplay fixture is claimed.

Catalog555 and verified date2026-11-26 remain the accepted 1.0.1 wiki
baseline until separate wiki publication and mandatory final catalog
refresh. All404 PNGs, attribution, shield gates, underground classification
and selected spider geometry are unchanged. Both targets rebuild because
uploads copies `src`; the reviewed nginx1.30 security base and smoke
floor1.30.8 remain unchanged. No API/config, migration, File import,
storage, authentication or proxy change is required.

Acceptance uses `1015-core-bundle.json`, SHA-256
`84320e99a771375fd09fb24edbce7d71b22655c8ba69b7d3be57ea871ce7a7f8`:
418 distribution files plus unchanged nginx `50x.html`,417 precache
entries and cache `874ed0bb8e`. Contract SHA-256
`f78919ef4e5dc4f45cca3560666445845e8dce9e95b725efcd3e2d5a1fc1f14b`
records exact advice/shield predicates and geometry in both bundles.

| Asset | SHA-256 |
|---|---|
| `app.8d50e7cf6f.js` | `8d50e7cf6fdca997c253dd2a4e0aaa64b8d548f3a0bf6de27bd2984de57e52e8` |
| `edit.d988e28b3c.js` | `d988e28b3ca55ae84ccd6ae2d156f84740f605aed379312f01c107b75eb6cb88` |
| `sw.js` | `77ffb16c5ae43627d05a2ce0fec38e620402e82e4e6375402d7e2213cd0f18ca` |

This pin is not a live claim or guard waiver. Require normal exact-source
review/candidate CI/merged-main CI and fresh whole-clean canonical state,
current runtime/mounts/hardening, exclusive NPM trust and no conflicting
writer/window. Preserve actual accepted3b0c3b8 images as rollback and
all prior evidence. Sole uploads-then-web activation requires full
IPv4/IPv6 sizes/SHA, independent418-file/advice/gate/geometry acceptance,
one new sharing/identity lifecycle and unchanged690 wiki revisions plus
26 Files before explicit release. Account scheduled read-only checks
separately; no snapshot trigger, denied-auth retry or unrelated repair
belongs to this rollout. Wiki publication remains serialized after
core release; fetch no unpublished catalog inputs.

### Final public 1.0.1.5 wiki catalog pin

Map PR78 source `a02c7474115801b89315513eb95f777bde997aba` follows
accepted wiki PR88 publication `5dd5793528d0d4d29b837dcb2c09f58907eb47f7`
(691 texts,35 required parses,26 existing Files/history preserved).
Only Version1.0.1.5/revision9500 is added to the bundled catalog:
556 titles, no removals, wiki/image verification date2026-11-29.
Legacy Version0.9.9.7/revision9263 still redirects to Version1.0.0.0.
The separately serialized wiki content window released14:48:36Z.

Latest1.0.1.5/noBeta, area13 advice and historical fallback, shield gates,
selected spider, all404 PNGs/mappings/attribution and reviewed nginx1.30
security baseline remain unchanged. Both targets rebuild because uploads
copies updated `src`; no API/config, migration, File import, proxy,
authentication, storage or other runtime change is required.

Acceptance uses `1015-final-bundle.json`, SHA-256
`571ba66f974b911706fa73661214655d0651af11d5a200eaf276111a76148213`:
418 distribution files plus unchanged nginx `50x.html`,417 precache
entries and cache `d2aef7d45b`. Contract SHA-256
`a5d99d2de36447c84ca16cae9639d17aedf691bff22fdb5a0078af6daa6565d2`
records accepted catalog/version/date and unchanged exact advice/shield/
geometry literals in both bundles.

| Asset | SHA-256 |
|---|---|
| `app.e11b10536b.js` | `e11b10536b7c224d06881ea859c85c20fb72d0abd2f86a6c05f4fb8040655326` |
| `edit.0774e606cf.js` | `0774e606cf874e26a56543c210a17b63b00f709d3ffeff0c8975f5bf0701b0fc` |

This pin is not a live claim or guard waiver. Require normal exact
candidate review/CI and merged-main CI, fresh whole-clean canonical/
origin, current runtime/full contracts/exclusive NPM and no conflicting
writer/window. Preserve acceptedf9632de core images as rollback and
historical acceptance/failure records. Sole uploads-then-web activation
requires full IPv4/IPv6 size/SHA verification, independent418-file/
catalog/gate/geometry proof, one new sharing/identity lifecycle and
unchanged691 wiki revisions plus26 File metadata/served hashes before
explicit release. Account scheduled read-only checks separately; no
snapshot trigger, denied-auth retry or unrelated repair belongs here.

### Final public 1.0.1.8 core and wiki catalog pin

Both targets pin merged main `b4b933f7901a1ee45b35b6b9c65920445572afe5`
from map PR79/80. Exact-source push CI47134092880 passed test and
docker-smoke. This is the first 1.0.1.8 activation, combining the reviewed
core and final catalog; it is not a claim to cover later game versions.
Latest/default becomes1.0.1.8 without Beta. Flint Axe297 is version-gated
(chopping2.2); selected/saved1.0.1.8 rain uses coefficient0.275/floor0.02,
while historical rules keep0.25/0.01 and the conditional clear roll.
The1.0.1.5 area13 advice/historical fallback,1.0.1.0 shield gate and
selected spider geometry remain intact in both viewer and editor.

Accepted wiki PR90 main `ff234c969bf07350cf14d864c133ba3a3d034148`
published through successful main CI46932769380:693 managed texts,
28 exact Files and preserved prior history. The catalog has558 titles,
verified2026-12-02:557 accepted managed namespace0 titles and unchanged
unmanaged lowercase Spider silk/revision8857. Only Flint Axe and
Version1.0.1.8 are added to the earlier556 titles. The accepted75x220
Flint Axe crop is `assets/wiki/item_297.46d9a39e08.png`, SHA-256
`46d9a39e081cfa0309d8b5e3329deff6c81db87e59754e90e0c1d7b1942e185c`.
All404 prior PNGs/mappings/attribution are unchanged;405 PNGs total.
Both uploads and web rebuild because uploads copies `src`; API, schema,
Docker/security/nginx contracts and current exact NPM trust do not change.

Final regenerated `1018-final-bundle.json` SHA-256
`49c09a81f5ba7e1972135ca69f4636f23258269134e80428be45e8efb001a72a`
contains419 distribution files,418 precache entries and cacheb7e9193383.
Contract SHA-256
`53b964bd0717d6d22062b5be62496ff9bcc4716901c931af0b4ad9337d3c55de`
pins the exact rain/version/advice/shield/spider/catalog/art assertions.
Viewer `app.c5bf052e08.js` is332818 bytes; editor `edit.f5a8e4196d.js`
is388612 bytes. Earlier candidate manifests are not final main artifacts.

This source pin is not deployment acceptance or a guard waiver. Recheck
normal exact-head review/CI, merged-main CI, canonical/actual-main
whole-clean state including untracked files, current owners/locks/jobs/
timers, exclusive NPM peers and full current runtime contracts. Dec3
preflight attributed the scheduled frontend recreation to successful
docker-compose-update invocation6113da1d4224448ca5e488eae0828f07;
both actual rollback images remain web6380e1ea and uploadsb14beddc.
Record and retain their full current image IDs before building under
`rollback-a02c747-20261203-final1018`; never restore stale CouchDB trust.
Activate uploads then web once in the sole guarded window, preserve the
shares volume, and require420 physical files including unchanged50x,
all public bytes over each IPv4/IPv6, independent final-rule acceptance,
one new sharing/delete/no-readd/final404 and client-identity/spoof-resistance
lifecycle, final no-collateral guards and explicit release. Preserve
all693 wiki revisions,28 File originals/authors/history and the actual
current cache tree. The completed artwork PRE/POST and two explicitly
unbacked regenerable responsive-cache additions remain separate evidence:
no wiki/File/import/snapshot trigger, privilege change or unrelated repair
belongs to this rollout.

### Final public 1.0.2.0 core and wiki catalog pin

Both targets pin merged main `9e7c565eefa0bc7f9b4d420947007da6f9eab283`
from map PR81/82; exact-source push CI47162866606 passed test and
docker-smoke. Latest/default is1.0.2.0 without Beta. Saved rain cooldown
is version-gated from1.0.2.0, decremented before the hourly forecast check;
the forecast does not invent unsaved fade state or future random cooldowns.
Optional menu/inventory-lock fields and undo are preserved. Earlier rain,
Flint Axe, shield, selected spider geometry and cave-advice rules remain intact.
Both uploads and web rebuild from the final source; API/schema, hardening,
private storage and exact trusted-proxy policy do not change.

Accepted wiki PR91 main `c8057b5785af59606900e5d6a4c3d8b9246bf8cd`
published through successful main CI47150949946 attempt2, with694 managed
texts and28 unchanged Files/authors/history. Catalog559 is verified2026-12-03:
558 managed namespace0 titles plus unchanged legacy Spider silk/revision8857.
Only Version1.0.2.0 is new since the accepted1.0.1.8 catalog; all405 prior
entity/environment PNGs, five PWA icons and art mappings remain exact.

Final `1020-final-bundle.json` SHA-256
`a68a38dcaa0572658093f57a32cd5cb2824c9eb0f57c84daa2639feebdf63d14`
pins419 distribution files,418 precache entries and cache87da84238e.
Contract SHA-256
`e713aa2ef8e1b6ed904b7377555cbd0987928503ae034f8daae6de0237c28ee6`
pins both final bundles: `app.6d2a67ef98.js`333063 bytes and
`edit.c82203cb60.js`388858 bytes.

The pin is not activation acceptance. Use fresh whole-clean canonical/actual-main,
exact-source review/CI, current runtime/rollback and exclusive proxy-peer proofs;
attribute peer deployments precisely rather than reusing earlier container IDs.
Parallel preparation/deployment is allowed, but serialize conflicting canonical
checkout, Compose, NixOS and NPM transitions under existing safeguards.
Never broaden trust or stop unrelated services. Preserve wiki uptime, all694
accepted texts,28 File originals/authors/full history and the current cache tree;
no wiki/File/snapshot writes belong here. Retain the actual predecessor images
under `rollback-b4b933f-20261203-final1020`, activate uploads then web once,
verify420 physical files including unchanged50x and all public bytes over each
IPv4/IPv6, obtain independent final-rule acceptance, complete one sharing/delete/
no-readd/final404 and real-client/spoof-resistance lifecycle, then record final
no-collateral guards and explicit release.

### Final public 1.0.2.5 core and wiki catalog pin

Both targets pin merged main `287286cd9b5139c2bc3fca152467876e60df4bd2`
from map PR83/84; exact-source push CI48128312748 passed test and
docker-smoke. Latest/default is1.0.2.5 without Beta. Gurb's Lantern stock
is version-gated from1.0.2.5; earlier merchant stock, rain/cooldown,
shield, cave, selected spider geometry and Flint Axe rules stay intact.
Both uploads and web rebuild from this final source; API/schema, private
storage, container hardening and exact trusted-proxy policy are unchanged.

Accepted wiki PR93 source `7033698d70891cc0fc5237724e4698a2c1bde59b`
published through successful main CI48117620632. Its content window was
released2026-12-08T18:09:50Z:695 texts,28 unchanged Files/originals/credits
and9572 visible history records. Catalog560 is verified2026-12-08:
559 managed namespace0 titles plus unchanged legacy Spider silk/revision8857.
Only Version1.0.2.5 is new since the accepted1.0.2.0 catalog; all405 prior
entity/environment PNGs, five PWA icons and art mappings remain exact.

Final `1025-final-bundle.json` SHA-256
`09299dc895709cff5f926b0c70703542ca66f63eb5c016874cf8bd7fe769ecc3`
pins419 distribution files,418 precache entries and cache5ca5f62392.
Contract SHA-256
`5792b14bf4ad68cb612b897345a4276695529f6dfb5e8b1bd1effc91e155c394`
pins `app.1e2bb19528.js`333155 bytes and `edit.fbf7afd544.js`388951 bytes.

This pin is not deployment acceptance. Recheck actual clean canonical/main,
exact-source review/CI, all current full runtime contracts, normal maintenance,
rollback and exclusive proxy peers. Attribute the completed Matcha-only
transition and any new wiki-generated derivative files individually; never
reuse stale130-container/cache equality or blanket-ignore thumbnails.
The previously accepted3315-file tree includes one regenerable Iron Chestplate
90px derivative absent from the earlier paired snapshot; its explicit exception
does not permit other drift. Older NPM, DNS/order and pruned predecessor-image
historical continuity gaps remain unproven, not reconstructed.

Preserve actual current predecessor images under
`rollback-9e7c565-20261208-final1025`, retain full raw private before/after
objects, activate uploads then web once and preserve all unrelated services,
wiki content/history/originals/cache, proxy trust and the shares volume.
No wiki/File/import/snapshot/NPM repair belongs in this update. Serialize only
actual conflicting canonical/Compose/NPM/NixOS critical sections. Verify420
physical files including unchanged50x and every public byte over each IPv4/IPv6,
obtain independent final-rule acceptance, complete one sharing/delete/no-readd/
final404 and actual-client/spoof-resistance lifecycle, then record final
preservation guards and explicit release.

### Final public 1.0.2.6 core and wiki catalog pin

Both targets pin merged main `0a9f288b466f2db49169328daa45c129d81fd0e5`,
map PR85/86, preserving intervening checkout-action pin `1887e04`.
Exact-source push CI48392442408 passed test and docker-smoke.
Latest/default is1.0.2.6 without Beta, sharing1.0.2.5's modeled rules;
historical cave/shield/rain/cooldown behavior, Gurb's Lantern stock,
Flint Axe and selected spider geometry remain intact. Both targets must
rebuild from the exact source even though server/container/deployment/sharing
sources are unchanged. No API, schema, auth, proxy or storage change is part
of this pin.

Wiki PR95/source `739a8b3c8306faf10ebea240914f71651c8ee3f9` published
through normal main48382261501:696 texts,28 unchanged Files and10025
history records (all10013 prior records plus12 reviewed revisions).
The publication window closed2026-12-09T19:45:11Z. The map owner then
independently verified all696 served raw hashes and28 File identities
after the separately coordinated MariaDB11.8.10 upgrade. Catalog561,
verified2026-12-09, adds Version1.0.2.6 and retains the distinct unmanaged
lowercase Spider silk/page1393/revision8857. All410 output PNGs, including
405 entity/environment pictures and five PWA icons, are unchanged.

Frozen `1026-final-bundle.json` SHA-256
`1592913d4d84ab7a9eed53db10d92c5ce56843afeff00327c299bc1f9def59ba`
pins419 distribution files,418 precache paths and cache575139c7d6.
Contract SHA-256
`8a85106251f64a50e6f4f743b0f5c1aa67c22b2087d8f7d1a280721f6b0d7263`
pins both actual catalogs and critical compiled rules in
`app.86c4072614.js` and `edit.a9811ac2d1.js`. Versus the accepted1.0.2.5
bundle, two hashed bundles are added/two removed; index.html, edit/index.html
and sw.js change;414 files are byte-identical.

This is source readiness, not a deployment claim. Before activation, obtain
fresh post-database and completed-peer preservation attribution for the entire
actual canonical source/model/runtime boundary, not the historical18:59
guard. Preserve current Wiki1.43.11, MariaDB11.8.10,696/28/10025 content/history,
art/cache/rights, and the new post-publication SQL backups. Those dumps cover
database rows, not physical files; do not call the old10013-revision paired
snapshot a current database backup. Preserve the repaired exact NPM hosts
192.168.128.66 and fd2b:92df:1a5b:1::42 only after rechecking exclusive actual
ownership, and retain the current canonical nginx bind unchanged.

Under the existing exclusive Compose lock, retain both actual predecessor
images and complete private raw observations, then build both exact targets
and verify actual immutable image labels,419 output bytes and the frozen
critical contract before activation. Activate only uploads then web with
no dependencies, no build and no pull; no Wiki/DB/schema/updater/NPM or
unrelated lifecycle belongs here. Retain post-command and failed-state raw
evidence before any separately authorized recovery; never blindly replay an
old driver or use stale hardcoded image/lock/data assumptions.
After both targets finish, verify420 physical files including unchanged50x,
all419 public files on each IPv4/IPv6 and independent map-owner acceptance.
Run sharing/delete/no-readd/final404 and actual-client/spoof-resistance
validation once each only after this activation, then final preservation
checks and explicit lock release. Any new delta needs exact attribution;
historical failures, backup/cache gaps and missing first-attempt raw evidence
remain historical, not retroactively proved.

### Historical beta-wiki acceptance identifiers

Expected predecessor beta-wiki Deno 2.9.7 build identifiers (compare the actual image and live bytes,
not just HTTP status):

| Asset | SHA-256 |
|---|---|
| `app.720f51cb2c.js` | `720f51cb2c9210675695f60c12445da541d72d7a3572c7fe7cd960ccc62746b4` |
| `edit.b6a21c0e42.js` | `b6a21c0e429884e6ee660ba04338c62d80be15cccc793998e112e615fe071f54` |
| `sw.js` | `b0f6f0e93751015082f76478dd65eb611afbb74bb85145a4bbd152fe9f8a5827` |

Stylesheets are `style.eac19037ec.css` and `editor.b1df531e67.css` (both
unchanged); the service worker keeps 417 entries (cache `4045f0807f`) and
lists both bundles, `assets/wiki/being_41.26af089dcc.png` and
`assets/wiki/item_277.b27dd464e2.png`, which are served as `image/png`. Both
browser bundles contain `Version 0.9.1.2`, `Version history` and
`Patch notes`. Both
browser bundles contain `latest:"0.9.6.5"`, `Version 0.9.6.5`,
`Wooden Buckler` and verification date `2026-11-23`.
Both browser bundles contain `Flint_Dagger_icon_(cropped).png` and
`Version 0.9.1.0`. Both browser bundles contain `0.9.1.0`, `Flint (Large)` and
`Flint Dagger`. Both browser bundles contain `0.9.0.2`, `0.9.0.1` and
`Poison Arrow II`. Both browser bundles contain
`Finish_Raft_sprite_(cropped).png`. Both browser bundles retain `0.9.0.0` and
`the game's Steam release`; `next_version_tester` now identifies the separate
0.9.9.7 beta rather than the historical 0.8.9.9 release. Both
browser bundles contain `Magus Clay (boss)`. Both browser
bundles contain `Game version rules`, The Terror's icon path
`M-2 -2.3 L-2.5 -6.1` and Magus Clay's `M0 -6.8 Q2.7 -6 2.7 -3.7`, and no longer
the old staff path `M-.6 -7 Q2 -6.8`; the map's also contains
`on no Steam branch now`, `Leeching` and `Grand Mother`,
and the editor's `does not have, so it could not load the save`,
`That takes back ` and `nothing to do: ` (neither is in the map's).

## Privacy, limits and retention

Five worlds per library; updating a world already in it never counts. Per
network (IPv4 address or IPv6 /64): ten stored worlds, ten new worlds per
rolling 24 hours (deleted ones count; rejected uploads do not) and ten named
libraries. A world is deleted **30 days after its last update**; updates extend
it. Packages are bounded at 64 MiB as sent and stored and at 4096 files; each
world has a 30-second update throttle and the backend allows 60 API
requests/minute per network. Since f7257fc clients send gzip-compressed
packages holding up to **256 MiB** of save once inflated. The backend inflates
into a buffer sized from the gzip trailer, refuses a declared size above
256 MiB before inflating and rejects a stream that disagrees; uncompressed
packages from older clients are still accepted up to 64 MiB, and are stored as
sent. The request body limit (`MAX_UPLOAD`, `/api/config` `maxBytes`, nginx's
and NPM's body bounds) stays 64 MiB. Worst case for one 256 MiB save is about
64 + 256 + 128 MiB (~450 MiB) and the backend processes one upload body at a
time, inside its 768 MiB limit; do not lower that limit.
The single-process store limits totals to 1 GiB / 128 worlds / 2,048 named
libraries. Do not scale the backend or attach a second writer to its volume.
The 1 GiB limit is an **application admission limit**, not a filesystem quota;
allow space for one atomic replacement and metadata. Monitor Docker disk space.
Expired worlds are denied immediately and cleaned each minute/on startup.
Delete removes a world's data at once (no tombstones). The server stores only
hashes of sync/share keys and salted network hashes (`/data/salt`);
`/data/adds.json` keeps those hashes with add times for 24 hours only, so daily
quotas survive restarts. Layout: `/data/worlds/`, `/data/libraries/`,
`/data/adds.json`, `/data/cheated.json`, `/data/salt`. On startup the backend
(since af0e249) deletes old seven-day share payloads (`/data/<64 hex>.bin`);
they are not migrated.

Since 800f34a, the first upload of a library world whose package carries the
Cheated mark adds its record key (a hash of the library hash and world ID) to
`/data/cheated.json`, a JSON array kept for good, outside the 30-day retention,
so the mark outlives deletion and expiry. World records may carry `fromShare` /
`cheated` flags, returned in WorldInfo only when true. A later upload of a
listed world without the mark is repacked with it before storing
(413 if that exceeds 64 MiB; since f7257fc the repack is gzip-compressed, and
413 also above 256 MiB inflated). Startup tolerates a missing `cheated.json` and
removes a stray `cheated.json.tmp`; invalid content stops the backend starting.
Since 0a38974 the mark and `fromShare` are read from the package's
`MirkMap.json` (a `cheated` entry; `"fromShare": true`), the repack writes
`MirkMap.json`, and package validation accepts `MirkMap.json` besides
`.save`, `.tmap`, `.png` and `.ini`. An old `MirkMap.ini` no longer counts;
existing records keep their stored flags, and a world's `fromShare` is re-read
on its next upload. No migration. API routes, quotas, `/api/config`, record
fields and the sharing format are otherwise unchanged.

Since 006f096 the upload server's `Player.save` validation (it parses
equipment inventories with the map's shared inventory reader) follows the
game's loader (`item_recreate_grid`, 0.8.1.5): a `null` inventory cell counts
as empty, and a container kept inside another container's grid is read as
empty without parsing its own stale saved grid. Saves like that, previously
rejected with 400 "Invalid inventory cell", are accepted; genuinely malformed
cells are still rejected. API routes, quotas, `/api/config` and stored formats
are unchanged; no migration.

Since f7257fc that reader also requires an item's `burnTimeLeft` (torch and
lantern fuel), when present, to be a finite number, as `durability` and `wet`
already were; the game always writes a number, and a package that breaks this
is refused with 400 "Invalid item burnTimeLeft".

One-time sync codes (since d30a806: `POST`/`DELETE /api/library/pair` with the
sync key, `POST /api/pair` to claim once) live only in backend memory and are
never written to `/data`. A library has one open code (a new one replaces it);
limits are ten open codes per network, 1,024 in total and 20 wrong or reused
codes per network per hour. Codes expire after 10 minutes and a restart or
recreate forgets them; users simply make a new one.

**Do not back up this volume or copy its payloads for rollback.** The current
Docker root is `/var/lib/docker`; existing rclone jobs cover selected
`/srv/docker/data`, `/data/automated-backups` and media/Nextcloud, not Docker named
volumes. Wiki SQL/files snapshots cover only wiki mounts. Recheck the actual
active backup units before rollout or changing Docker's data root/backup scope.
No new backup job is appropriate: backups would break the 30-day retention
promise.

API access/error logs are disabled in both web nginx and its NPM location.
Backend Docker logging is disabled because filesystem exceptions can include
capability filenames; HTTP failures and container health remain observable.
Never paste sync/share keys into diagnostics, issue comments or shell arguments.
The CSP permits only same-origin connections (`connect-src 'self'`) and
same-origin manifests and service workers (`manifest-src`/`worker-src 'self'`).
`base-uri 'self'` (since 800f34a; previously `'none'`, under which browsers
ignore `/edit/`'s `<base href="../">` and the editor loads unstyled and without
its script) still refuses a base URL on any other origin.

## NPM prerequisites (before enabling uploads)

Existing proxy host **70**, domain `map.mirklurk.danteb.com`, routes HTTP to
`mirklurk-map:8080` with a dedicated valid certificate. Keep caching off and
public access. Do not change unrelated proxy hosts, certificates or containers.

`nginx/mirklurk-map-npm.conf` is the complete map host **Advanced** configuration
(not a Custom Location). It disables API access/error logging and buffering,
sets the 64 MiB body bound, and rejects plain-HTTP API requests. The site is
DNS-only, so it forwards **`$realip_remote_addr`**, the actual socket peer before
NPM's broad global real-IP rewrites, rather than trusting supplied headers.
Preserve other NPM settings; the previously observed HTTP-page redirect/HSTS
discrepancy is separate from this release. Always use the HTTPS URL.

`scripts/mirklurk-map-proxy.sh --check` verifies the exact existing host through
NPM's supported REST API. `--apply` installs only this reviewed Advanced block,
using the existing `bmc-ip-monitor` credential environment. It refuses unexpected routing, extra domains,
custom locations, caching, missing TLS or unknown nonempty Advanced content.
It never prints credentials, edits the database, or patches generated files.
NPM performs its normal configuration reload; no container restart is needed.
Only run `--apply` from reviewed merged code under the shared mutation lock.
Alternatively the owner can paste the file into that host's Advanced tab.

`nginx/mirklurk-map.conf` follows the exact source nginx contract and adds only
real-IP trust plus API error-log suppression. It trusts NPM's observed
`compose_proxy` addresses **192.168.128.23** and **fd2b:92df:1a5b:1::17**, not
the shared Docker subnet. Confirm these addresses before each deploy; if NPM
is recreated with different addresses, update/review this file before enabling
uploads. The 2026-10-21 daily update recreated NPM, moving it from
192.168.128.46 / fd2b:92df:1a5b:1::2e (which `mirklurk-map` itself then took)
to 192.168.128.33 / fd2b:92df:1a5b:1::21; until the 00b3872 release updated
this file, web nginx saw every client as NPM, so all clients shared one quota
bucket. NPM was recreated again at 2026-10-22 13:47 UTC, moving to the current
addresses, and `immich_server` then took 192.168.128.33 / ::21; the 5515978
release replaced them. By 2026-11-05 NPM had moved again to .27 / ::1b,
while Dashdot owned the old .15 / ::f. The e1979ae release replaces those
stale exact entries, without retaining them or trusting additional peers.
On 2026-11-10 NPM was observed at .24 / ::18 after host lifecycle changes;
Navidrome owned the stale .27 / ::1b pair. Exact-peer maintenance replaces
both entries and removes the stale pair. Source remains 66a4bae; no app
rebuild, uploads restart, NPM change or broader trust is required. Under the
standard shared lock, recreate only web from its retained current image with
`docker compose up -d --no-deps --no-build --pull never --force-recreate
--wait --wait-timeout 90 mirklurk-map`, so its read-only bind sees the
reviewed config inode. Verify actual NPM identity/addresses again before
activation and complete normal public/identity acceptance afterward.
No NPM API apply or network change is needed. A stale entry trusts
whichever container takes that address next, so replace it; never add to it.
After the user-initiated reboot at 2026-11-12 01:23 UTC, the same NPM
container acquired .60 / ::3c and code-server acquired .24 / ::18.
The 2322d41 catalog rollout replaces that stale pair with only the newly
verified NPM addresses. It does not broaden trust, pin network addresses,
change NPM or reinstate the old pair on rollback. Recheck actual ownership
again before activation; dynamic leases may change after future restarts.
The 2026-11-12 ordinary updater recreated NPM at 10:08 UTC, moving it to
.46 / ::2e; searxng acquired the stale .60 / ::3c pair. Exact-peer
maintenance replaces both entries without retaining stale peers or
changing the accepted 2322d41 application source/images. Under the existing
shared lock, use a private Compose override pinning the actual current web
image ID and recreate only web with `--no-deps --no-build --pull never
--force-recreate --wait`. Keep uploads and every other container unchanged;
do not apply NPM config when its supported privacy check already passes.
Recheck actual NPM container identity and both addresses before activation,
then verify full public bytes, client identity and spoof resistance.
Do not restore the previous stale trust file as an image rollback.
The 2026-11-13 ordinary updater recreated NPM at 10:10 UTC; its verified
addresses are now .23 / ::17, while Forgejo owns the stale .46 / ::2e pair.
Apply the same reviewed exact-peer-only procedure, removing both stale entries
and rechecking exclusive ownership before merge and activation. Preserve the
accepted 21abd3a map source and both immutable images, uploads and all other
containers, including the scheduled 0111204 wiki runtime. Recreate only web
using its actual image-ID override; do not rebuild, pull, rerun the wiki
updater or change NPM. Revalidate complete IPv4/IPv6 bytes, protections,
actual client identities, spoof resistance and one sharing/cleanup lifecycle.
On 2026-11-14 the same NPM container restarted at 02:22 UTC and acquired
.36 / ::24; Prowlarr owns the stale .23 / ::17 pair. Replace only those
two entries after fresh exclusive ownership checks. Keep the accepted
21abd3a images and recreate only web; no NPM API apply is indicated.
On 2026-11-21 read-only verification found NPM recreated on November 19
at 10:07 UTC, now exclusively owning .18 / ::12; Stirling-PDF owns the
stale .36 / ::24 pair. Replace only those exact trusted entries after fresh
ownership checks and reviewed checks/merge. The current map images were
rebuilt on November 15 with unchanged 21abd3a content: retain actual web
`sha256:b023b2e6b225025279e42054c88f89b165dacd83ccb99e7217de6dee8a6b1954`
and uploads
`sha256:2a4dc07b9b304ea37d22fe0823adb2cf5b1ad254339709f6efbcad0b908901e7`,
not the historical November 14 image IDs. Use ordinary clean canonical
guards and the existing exclusive shared lock, a same-current-image WEB-ONLY
override, unchanged mounts/hardening/timers and normal full-byte,
independent public and sole sharing/identity acceptance. Preserve the
November 21 whole-Compose updater failure (homepage-inventory build
self-tests failed); do not retry/reset it or redeploy that service as part
of exact-peer maintenance. Review all intervening upstream changes before
canonical fast-forward; stop if they affect the narrow deployment contract.
Do not use historical frozen-edit fingerprints to authorize new edits.
On 2026-11-22 the same NPM container restarted after the host reboot and
exclusively acquired .27 / ::1b; Syncthing now owns stale .18 / ::12.
The reviewed core rollout replaces only these two trusted peers and builds
both targets as described above. Its actual retained 21abd3a rollback images
are web `sha256:1b103a8baaf2f688c04439cdbf5ae8a7f8c8c8e6e42b86c0a39b3ab920895ed6`
and uploads `sha256:4052e7574ebd103f7394bfd312aea6d1976a832ba1f2f982d21f97092e42f480`.
Reverify ownership, clean canonical state, current images and unrelated
container starts before activation; no earlier restart-loop exception applies.
At 2026-11-23 00:46 UTC, read-only recovery verification found the externally
recreated NPM and map web services already running since 00:00:44/45 UTC.
NPM now exclusively owns .46 / ::2e; plex-navidrome-sync owns stale .27 / ::1b.
Replace only those two trusted peers through normal review/CI, preserving the
accepted 64cbf776 core images and the legitimate intervening Homepage Dockerfile
commit. Use the same-current-image web-only procedure above; no NPM restart,
API apply, app build, uploads recreation or broader network trust is required.
Retain the earlier core acceptance and subsequent outage as separate records,
and obtain fresh current-identity/public/rollback/no-collateral acceptance.
At 2026-11-23 14:10 UTC, fresh read-only checks found the completed ordinary
04:00 CST updater had recreated NPM and map web around 10:05 UTC. Current NPM
exclusively owns .35 / ::23; Nextcloud now owns stale .46 / ::2e. Replace only
these two trust entries through normal reviewed CI/merge and the established
same-current-image web-only activation. Preserve the accepted 5bf54cc split-
history source, stable Latest 0.9.6.5 and both actual images:
web `sha256:5edba7c164094479cc3772569225f5184dfcdecda811625b17b577f64f1438ad`,
uploads `sha256:1a969945354a227375f32587e4615078dffc7f48b7d741a003ca137987dcda3f`.
Keep uploads unchanged; no beta build/import, NPM recreation/API apply, subnet
trust or unrelated repair. Reverify exclusive current ownership before merge,
activation and acceptance; verify all 405 distribution files plus unchanged
`50x.html` over IPv4/IPv6, 404 precache/cache `0b3183272b`, current protection
and one separate sharing/identity lifecycle with independent acceptance.
Capture the updater's new successful invocation as current preservation evidence,
not a claim that this repair fixed the historical Homepage failure. After
release, artwork maintenance still needs a fresh paired preimport snapshot.
At 2026-12-02 15:19 UTC, fresh read-only checks found NPM exclusively owning
.23 / ::17; CouchDB owns stale .35 / ::23. The reviewed prerequisite replaces
only those two exact trust entries, retaining X-Forwarded-For recursion,
upload identity overwriting and all auth/quota protections. This is separate
from the pending 1.0.1.8 source/artwork rollout: retain accepted application
source `a02c7474115801b89315513eb95f777bde997aba` and both actual current images,
web `sha256:6380e1ead1bef751a8df9f71a6e571a280f0148f19857689fb4bc9f857274deb`
and uploads `sha256:b14beddc3000361d72f54ea7c30e8ddd0b3fe2d903396dd56321b892aafc2ca4`.
Merge and activation remain held until a separately released sole window.
After exact-source review/CI, recheck current ownership, clean canonical/main
state, current image IDs, jobs/writers and all 128 current container contracts;
attribute legitimate baseline changes rather than assuming the earlier 126.
Under the existing lock use the same-current-image, private-override web-only
procedure above, verifying `nginx -t` and the effective trust after recreation.
No application build, uploads restart, NPM API change or other service recreation
belongs to this correction. Require all 418 current distribution files plus
unchanged `50x.html` over IPv4/IPv6, independent acceptance, one new sharing/
actual-client identity and spoof-resistance lifecycle, and final no-collateral
guards. Never restore the stale CouchDB peers on rollback.
The separate two-new-File artwork import remains held: the documented operator
workflow requires immediate validated paired snapshots before and after writes.
Use only the reviewed narrow trigger permission:
`sudo -n /run/current-system/sw/bin/systemctl start mirklurk-snapshot.service`.
No other sudo command, unit or verb is authorized; the successful scheduled
backup is not a substitute for an immediate pre/post pair. Report trigger
failures without retrying broader authentication, choosing another trigger or
weakening backup/freeze safeguards.
Web nginx always overwrites `X-Upload-IP` with its validated client IP.
Backend `TRUST_UPLOAD_PROXY=true` is safe only on the two-service private network.
Verify distinct real external IPs form distinct quota buckets and spoofed
`X-Forwarded-For` / `X-Real-IP` / `X-Upload-IP` cannot change them.

## Guarded release

The final 0.9.6.5 post-wiki release pins both targets to
`40766cb1bdaa5f4cfa31dc1d14fdde72fd812d75`, after accepted wiki publication
`f95d8c695620511b33be20caa5619289e39df5fd`. Its 533-title catalog includes
317 wiki PNGs and the unchanged 74 game PNGs; nine verified crops cover five
new entities and four version-qualified replacements. Latest remains 0.9.6.5,
wiki verification is 2026-11-23, and cache `f826f7b00e` precaches 404 files.
The reviewed distribution contains 405 files, plus nginx's unchanged `50x.html`
in the web image. Rebuild both targets because uploads copies the entire `src`
tree, even though API/storage contracts are unchanged. Retain the actual
accepted core images as rollback, recheck current exclusive NPM peers and
all ordinary guards, and perform separate full-byte/public/lifecycle acceptance.
Do not conflate this rollout with the earlier core or exact-peer recovery.
Acceptance must compare both pinned source labels and every file's size and
full SHA-256 against the final `0965-wiki-bundle.json` (manifest SHA-256
`6f7a6c4cea7d2c4cb2c8d033792e41049da010dde613af4d6f18bbf2ad748ffd`),
including all nine imported crops, over both public address families.
That completed release used cache `f826f7b00e` and the historical 40766cb
identifiers, not the subsequently refreshed current identifiers above.
Require exactly 405 distribution files, the unchanged additional `50x.html`,
404 precache entries and the release-specific identifiers; historical core hashes
and image IDs are rollback evidence, not final-release acceptance criteria.

### Split version-history catalog refresh

After the accepted wiki history revision `ec6f5e8d` (671 text pages),
`5bf54cc893d81f5c8f440a8c2fe7fa4a9cbb51b7` adds exactly three version-title
links, bringing the catalog to 536 titles. Latest remains 0.9.6.5 and wiki
verification remains 2026-11-23. All 317 wiki PNGs and 74 game PNGs are unchanged;
there are no API, schema, model or artwork changes. Build/pin both targets
because uploads still copies `src`, then use the same ordinary serialized
uploads-then-web guarded rollout.

Current acceptance uses `split-history-bundle.json`, SHA-256
`6bb4bd83cf26883ea9a9eedfd8ea899b42b2b29f94217df6413b4a0ddd89b166`:
405 distribution files, unchanged additional `50x.html`, 404 precache entries
and cache `0b3183272b`, with current bundle hashes above. Retain actual accepted
40766cb image IDs as rollback and reverify all guards, full public IPv4/IPv6
bytes, normal protection/identity/sharing and independent acceptance in a
separate window. Preserve earlier completed release records; never substitute
their cache, hashes or lifecycle run for this refresh's acceptance.

### Explicit opt-in isolated source preparation for frozen unrelated edits

Ordinary deployment still requires its existing whole-clean canonical tree.
Do not silently ignore dirty paths, use another project, change nginx's mount,
or change the daily updater. The separately authorized November14 exception
uses `scripts/mirklurk-map-isolated.py` **from a standalone, wholly clean clone
of the exact reviewed merged homeserver main**. It validates isolated source,
then fast-forwards canonical main to that same revision without touching the
two frozen unrelated edits. Activation remains the canonical main-entry
same-image WEB-ONLY procedure; this is not an alternate runtime mount/stack.

The exception accepts exactly **unstaged** modifications to
`docker/monitoring/prometheus.yml` and `homepage/services.yaml`. Record their
SHA256, device/inode, mode, size, mtime and index entries privately before
preparation. `state(Path("/srv/homeserver"))` in the reviewed helper supplies
that JSON without contents. Both paths must remain byte-for-byte/in place,
and the entire candidate history must never touch them. Any other tracked,
untracked or staged change, preservation conflict or host drift is a blocker.
Candidate changes are restricted to this helper/tests/runbook/two nginx peers.
The clone must have no tracked, untracked **or ignored** files, including .env.

Before any host use, complete normal PR checks/review/authorized merge and
exact merged-main CI. Reconfirm no operator window, current source/image and
exclusive actual NPM addresses. Under the **existing** exclusive descriptor9
shared lock, create a private standalone HTTPS clone, detach at the exact
approved SHA, verify clean identity, and record prior edit fingerprints.
Do not copy production credentials/environment into the clone. The helper
passes canonical `docker/.env` directly to Compose without printing values.
Rendering uses `config --no-env-resolution`: CLI interpolation still uses
that canonical file, but unrelated service-level env files (such as Immich's)
are not read from the clean clone. Map services must not declare any unresolved
service env files; the helper rejects that additional dependency.

```bash
# Inside the coordinated exclusive-lock window; all arguments are exact,
# freshly verified values. The caller keeps descriptor9 locked throughout.
python3 "$isolated/docker/scripts/mirklurk-map-isolated.py" \
  --source "$isolated" --base "$canonical_before" --revision "$reviewed_main" \
  --review-base "$reviewed_upstream_base" \
  --edits "$private_edit_fingerprints" --proxy-id "$npm_id" \
  --ipv4 "$npm_ipv4" --ipv6 "$npm_ipv6"
```

The helper requires ancestor-only canonical fast-forward, unchanged frozen
edit identities/index, no dirty-path deployment dependency overlap, and
clean/canonical map model equivalence after normalizing only clone-root paths.
It validates project `compose`, referenced network/volume/secret identities,
both accepted immutable images, wiki runtime, maintenance guards and the
existing canonical read-only nginx bind with `create_host_path: false`.
It fetches already-reviewed objects from the clean clone and explicitly uses
`merge --no-autostash --ff-only`, overriding any merge.autoStash setting;
there is no stash/reset/remote
change or direct file overwrite. No service operation occurs in the helper.
If legitimate upstream main has advanced beyond the canonical base, pin that
already-reviewed upstream SHA separately with `--review-base` (otherwise it
defaults to canonical base). Verify both ancestor relationships and review
the exact candidate against that pinned upstream base before use. Only that
candidate diff may contain the five exception files; frozen-path history and
clean/canonical map equivalence remain enforced across the **entire** canonical
base to final revision. Never use this option to conceal candidate changes or
skip an upstream preservation/contract conflict.
No extra privileges are required. Preserve the clone/private fingerprints
as acceptance evidence, not as a new scheduler or runtime dependency.

After preparation, revalidate the same guards and use the existing private
image-ID override with canonical `docker/docker-compose.yml`, project
`compose`, `--no-deps --no-build --pull never --force-recreate --wait`
for **mirklurk-map only**. Run the helper again with `--verify-only` before
activation and after complete byte/protection acceptance; that mode requires
exact canonical reviewed main and does not fetch/merge. Keep the lock until
full IPv4/IPv6 file verification and unchanged-container/timer/mount checks
finish. Then perform exactly one normal sharing/cleanup and independent
client/identity acceptance, plus final frozen-edit verification.

Recovery retains the same immutable web image and **current reviewed trust**
at the same canonical bind source; never reinstate stale peers or alter the
two edits. If preservation/contract checks fail, stop and report; do not
clean/stash/commit/move edits or reset canonical. A prepared canonical tree
remains intentionally dirty in only those two paths, so ordinary clean-tree
deployments remain blocked until separately resolved by their owner.

Update both image tags, full-SHA Git contexts, revision labels, this runbook,
and the nginx contract together. Use only merged source with successful exact
CI. Normal PR checks/merge are required; a merged pin is not proof of deployment.
The daily updater also builds these pins, so complete proxy/privacy prerequisites
in an attended locked window before it can activate the backend.

1. Coordinate with every active homeserver rollout. Never advance canonical main,
   merge, build or mutate the host while another owner holds its maintenance
   window. Inspect current maintenance guards/timers; do not resume/remove another
   owner's guards or change wiki, backups, OS, router or unrelated services.
2. Record canonical SHA, running map image/container identity, other container
   IDs/start times, proxy addresses/config and backup scope. Retain the exact old
   map image under a rollback tag. Confirm Docker disk space.
3. After checks and authorized normal merge, open the **existing lock inode
   read-only** and acquire exclusive flock. Never replace/chmod it. Fast-forward
   `/srv/homeserver` to reviewed merged main only. HTTPS fetch is acceptable when
   the server account's Git SSH key cannot fetch; do not change remotes/reset.
4. Under that lock validate the **main-entry** Compose model, configure NPM,
   build both exact targets, start uploads healthy, then recreate only web.
   The explicit commands below avoid `deploy-update.sh`'s one-service interface
   and its observed service-list pipeline failure. Never use category `up`.

```bash
z /srv/homeserver/docker
# Run within the coordinated, attended window after the reviewed fast-forward:
bash -c '
  set -euo pipefail
  exec 9</run/lock/homeserver-compose.lock
  flock -x -w 30 9
  docker compose config --quiet
  sh scripts/mirklurk-map-proxy.sh --apply
  docker compose build mirklurk-map mirklurk-map-uploads
  docker compose up -d --no-deps --wait --wait-timeout 90 mirklurk-map-uploads
  docker compose up -d --no-deps --force-recreate --wait --wait-timeout 90 mirklurk-map
'
```

5. Verify exact source labels/image IDs, UID 101/1993, volume ownership,
   read-only roots, resource bounds, healthy containers, only intended network
   members and no published backend ports. Check nginx effective real-IP/log
   config, NPM health route, HTTPS IPv4/IPv6, expected sharing/mobile UI and
   exact HTML/JS/CSS/art bytes versus the pinned image, not just HTTP 200.
   Check the CSP (`base-uri 'self'`), `/manifest.webmanifest` content type,
   `/sw.js` `no-cache`, that `/edit/` serves the editor page with
   `<base href="../">` and immutable `edit.*.js` / `editor.*.css` of the right
   types, and that `POST /api/library/pair` without a key returns 401.
6. Use only a small **synthetic** save in a fresh random library: create, list,
   read data with ETag/304, read through its derived share key, reject writes via
   the share key and on the read-only view, reject a mismatched world ID, respect
   the 30-second throttle (including a matching exact ETag), and reject stale
   exact ETags with 412 before throttling. Update with `If-Match: *` (retention
   extended, creation time kept), reject the old ETag, reset the share link,
   delete, then verify 404 and that neither a wildcard nor an exact `If-Match`
   re-adds the deleted world (412). Never upload real saves or print keys.
   Confirm other containers and all maintenance/timer state remained unchanged.

`python3 -B docker/scripts/mirklurk-map-smoke.py --family 4` (or `6`)
performs that synthetic HTTPS lifecycle without printing keys. The manually
dispatched **Verify deployed Mirklurk map sharing** workflow runs it from a
GitHub-hosted external IPv4 client, so acceptance is not limited to LAN hairpin
traffic and does not consume the owner's network quota. It never deploys and
runs only on merged main. Each run uses one of that client's ten new worlds per
rolling 24 hours even after deletion; do not run it in a loop.
Compare its capability-free health-probe peer with a separate IPv6 client's
quota bucket. LAN IPv4 hairpin requests may correctly share the router's
`192.168.50.1` NAT identity; do not mistake that for the Docker proxy identity.

## Rollback

Previous source: `7c60d37c1ed4563511107af6d11f5d9d8be17f65`, tags
`mirklurk-map:7c60d37` / `mirklurk-map-uploads:7c60d37`. Preflight on
2026-11-12 UTC observed exact running images
`sha256:7f7069cfc6d6f2f22b45b640c1eef25df4cb7dc8d818dc82116ba0db0383de1c`
(web) and
`sha256:387a55e01a46c18c5dbff7584c146279189ee793fb21644403ac8e082f2bfb91`
(uploads). Retain and recheck both under `rollback-7c60d37-20261112-21abd3a`.
This catalog-only refresh adds Version 0.9.5.6; API, schema, server logic,
modeled rules and PNGs are unchanged. Recreate uploads then web from the
retained exact images under the shared lock, preserving the shares volume
and current freshly verified exact NPM trust. Never restore stale peers.
This restores accepted core 0.9.5.6 with its earlier 522-title wiki catalog.

Previous source: `2322d4194c04b9d9b1e25ea3015cb912e60bc42d`, tags
`mirklurk-map:2322d41` / `mirklurk-map-uploads:2322d41`. Preflight on
2026-11-12 UTC observed exact running images
`sha256:1ba7e5e92eb4257cb0bf952dc186b4996fdd624596ec203ebd0568b3b1fb7942`
(web) and
`sha256:6882f5ab4e878f23e2b11bf6e28be57bc2cd614ffa7a60bb877a27f25619be30`
(uploads). Retain and recheck both under `rollback-2322d41-20261112-7c60d37`.
This core release updates server-reachable version metadata, not API, schema,
calculations or sharing behavior. Recreate uploads then web from the retained
exact images under the shared lock, preserving the shares volume and current
freshly verified exact NPM trust. Never restore stale peers. This restores
Latest 0.9.5.5 and its accepted 522-title catalog, not older modeled rules.

Previous source: `672918c0f0fb1a8b4031c85287220256d5f99e9d`, tags
`mirklurk-map:672918c` / `mirklurk-map-uploads:672918c`. Preflight on
2026-11-12 UTC observed exact running images
`sha256:c10b8ebe755786af40a055afb0cf86156bdc38a8632bea5a15eda3901c6925c4`
(web) and
`sha256:9391a308f08e54c5d670e1da3646d8c5ffd18b9db0d0edefbe8a0d5ce8709cd3`
(uploads). Retain and recheck both under `rollback-672918c-20261112-2322d41`.
This catalog-only refresh adds Version 0.9.5.5 and new verification dates;
server-reachable logic, API, save formats and PNGs are unchanged.
Recreate uploads then web from retained exact images under the shared lock,
preserving **current** verified NPM trust and the shares volume. Never
restore the stale .24 / ::18 trust pair. This restores core 0.9.5.5 with
its older wiki catalog, not older game rules.

Previous source: `66a4baebb5be5700e98ba696b57a6d0445ee95cd`, tags
`mirklurk-map:66a4bae` / `mirklurk-map-uploads:66a4bae`. Preflight on
2026-11-12 UTC observed exact running images
`sha256:b55f7a8eb1ea789cf4840f44e8001da8e16b934495004cdfe0a8d22e44d03784`
(web) and
`sha256:9e08c572b1b1df04d7da082af5df603911bbfd45ae65911a5b50fda3e5b1bb94`
(uploads). Retain and recheck both under `rollback-66a4bae-20261112-672918c`.
The 672918c release changes release detection/shared-rule metadata reachable
by save parsing, audit stamps and regression tests; server/API/schema/sharing,
PNG bytes and deployment configuration are unchanged. Recreate uploads then
web from the retained exact images under the shared lock, preserving current
exact NPM trust and the shares volume. This restores 0.9.5.3 as Latest, not
older sharing storage or game data.

Previous source: `8999d9a0527a9ea45b50b579c39b0c11729ecd65`, tags
`mirklurk-map:8999d9a` / `mirklurk-map-uploads:8999d9a`. Preflight on
2026-11-07 UTC observed exact running images
`sha256:1cffbf4be61222b3f9b5fe3990bf01cba4895684b263070dc84a5c885848380d`
(web) and
`sha256:5ee017d60cd7f4d7b6186a495a728327f9ed5f596d1b239660b2118fd52d9880`
(uploads). Retain and recheck both under `rollback-8999d9a-20261107-66a4bae`.
This catalog-only refresh changes README, wiki data/art verification metadata
and link regression tests. No runtime/server-reachable module or image bytes
change. Recreate uploads then web from retained exact images under the shared
lock, preserving current exact NPM trust and the shares volume. This restores
the core 0.9.5.3 release with its older wiki catalog, not older game rules.

Previous source: `b3deb6a6b43f027bbcd38f352fdc9febbaf4f22b`, tags
`mirklurk-map:b3deb6a` / `mirklurk-map-uploads:b3deb6a`. Preflight on
2026-11-07 UTC observed exact running images
`sha256:2b10f7713206e8394b69d3815d499d15ddb95ce42304200d5cbc6d0c3d3f9147`
(web) and
`sha256:5471f31753e3fecd457297bd3d1ca0dbc9eba902eb9fd9f735206f708993eeb3`
(uploads). Retain and recheck both under `rollback-b3deb6a-20261107-8999d9a`.
The 8999d9a release adds shared-rule version registration and source/version
metadata, tests and documentation. `server/`, Dockerfile, `deploy/`, sharing
policy and asset bytes are unchanged. The server-reachable version registry
is used by save parsing; no upload schema or rule calculation changes.
Recreate uploads then web from retained exact images under the shared lock,
preserving current exact NPM trust and the shares volume. This restores
0.9.5.0 as Latest, not older sharing storage or game data.

Previous source: `e1979ae8eddac8084d8737df3eb704ac5b0183a4`, tags
`mirklurk-map:e1979ae` / `mirklurk-map-uploads:e1979ae`. Verified running
images on 2026-11-05:
`sha256:7b3c9d8f97699d568407b72feb79890c7323d19af0d6353bc0a03741cfd8775b`
(web) and
`sha256:1697b20fe639e676569b79d2d6ea5eed50a6015162709ef2504356a0bdb2835d`
(uploads). Retain both as `rollback-e1979ae-20261105-b3deb6a`.
The b3deb6a refresh changes only wiki catalog/art metadata, four added cropped
PNG files, tests and documentation; no shared parser/server/deployment change.
Recreate uploads then web from the retained exact images under the shared lock,
preserving current exact NPM trust and the shares volume. This restores the
core 0.9.5.0 release with its older wiki snapshot, not older game rules.

Previous source: `b2d6538dff1e6b70444502c84a11e283dda2c568`, tags
`mirklurk-map:b2d6538` / `mirklurk-map-uploads:b2d6538`. Preflight on
2026-11-05 UTC observed exact running images
`sha256:14b93ec612bfea92bb6088b6d31bcd58f4609bfac4607a7555acf682cbc7b123`
(web) and
`sha256:0a58060bbcb8db9f15a9a031393f5df133746afebf56935ea7832ff9384c4b6e`
(uploads). Retain and recheck both under
`rollback-b2d6538-20261105-e1979ae` before mutation. The source release is
[dantebarbieri/mirklurk-map#59](https://github.com/dantebarbieri/mirklurk-map/pull/59).
The shared parser reads optional finite Survivor ranks; no new mandatory save
fields, stored-format migration or sharing-policy change occurs. `server/`,
Dockerfile, `.dockerignore`, `deploy/`, Compose and sharing code are unchanged.
Recreate uploads, then web from retained exact b2d6538 images under the lock,
keeping the current corrected NPM trust addresses; never restore the uploads
volume or the stale trusted peer. This restores 0.9.2.0's viewer/editor rules
without losing stored worlds.

Previous source: `7370c9cbb2468e0d5416b9d6c5dc8e3ef02af0a5`, tags
`mirklurk-map:7370c9c` / `mirklurk-map-uploads:7370c9c`. Preflight on
2026-10-30 UTC observed exact running images
`sha256:8df7cf27a924bd01e4789b7dd97388b4af9cc998b2a318542ac21f52bd33358c`
(web) and
`sha256:2f914b64baf8e7b18e57400ca4362054f43f8c9e319d65fb6e093652a5444142`
(uploads). Retain and recheck both under
`rollback-7370c9c-20261030-b2d6538` before mutation. The release is
[dantebarbieri/mirklurk-map#58](https://github.com/dantebarbieri/mirklurk-map/pull/58):
only `src/wikidata.json`, `src/wikiart.json` and `tests/wiki_test.ts` change.
All game/wiki images are unchanged. The upload server imports neither data
file, so no backend behavior, save format, API, quota, migration, secret,
container or proxy change is required. Roll back only the pin and recreate
uploads, then web from the retained exact 7370c9c images under the shared
lock; never restore the uploads volume. This only reverts the wiki catalog
refresh, retaining 0.9.2.0's game rules.

Previous source: `5515978b423e278fbf6dde74d8c9e652a69faf5b`, tags
`mirklurk-map:5515978` / `mirklurk-map-uploads:5515978`. Preflight on
2026-10-30 UTC observed exact running images
`sha256:31690a0c0e4670c707a68f057a19dd8ea32ad5021d740310af15746b53ec770b`
(web) and
`sha256:a6f0406a849a5695f895c300597d347d33b57431692cb563770089582f7fed58`
(uploads). Retain and recheck both under
`rollback-5515978-20261030-7370c9c` before mutation. The release is
[dantebarbieri/mirklurk-map#57](https://github.com/dantebarbieri/mirklurk-map/pull/57).
It changes browser rules, editor/player parsing, tests, generated torch stack
limits and art version stamps. `server/`, Dockerfile, `.dockerignore`,
`deploy/`, Compose, sharing code, game/wiki images and smoke tools are
unchanged. The server-reachable player parser gains optional Shield Savant
metadata, but sharing consumes only its unchanged grid; other changed
server-reachable modules have header-comment changes only. The upload API
does not change validation, routes, quotas or stored format.
No migration, secret, proxy or volume change is required. Roll back only
the pin and recreate uploads, then web from the retained exact 5515978
images under the shared lock; never restore the uploads volume. Earlier
rules return, without losing stored worlds.

Previous source: `278950d9d8f53f0ae7034c13ae9a3953b7d25bfd`, tags
`mirklurk-map:278950d` / `mirklurk-map-uploads:278950d` (also tagged
`rollback-278950d-20261022-5515978`). Preflight on
2026-10-22 UTC observed exact running images
`sha256:39538968fdbb952dfd17ad20c13207df3c4a822f29523d9e661a1eb9b6461c31` (web)
and `sha256:4f6a06401fbd1b8c56961decb8332a17975397237a64051254c12f692077b6ae`
(uploads); retain and recheck these exact images before mutation.
The 278950d -> 5515978 release is
[dantebarbieri/mirklurk-map#56](https://github.com/dantebarbieri/mirklurk-map/pull/56)
(wiki data for the 0.9.1.2 pages). It changes only `src/wikidata.json` (four
new verified titles and the verified date) and the verified date in
`src/wikiart.json`. `server/`, the Dockerfile, `.dockerignore`, source
`deploy/nginx.conf`, compose, the sharing code, `assets/` and `tools/smoke.sh`
are unchanged (the service worker keeps 394 files), and the upload server
imports neither changed file, so the rebuilt uploads image behaves
identically: no validation outcome, API route, quota, `/api/config` or stored
format changes. `nginx/mirklurk-map.conf` changes its source-SHA comment and,
separately, its trusted NPM addresses (see NPM prerequisites). No migration,
secret or NPM proxy-host change is required. Revert only the pin (keep the
current NPM addresses in `nginx/mirklurk-map.conf`) and recreate only
uploads, then web, from the retained exact 278950d images under the shared
lock; never restore the uploads volume. The rollback has no format
incompatibility; it only brings back the older wiki title list.

Rolling back further to `5dbd86a2b99ae28b538c4e191ed8d66789055a73`, tags
`mirklurk-map:5dbd86a` / `mirklurk-map-uploads:5dbd86a` (also tagged
`rollback-5dbd86a-20261022-278950d`). Preflight on
2026-10-22 UTC observed exact running images
`sha256:731b4fc95a13e1bd934eedc859e0dee8c0c2fefcc7808de1e366cf98724333c8` (web)
and `sha256:d5cd49e402e735894661e1c1938e6fd87428d9ff9403b1a542d28d3be36ced40`
(uploads); retain and recheck these exact images before mutation.
The 5dbd86a -> 278950d release is
[dantebarbieri/mirklurk-map#55](https://github.com/dantebarbieri/mirklurk-map/pull/55)
(Mirklurk 0.9.1.2 is Latest with 0.9.1.0's rules). It changes
`src/version.ts`, the version stamp in `src/artdata.json` and
`tools/dump_art.csx`, header comments elsewhere, tests and the README.
`server/`, the Dockerfile, `.dockerignore`, source `deploy/nginx.conf`,
compose, the sharing code, `assets/` and `tools/smoke.sh` are unchanged (the
service worker keeps 394 files). Of what the upload server runs only comments
change (`src/health.ts`, `src/rules.ts`, `src/weather.ts`); `src/armor.ts`,
`src/chop.ts` and `src/version.ts` reach it only through `src/save.ts`'s
type-only import, erased at runtime, so the rebuilt uploads image behaves
identically: no validation outcome, API route, quota, `/api/config` or stored
format changes. `nginx/mirklurk-map.conf` changes only its source-SHA comment.
No migration, config, secret or proxy change is required. Revert the pin and
recreate only uploads, then web, from the retained exact 5dbd86a images under
the shared lock; never restore the uploads volume. The rollback has no format
incompatibility; it only brings back 0.9.1.0 as Latest, under which 0.9.1.2
saves are read with 0.9.1.0's (identical) rules.

Rolling back further to `00b3872fb36a5d1535a7d5e45a0e8bf9194cf677`, tags
`mirklurk-map:00b3872` / `mirklurk-map-uploads:00b3872` (also tagged
`rollback-00b3872-20261021-5dbd86a`). Preflight on
2026-10-21 UTC observed exact running images
`sha256:f1bc26dda44171aeef519db43ad38b7cdf041a42d80fcfd03f01387d8f1f87d4` (web)
and `sha256:dd5828c24bd85cf1ae5d51ee1e255dc6990dd43d96dbc5c74f0cc02e20369cfa`
(uploads); retain and recheck these exact images before mutation.
The 00b3872 -> 5dbd86a release is
[dantebarbieri/mirklurk-map#54](https://github.com/dantebarbieri/mirklurk-map/pull/54)
(wiki data for the 0.9.1.0 pages) and the docs-only
[dantebarbieri/mirklurk-map#53](https://github.com/dantebarbieri/mirklurk-map/pull/53)
(`.github/skills/game-update/SKILL.md`, not copied into either image). It
changes `src/wikidata.json`, `src/wikiart.json` and `tests/wiki_test.ts` and
adds `assets/wiki/item_276.a7eb5c2fd3.png` and `item_277.b27dd464e2.png` (the
service worker keeps 394 files). `server/`, the Dockerfile, `.dockerignore`,
source `deploy/nginx.conf`, compose, the sharing code and `tools/smoke.sh` are
unchanged, no existing asset changes, and the upload server imports none of
the changed files, so the rebuilt uploads image behaves identically: no
validation outcome, API route, quota, `/api/config` or stored format changes.
`nginx/mirklurk-map.conf` changes only its source-SHA comment. No migration,
config, secret or proxy change is required. Revert the pin and recreate only
uploads, then web, from the retained exact 00b3872 images under the shared
lock; never restore the uploads volume. The rollback has no format
incompatibility; it only brings back Flint (Large) and the Flint Dagger
without wiki pictures or page links.

Rolling back further to `e499f3b09018991ca6ae6b35baf88ba23171e396`, tags
`mirklurk-map:e499f3b` / `mirklurk-map-uploads:e499f3b` (also tagged
`rollback-e499f3b-20261021-00b3872`). Preflight on
2026-10-21 UTC observed exact running images
`sha256:206719fec71d58eb2a14995a5382d3ef3e8ae789fa64366f929fc36ce434c212` (web)
and `sha256:6857667c8df14170aee0a1e88ecae3918edd6757687c37f87140842f0df70d49`
(uploads); retain and recheck these exact images before mutation.
The e499f3b -> 00b3872 release is
[dantebarbieri/mirklurk-map#52](https://github.com/dantebarbieri/mirklurk-map/pull/52)
(Mirklurk 0.9.1.0 is Latest with its own rules). It changes
`src/version.ts`, `src/chop.ts`, `src/inspect.ts`, `src/view.ts`, a doc
comment in `src/coins.ts`, regenerated `src/itemdata.ts` / `src/gamedata.ts`
(items 276-277 only), the version stamp in `src/artdata.json` and
`tools/dump_art.csx`, header comments elsewhere, tests and the README.
`server/`, the Dockerfile, `.dockerignore`, source `deploy/nginx.conf`,
compose, the sharing code, `assets/` and `tools/smoke.sh` are unchanged (the
service worker keeps 392 files). Of what the upload server runs only comments
change (`src/health.ts`, `src/rules.ts`, `src/weather.ts`); `src/armor.ts`,
`src/chop.ts`, `src/itemdata.ts` and `src/version.ts` reach it only through
type-only imports erased at runtime, so the rebuilt uploads image behaves
identically: no validation outcome, API route, quota, `/api/config` or stored
format changes. `nginx/mirklurk-map.conf` changes its source-SHA comment and,
separately, its trusted NPM addresses (see NPM prerequisites). No migration,
secret or NPM proxy-host change is required. Revert only the pin (keep the
current NPM addresses in `nginx/mirklurk-map.conf`) and recreate only
uploads, then web, from the retained exact e499f3b images under the shared
lock; never restore the uploads volume. The rollback has no format
incompatibility; it only brings back 0.9.0.2 as Latest with 0.9.0.1's rules,
under which 0.9.1.0 saves are read without items 276-277 or the Flint
Dagger's chopping bonus.

Rolling back further to `a38013f49ac5b53aa2677c70c6f40537d65dd239`, tags
`mirklurk-map:a38013f` / `mirklurk-map-uploads:a38013f` (also tagged
`rollback-a38013f-20261016-e499f3b`). Preflight on
2026-10-16 UTC observed exact running images
`sha256:17f174d68652e21f6f00928a9911a73213769fbe79a85bb01b8ca2ce3343b8dc` (web)
and `sha256:db8f8e8b3ba63b8f2bd97f62141816924539536f915ad8dbbea585aa1085df8e`
(uploads); retain and recheck these exact images before mutation.
The a38013f -> e499f3b release is
[dantebarbieri/mirklurk-map#51](https://github.com/dantebarbieri/mirklurk-map/pull/51)
(Mirklurk 0.9.0.2 is Latest with 0.9.0.1's rules). It changes
`src/version.ts`, `src/condition.ts`, `src/bestiary.ts`, `src/creature.ts`,
`src/merchants.ts`, `src/inspect.ts`, `src/player.ts`, `src/view.ts`, the
editor, regenerated `src/itemdata.ts` / `src/gamedata.ts`, refreshed
`src/wikidata.json` / `src/wikiart.json`, the art version stamp, comments
elsewhere, tests and the README. `server/`, the Dockerfile, `.dockerignore`,
source `deploy/nginx.conf`, compose, the sharing code, `assets/` and
`tools/smoke.sh` are unchanged (the service worker keeps 392 files). Of what
the upload server imports only comments change, plus `src/itemdata.ts` (the
orbs' durability), which reaches it only through a type-only import erased at
runtime, so the rebuilt uploads image behaves identically: no validation
outcome, API route, quota, `/api/config` or stored format changes.
`nginx/mirklurk-map.conf` changes only its source-SHA comment. No migration,
config, secret or proxy change is required. Revert the pin and recreate only
uploads, then web, from the retained exact a38013f images under the shared
lock; never restore the uploads volume. The rollback has no format
incompatibility; it only brings back 0.9.0.0 as Latest with its rules.

Rolling back further to `3fb50b11c3701512b9ba49d08577521fe391a9df`, tags
`mirklurk-map:3fb50b1` / `mirklurk-map-uploads:3fb50b1` (also tagged
`rollback-3fb50b1-20261015-a38013f`). Preflight on
2026-10-15 UTC observed exact running images
`sha256:c9cb33608ece3580d3e15481355fe3dd66ead44f4edba9a51b97468b1c90332f` (web)
and `sha256:4246a95e90a6f785e50321039b29a00317fdede00648a8223f346187ad4dea36`
(uploads); retain and recheck these exact images before mutation.
The 3fb50b1 -> a38013f release is
[dantebarbieri/mirklurk-map#49](https://github.com/dantebarbieri/mirklurk-map/pull/49)
(wiki titles for the 0.9.0.0 pages) and
[dantebarbieri/mirklurk-map#50](https://github.com/dantebarbieri/mirklurk-map/pull/50)
(wiki pictures looked up by page title). It changes `src/wikidata.json`,
the `source` fields in `src/wikiart.json`, `src/wiki.ts`, `tools/wiki.ts`
and tests. `server/`, the Dockerfile, `.dockerignore`, source
`deploy/nginx.conf`, compose, the sharing code, `assets/` and
`tools/smoke.sh` are unchanged (the service worker keeps 392 files), and the
upload server imports none of the changed files, so the rebuilt uploads
image behaves identically: no validation outcome, API route, quota,
`/api/config` or stored format changes.
`nginx/mirklurk-map.conf` changes only its source-SHA comment. No migration,
config, secret or proxy change is required. Revert the pin and recreate only
uploads, then web, from the retained exact 3fb50b1 images under the shared
lock; never restore the uploads volume. The rollback has no format
incompatibility; it only brings back the older wiki title list and picture
source names.

Rolling back further to `5ce1c5fb8ed6d25034c696bfd385d42e7c69bf33`, tags
`mirklurk-map:5ce1c5f` / `mirklurk-map-uploads:5ce1c5f` (also tagged
`rollback-5ce1c5f-20261014-3fb50b1`). Preflight on
2026-10-14 UTC observed exact running images
`sha256:d186665d95e2159acd2b9c3e320fed2b7d355205716e43986ff35170fd58ab3d` (web)
and `sha256:9bc613f251cb2d89003c1dd85086773679a7a469d3138158b466b1f6bef2a7f8`
(uploads); retain and recheck these exact images before mutation.
The 5ce1c5f -> 3fb50b1 release is
[dantebarbieri/mirklurk-map#48](https://github.com/dantebarbieri/mirklurk-map/pull/48)
(Mirklurk 0.9.0.0 is Latest and the Beta switch is hidden). It changes
`src/version.ts`, `src/versionview.ts`, `src/editor/main.ts`, the version
stamp in `src/artdata.json`, comments elsewhere (including `style.css`),
tests and the README. `server/`, the Dockerfile, `.dockerignore`, source
`deploy/nginx.conf`, compose, the sharing code, `assets/` and
`tools/smoke.sh` are unchanged (the service worker keeps 392 files), and of
what the upload server imports only comments change, so the rebuilt uploads
image behaves identically: no validation outcome, API route, quota,
`/api/config` or stored format changes.
`nginx/mirklurk-map.conf` changes only its source-SHA comment. No migration,
config, secret or proxy change is required. Revert the pin and recreate only
uploads, then web, from the retained exact 5ce1c5f images under the shared
lock; never restore the uploads volume. The rollback has no format
incompatibility; it only brings back 0.8.1.5 as Latest and the Latest/Beta
switch.

Rolling back further to `a83056cea70de22a736009beb5c8e8f630820f84`, tags
`mirklurk-map:a83056c` / `mirklurk-map-uploads:a83056c` (also tagged
`rollback-a83056c-20261013-5ce1c5f`). Preflight on
2026-10-13 UTC observed exact running images
`sha256:ecb415d4283d2006e456a22a1b07d5981a5590c0019bb1218099ddc66995ea66` (web)
and `sha256:278b87367a4b1ee8ead9a88e1e482dd14f272a199d9c47e39e5a4c783b22bbc4`
(uploads); retain and recheck these exact images before mutation.
The a83056c -> 5ce1c5f release is
[dantebarbieri/mirklurk-map#47](https://github.com/dantebarbieri/mirklurk-map/pull/47)
(refreshed wiki pictures for 0.8.9.9; Magus Clay's realm picture and boss
page). It adds 24 PNGs under `assets/wiki/` and changes `src/wikiart.json`,
`src/wikidata.json`, `src/wiki.ts`, `src/inspect.ts`, tests and the README.
`server/`, the Dockerfile, `.dockerignore`, source `deploy/nginx.conf`,
compose, the sharing code and `tools/smoke.sh` are unchanged, and no existing
asset changes (the service worker keeps 392 files), so the rebuilt uploads
image behaves identically: no validation outcome, API route, quota,
`/api/config` or stored format changes.
`nginx/mirklurk-map.conf` changes only its source-SHA comment. No migration,
config, secret or proxy change is required. Revert the pin and recreate only
uploads, then web, from the retained exact a83056c images under the shared
lock; never restore the uploads volume. The rollback has no format
incompatibility; it only brings back the earlier wiki pictures and Magus
Clay's realm without his own picture or boss link.

Rolling back further to `407e030694efc0cc117e1df97fec3c0a1f6d293c`, tags
`mirklurk-map:407e030` / `mirklurk-map-uploads:407e030` (also tagged
`rollback-407e030-20261013-a83056c`). Preflight on
2026-10-13 UTC observed exact running images
`sha256:967d7c19befd895ffe6576df51fb2d19952228b390f9c78dce2391fc33855c92` (web)
and `sha256:4876dbdb6104bbf7333899252616fe5f7fd22c14542696bf540342ef042a50be`
(uploads); retain and recheck these exact images before mutation.
The 407e030 -> a83056c release is
[dantebarbieri/mirklurk-map#46](https://github.com/dantebarbieri/mirklurk-map/pull/46)
(the save editor drops unsaved changes a later change leaves with nothing to
do). It changes only `src/editor/main.ts`, `src/editor/session.ts`, tests and
the README. `server/`, the Dockerfile, `.dockerignore`, source
`deploy/nginx.conf`, compose, the sharing code, `assets/` and `tools/smoke.sh`
are unchanged (the service worker keeps 368 files, and the map bundle is
byte-identical), and nothing the upload server imports changes, so the rebuilt
uploads image behaves identically: no validation outcome, API route, quota,
`/api/config` or stored format changes.
`nginx/mirklurk-map.conf` changes only its source-SHA comment. No migration,
config, secret or proxy change is required. Revert the pin and recreate only
uploads, then web, from the retained exact 407e030 images under the shared
lock; never restore the uploads volume. The rollback has no format
incompatibility; it only brings back the editor listing every earlier change
a later one made redundant. Edits already saved to local game files are
unaffected.

Rolling back further to `a4671a4250d872d893bb1b2055dfd4ea27980a54`, tags
`mirklurk-map:a4671a4` / `mirklurk-map-uploads:a4671a4` (also tagged
`rollback-a4671a4-20261013-407e030`). Preflight on
2026-10-13 UTC observed exact running images
`sha256:0130950708e59f1236e131914db7d2f73c9f02c58f9e3051362dee17af841baf` (web)
and `sha256:71c6fd12e152ed57303024dd71d2669e61aed3d112e7f8bea15ecff5b5c3f189`
(uploads); retain and recheck these exact images before mutation.
The a4671a4 -> 407e030 release is
[dantebarbieri/mirklurk-map#45](https://github.com/dantebarbieri/mirklurk-map/pull/45)
(The Terror's own creature icon and Magus Clay's redrawn one). It changes only
`src/mapview.ts`, `src/objects.ts`, tests and the README. `server/`, the
Dockerfile, `.dockerignore`, source `deploy/nginx.conf`, compose, the sharing
code, `assets/` and `tools/smoke.sh` are unchanged (the service worker keeps
368 files), and nothing the upload server imports changes, so the rebuilt
uploads image behaves identically: no validation outcome, API route, quota,
`/api/config` or stored format changes.
`nginx/mirklurk-map.conf` changes only its source-SHA comment. No migration,
config, secret or proxy change is required. Revert the pin and recreate only
uploads, then web, from the retained exact a4671a4 images under the shared
lock; never restore the uploads volume. The rollback has no format
incompatibility; it only brings back the Mirkfangs' bat for The Terror and
Magus Clay's earlier icon.

Rolling back further to `a4220adcd704a43f0c954137ce1a167c71342cc1`, tags
`mirklurk-map:a4220ad` / `mirklurk-map-uploads:a4220ad` (also tagged
`rollback-a4220ad-20261013-a4671a4`). Preflight on
2026-10-13 UTC observed exact running images
`sha256:f14ad2299f50a08263039f45408e738b2a9d3d276647c9c872ca201df72ff6c0` (web)
and `sha256:802e75bd96073caa3982f980d8260a12655441af02b5ecdd303a9e223215d791`
(uploads); retain and recheck these exact images before mutation.
The a4220ad -> a4671a4 release includes
[dantebarbieri/mirklurk-map#43](https://github.com/dantebarbieri/mirklurk-map/pull/43)
(Mirklurk 0.8.9.9's beings, items, merchants, Survivors' camp, Magus realm and
rule changes, with regenerated data and art) and
[dantebarbieri/mirklurk-map#44](https://github.com/dantebarbieri/mirklurk-map/pull/44)
(each save's version is followed, the Latest/Beta switch, and the editor's
refusal to write what the chosen version lacks). `server/`, the Dockerfile,
`.dockerignore`, source `deploy/nginx.conf`, compose, the sharing code and
`tools/smoke.sh` are unchanged; `assets/game/` swaps content-hashed art (one
more PNG, so the service worker keeps 368 files) and `tools/` changes only
generators that are not copied into the image. Of what the upload server
imports, `src/save.ts` reads 0.8.9.9's added keys (`camp`, `campQ`, `xscale`)
additively and `src/itemdata.ts`, `src/armor.ts` and `src/rules.ts` gain
0.8.9.9 data, so the uploads image changes but no validation outcome, API
route, quota, `/api/config` or stored format does.
`nginx/mirklurk-map.conf` changes only its source-SHA comment. No migration,
config, secret or proxy change is required. Revert the pin and recreate only
uploads, then web, from the retained exact a4220ad images under the shared
lock; never restore the uploads volume. The rollback has no format
incompatibility; it removes 0.8.9.9 support and the Latest/Beta switch, so
0.8.9.9 saves are again read with 0.8.1.5 rules. Edits already saved to local
game files are unaffected.

Rolling back further to `f7257fc0c5c409aac06dba8a8f5976d1d1cf81bc`, tags
`mirklurk-map:f7257fc` / `mirklurk-map-uploads:f7257fc` (also tagged
`rollback-f7257fc-20261013-a4220ad`). Preflight on
2026-10-13 UTC observed exact running images
`sha256:419e17708118b9f8662638d9611bac559e9ff1487e841d047eb0b5f3d158866b` (web)
and `sha256:c9ce0d92ac676d98122974e03244513a663765366ff4acd0f5098874f63c01b6`
(uploads); retain and recheck these exact images before mutation.
The f7257fc -> a4220ad release includes
[dantebarbieri/mirklurk-map#41](https://github.com/dantebarbieri/mirklurk-map/pull/41)
(editable character preview and exact ETag handling),
[dantebarbieri/mirklurk-map#40](https://github.com/dantebarbieri/mirklurk-map/pull/40)
(shared helpers, development path validation and the map timer) and
[dantebarbieri/mirklurk-map#38](https://github.com/dantebarbieri/mirklurk-map/pull/38)
(reliable assertions, shared equipment rules and explicit malformed-object
warnings). The Dockerfile and `.dockerignore` add `tools/shared.ts` to the
build; runtime hardening, mounts, networks, resources, source nginx contract,
assets, API routes, quotas, `/api/config` and stored formats are unchanged.
`nginx/mirklurk-map.conf` changes only its source-SHA comment. No migration,
config, secret or proxy change is required. Revert the pin and recreate only
uploads, then web, from the retained exact f7257fc images under the shared
lock; never restore the uploads volume. Gzip packages already work at f7257fc,
so this rollback has no format incompatibility. It removes the new preview
and malformed-area behavior and the exact-ETag lost-update guard: f7257fc
honors only `If-Match: *` when refusing to re-add deleted worlds.

Rolling back further to `d2ad2d4d57530b68ec1e754c81a4d172aca9d9fe`, tags
`mirklurk-map:d2ad2d4` / `mirklurk-map-uploads:d2ad2d4`. Preflight on
2026-10-12 observed exact running images
`sha256:55530d749d1432b9f283577a331bc5f52e6c72f55b26434026e525714eaa2a3e` (web)
and `sha256:eb36ba0e5f1ea7dd981e6fe747d025b77d0e51746f2558e218cefd9c1514024a`
(uploads); record again before mutation because tagged base-image rebuilds can
change it. The d2ad2d4 → f7257fc release (mirklurk-map#29–#34, #36, #39)
changes the frontend (above) and the upload server's behavior: of
`server/`, the Dockerfile, `.dockerignore`, source `deploy/nginx.conf`,
compose, `assets/` and `tools/smoke.sh`, only `server/uploads.ts` changed (it
awaits the now-async `unpackSave`), and `deno.json` gained only tasks, lint
and coverage settings. Of what the upload server imports, `src/sharing-format.ts`
now reads gzip packages up to 256 MiB inflated and writes the Cheated-mark
repack gzip-compressed (above); `src/inventory.ts` also validates
`burnTimeLeft`; `src/save.ts`, `src/health.ts` and `src/files.ts` changed
additively. API routes, quotas and `/api/config` are unchanged
(`nginx/mirklurk-map.conf` changed only its source-SHA comment; the service
worker still keeps 367 files). No config, secret, proxy or nginx change and no
migration. Rolling back to d2ad2d4 is a pin revert plus recreating uploads
then web, with a **format caveat**: packages uploaded after this deploy (and
any the backend repacked with the Cheated mark) are stored gzip-compressed.
The d2ad2d4 client cannot open those worlds, and the d2ad2d4 backend rejects
gzip uploads from browsers that still run the cached f7257fc app, until rolling
forward again. Stored data is never lost, and worlds stored uncompressed (by
older clients) keep working. The locate crosshair, item condition display and
editing, the journal, hit-point status and timed-condition editing, interior
moves and the shared opened save (with the editor's My worlds saving)
disappear.

Rolling back further to `a70f5135cf9afe3ca9490a17e0cc365f6141e448`
(`mirklurk-map:a70f513` / `mirklurk-map-uploads:a70f513`, observed
`sha256:27e83d743dcbb4148b6bda04424f7e4ade30aff1f571a925d6f92c0df4968993` /
`sha256:120045f3859362305baafa08b745c30f9491e0fffb75859a6835c7d6466809c3` on
2026-10-12) also removes the d2ad2d4 release, which was frontend: it changed
`edit.html`, `style.css`, `src/editor/`, `src/dialog.ts`, `src/inspect.ts`,
`src/itemdata.ts`, `src/mapview.ts`, `src/objects.ts`, `src/save.ts`,
`src/view.ts`, `tools/itemdata.ts`, tests and the README (water and raft
moves, every carryable item, creatures only where they live, the Rafts layer,
above). `server/`, the Dockerfile, `.dockerignore`, source `deploy/nginx.conf`,
compose, the sharing code, `assets/` and `tools/smoke.sh` were unchanged
(`nginx/mirklurk-map.conf` changed only its source-SHA comment; the service
worker kept 367 files). Of what the upload server imports only
`src/save.ts` changed, additively (`parsePlayer` also reads `ensureRaft` into
`onRaft`), so the uploads image changed but no API route, quota,
`/api/config`, validation outcome or stored format did. It is a pin revert
plus recreating uploads then web; no migration, data or proxy change is
involved and no data is lost (the f7257fc gzip caveat above applies to this
and every earlier release). The editor again refuses to
move you into water, rafts are neither brought, made, left nor docked, the
non-lootable items and creature habitat checks disappear, and the map loses
its Rafts layer. Edits already saved to local game files are unaffected.

Rolling back further to `006f096ca20d755d8364e284f7292818548f1042`
(`mirklurk-map:006f096` / `mirklurk-map-uploads:006f096`, observed
`sha256:8a7efa4afe823a45efc745c1ba3a2d1e9bea2c9effa7089e17bac86cd6d46f93` /
`sha256:5edbf80ddaece62fbfcef5919c378d6b94a4e23dc4035c287af4e4ec1e5851ff` on
2026-10-12) also removes the a70f513 release, which was frontend only: it
changed `edit.html`, `src/editor/`, tests and the README (the editor's Reload
save, above). `server/`, the Dockerfile, `.dockerignore`, source
`deploy/nginx.conf`, compose, the sharing code, `assets/` and `tools/smoke.sh`
were unchanged, and nothing the upload server imports changed
(`nginx/mirklurk-map.conf` changed only its source-SHA comment; the service
worker kept 367 files). It is a pin revert plus recreating uploads then web;
the API and stored formats are the same, so no migration, data or proxy change
is involved. The editor's Reload save also disappears (and stats/time edits
again write every value of their group).

Rolling back further to `911dc35077b8ff3e0e2e7cc30fa4d622395d475f`
(`mirklurk-map:911dc35` / `mirklurk-map-uploads:911dc35`, observed
`sha256:6bbad9fa2f3f0491cfeb9c0947af26881f7b35755a3c56b5702f9cf22367ca0b` /
`sha256:9d7a52ee25e7a20a5af2ab05545eac969dca993147c7ab3c71526bb291638236` on
2026-10-12) also removes the 006f096 release, which changed `src/inventory.ts`
(the shared inventory reader, above), `src/editor/`, `editor.css`, tests and
the README. `server/`, the Dockerfile, `.dockerignore`, source
`deploy/nginx.conf`, compose, the sharing code, `assets/` and `tools/smoke.sh`
were unchanged (`nginx/mirklurk-map.conf` changed only its source-SHA comment;
the service worker kept 367 files), but the uploads image did change behavior:
`unpackSave` validates `Player.save` with that reader. It is a pin revert plus
recreating uploads then web; the API and stored formats are the same, so no
migration, data or proxy change is involved, and no data is lost. The 911dc35
images (and clients loaded from them) again reject `Player.save` files with a
stale grid inside a nested container: uploading one returns 400, and a world
stored with one since 006f096 does not open in a rolled-back client until it
is uploaded again or after rolling forward. The editor's Move to…, container
sizes and sideways adding disappear.

Rolling back further to `0a38974793b401368804626cd8b801575ad2c0cb`
(`mirklurk-map:0a38974` / `mirklurk-map-uploads:0a38974`, observed
`sha256:b1ee5a914038cd3da742a53c937be953ada989f647b001d5ed5419bad952b484` /
`sha256:f1a8107546faf69897993763ae4a616a6aa656d103db723fe9bb10dddca6cc1a` on
2026-10-12) also removes the 911dc35 release, which was frontend only: it
changed `src/editor/`, `editor.css`, tests and the README (the save editor's
equipping, above); `server/`, the Dockerfile, `.dockerignore`, source
`deploy/nginx.conf`, the sharing code, `assets/` and `tools/smoke.sh` were
unchanged (`nginx/mirklurk-map.conf` changed only its source-SHA comment; the
service worker kept 367 files). It is a pin revert plus recreating uploads then
web; the API and stored formats are the same, so no migration, data or proxy
change is involved. The editor's Wear it / Wear / Take off also disappear.

Rolling back further to `800f34a8f054ec0d0e092104ced20aaa0fd48946`
(`mirklurk-map:800f34a` / `mirklurk-map-uploads:800f34a`, observed
`sha256:0ed5a76acc1ab12e683b0acd19a2e26f745714e610cc322333594478487e5247` /
`sha256:91b8bda1c2b068421907924a43827bef9757524db4b1cbc47f45b23cd9c28db3` on
2026-10-12) also removes the 0a38974 release, which changed only application
code (the Dockerfile, `.dockerignore`, source `deploy/nginx.conf`, `assets/`
and `tools/smoke.sh` were unchanged; `nginx/mirklurk-map.conf` changed only its
source-SHA comment; the service worker kept 367 files). That release moved
MirkMap's notes from `MirkMap.ini` to `MirkMap.json` (above) and added the
editor's Full map, per-change Undo, item removal and in-page dialogs. It is a
pin revert plus recreating uploads then web; no migration, data or proxy
change is involved. The 800f34a backend accepts the
same record fields and keeps `cheated.json`, but every release before 0a38974
rejects packages containing `MirkMap.json` ("Invalid save file entry"): a world
stored since 0a38974 with that file (marked by the editor, repacked with
the mark, or a downloaded share added again) does not open in the rolled-back
map until it is uploaded again from the rolled-back page (whose packer skips
`MirkMap.json`; a listed world is re-marked with `MirkMap.ini`) or after rolling
forward. Nothing is deleted. The rolled-back editor again cannot save on
Windows Chrome/Edge.

Rolling back further to `d30a80686165d45fbe129f574ba8f04063180e7f`
(`mirklurk-map:d30a806` / `mirklurk-map-uploads:d30a806`, observed
`sha256:4aba2142a23af6c3874af7ecd3629d2b9df8ab50da26d8cf46bdf2a78cda4cfa` /
`sha256:5886b38218d8baa2f4e2079e489dc60102d670537bbe2d9df29f69cdfd62d659` on
2026-10-11) also removes the 800f34a release: the save editor (the
Dockerfile/`.dockerignore` copy `edit.html` and `editor.css`; the
service worker kept 364 files before it; `assets/` is unchanged), the map's
C/S badges, gatherables, creature icons, time and weather and world ZIP
downloads, the additive `cheated.json` / record-flag handling in `server/`
(above) and two nginx contract changes (`edit`/`editor` hashed assets
immutable; CSP `base-uri 'self'`). It is a pin revert that
includes `nginx/mirklurk-map.conf`, plus recreating uploads then web; no
migration, data or proxy change is involved. The d30a806 backend ignores the
extra record fields and `cheated.json` (which stays in the volume); a world it
rewrites loses the record flags and a package without the mark is not
re-marked, but after rolling forward again `cheated.json` restores the mark on
that world's next upload. `/edit/` is gone while rolled back.

Rolling back to `b16fbb1` (`mirklurk-map:b16fbb1` /
`mirklurk-map-uploads:b16fbb1`, observed
`sha256:58eea02db725d27e000964535b32bd81662f22bb55278625aff97a5879d5d1fe` /
`sha256:18f8d788bbfe1dbdd23ef032f98f40f754e721f3d916767f4ed0517ce20b2561` on
2026-10-10) also removes the MirkMap rebrand, the PWA files (manifest,
service worker, icons), the in-memory sync-code endpoints and that release's
nginx contract changes (CSP `manifest-src`/`worker-src 'self'`; the manifest
content type). Existing API routes, quotas, `/api/config`, the sharing format
and `assets/` are unchanged across both releases. It is likewise a pin revert
including `nginx/mirklurk-map.conf`, plus recreating uploads then web; open sync
codes are dropped (as on any restart). Browsers that installed the app keep its
service worker, but pages load network-first, so online visits get the
rolled-back page and its assets. The same holds back to `af0e249`
(`mirklurk-map:6e8929b` / `:af0e249` and their `mirklurk-map-uploads` tags are
retained), whose releases changed only the frontend.

Rolling back further to `8676b17` crosses the storage-format change
(seven-day shares → synced libraries) and the wiki-art immutable-cache rule.
Per upstream, the 8676b17 backend ignores the `worlds/`, `libraries/` and
`adds.json` files and starts empty, so that is a pin revert (including the
nginx cache rule) plus recreating uploads then web; rolling forward again
serves the retained worlds. Deleted seven-day payloads cannot be restored.

To remove sharing entirely (rollback to a pre-sharing release), restore
**only** the prior web image/pin and remove its
new nginx mount, uploads dependency and backend network membership; leave
unrelated commits intact. Recreate just web under the existing lock. Keep the
NPM API log suppression even when API returns 404. Keep the private upload
backend running for expiry cleanup (still no host ports), or explicitly purge
payloads before stopping it: stopping alone would retain stored worlds beyond
their retention. Never restore old upload-volume snapshots. Remove only this
backend/volume after its retention obligation is satisfied and removal is
authorized. No wiki/database migrations or restores are involved.
