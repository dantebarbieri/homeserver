import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request


API = "https://api.modrinth.com/v2/"
MATCHA = "QI0EmgZ1"
ROOT_MODS = ("easy-shulker-boxes", "bundle-upgrade")
# Server halves of client mods that stay optional for players, plus server-side
# performance mods. Best effort: one missing for a new Minecraft release is skipped
# instead of holding the update back. No AppleSkin: Matcha removes hunger.
OPTIONAL_SERVER_MODS = ("distanthorizons", "jade", "lithium", "ferrite-core")
DH_THREADS = 4
BACKUPS = "maintenance-backups"
# Derived notes that must not count as a release change (and trigger a backup).
NOTES = ("held_back", "optional_skipped")


def log(message):
    print(f"[matcha-update] {message}", file=sys.stderr, flush=True)


def read_url(url):
    request = urllib.request.Request(url, headers={"User-Agent": "homeserver-matcha-updater/1.0"})
    with urllib.request.urlopen(request, timeout=90) as response:
        return response.read()


def read_json(url):
    return json.loads(read_url(url))


def stable(versions, loader):
    return sorted(
        (v for v in versions if v["version_type"] == "release"
         and v.get("status", "listed") == "listed" and loader in v["loaders"]),
        key=lambda v: v["date_published"], reverse=True,
    )


class Incompatible(RuntimeError):
    pass


class UpstreamHold(RuntimeError):
    """The nightly updater keeps the running image without reporting a failure."""


def resolve(java_major, get_json=read_json):
    cache = {}

    def get(url):
        if url not in cache:
            cache[url] = get_json(url)
        return cache[url]

    def api(path):
        return get(API + path)

    try:
        versions = api(f"project/{MATCHA}/version")
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise UpstreamHold("Matcha is not listed on Modrinth; keeping the current image") from error
        raise
    games = sorted(
        (v for v in get("https://piston-meta.mojang.com/mc/game/version_manifest_v2.json")["versions"]
         if v["type"] == "release"),
        key=lambda v: v["releaseTime"], reverse=True,
    )
    skipped = []
    for game in games:
        datapacks = [v for v in stable(versions, "datapack") if game["id"] in v["game_versions"]]
        if not datapacks:
            continue
        try:
            metadata = get(game["url"])
            if metadata["javaVersion"]["majorVersion"] > java_major:
                raise Incompatible(f"{game['id']} needs a newer Java runtime")
            roots = []
            for slug in ROOT_MODS:
                compatible = [
                    v for v in stable(api(f"project/{slug}/version"), "fabric")
                    if game["id"] in v["game_versions"]
                ]
                if not compatible:
                    raise Incompatible(f"{slug} has no stable Fabric build for {game['id']}")
                roots.append(compatible[0])
            loaders = [
                v for v in get(f"https://meta.fabricmc.net/v2/versions/loader/{game['id']}")
                if v["loader"]["stable"]
            ]
            if not loaders:
                raise Incompatible(f"No stable Fabric loader for {game['id']}")
            datapack = datapacks[0]
            resource_refs = [
                d for d in datapack["dependencies"]
                if d["dependency_type"] == "required" and d["project_id"] == MATCHA
            ]
            if len(resource_refs) != 1 or not resource_refs[0].get("version_id"):
                raise RuntimeError("Matcha no longer declares one exact required resource-pack version")
            resource = api("version/" + resource_refs[0]["version_id"])
            if (not stable([resource], "minecraft") or game["id"] not in resource["game_versions"]
                    or resource["project_id"] != MATCHA
                    or resource["version_number"].removesuffix("+rp")
                    != datapack["version_number"].removesuffix("+dp")):
                raise RuntimeError("Matcha datapack and resource pack do not form a stable matching pair")
            selected = {}

            def close(pending, selected):
                while pending:
                    version = pending.pop(0)
                    project = version["project_id"]
                    if project in selected:
                        if selected[project]["id"] != version["id"]:
                            raise Incompatible(f"Conflicting required versions for project {project}")
                        continue
                    loader = "datapack" if project == MATCHA else "fabric"
                    if (not stable([version], loader)
                            or game["id"] not in version["game_versions"]):
                        raise Incompatible(f"Required dependency {version['id']} does not support {game['id']}")
                    selected[project] = version
                    for dependency in version["dependencies"]:
                        if dependency["dependency_type"] != "required":
                            continue
                        if dependency["project_id"] == MATCHA:
                            if dependency["version_id"] != resource["id"]:
                                raise RuntimeError("Unexpected additional Matcha dependency")
                            continue
                        if dependency.get("version_id"):
                            child = api("version/" + dependency["version_id"])
                        else:
                            choices = [
                                v for v in stable(api(f"project/{dependency['project_id']}/version"), "fabric")
                                if game["id"] in v["game_versions"]
                            ]
                            if not choices:
                                raise Incompatible(f"No compatible required dependency {dependency['project_id']}")
                            child = choices[0]
                        pending.append(child)

            close([datapack, *roots], selected)
            optional, optional_skipped = [], []
            for slug in OPTIONAL_SERVER_MODS:
                try:
                    compatible = [
                        v for v in stable(api(f"project/{slug}/version"), "fabric")
                        if game["id"] in v["game_versions"]
                    ]
                    if not compatible:
                        raise Incompatible(f"no stable Fabric build for {game['id']}")
                    trial = dict(selected)
                    close([compatible[0]], trial)
                except Incompatible as error:
                    optional_skipped.append(f"{slug}: {error}")
                    log(f"Skipping optional server mod {slug}: {error}")
                    continue
                optional += [p for p in trial if p not in selected]
                selected = trial
            artifacts = []
            for version in [*selected.values(), resource]:
                files = [f for f in version["files"] if f["primary"]]
                if len(files) != 1:
                    raise RuntimeError(f"Expected one primary download for {version['id']}")
                artifacts.append({
                    "project": version["project_id"], "id": version["id"],
                    "version": version["version_number"], "file": files[0],
                })
            projects = [
                ("datapack:" if project == MATCHA else "") + project + ":" + version["id"]
                for project, version in selected.items()
            ]
            return {
                "minecraft": game["id"], "minecraft_release_time": game["releaseTime"],
                "java_required": metadata["javaVersion"]["majorVersion"],
                "fabric_loader": loaders[0]["loader"]["version"],
                "datapack": datapack["version_number"], "datapack_published": datapack["date_published"],
                "resource_pack": artifacts[-1]["file"],
                "projects": projects, "artifacts": artifacts, "held_back": skipped,
                # Installed on the server only; players may add their client halves.
                "client_optional": optional, "optional_skipped": optional_skipped,
            }
        except Incompatible as error:
            skipped.append(str(error))
            log(f"Holding back incompatible release: {error}")
    raise RuntimeError("No complete stable Matcha/Minecraft/Fabric/mod release set is available")


