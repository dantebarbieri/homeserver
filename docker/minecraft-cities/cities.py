#!/usr/bin/env python3
"""Generate the real-city worlds for minecraft-cities-server with Arnis.

Each world in cities.json is one Arnis One World; its areas are added in
order, and a rerun skips the areas the world already has. Paper keeps every
world's map items (street signs, info boards) in the main world, and every
Arnis world numbers them from 1,000,000, so each world's map ids are moved to
its own block of a million right after generation. See docs/MINECRAFT.md.

Standard library only:
  ./cities.py list
  ./cities.py generate --arnis ~/arnis --saves ~/city-worlds seattle capetown
  ./cities.py verify --saves ~/city-worlds
  ./cities.py commands-yml --saves ~/city-worlds --places ~/city-worlds/places.json
  ./cities.py help-yml --saves ~/city-worlds --places ~/city-worlds/places.json
"""

from __future__ import annotations

import argparse
import gzip
import json
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

CONFIG = Path(__file__).with_name("cities.json")
ARNIS_FIRST_MAP_ID = 1_000_000
BLOCK = 1_000_000
SECTOR = 4096
MAP_ID_TAG = b"\x03\x00\x10minecraft:map_id"
IDCOUNT_TAG = b"\x03\x00\x03map"
COMPRESSION_GZIP, COMPRESSION_ZLIB, COMPRESSION_NONE = 1, 2, 3


def load_config(path: Path = CONFIG) -> dict:
    return json.loads(path.read_text())


def map_id_base(world: dict) -> int:
    return ARNIS_FIRST_MAP_ID + world["map_id_block"] * BLOCK


def shift_id(map_id: int, base: int) -> int:
    """Arnis' default range moves to the world's block; anything else is left alone."""
    if ARNIS_FIRST_MAP_ID <= map_id < ARNIS_FIRST_MAP_ID + BLOCK:
        return map_id - ARNIS_FIRST_MAP_ID + base
    return map_id


def patch_int_tags(data: bytes, tag: bytes, fn) -> tuple[bytes, list[int]]:
    """Rewrite every Int tag with this exact name, in place, in uncompressed NBT."""
    out = bytearray(data)
    seen: list[int] = []
    start = 0
    while (i := out.find(tag, start)) != -1:
        at = i + len(tag)
        old = struct.unpack_from(">i", out, at)[0]
        new = fn(old)
        seen.append(new)
        struct.pack_into(">i", out, at, new)
        start = at + 4
    return bytes(out), seen


def read_region(path: Path) -> tuple[list[tuple[int, int, bytes] | None], bytes]:
    raw = path.read_bytes()
    if len(raw) < 2 * SECTOR:
        return [None] * 1024, bytes(SECTOR)
    chunks: list[tuple[int, int, bytes] | None] = []
    for i in range(1024):
        loc = int.from_bytes(raw[i * 4 : i * 4 + 3], "big")
        if not loc:
            chunks.append(None)
            continue
        p = loc * SECTOR
        length = struct.unpack_from(">I", raw, p)[0]
        kind = raw[p + 4]
        if kind & 0x80:
            raise SystemExit(f"{path}: chunk {i} is stored outside the region file; not supported")
        payload = raw[p + 5 : p + 4 + length]
        if kind == COMPRESSION_ZLIB:
            nbt = zlib.decompress(payload)
        elif kind == COMPRESSION_GZIP:
            nbt = gzip.decompress(payload)
        elif kind == COMPRESSION_NONE:
            nbt = payload
        else:
            raise SystemExit(f"{path}: chunk {i} uses compression {kind}; not supported")
        chunks.append((i, kind, nbt))
    return chunks, raw[SECTOR : 2 * SECTOR]


def write_region(path: Path, chunks: list[tuple[int, int, bytes] | None], timestamps: bytes) -> None:
    locations = bytearray(SECTOR)
    body = bytearray()
    sector = 2
    for entry in chunks:
        if entry is None:
            continue
        i, _, nbt = entry
        record = struct.pack(">IB", len(packed := zlib.compress(nbt)) + 1, COMPRESSION_ZLIB) + packed
        record += bytes(-len(record) % SECTOR)
        count = len(record) // SECTOR
        if count > 255:
            raise SystemExit(f"{path}: chunk {i} is too large to store")
        locations[i * 4 : i * 4 + 4] = sector.to_bytes(3, "big") + bytes([count])
        body += record
        sector += count
    tmp = path.with_suffix(".mca.tmp")
    tmp.write_bytes(bytes(locations) + timestamps + bytes(body))
    tmp.replace(path)


