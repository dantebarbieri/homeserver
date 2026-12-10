"""Keeps the Earth server on the newest Earth Platform release that is a couple of days old.

`resolve` runs while the image builds (compose disables its cache, so the nightly
build checks for releases); `start` installs the baked pack and publishes it for
minecraft-portal, which offers players the same pack.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile


REPOSITORY = "pirut/earth-platform"
# Only NeoForge 1.21 packs: the `-mc1.20.1` tags are an older line.
TAG = re.compile(r"combined-(\d+)")
ASSET = "earth-platform-neoforge-combined-{}.mrpack"
# combined-89 and earlier leave terrain unloaded after a quick return teleport.
MINIMUM = 90
# Fixes often follow a release within a day; let those land first.
MIN_AGE = timedelta(days=2)
HOME = Path("/opt/earth")


def log(message):
    print(f"[earth-update] {message}", file=sys.stderr, flush=True)


def read_url(url):
    request = urllib.request.Request(url, headers={"User-Agent": "homeserver-earth-updater/1.0"})
    with urllib.request.urlopen(request, timeout=90) as response:
        return response.read()


def read_json(url):
    return json.loads(read_url(url))


def published(release):
    return datetime.fromisoformat(release["published_at"].replace("Z", "+00:00"))


def resolve(now, get_json=read_json):
    candidates = []
    for release in get_json(f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=50"):
        match = TAG.fullmatch(release["tag_name"])
        if not match or release["draft"] or release["prerelease"]:
            continue
        number = int(match.group(1))
        if number < MINIMUM or now - published(release) < MIN_AGE:
            continue
        asset = next((a for a in release["assets"] if a["name"] == ASSET.format(number)), None)
        if asset and (asset.get("digest") or "").startswith("sha256:"):
            candidates.append((number, release, asset))
    if not candidates:
        raise RuntimeError(f"No Earth Platform release from combined-{MINIMUM} on is old enough")
    number, release, asset = max(candidates, key=lambda c: c[0])
    return {
        "release": number, "tag": release["tag_name"], "published": release["published_at"],
        "file": asset["name"], "url": asset["browser_download_url"], "size": asset["size"],
        "sha256": asset["digest"].removeprefix("sha256:"),
    }


def java_major():
    java = subprocess.run(["java", "-XshowSettings:properties", "-version"],
                          capture_output=True, text=True, check=True)
    match = re.search(r"java\.specification\.version = (\d+)", java.stderr)
    if not match:
        raise RuntimeError("Cannot determine the image's Java version")
    return int(match.group(1))


def check_pack(data, release, java, get_json=read_json):
    """The pack must be the release's file and run on this image's Java."""
    if len(data) != release["size"] or hashlib.sha256(data).hexdigest() != release["sha256"]:
        raise RuntimeError(f"Wrong size or checksum for {release['file']}")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if archive.testzip() is not None:
            raise RuntimeError(f"{release['file']} is corrupt")
        dependencies = json.loads(archive.read("modrinth.index.json"))["dependencies"]
    game = dependencies["minecraft"]
    manifest = get_json("https://piston-meta.mojang.com/mc/game/version_manifest_v2.json")
    entry = next((v for v in manifest["versions"] if v["id"] == game), None)
    if entry is None:
        raise RuntimeError(f"Mojang doesn't list Minecraft {game}")
    required = get_json(entry["url"])["javaVersion"]["majorVersion"]
    if required > java:
        raise RuntimeError(f"{release['tag']} needs Java {required}; the image has {java}")
    return {**release, "minecraft": game, "neoforge": dependencies.get("neoforge")}


def write_release(home=HOME):
    release = resolve(datetime.now(timezone.utc))
    if not release["url"].startswith(f"https://github.com/{REPOSITORY}/releases/download/"):
        raise RuntimeError("Unexpected download host")
    data = read_url(release["url"])
    release = check_pack(data, release, java_major())
    home.mkdir(parents=True, exist_ok=True)
    # itzg reinstalls a pack when its path changes, so each release keeps its own name.
    (home / release["file"]).write_bytes(data)
    (home / "release.json").write_text(json.dumps(release, sort_keys=True, indent=2) + "\n")
    log(f"Resolved {release['tag']} (Minecraft {release['minecraft']}, NeoForge {release['neoforge']})")


def prepare(data, release):
    marker = data / ".earth-release.json"
    previous = json.loads(marker.read_text()) if marker.exists() else None
    if previous and previous["release"] > release["release"]:
        raise RuntimeError(f"Refusing to go back from {previous['tag']} to {release['tag']}")
    if not previous or previous["release"] != release["release"]:
        log(f"Installing {release['tag']}" + (f" over {previous['tag']}" if previous else ""))
    temporary = marker.with_suffix(".tmp")
    temporary.write_text(json.dumps(release, sort_keys=True, indent=2))
    temporary.replace(marker)


def publish(feed, pack):
    """Share the running pack with minecraft-portal."""
    if not feed.is_dir():
        return
    try:
        temporary = feed / "earth.mrpack.tmp"
        temporary.write_bytes(pack.read_bytes())
        temporary.chmod(0o644)
        temporary.replace(feed / "earth.mrpack")
    except OSError as error:
        log(f"Could not publish the pack for minecraft-portal: {error}")


def main():
    if sys.argv[1:] == ["resolve"]:
        write_release()
    elif sys.argv[1:] == ["start"]:
        release = json.loads((HOME / "release.json").read_text())
        pack = HOME / release["file"]
        prepare(Path("/data"), release)
        publish(Path("/portal"), pack)
        os.environ.update({"TYPE": "MODRINTH", "MODRINTH_MODPACK": str(pack)})
        os.execv("/start", ["/start"])
    else:
        raise ValueError("Expected resolve or start")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError, zipfile.BadZipFile,
            urllib.error.URLError, subprocess.CalledProcessError) as error:
        log(f"ERROR: {error}")
        raise SystemExit(1) from error