def write_release(destination):
    java = subprocess.run(
        ["java", "-XshowSettings:properties", "-version"],
        capture_output=True, text=True, check=True,
    )
    match = re.search(r"java\.specification\.version = (\d+)", java.stderr)
    if not match:
        raise RuntimeError("Cannot determine the image's Java version")
    release = resolve(int(match.group(1)))
    for artifact in release["artifacts"]:
        file = artifact["file"]
        if not file["url"].startswith("https://cdn.modrinth.com/"):
            raise RuntimeError("Unexpected artifact download host")
        data = read_url(file["url"])
        if len(data) != file["size"] or not file["hashes"]:
            raise RuntimeError(f"Wrong size or missing hashes for {file['filename']}")
        for algorithm, expected in file["hashes"].items():
            if hashlib.new(algorithm, data).hexdigest() != expected:
                raise RuntimeError(f"Checksum mismatch for {file['filename']}")
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "release.json").write_text(json.dumps(release, sort_keys=True, indent=2) + "\n")
    log(f"Resolved {release['datapack']} / Minecraft {release['minecraft']}"
        f" / Fabric {release['fabric_loader']} with matching resource pack and all required mods"
        f"; optional server mods: {', '.join(release['client_optional']) or 'none'}")


def release_environment(release):
    return {
        "TYPE": "FABRIC", "VERSION": release["minecraft"],
        "FABRIC_LOADER_VERSION": release["fabric_loader"],
        "VERSION_FROM_MODRINTH_PROJECTS": "false",
        "MODRINTH_PROJECTS": "\n".join(release["projects"]),
        "MODRINTH_DOWNLOAD_DEPENDENCIES": "none",
        "RESOURCE_PACK": release["resource_pack"]["url"],
        "RESOURCE_PACK_SHA1": release["resource_pack"]["hashes"]["sha1"],
    }