def region_map_ids(world_dir: Path, fn=None) -> list[int]:
    """Map ids referenced by blocks and entities; with fn, rewrites them."""
    found: list[int] = []
    for folder in ("region", "entities"):
        for path in sorted((world_dir / folder).glob("*.mca")):
            chunks, timestamps = read_region(path)
            changed = False
            for n, entry in enumerate(chunks):
                if entry is None or MAP_ID_TAG not in entry[2]:
                    continue
                i, kind, nbt = entry
                new, ids = patch_int_tags(nbt, MAP_ID_TAG, fn or (lambda v: v))
                found += ids
                if new != nbt:
                    chunks[n] = (i, kind, new)
                    changed = True
            if changed:
                write_region(path, chunks, timestamps)
    return found


def patch_gzip_nbt(path: Path, tag: bytes, fn) -> list[int]:
    if not path.exists():
        return []
    nbt = gzip.decompress(path.read_bytes())
    new, ids = patch_int_tags(nbt, tag, fn)
    if new != nbt:
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(gzip.compress(new))
        tmp.replace(path)
    return ids


def map_files(world_dir: Path) -> dict[int, Path]:
    return {int(p.stem[4:]): p for p in (world_dir / "data").glob("map_*.dat")}


def move_map_ids(world_dir: Path, base: int) -> int:
    """Moves a world's map ids from Arnis' default range to its own; safe to rerun."""
    if (world_dir / "dimensions").exists():
        raise SystemExit(f"{world_dir} is in the 26.1+ layout; only Arnis' legacy layout is supported")
    fn = lambda v: shift_id(v, base)  # noqa: E731
    region_map_ids(world_dir, fn)
    patch_gzip_nbt(world_dir / "level.dat", MAP_ID_TAG, fn)
    moved = 0
    for map_id, path in sorted(map_files(world_dir).items(), reverse=True):
        if (new := fn(map_id)) != map_id:
            path.replace(path.with_name(f"map_{new}.dat"))
            moved += 1
    highest = max(map_files(world_dir), default=None)
    counter = world_dir / "data" / "idcounts.dat"
    if highest is not None:
        patch_gzip_nbt(counter, IDCOUNT_TAG, lambda v: max(fn(v), highest))
    manifest_path = world_dir / "arnis_one_world.json"
    manifest = json.loads(manifest_path.read_text())
    if isinstance(manifest.get("map_id"), int):
        manifest["map_id"] = fn(manifest["map_id"])
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    return moved


def recorded(world_dir: Path, bbox: list[float]) -> bool:
    """Arnis snaps an area outwards to whole chunks, so a recorded area contains its bbox."""
    manifest_path = world_dir / "arnis_one_world.json"
    if not manifest_path.exists():
        return False
    min_lat, min_lng, max_lat, max_lng = bbox
    eps = 1e-6
    return any(
        a["min_lat"] <= min_lat + eps
        and a["min_lon"] <= min_lng + eps
        and a["max_lat"] >= max_lat - eps
        and a["max_lon"] >= max_lng - eps
        for a in json.loads(manifest_path.read_text()).get("areas", [])
    )


def arnis_command(arnis: str, saves: Path, name: str, world: dict, area: dict, first: bool, threads: int | None) -> list[str]:
    bbox = ",".join(str(v) for v in area["bbox"])
    cmd = [
        arnis,
        "--one-world",
        f"--world-name={name}",
        f"--output-dir={saves}",
        f"--bbox={bbox}",
        "--interior",
        "--world-border",
        "--no-update-check",
    ]
    if first:
        lat, lng = world["spawn"]
        cmd += [f"--spawn-lat={lat}", f"--spawn-lng={lng}"]
    if threads:
        cmd.append(f"--threads={threads}")
    return cmd


def generate(args: argparse.Namespace, config: dict) -> None:
    saves = args.saves.expanduser().resolve()
    saves.mkdir(parents=True, exist_ok=True)
    for name in args.worlds:
        world = config["worlds"][name]
        world_dir = saves / name
        for area in world["areas"]:
            if recorded(world_dir, area["bbox"]):
                print(f"{name}: {area['name']} already generated")
                continue
            first = not (world_dir / "arnis_one_world.json").exists()
            cmd = arnis_command(args.arnis, saves, name, world, area, first, args.threads)
            print(f"{name}: generating {area['name']}\n  {' '.join(cmd)}", flush=True)
            if args.dry_run:
                continue
            subprocess.run(cmd, check=True)
            # Before the next area, so Arnis numbers its maps on from this world's block.
            move_map_ids(world_dir, map_id_base(world))
        if not args.dry_run:
            print(f"{name}: map ids from {map_id_base(world)}; ready to install")


