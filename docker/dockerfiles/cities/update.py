"""Keeps the Cities server on the newest Minecraft release that Paper has a stable build for.

`resolve` runs while the image builds (compose disables its cache, so the nightly
build checks for releases); `start` installs the plugins, publishes the release
for minecraft-portal and minecraft-cities/auto-regenerate.sh, then hands over to
the itzg image.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile


PAPER = "https://fill.papermc.io/v3/projects/paper"
MOJANG = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
MODRINTH = "https://api.modrinth.com/v2"
# DH 3.3+ clients need DH Support 0.15 or later, which is only built on develop.
DH_SUPPORT = ("https://gitlab.com/distant-horizons-team/distant-horizons-server-plugin"
              "/-/jobs/artifacts/develop/download?job=build")
DH_JAR = re.compile(r"DistantHorizonsSupport[^/]*\.jar")
HOME = Path("/opt/cities")


def log(message):
    print(f"[cities-update] {message}", file=sys.stderr, flush=True)


def read_url(url):
    request = urllib.request.Request(url, headers={"User-Agent": "homeserver-cities-updater/1.0"})
    with urllib.request.urlopen(request, timeout=90) as response:
        return response.read()


def read_json(url):
    return json.loads(read_url(url))


def plugin(get_json, slug, game, types):
    """Newest Paper build of a plugin for this Minecraft version, preferring the first type."""
    query = urllib.parse.urlencode({"loaders": '["paper"]', "game_versions": json.dumps([game])})
    versions = [v for v in get_json(f"{MODRINTH}/project/{slug}/version?{query}")
                if game in v["game_versions"] and "paper" in v["loaders"]]
    for kind in types:
        for version in versions:
            if version["version_type"] == kind:
                return {"project": version["project_id"], "id": version["id"],
                        "version": version["version_number"], "type": kind}
    return None


def resolve(java, get_json=read_json):
    paper = {v for group in get_json(PAPER)["versions"].values() for v in group}
    for game in get_json(MOJANG)["versions"]:
        if game["type"] != "release" or game["id"] not in paper:
            continue
        name = game["id"]
        stable = [b for b in get_json(f"{PAPER}/versions/{name}/builds") if b["channel"] == "STABLE"]
        if not stable:
            log(f"Holding back Minecraft {name}: Paper has no stable build yet")
            continue
        required = max(get_json(game["url"])["javaVersion"]["majorVersion"],
                       get_json(f"{PAPER}/versions/{name}")["version"]["java"]["version"]["minimum"])
        if required > java:
            log(f"Holding back Minecraft {name}: it needs Java {required}; the image has {java}")
            continue
        # Every city is a Multiverse world, so there is no server without it.
        multiverse = plugin(get_json, "multiverse-core", name, ["release"])
        if not multiverse:
            log(f"Holding back Minecraft {name}: Multiverse-Core has no release for it yet")
            continue
        # Optional: lets newer clients join before Paper catches up.
        viaversion = plugin(get_json, "viaversion", name, ["release", "beta"])
        if not viaversion:
            log(f"ViaVersion has no build for Minecraft {name}; starting without it")
        build = max(stable, key=lambda b: b["id"])
        download = build["downloads"]["server:default"]
        return {
            "minecraft": name, "minecraft_release_time": game["releaseTime"], "java_required": required,
            "paper_build": build["id"], "paper_file": download["name"],
            "paper_sha256": download["checksums"]["sha256"],
            "plugins": [p for p in (multiverse, viaversion) if p],
        }
    raise RuntimeError("No Minecraft release has a stable Paper build and a Multiverse-Core release")


def dh_support(data):
    """The develop artifact is a zip holding exactly one plugin jar."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        jars = [n for n in archive.namelist() if DH_JAR.fullmatch(Path(n).name)]
        if len(jars) != 1 or archive.testzip() is not None:
            raise RuntimeError(f"Expected one DH Support jar in the develop artifact, found {jars}")
        return Path(jars[0]).name, archive.read(jars[0])


def java_major():
    java = subprocess.run(["java", "-XshowSettings:properties", "-version"],
                          capture_output=True, text=True, check=True)
    match = re.search(r"java\.specification\.version = (\d+)", java.stderr)
    if not match:
        raise RuntimeError("Cannot determine the image's Java version")
    return int(match.group(1))


def write_release(home=HOME):
    release = resolve(java_major())
    name, jar = dh_support(read_url(DH_SUPPORT))
    plugins = home / "plugins"
    plugins.mkdir(parents=True, exist_ok=True)
    (plugins / name).write_bytes(jar)
    release["dh_support"] = {"file": name, "sha256": hashlib.sha256(jar).hexdigest()}
    (home / "release.json").write_text(json.dumps(release, sort_keys=True, indent=2) + "\n")
    log(f"Resolved Minecraft {release['minecraft']} on Paper build {release['paper_build']} with "
        + ", ".join(f"{p['version']}" for p in release["plugins"]) + f" and {name}")


def atomic_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, sort_keys=True, indent=2))
    temporary.replace(path)


def prepare(data, release):
    marker = data / ".cities-release.json"
    previous = json.loads(marker.read_text()) if marker.exists() else None
    if previous and previous["minecraft_release_time"] > release["minecraft_release_time"]:
        raise RuntimeError(f"Refusing to go back from Minecraft {previous['minecraft']} to {release['minecraft']}")
    if previous and previous["minecraft"] != release["minecraft"]:
        log(f"Upgrading from Minecraft {previous['minecraft']} to {release['minecraft']}")
    atomic_json(marker, release)


def install_dh_support(home, data, uid, gid):
    plugins = data / "plugins"
    plugins.mkdir(exist_ok=True)
    for old in plugins.iterdir():
        if DH_JAR.fullmatch(old.name):
            old.unlink()
    for jar in (home / "plugins").iterdir():
        shutil.copyfile(jar, plugins / jar.name)
        os.chown(plugins / jar.name, uid, gid)


def publish(feed, release):
    """Share the running release with minecraft-portal, which builds client packs from it."""
    if not feed.is_dir():
        return
    try:
        atomic_json(feed / "cities.json", release)
        (feed / "cities.json").chmod(0o644)
    except OSError as error:
        log(f"Could not publish the release for minecraft-portal: {error}")


def release_environment(release):
    return {
        "TYPE": "PAPER", "VERSION": release["minecraft"], "PAPER_BUILD": str(release["paper_build"]),
        "MODRINTH_PROJECTS": "\n".join(f"{p['project']}:{p['id']}" for p in release["plugins"]),
        "MODRINTH_DOWNLOAD_DEPENDENCIES": "none",
    }


def main():
    if sys.argv[1:] == ["resolve"]:
        write_release()
    elif sys.argv[1:] == ["start"]:
        release = json.loads((HOME / "release.json").read_text())
        data = Path("/data")
        prepare(data, release)
        install_dh_support(HOME, data, int(os.environ.get("UID", 1000)), int(os.environ.get("GID", 1000)))
        publish(Path("/portal"), release)
        os.environ.update(release_environment(release))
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