def atomic_json(path, value):
    temporary = path.with_suffix(".tmp")
    with temporary.open("w") as stream:
        json.dump(value, stream, sort_keys=True, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def matcha_listed(get_json=read_json):
    """False only when Modrinth says the Matcha project does not exist."""
    try:
        get_json(f"{API}project/{MATCHA}")
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return False
    except (OSError, ValueError):
        pass
    return True


def installed_offline(data, release):
    """While Matcha is unlisted, start from the files already installed instead of Modrinth."""
    marker = data / ".matcha-release.json"
    manifest = data / ".modrinth-manifest.json"
    if not marker.exists() or not manifest.exists():
        raise UpstreamHold("Matcha is not listed on Modrinth and nothing is installed yet")
    installed = json.loads(marker.read_text())
    if {k: v for k, v in installed.items() if k not in NOTES} != {
            k: v for k, v in release.items() if k not in NOTES}:
        raise UpstreamHold("Matcha is not listed on Modrinth and the installed release differs")
    tracked = json.loads(manifest.read_text())
    missing = [f for f in tracked["files"] if not (data / f).is_file()]
    if missing or sorted(tracked["projects"]) != sorted(release["projects"]):
        raise UpstreamHold("Matcha is not listed on Modrinth and installed files are incomplete")
    log("Matcha is not listed on Modrinth; starting from the installed release without Modrinth")


def prepare(data, release):
    marker = data / ".matcha-release.json"
    previous = json.loads(marker.read_text()) if marker.exists() else None
    identity = {k: v for k, v in release.items() if k not in NOTES}
    if previous:
        if previous["minecraft_release_time"] > release["minecraft_release_time"]:
            raise RuntimeError("Refusing an automatic Minecraft downgrade; restore a matching backup manually")
        if previous["datapack_published"] > release["datapack_published"]:
            raise RuntimeError("Refusing an automatic Matcha downgrade; restore a matching backup manually")
        if identity == {k: v for k, v in previous.items() if k not in NOTES}:
            log("Release unchanged; no update backup needed")
            return
    properties = {}
    settings = data / "server.properties"
    if settings.exists():
        for line in settings.read_text().splitlines():
            key, separator, value = line.partition("=")
            if separator:
                properties[key] = value
    level = os.environ.get("LEVEL", properties.get("level-name", "world"))
    if not level or Path(level).name != level or level in (".", "..", BACKUPS):
        raise RuntimeError("Unsafe or unsupported level-name; refusing automatic update")
    world = data / level
    if world.is_symlink():
        raise RuntimeError("Refusing to back up a symlinked world")
    if world.exists():
        if not (world / "level.dat").is_file():
            raise RuntimeError("Existing world has no level.dat; refusing automatic update")
        sources = [p for p in data.iterdir() if p.name != BACKUPS]
        total = 0
        for source in sources:
            if source.is_file():
                total += source.stat().st_size
            elif source.is_dir() and not source.is_symlink():
                for directory, _, filenames in os.walk(source, followlinks=False):
                    total += sum((Path(directory) / f).lstat().st_size for f in filenames)
        if shutil.disk_usage(data).free < total * 2 + 10 * 1024**3:
            raise RuntimeError("Insufficient disk space for a stopped-world update backup plus 10 GiB reserve")
        backups = data / BACKUPS / "automatic"
        backups.mkdir(parents=True, exist_ok=True, mode=0o700)
        archive = backups / (time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + f"-{time.time_ns()}.tar")
        partial = archive.with_suffix(".partial")
        log(f"Backing up stopped server data to {archive}; prior archives are excluded")
        with partial.open("xb") as stream:
            with tarfile.open(fileobj=stream, mode="w") as tar:
                for source in sorted(sources):
                    tar.add(source, arcname=source.name, recursive=True)
            stream.flush()
            os.fsync(stream.fileno())
        with partial.open("rb") as stream:
            checksum = hashlib.file_digest(stream, "sha256").hexdigest()
        with tarfile.open(partial) as tar:
            if f"{level}/level.dat" not in tar.getnames():
                raise RuntimeError("Update backup is missing level.dat")
        partial.replace(archive)
        archive.with_suffix(".tar.sha256").write_text(f"{checksum}  {archive.name}\n")
        log(f"Backup complete: {archive.name}; SHA-256 {checksum}")
    else:
        log("No existing world; starting fresh without deleting or resetting anything")
    atomic_json(marker, release)


def publish(feed, release):
    """Share the running release with minecraft-portal, which builds client packs from it."""
    if not feed.is_dir():
        return
    try:
        atomic_json(feed / "matcha.json", release)
        (feed / "matcha.json").chmod(0o644)
    except OSError as error:
        log(f"Could not publish the release for minecraft-portal: {error}")


def tune_distant_horizons(data, threads=DH_THREADS):
    """Cap DH's LOD workers; its default (half the host's cores) would crowd the other services."""
    config = data / "config" / "DistantHorizons.toml"
    if not config.is_file():
        return
    text = config.read_text()
    tuned, count = re.subn(r"(?m)^(\s*numberOfThreads\s*=\s*)\d+\s*$", rf"\g<1>{threads}", text)
    if not count:
        log("Distant Horizons config has no numberOfThreads; leaving its thread count alone")
    elif tuned != text:
        config.write_text(tuned)
        log(f"Distant Horizons limited to {threads} threads")


def main():
    if sys.argv[1:] == ["resolve"]:
        write_release(Path("/opt/matcha"))
    elif sys.argv[1:] == ["start"]:
        release = json.loads(Path("/opt/matcha/release.json").read_text())
        offline = not matcha_listed()
        if offline:
            installed_offline(Path("/data"), release)
        else:
            prepare(Path("/data"), release)
        publish(Path("/portal"), release)
        tune_distant_horizons(Path("/data"))
        os.environ.update(release_environment(release))
        if offline:
            # mc-image-helper fails on an unlisted project; skipping it keeps the installed files.
            os.environ.pop("MODRINTH_PROJECTS")
        os.execv("/start", ["/start"])
    else:
        raise ValueError("Expected resolve or start")


if __name__ == "__main__":
    try:
        main()
    except UpstreamHold as error:
        log(f"UPSTREAM-HOLD: {error}")
        raise SystemExit(1) from error
    except (OSError, ValueError, RuntimeError, tarfile.TarError,
            urllib.error.URLError, subprocess.CalledProcessError) as error:
        log(f"ERROR: {error}")
        raise SystemExit(1) from error