def verify(args: argparse.Namespace, config: dict) -> None:
    """Every world's maps sit in its own block, and every referenced map exists."""
    saves = args.saves.expanduser().resolve()
    errors = []
    for name, world in config["worlds"].items():
        world_dir = saves / name
        if not world_dir.exists():
            continue
        base = map_id_base(world)
        files = set(map_files(world_dir))
        refs = set(region_map_ids(world_dir))
        outside = sorted(i for i in files | refs if not base <= i < base + BLOCK)
        missing = sorted(refs - files)
        if outside:
            errors.append(f"{name}: map ids outside {base}..{base + BLOCK - 1}: {outside[:5]}")
        if missing:
            errors.append(f"{name}: frames show maps with no file: {missing[:5]}")
        print(f"{name}: {len(files)} maps, {len(refs)} map references")
    if errors:
        raise SystemExit("\n".join(errors))


def read_nbt(data: bytes):
    """Uncompressed NBT to Python values; just enough to read chunk sections."""
    pos = 0

    def take(fmt: str):
        nonlocal pos
        value = struct.unpack_from(fmt, data, pos)
        pos += struct.calcsize(fmt)
        return value if len(value) > 1 else value[0]

    def string() -> str:
        nonlocal pos
        n = take(">H")
        pos += n
        return data[pos - n : pos].decode("utf-8", "replace")

    def payload(kind: int):
        nonlocal pos
        if kind in SCALARS:
            return take(SCALARS[kind])
        if kind in ARRAYS:
            n = take(">i")
            fmt = f">{n}{ARRAYS[kind]}"
            values = list(struct.unpack_from(fmt, data, pos))
            pos += struct.calcsize(fmt)
            return values
        if kind == 8:
            return string()
        if kind == 9:
            item, n = take(">bi")
            return [payload(item) for _ in range(n)]
        if kind == 10:
            out = {}
            while (child := take(">b")) != 0:
                key = string()
                out[key] = payload(child)
            return out
        raise ValueError(f"unknown NBT tag {kind}")

    kind = take(">b")
    string()
    return payload(kind)


SCALARS = {1: ">b", 2: ">h", 3: ">i", 4: ">q", 5: ">f", 6: ">d"}
ARRAYS = {7: "b", 11: "i", 12: "q"}
AIR = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air"}
FACING = {"south": 0, "west": 90, "north": 180, "east": -90}


