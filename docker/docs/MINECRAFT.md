# Minecraft server isolation

All three Minecraft servers are intentional and use separate named volumes:

| Server | Compose service | World volume | Host port |
|---|---|---|---|
| Earth Platform (NeoForge) | `minecraft-server` | `compose_minecraft-earth-server` | 36677 |
| Matcha Flavored (Fabric) | `matcha-minecraft-server` | `compose_matcha-minecraft-server` | 36678 |
| Cities (Paper) | `minecraft-cities-server` | `compose_minecraft-cities-server` | 36676 |

Earth installs only from its release `.mrpack` (see below). Matcha owns the
Matcha datapack, Easy Shulker Boxes and Bundle Upgrade configuration. Cities
gets its worlds from `docker/minecraft-cities/` (see below). Use the main Compose entry point; do
not share or rename these world volumes.

## Ports and addresses

Minecraft owns host ports **36676–36687** (TCP and UDP): twelve ports, one per
slot on the portal's End portal. IANA lists 36603–36699 as unassigned, and nothing
else on calcifer listens there. The whole range is open in
`nixos/modules/networking.nix`, forwarded on the router for IPv4, and allowed to
calcifer's GUA in the router's IPv6 firewall. A new server needs no firewall or
router change; take the next free port (36679 is next).

Players join by name, without a port: each name has a Cloudflare SRV record,
`_minecraft._tcp.<name>.danteb.com` → `0 0 <port> <name>.danteb.com`. The wildcard
CNAME already covers the name itself. A renamed server's old name loses its SRV
record, so saved server entries must be updated (`mc.danteb.com` was renamed to
`earth.danteb.com` this way; only its web page redirects).

To add a server:

1. Add the service to `compose.gaming.yml` with `"<port>:25565/tcp"` and
   `"<port>:25565/udp"`, its own named volume, and the `minecraft` network so the
   portal can ping it.
2. Add a Cloudflare SRV record for its name.
3. Add it to `dockerfiles/minecraft-portal/servers.json` (`hosts`, `address`,
   `internal`), add the name to `domains` in `scripts/setup-minecraft-portal-proxy.sh`
   and run the script.
4. Add it to `homepage/services.yaml`, and to the table above.

To rename one, change its `hosts`/`address` and the script's `domains`, add the old
name to the script's `redirects`, and rename its SRV record.

## Matcha Flavoured

Matcha **automatically updates as a matched release set** through the existing
04:00 server updater. `homeserver-matcha:local` builds from
`dockerfiles/matcha/`; this service's `build.no_cache` makes each nightly build
check Modrinth even if no repository files changed. No separate scheduler or
Docker-socket access is added to the container.

The build selects the newest released Minecraft version with a complete stable
set of Matcha, Easy Shulker Boxes, Bundle Upgrade, their required Fabric mods
and a stable Fabric loader. The mandatory resource pack comes from the
datapack's **exact required dependency**, with matching release number/game
version and verified download hashes. Every mod and the datapack are pinned to
the resolved version IDs inside that image; nothing independently floats at
startup. The upstream `itzg/minecraft-server:latest` base supplies Java, and the
resolver checks it is new enough for the selected Minecraft version.

Minecraft upgrades are intentional and user-approved, but wait for stable
compatible mods. Preview builds are excluded. API failures, malformed release
pairs or checksum failures fail the build; the existing nightly updater keeps
the previous container and reports the failure through its usual alerting.
A newer release requiring an unavailable mod/runtime is explicitly logged as
held back. Read the actual set in `/opt/matcha/release.json` in the container.

