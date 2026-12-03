# Minecraft server isolation

All three Minecraft servers are intentional and use separate named volumes:

| Server | Compose service | World volume | Host port |
|---|---|---|---|
| Earth Platform (NeoForge) | `minecraft-server` | `compose_minecraft-earth-server` | 36677 |
| Matcha Flavored (Fabric) | `matcha-minecraft-server` | `compose_matcha-minecraft-server` | 36678 |
| RLCraft | `rlcraft-minecraft-server` | `compose_rlcraft-minecraft-server` | 36676 |

Earth installs only from its release `.mrpack` (see below). Matcha owns the
Matcha datapack, Easy Shulker Boxes and Bundle Upgrade configuration. RLCraft
uses its existing CurseForge configuration. Use the main Compose entry point; do
not share or rename these world volumes.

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
were not restarted.

When removing any future unwanted datapack, back up and stop the affected server
first. Removing just its ZIP can leave a stale enabled-pack reference in
`level.dat`. Do not reset the world or clear another server's datapacks as a
shortcut. A rollback must restore the matching world snapshot and quarantined
pack/mod state while Hardcore is stopped.

## Earth Platform

`minecraft-server` (`mc.danteb.com`, port 36677) runs
[Earth Platform](https://github.com/pirut/earth-platform): the real world at 1:1,
generated on demand from public elevation, land-cover and map data. It replaced
vanilla Hardcore on December 3, 2026, on a fresh volume. Settings:

- Creative mode, whitelist (`DanteVB`; add others in game or with
  `docker exec minecraft-server rcon-cli whitelist add <name>`), at most 4 players.
- New worlds start in Austin, Texas on the BuildTheEarth (`bte-dymaxion-v1`)
  projection; `/earth goto` is open to everyone on the whitelist. See
  `docker/minecraft-earth/`.
- Minecraft 1.21.1 and NeoForge, both pinned by the release `.mrpack` in
  `MODRINTH_MODPACK`. Its client-only mods (Sodium, Iris, Photon shaders) are
  skipped on the server.

### Client

Use the same release on the client: import
`earth-platform-neoforge-combined-<N>.mrpack` from the matching
[GitHub release](https://github.com/pirut/earth-platform/releases) into Prism
Launcher or the Modrinth App, set the instance's memory to 6 GB, then join
`mc.danteb.com`. Shaders are optional for joining; the Earth Platform version must
match the server. The vanilla, Matcha and RLCraft clients cannot join.

GitHub releases can be replaced, so check the download: `combined-90`'s NeoForge
`.mrpack` (Minecraft 1.21.1, NeoForge 21.1.259) has SHA-256
`92c6b1d4270a66c62eb1ac239c214ef70f5a395dbd6cbf11e7d6aa89b345d56b`.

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

Bump the release tag in `MODRINTH_MODPACK` and have clients import the same
release. itzg replaces the mod and loader on the next start. The release
`combined-89` and earlier lack the fix for terrain left unloaded after a quick
return teleport (upstream `36df20e9`); use `combined-90` or newer.

Stop the server and copy the world before a mod update:

```bash
z /srv/homeserver/docker
docker compose stop minecraft-server
docker run --rm --network none -v compose_minecraft-earth-server:/world:ro \
  -v /data/minecraft-backups:/backup alpine tar -C /world \
  --exclude=./earthplatform/cache -czf /backup/minecraft-earth-$(date +%F).tar.gz .
docker compose up -d minecraft-server
```

Like Matcha and RLCraft, the world is not backed up automatically. Terrain
regenerates from Earth data; only player edits would be lost.

### Old Hardcore world

The Hardcore world stays on disk, unmounted, in the `compose_minecraft-server`
volume (2.5 GB), with a cold copy in `/data/minecraft-backups/`. To restore
Hardcore, revert the Compose change that replaced it. Once nobody needs it:
`docker volume rm compose_minecraft-server`.