def block_xz(world_dir: Path, lat: float, lon: float) -> tuple[int, int] | None:
    """The block at a latitude and longitude, from the areas Arnis recorded."""
    manifest = world_dir / "arnis_one_world.json"
    if not manifest.exists():
        return None
    for a in json.loads(manifest.read_text()).get("areas", []):
        if a["min_lat"] <= lat <= a["max_lat"] and a["min_lon"] <= lon <= a["max_lon"]:
            x = a["min_x"] + (lon - a["min_lon"]) / (a["max_lon"] - a["min_lon"]) * (a["max_x"] - a["min_x"] + 1)
            z = a["min_z"] + (a["max_lat"] - lat) / (a["max_lat"] - a["min_lat"]) * (a["max_z"] - a["min_z"] + 1)
            return int(x // 1), int(z // 1)
    return None


def surface_y(world_dir: Path, x: int, z: int) -> int | None:
    """The first free block above the highest solid one in a column, read from the region file.

    Arnis' heightmaps assume a 384-block world and Paper discards them, so the block data is read directly.
    """
    path = world_dir / "region" / f"r.{x >> 9}.{z >> 9}.mca"
    if not path.exists():
        return None
    raw = path.read_bytes()
    i = ((x >> 4) & 31) + ((z >> 4) & 31) * 32
    loc = int.from_bytes(raw[i * 4 : i * 4 + 3], "big")
    if not loc:
        return None
    p = loc * SECTOR
    length, kind = struct.unpack_from(">IB", raw, p)
    body = raw[p + 5 : p + 4 + length]
    chunk = read_nbt(zlib.decompress(body) if kind == COMPRESSION_ZLIB else gzip.decompress(body) if kind == COMPRESSION_GZIP else body)
    sections = chunk.get("sections") or chunk.get("Level", {}).get("Sections", [])
    column = (z & 15) * 16 + (x & 15)
    for section in sorted(sections, key=lambda s: s["Y"], reverse=True):
        states = section.get("block_states")
        if not states:
            continue
        palette = [b["Name"] for b in states["palette"]]
        if all(name in AIR for name in palette):
            continue
        data = states.get("data")
        bits = max(4, (len(palette) - 1).bit_length())
        per_long = 64 // bits
        for y in range(15, -1, -1):
            index = y * 256 + column
            if data:
                value = ((data[index // per_long] & 0xFFFFFFFFFFFFFFFF) >> (index % per_long * bits)) & ((1 << bits) - 1)
            else:
                value = 0
            if palette[value] not in AIR:
                return section["Y"] * 16 + y + 1
    return None


def places(config: dict, private: Path | None = None) -> dict[str, tuple[str, dict]]:
    """Named spots from cities.json, plus private ones (homes) kept out of the repository."""
    found = {name: (world, place) for world, w in config["worlds"].items() for name, place in w.get("places", {}).items()}
    if private and private.exists():
        for world, named in json.loads(private.read_text()).items():
            if world not in config["worlds"]:
                raise SystemExit(f"{private}: unknown world {world}")
            found.update({name: (world, place) for name, place in named.items()})
    clash = set(found) & (set(config["worlds"]) | {"cities", "places"})
    if clash:
        raise SystemExit(f"places named like a world: {', '.join(sorted(clash))}")
    return found


def place_destination(saves: Path, world: str, place: dict) -> str | None:
    """A Multiverse exact destination standing on top of whatever is at the place."""
    xz = block_xz(saves / world, *place["at"])
    if xz is None:
        return None
    x, z = xz
    y = surface_y(saves / world, x, z)
    if y is None:
        return None
    return f"e:{world}:{x + 0.5},{y},{z + 0.5}:0:{FACING[place.get('facing', 'north')]}"


def shortcuts(config: dict, saves: Path | None, private: Path | None) -> dict[str, tuple[str, dict, str]]:
    """Each place that lands on a generated block: name -> (world, place, destination)."""
    found = {}
    for name, (world, place) in places(config, private).items() if saves else ():
        dest = place_destination(saves, world, place)
        if dest is None:
            print(f"/{name}: no block at {place['at']} in {world}; left out", file=sys.stderr)
            continue
        found[name] = (world, place, dest)
    return found


def commands_yml(config: dict, saves: Path | None = None, private: Path | None = None) -> str:
    """Bukkit command aliases, so /austin works like /mvtp austin and /capitol lands at the Capitol.

    A city takes only the player who asks; a place takes everyone online, so friends
    touring together arrive at the same spot. /places pages through help.yml.
    --unsafe: Arnis puts the spawn at ground height, which can be inside a building, and
    Multiverse then refuses the trip. Everyone is in creative, so a wall cannot hurt them.
    Places need the generated worlds (saves) to find their blocks; places outside them are left out.
    """
    lines = ["# Written by install-worlds.sh from cities.json; edits are overwritten.", "aliases:"]
    for name in config["worlds"]:
        lines += [f"  {name}:", f"  - mvtp {name} --unsafe"]
    lines += ["  cities:", "  - mv list", "  places:", "  - help places $1"]
    for name, (_, _, dest) in shortcuts(config, saves, private).items():
        lines += [f"  {name}:", f"  - mvtp @a {dest} --unsafe"]
    return "\n".join(lines) + "\n"


def help_yml(config: dict, saves: Path | None = None, private: Path | None = None) -> str:
    """Bukkit help.yml with a "places" topic, which /help pages as /places [page]."""
    found = shortcuts(config, saves, private)
    text = ["&7A place takes everyone online; a city only you."]
    for world, w in config["worlds"].items():
        text.append(f"&6{w['alias']}: &e/{world}")
        text += [f"  &e/{name} &f{place.get('label', '')}".rstrip()
                 for name, (in_world, place, _) in found.items() if in_world == world]
    topic = {"shortText": "Teleport shortcuts: /places [page]", "fullText": "\n".join(text)}
    return ("# Written by install-worlds.sh from cities.json; edits are overwritten.\n"
            + json.dumps({"general-topics": {"places": topic}}, indent=2, ensure_ascii=False) + "\n")


def world_border(world_dir: Path, margin: int = 32) -> tuple[float, float, int] | None:
    """Centre and width of a square border around every area of the world."""
    manifest = world_dir / "arnis_one_world.json"
    if not manifest.exists():
        return None
    areas = json.loads(manifest.read_text()).get("areas", [])
    if not areas:
        return None
    min_x, min_z = min(a["min_x"] for a in areas), min(a["min_z"] for a in areas)
    max_x, max_z = max(a["max_x"] for a in areas), max(a["max_z"] for a in areas)
    size = max(max_x - min_x, max_z - min_z) + 1 + 2 * margin
    return (min_x + max_x + 1) / 2, (min_z + max_z + 1) / 2, size


def server_commands(config: dict, saves: Path, worlds: list[str]) -> list[str]:
    """RCON commands that register freshly copied worlds with Multiverse and set them up."""
    cmds = []
    for name in worlds:
        world = config["worlds"][name]
        dim = f"execute in minecraft:{name} run"
        cmds += [
            f"mv import {name} normal",
            f"mv modify {name} set alias {world['alias'].replace(' ', '_')}",
            f"mv modify {name} set gamemode creative",
            f"mv modify {name} set difficulty peaceful",
            f"mv modify {name} set pvp false",
            f"mv modify {name} set hunger false",
            f"mv modify {name} set allow-flight true",
            f"{dim} gamerule spawn_mobs false",
            f"{dim} gamerule advance_time false",
            f"{dim} gamerule advance_weather false",
            f"{dim} time set noon",
            f"{dim} weather clear",
        ]
        if border := world_border(saves / name):
            x, z, size = border
            cmds += [f"{dim} worldborder center {x} {z}", f"{dim} worldborder set {size}"]
    # Players who end up in the empty lobby can still fly out of it.
    cmds += ["mv modify cities set gamemode creative", "mv config use-finer-teleport-permissions false"]
    first = config["first_spawn"]
    if first in worlds or (saves / first).exists():
        cmds += ["mv config first-spawn-override true", f"mv config first-spawn-location {first}"]
    return cmds


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="show the worlds and their areas")
    gen = sub.add_parser("generate", help="generate or extend worlds")
    gen.add_argument("worlds", nargs="+")
    gen.add_argument("--arnis", default=shutil.which("arnis") or "arnis", help="Arnis binary")
    gen.add_argument("--saves", type=Path, required=True, help="folder the worlds are built in")
    gen.add_argument("--threads", type=int)
    gen.add_argument("--dry-run", action="store_true")
    ver = sub.add_parser("verify", help="check the generated worlds' map ids")
    ver.add_argument("--saves", type=Path, required=True)
    cmd = sub.add_parser("commands-yml", help="print the Bukkit commands.yml with /<world> and /<place> shortcuts")
    cmd.add_argument("--saves", type=Path, help="generated worlds, to find the places in")
    cmd.add_argument("--places", type=Path, help="private places file, used if it exists")
    hlp = sub.add_parser("help-yml", help="print the Bukkit help.yml that /places pages through")
    hlp.add_argument("--saves", type=Path, help="generated worlds, to find the places in")
    hlp.add_argument("--places", type=Path, help="private places file, used if it exists")
    srv = sub.add_parser("server-commands", help="print the RCON commands that set up installed worlds")
    srv.add_argument("worlds", nargs="*")
    srv.add_argument("--saves", type=Path, required=True)
    args = parser.parse_args(argv)
    config = load_config()
    unknown = [w for w in getattr(args, "worlds", []) if w not in config["worlds"]]
    if unknown:
        parser.error(f"unknown world(s): {', '.join(unknown)}")

    if args.command == "list":
        for name, world in config["worlds"].items():
            print(f"{name} ({world['alias']}), maps from {map_id_base(world)}")
            for area in world["areas"]:
                print(f"  {area['name']}: {','.join(map(str, area['bbox']))}")
    elif args.command == "generate":
        generate(args, config)
    elif args.command == "commands-yml":
        print(commands_yml(config, args.saves, args.places), end="")
    elif args.command == "help-yml":
        print(help_yml(config, args.saves, args.places), end="")
    elif args.command == "server-commands":
        print("\n".join(server_commands(config, args.saves, args.worlds)))
    else:
        verify(args, config)


if __name__ == "__main__":
    main(sys.argv[1:])