The initially reviewed set is [Matcha 1.12.10](https://modrinth.com/datapack/matcha-flavoured/version/hOTmOyW0)
(December 2, 2026), Minecraft **26.3**, Java **25**, Fabric loader **0.20.1**,
and Easy Shulker Boxes / Bundle Upgrade **26.3.4**. Its resource pack is
`MFRP_1_12_10_26_3.zip` (`Yj0KPMtq`, SHA-1
`4e4ba26d0eea1a3b37896900e953c1fbc29f3916`); its datapack is
`MFDP_1_12_10_26_3.zip` (`hOTmOyW0`). Previously the datapack/Minecraft
floated while clients were still sent the 1.12 resource pack for Minecraft 26.2.
No additional ecology mods are included.

### Optional server mods

`OPTIONAL_SERVER_MODS` in `update.py` adds mods that players don't need. A
vanilla Matcha pack still joins. Players who add Distant Horizons or Jade get more:

- **Distant Horizons:** the server builds and sends far terrain (LODs), including
  for areas nobody has visited. It doesn't save those chunks to the world. LODs
  are stored in `world/dimensions/minecraft/*/data/DistantHorizons.sqlite`, so
  they are in update backups too. Defaults allow 500 KB/s of LOD traffic per
  player. At every start `update.py` caps its LOD workers at 4 threads
  (`DH_THREADS`; the default is half the host's cores). Other settings live in
  `/data/config/DistantHorizons.toml`.
- **Jade:** shows chest, furnace and beehive contents.

Lithium (faster game logic, built to match vanilla) and FerriteCore (less
memory) make the server itself faster; clients gain nothing from them on the
server. AppleSkin is left out because Matcha removes hunger.

They are best effort: each gets its newest stable Fabric build for the resolved
Minecraft version, sharing the required mods. One without a build, or with
conflicting dependencies, is left out (logged, and listed under
`optional_skipped` in the release) and never holds an update back. A mod coming
or going changes the release, so it triggers a backup.

The release lists them under `client_optional`. The portal keeps them out of the
required pack, lists them as "Also on the server" and tags them "server" among
the add-ons. A player who picks one gets the server's exact version, since DH
needs matching versions on both sides. Xaero's maps are not added: on the server
they only separate waypoints per world and enforce map settings, which one world
doesn't need.

### Automatic backups and world preservation

When the resolved release set changes, the new container backs up the stopped
server's `/data` **before** the upstream installer or game can alter it.
Uncompressed archives and SHA-256 files live in
`/data/maintenance-backups/automatic/`; prior maintenance archives are excluded
to avoid recursive backups. World/player data, mods, libraries, settings and
the previous release marker are included. Backups are retained, not silently
deleted. Insufficient disk space (backup headroom plus a 10 GiB reserve), an
invalid world path or a failed backup prevents startup with an explicit error.
An unchanged release needs no new backup. The marker is
`/data/.matcha-release.json`; it records the prepared set, not a health verdict.

**Automatic updates never reset the world.** Automatic Minecraft/Matcha
downgrades are refused. A failed runtime migration needs an attended restore
of matching data and runtime; it is not automatically rolled back against a
potentially upgraded world. Players may need a newer Minecraft client after
an automatic Minecraft upgrade; the server supplies the matching resource pack.

### Updating safely

These are deployment requirements, not a record that the release is live.
The user also requested a **fresh Matcha world** for this update: after the
verified stopped-volume backup, archive the old `world` directory beneath
`maintenance-backups/` in the same volume before startup. Preserve its complete
contents (all dimensions, inventories, advancements and player locations), not
just region files. Leave server configuration, operator/whitelist files and
other servers' volumes intact. The new `world` is generated with a random seed.

1. Obtain the sensitive deployment coordinator's explicit timing release first;
   an idle session or a free host lock is not permission. The Mirklurk
   coordinator released this update's timing hold on December 8, 2026 for
   isolated Matcha-only activity under the shared lock, despite ongoing wiki
   acceptance. This does not authorize changes to shared services.
2. Commit/push the reviewed changes before advancing clean canonical
   `/srv/homeserver` on `main`. Coordinate the auto-update timer and hold the
   existing `/run/lock/homeserver-compose.lock` exclusively throughout source
   advancement, backup and activation. Open the existing lock read-only
   (`exec 9</run/lock/homeserver-compose.lock; flock -x -w 30 9`); never replace
   or chmod it. Do not use a whole-stack update.
3. Before stopping anything, validate the main Compose entry point and build only
   `matcha-minecraft-server` (`docker compose build --pull matcha-minecraft-server`).
   Record its current image ID, Minecraft/Fabric
   versions, datapacks, mod manifest and resource-pack properties privately.
   Keep the old image under a rollback tag and save the old service configuration.
   Check free disk space against the complete named volume before backing up.
4. Announce downtime and stop **only** `matcha-minecraft-server` through the main
   Compose entry point. Back up the entire `compose_matcha-minecraft-server`
   volume while stopped, including the world, `level.dat`, player data, mods,
   configuration and download manifests; verify the archive before activation.
   Do not reset the world, remove datapacks blindly, or touch Earth/Cities volumes.
   The explicit fresh-world request above is the exception: move the stopped
   old `world` into its timestamped archive only after verifying the backup,
   then let the new release create `world`; never delete/recreate the volume.
5. Recreate only that service with
   `docker compose up -d --no-deps --force-recreate matcha-minecraft-server`.
   Check health and startup logs for datapack/mod errors, then use RCON to check
   `list` and `datapack list enabled`. Confirm the actual Minecraft/Fabric
   versions, installed Matcha ZIP hash and generated resource-pack URL/hash.
   A client joining on Minecraft 26.3 should be offered the matching mandatory
   pack; an in-game join/render check still needs a player.

If activation fails, stop Matcha again. Restore the **entire stopped-volume
snapshot**, old service configuration and retained image together before
starting it; downgrading Minecraft against a world saved by a newer version is
not a rollback. Keep the failed upgraded state separately for investigation.
Release the shared lock and restore only the timer state this deployment changed.

## Former Hardcore world: stale Matcha files

On October 7, 2026, Hardcore still had a July 27 Modrinth manifest, five Fabric
mods and `world/datapacks/Matcha_Flavoured.zip` in its own volume. These were
persisted leftovers, not a shared mount or the current Compose configuration.
The incompatible datapack prevented world loading. Its persisted
`server.properties` also still required the old Matcha client resource pack;
the explicit empty resource-pack settings clear that leftover on startup.

With Hardcore stopped, its complete world, original `level.dat`, Modrinth
manifest, mods and server properties were backed up under
`/srv/homeserver/production-configs/hardcore-vanilla-2026-10-07/`.
The old pack/mod files were moved, not deleted, into
`/data/maintenance-backups/vanilla-2026-10-07/` inside the Hardcore volume.

The saved world's `Data.DataPacks.Enabled` list was changed from
`["vanilla", "file/Matcha_Flavoured.zip"]` to `["vanilla"]` with a typed NBT editor.
All other NBT values and the file's ownership/mode were checked unchanged before
startup. Region/player files were not edited or regenerated. Matcha and RLCraft
(since replaced by Cities) were not restarted.

When removing any future unwanted datapack, back up and stop the affected server
first. Removing just its ZIP can leave a stale enabled-pack reference in
`level.dat`. Do not reset the world or clear another server's datapacks as a
shortcut. A rollback must restore the matching world snapshot and quarantined
pack/mod state while Hardcore is stopped.

## Earth Platform

`minecraft-server` (`earth.danteb.com`, port 36677; formerly `mc.danteb.com`) runs
[Earth Platform](https://github.com/pirut/earth-platform): the real world at 1:1,
generated on demand from public elevation, land-cover and map data. It replaced
vanilla Hardcore on December 3, 2026, on a fresh volume. Settings:

- Creative mode, whitelist (`DanteVB`; add others in game or with
  `docker exec minecraft-server rcon-cli whitelist add <name>`), at most 4 players.
- New worlds start in Austin, Texas on the BuildTheEarth (`bte-dymaxion-v1`)
  projection; `/earth goto` is open to everyone on the whitelist. See
  `docker/minecraft-earth/`.
- Minecraft 1.21.1 and NeoForge, both set by the Earth Platform release the image
  bakes in (see [Updating](#updating)). Its client-only mods (Sodium, Iris, Photon
  shaders) are skipped on the server.

### Client

Download the pack from `earth.danteb.com`: it is the release the server runs, plus
the server entry and any add-ons picked there. Import it into Prism Launcher, set
the instance's memory to 6 GB, then join `earth.danteb.com`. Shaders are optional
for joining; the Earth Platform version must match the server, so download the pack
again after an update. The vanilla, Matcha and Cities clients cannot join.

### Resources

Sized for usually one player, occasionally two, never more than four:

- 6 GiB Java heap inside a 10 GiB memory (and memory+swap) limit and 8 CPUs.
  View distance 8 and simulation distance 4 keep on-demand generation cheap.
- Storage grows only where players go: roughly 2-4 MB of saved world per square
  kilometre explored, a download cache capped at 8 GiB (upstream default) and a
  regenerable far-terrain store of a few GiB. A few thousand km² of travel is
  tens of GiB at most, on the root filesystem (about 1.3 TiB free).
- First visits to a place download Earth data, so the server needs internet
  access. Do not pre-generate the world.

These are estimates, not Calcifer measurements; check `docker stats
minecraft-server` after real sessions before changing them.

### Updating

Earth updates itself through the 04:00 server updater. `homeserver-earth:local`
builds from `dockerfiles/earth/` with `build.no_cache`, so each nightly build asks
GitHub for the newest [Earth Platform release](https://github.com/pirut/earth-platform/releases)
(`combined-<N>`, NeoForge) that is at least two days old, since fixes often follow
within a day. `combined-89` and earlier are never used: they lack the fix for
terrain left unloaded after a quick return teleport (upstream `36df20e9`).
The `.mrpack` is checked against GitHub's SHA-256 digest and baked into the image;
a download failure or mismatch fails the build, and the updater keeps the running
container. At start, itzg installs the pack's loader and mods (a new release name
reinstalls them), and the pack is published to the `minecraft-portal-feed` volume
for `earth.danteb.com`. `/data/.earth-release.json` records the installed release;
an older one is refused. Read it with
`docker compose exec minecraft-server cat /data/.earth-release.json`.

Players must download the new pack after an update. To copy the world first,
for example before a release that changes the Minecraft version:

```bash
z /srv/homeserver/docker
docker compose stop minecraft-server
docker run --rm --network none -v compose_minecraft-earth-server:/world:ro \
  -v /data/minecraft-backups:/backup alpine tar -C /world \
  --exclude=./earthplatform/cache -czf /backup/minecraft-earth-$(date +%F).tar.gz .
docker compose up -d minecraft-server
```

Like Matcha and Cities, the world is not backed up automatically. Terrain
regenerates from Earth data; only player edits would be lost.

### Old Hardcore world

The Hardcore world stays on disk, unmounted, in the `compose_minecraft-server`
volume (2.5 GB), with a cold copy in `/data/minecraft-backups/`. To restore
Hardcore, revert the Compose change that replaced it. Once nobody needs it:
`docker volume rm compose_minecraft-server`.

## Cities

`minecraft-cities-server` (`cities.danteb.com`, port 36676) serves real cities at
1:1, with buildings and interiors, to an **unmodded** Java client: Paper with
Multiverse-Core, plus ViaVersion so newer clients can join after a Minecraft
update. It replaced RLCraft on December 3, 2026. Creative, peaceful, whitelisted
(`DanteVB`; add others with
`docker compose exec minecraft-cities-server rcon-cli whitelist add <name>`).

Each city is its own world, listed in `docker/minecraft-cities/cities.json`:
Austin, Houston (Downtown through the Museum District and Medical Center to the
Galleria), Seattle (Microsoft campus, Bellevue, Lake Washington, downtown),
College Station, The Woodlands, Cape Town and Monterey (Aptos and Day Valley
through Monterey and Carmel down the Big Sur coast to McWay Falls). New players start in Austin
(`first_spawn`). Anyone on the whitelist can travel:

- `/cities` lists the worlds; `/austin`, `/houston`, `/seattle`, `/capetown`,
  `/collegestation`, `/woodlands`, `/monterey` go to one (`/mvtp <world> --unsafe`).
- `/mvspawn` returns to the current city's spawn.
- Place shortcuts land on top of a named spot: `/capitol` (south lawn, facing the
  Capitol), `/hmns` (Houston Museum of Natural Science), `/medicalcenter`,
  `/zachry`, `/b42` (Microsoft Building 42), `/tablemountain`, `/robbenisland`,
  `/capepoint`, `/stellenbosch`, `/wharf` (Monterey's Old Fisherman's Wharf),
  `/aquarium` (Monterey Bay Aquarium), `/loverspoint`, `/pebblebeach`, `/lonecypress`,
  `/carmel`, `/pointlobos`, `/bixby` (Bixby Creek Bridge), `/pointsur` (the
  lighthouse), `/bigsur` (Pfeiffer Big Sur State Park), `/mcway` (McWay Falls, Julia
  Pfeiffer Burns State Park), `/aptos`. They are `places` in `cities.json`, as
  latitude and longitude, with a `label`. A place shortcut takes **everyone
  online** to the same spot (`/mvtp @a e:... --unsafe`), so a tour stays
  together; a city command moves only you.
- `/places [page]` lists every city and place shortcut, including private ones,
  through a Bukkit help topic in the generated `/data/help.yml`.

Private places, such as homes, stay out of this public repository: they go in
`/srv/docker/data/minecraft-cities/worlds/places.json`, keyed by world, in the
same form (`{"austin": {"dantehome": {"at": [lat, lon], "label": "Dante's home"}}}`).
Avoid `&` in labels: Bukkit reads it as a colour code. After editing it,
`minecraft-cities/install-worlds.sh /srv/docker/data/minecraft-cities/worlds`
(no world names) rewrites the shortcuts and restarts the server. The height
comes from the generated world, so a place outside every area is left out.

The main world, `cities`, is an empty void lobby. Paper keeps two things
globally in it: the `arnis_tall` datapack that makes the worlds tall enough for
real elevation, and every world's map items (street signs, info boards).

### Generating and installing worlds

Worlds are generated with [Arnis](https://github.com/louis-e/arnis), then
installed into the server. After a Minecraft upgrade this happens on its own
(see [Updates](#updates)); by hand, `cities.py` runs Arnis once per area and moves each world's map ids
into its own block of a million, so worlds don't overwrite each other's maps.
Rerunning skips areas a world already has; adding an area to `cities.json` and
rerunning extends the world.

```bash
# On a fast machine (about 5 s and 15 MB per km²):
docker/minecraft-cities/cities.py generate --arnis ~/arnis --saves ~/city-worlds austin
rsync -a ~/city-worlds/austin calcifer:/srv/docker/data/minecraft-cities/worlds/
# On calcifer:
z /srv/homeserver/docker
minecraft-cities/install-worlds.sh /srv/docker/data/minecraft-cities/worlds austin
```

`install-worlds.sh` verifies the map ids, replaces the named worlds (anything
built in them is lost), copies their maps and datapack into the lobby, writes
`commands.yml` with the travel shortcuts and `help.yml` with `/places`, and imports each world over RCON with
its settings and a border around its areas. The server restarts once.

### Client

Vanilla Minecraft at the server's version (shown on `cities.danteb.com`), with no
mods. In Prism Launcher,
give the instance 6-8 GB of memory: the worlds are about 4,000 blocks tall.
Sodium and Distant Horizons are optional client-side extras.

The server runs DH Support, the Distant Horizons server plugin, so a client with
Distant Horizons gets far terrain from the server instead of only the chunks it
has loaded. Its settings are `docker/minecraft-cities/dhsupport/config.yml`,
copied in at every start (`APPLY_EXTRA_FILES` takes a directory, not a file): it
never generates chunks and rebuilds LODs from the blocks, since
Arnis's height maps don't fit the tall worlds. LODs are built on demand and
stored in `plugins/DHSupport/data.sqlite`; `rcon-cli dhs status` shows progress.
To build LODs ahead of time, for example after installing a world, run
`minecraft-cities/pregen-lods.sh --spots` from `docker/` (usage in the script): it
covers about 1 km, then 2 km, around every world spawn and place shortcut, roughly
4 and then 13 minutes a spot. `pregen-lods.sh [worlds...]` does whole worlds, which
takes about 10 hours for Austin and longer for the larger worlds. It runs one `dhs pregen` job at a time: each job holds one of the plugin's worker
threads while it waits, so concurrent jobs can take them all and deadlock LOD
building, for players too, until the server restarts.
Distant Horizons 3.4 speaks protocol 17, which only the plugin's 0.16
development build supports (older builds make clients report "This server's DH
plugin is outdated" and send no LODs). A DH client update can need a newer plugin
build again, so every image build takes the
[latest development build](https://gitlab.com/distant-horizons-team/distant-horizons-server-plugin/-/jobs/artifacts/develop/download?job=build)
and copies it into the server's `plugins/` at start, replacing the previous jar.

### Updates

Cities updates itself through the 04:00 server updater. `homeserver-cities:local`
builds from `dockerfiles/cities/` with `build.no_cache`; each build picks the newest
Minecraft release that has a **stable** Paper build, runs on the image's Java and
has a Multiverse-Core release on Modrinth. ViaVersion is pinned to its newest
release for that version (or beta). Anything missing holds the upgrade back, which
is logged; a failed lookup or download fails the build, and the updater keeps the
running container. Paper, its build and the plugin versions are pinned inside the
image; `/data/.cities-release.json` records them and refuses an older Minecraft.
Read the set with `docker compose exec minecraft-cities-server cat /opt/cities/release.json`.
The release is published to the `minecraft-portal-feed` volume for
`cities.danteb.com`.

Each new Minecraft version also gets freshly generated worlds, from the newest
Arnis. The
`minecraft-cities-regenerate` timer (daily 05:00, `nixos/modules/minecraft-cities.nix`)
runs `minecraft-cities/auto-regenerate.sh`, which compares the server's Minecraft
version with `worlds/generated.json`. On a change it:

1. Builds `cities-arnis:local` (`dockerfiles/cities-arnis/`) with the newest Arnis
   release, checked against GitHub's SHA-256 digest.
2. Generates every world into `worlds-next/` (about 13 hours with 16 CPUs; it
   resumes where it stopped after a reboot), then verifies the map ids. It needs
   free space for a second copy of the worlds plus 20 GB.
3. Installs them with `install-worlds.sh` once nobody is online, under the shared
   compose lock and never while a safe reboot is pending; otherwise the next
   morning's run tries again. **Anything built in the worlds is lost.**
4. Starts `minecraft-cities-pregen` to build Distant Horizons LODs around the
   spawns and places.

Until then players join the old worlds on the new version, which Minecraft
upgrades as they load. To run it now:
`sudo systemctl start --no-block minecraft-cities-regenerate`, then
`journalctl -fu minecraft-cities-regenerate`. Delete `worlds/generated.json` to
adopt the current worlds as up to date.

### Resources and backups

6 GiB heap inside a 10 GiB limit and 8 CPUs, view distance 10. The worlds are
pre-generated, so nothing is downloaded at runtime; about 15 GB for all five
cities. They are not backed up: regenerate them from `cities.json`. The copies
under `/srv/docker/data/minecraft-cities/worlds` are a ready reinstall source.

## Server portal (`minecraft-portal`)

`minecraft-portal` (`dockerfiles/minecraft-portal/`, stdlib Python) serves a public
page per server. It shows the icon, MOTD, address, players, version and mods, and
builds a Prism Launcher `.mrpack`. The pack contains the server's client mods, its
icon and a `servers.dat` entry, plus any optional add-ons and shaders the visitor
picks. Servers, add-ons and shaders are listed in `servers.json`. The page picks the
server by `Host`:

| NPM proxy host | Page |
|---|---|
| `minecraft.danteb.com` | Index (the End portal) |
| `earth.danteb.com` | Earth |
| `matcha.danteb.com` | Matcha |
| `cities.danteb.com` | Cities |

Every host forwards to `http://minecraft-portal:8080`, with SSL and Block Common
Exploits on and no Authelia; `scripts/setup-minecraft-portal-proxy.sh` creates this
one NPM proxy host and a 301 redirection host from the old `mc.danteb.com` to
`earth.danteb.com` (idempotent; it also renames the proxy host's domains). The game
addresses are unchanged: HTTP is on 443, while the games use their own ports.
Homepage links to these pages.

Where each server's mods come from:

- **Earth:** the release `.mrpack` that `update.py` publishes to the
  `minecraft-portal-feed` volume at startup.
- **Matcha:** the release that `update.py` publishes to the `minecraft-portal-feed`
  volume at startup.
- **Cities:** Paper. Its version comes from the release `update.py` publishes to the
  same volume, and its plugins are read through Query.

A server's `server_supports` in `servers.json` tags add-ons whose server half it
runs as a plugin (Cities: Distant Horizons through DH Support). Matcha's come from
its release instead.

Pack builds and Modrinth lookups are cached in `minecraft-portal-cache`. Add-on
lists are keyed by a hash of the config, so browsers pick up config changes without
a hard reload.

### Server states

The portal pings each server over the internal `minecraft` network. When a ping
fails, it asks `minecraft-portal-docker` for the container's state and health:

| State | Means | Signal icon |
|---|---|---|
| Online | Answered the ping | Green bars by the browser's round trip to the portal; they scan in blue while it is measured |
| Starting | The container is restarting, or its health is `starting` | Green bars that fill up and start over |
| Unreachable | Running, but not answering | Gold `!` over dim bars |
| Offline | Stopped, missing, or Docker is unknown | Red X over dim bars, as in the game |

`minecraft-portal-docker` is a read-only `wollomatic/socket-proxy`. It accepts
requests only from `minecraft-portal`, only on its internal network, and only for
`GET /containers/json`. Do not allow `/containers/<name>/json`: inspect returns the
container's environment, which holds secrets. Online is measured from the server,
so a broken port forward can still show Online.

RLCraft's world stays on disk, unmounted, in `compose_rlcraft-minecraft-server`.
Once nobody needs it: `docker volume rm compose_rlcraft-minecraft-server`.
