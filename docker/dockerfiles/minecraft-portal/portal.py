#!/usr/bin/env python3
"""Status pages and Prism Launcher packs for the Minecraft servers.

Each server gets a page with its live status (Server List Ping plus Query)
and the mods it needs. The page also builds a Modrinth .mrpack on request.
The pack holds the server's client mods, its icon and a servers.dat entry,
plus any optional add-ons and shaders the visitor picks from Modrinth.
"""

import base64
import concurrent.futures
import hashlib
import html
import http.client
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import socket
import struct
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


HERE = Path(__file__).resolve().parent
MODRINTH = "https://api.modrinth.com/v2/"
FABRIC_META = "https://meta.fabricmc.net/v2/versions/loader/"
USER_AGENT = "dantebarbieri/homeserver-minecraft-portal/1.0 (https://github.com/dantebarbieri/homeserver)"
MAX_JSON = 16 * 1024 * 1024
MAX_MRPACK = 256 * 1024 * 1024
STATUS_TTL = 15
LOADER_KEYS = {"fabric-loader": "fabric", "neoforge": "neoforge", "forge": "forge", "quilt-loader": "quilt"}
LOADER_NAMES = {"fabric": "Fabric", "neoforge": "NeoForge", "forge": "Forge", "quilt": "Quilt"}
CDN_PROJECT = re.compile(r"https://cdn\.modrinth\.com/data/([A-Za-z0-9]+)/")
USERNAME = re.compile(r"\w{1,16}")
STORED = (".jar", ".zip", ".png", ".mrpack")


class PortalError(Exception):
    """A problem worth showing to the visitor."""


def log(message):
    print(f"[minecraft-portal] {message}", file=sys.stderr, flush=True)


# --- configuration -----------------------------------------------------------

def expand(value):
    if isinstance(value, str):
        def lookup(match):
            if match.group(1) not in os.environ:
                raise KeyError(f"Environment variable {match.group(1)} is not set")
            return os.environ[match.group(1)]
        return re.sub(r"\$\{(\w+)\}", lookup, value)
    if isinstance(value, list):
        return [expand(v) for v in value]
    if isinstance(value, dict):
        return {k: expand(v) for k, v in value.items()}
    return value


def load_config(path=None):
    path = Path(path or os.environ.get("PORTAL_CONFIG") or HERE / "servers.json")
    config = expand(json.loads(path.read_text(encoding="utf-8")))
    ids = [s["id"] for s in config["servers"]]
    if len(ids) != len(set(ids)) or not all(re.fullmatch(r"[a-z0-9-]+", i) for i in ids):
        raise ValueError("Server ids must be unique lowercase slugs")
    for server in config["servers"]:
        for key in ("recommended", "exclude", "server_supports"):
            unknown = set(server.get(key, [])) - set(config["addons"])
            if unknown:
                raise ValueError(f"{server['id']} {key} lists unknown add-ons: {sorted(unknown)}")
    return config


# --- HTTP fetching with a small cache ----------------------------------------

def urlopen(url, limit):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise PortalError(f"Download too large: {url}")
    return data


class Fetcher:
    def __init__(self, opener=urlopen):
        self._open = opener
        self._cache = {}
        self._lock = threading.Lock()

    def json(self, url, ttl=3600):
        now = time.monotonic()
        with self._lock:
            hit = self._cache.get(url)
        if hit and hit[0] > now:
            return hit[1]
        try:
            value = json.loads(self._open(url, MAX_JSON))
        except urllib.error.HTTPError:
            raise
        except (OSError, ValueError):
            if hit:  # serve stale data while the upstream is down
                return hit[1]
            raise
        with self._lock:
            if len(self._cache) > 4000:
                self._cache = {k: v for k, v in self._cache.items() if v[0] > now}
            self._cache[url] = (now + ttl, value)
        return value

    def bytes(self, url, limit):
        return self._open(url, limit)


# --- Minecraft protocol --------------------------------------------------------

def write_varint(value):
    value &= 0xFFFFFFFF
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def read_varint(read):
    result = 0
    for shift in range(0, 35, 7):
        byte = read(1)[0]
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result - (1 << 32) if result & (1 << 31) else result
    raise ValueError("VarInt too long")


def mc_string(text):
    data = text.encode("utf-8")
    return write_varint(len(data)) + data


def packet(data):
    return write_varint(len(data)) + data


def status_ping(host, port, timeout=3.0):
    """Server List Ping: returns the server's status JSON."""
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall(packet(b"\x00" + write_varint(-1) + mc_string(host)
                            + struct.pack(">H", port) + write_varint(1)) + packet(b"\x00"))
        stream = sock.makefile("rb")

        def read(n):
            data = stream.read(n)
            if len(data) != n:
                raise ValueError("Connection closed mid-packet")
            return data

        length = read_varint(read)
        if not 0 < length <= 1 << 20:
            raise ValueError("Unexpected status length")
        body = io.BytesIO(read(length))
        if read_varint(body.read) != 0:
            raise ValueError("Unexpected status packet")
        size = read_varint(body.read)
        return json.loads(body.read(size).decode("utf-8"))


def parse_full_stat(data):
    """Decode a Query full-stat response into (key/values, players)."""
    if len(data) < 16 or data[0] != 0:
        raise ValueError("Not a full-stat response")
    body = data[16:]  # type, session id and the constant "splitnum" padding
    values, _, players = body.partition(b"\x01player_\x00\x00")
    items = values.split(b"\x00")
    stat = {}
    for key, value in zip(items[::2], items[1::2]):
        if not key:
            break
        stat[key.decode("utf-8", "replace")] = value.decode("utf-8", "replace")
    names = [p.decode("utf-8", "replace") for p in players.split(b"\x00") if p]
    return stat, names


def full_stat(host, port, timeout=2.0):
    family, kind, proto, _, address = socket.getaddrinfo(host, port, type=socket.SOCK_DGRAM)[0]
    session = struct.pack(">i", int(time.time()) & 0x0F0F0F0F)
    with socket.socket(family, kind, proto) as sock:
        sock.settimeout(timeout)
        sock.sendto(b"\xfe\xfd\x09" + session, address)
        reply = sock.recv(2048)
        if reply[:1] != b"\x09":
            raise ValueError("Unexpected Query handshake")
        token = int(reply[5:].split(b"\x00")[0])
        sock.sendto(b"\xfe\xfd\x00" + session + struct.pack(">i", token) + b"\x00" * 4, address)
        return parse_full_stat(sock.recv(65535))


def parse_plugins(value):
    """'Paper on Bukkit 26.3: A 1.0; B 2.0' -> ('Paper on Bukkit 26.3', ['A 1.0', 'B 2.0'])."""
    software, colon, rest = (value or "").partition(":")
    if not colon:
        return software.strip(), []
    return software.strip(), [p.strip() for p in rest.split(";") if p.strip()]


# --- container state ---------------------------------------------------------

STATE_LABELS = {"online": "Online", "starting": "Starting", "unreachable": "Unreachable", "offline": "Offline"}
STATE_DETAILS = {
    "starting": "Starting up…",
    "unreachable": "Running, but not answering",
    "offline": "Offline",
}
HEALTH = re.compile(r"\((healthy|unhealthy|health: starting)\)")


class DockerStates:
    """Looks up a container through a socket proxy that only allows listing containers.

    The list never includes environment variables, unlike /containers/<name>/json.
    """

    def __init__(self, url=None, timeout=2.0):
        url = os.environ.get("DOCKER_HOST", "") if url is None else url
        parsed = urllib.parse.urlsplit(url.replace("tcp://", "http://", 1)) if url else None
        self.address = (parsed.hostname, parsed.port or 2375) if parsed and parsed.hostname else None
        self.timeout = timeout

    def __call__(self, name):
        """(state, health) such as ('running', 'starting'); ('missing', None); None if unknown."""
        if not self.address:
            return None
        query = urllib.parse.urlencode({"all": "1", "filters": json.dumps({"name": [f"^/{name}$"]})})
        connection = http.client.HTTPConnection(*self.address, timeout=self.timeout)
        try:
            connection.request("GET", f"/containers/json?{query}")
            response = connection.getresponse()
            body = response.read(MAX_JSON)
        finally:
            connection.close()
        if response.status != 200:
            raise OSError(f"Docker API answered {response.status}")
        for container in json.loads(body):
            if f"/{name}" in container.get("Names", []):
                health = (container.get("Health") or {}).get("Status")
                if not health:
                    match = HEALTH.search(container.get("Status", ""))
                    health = match and match.group(1).replace("health: ", "")
                return container.get("State", ""), health
        return "missing", None


def container_state(info):
    """Why a server that didn't answer the ping is down, from its container's state."""
    if info is None:
        return "offline"
    state, health = info
    if state == "restarting" or (state == "running" and health == "starting"):
        return "starting"
    if state in ("running", "paused"):
        return "unreachable"
    return "offline"


# --- MOTD rendering ----------------------------------------------------------

COLORS = {
    "black": "#000000", "dark_blue": "#0000AA", "dark_green": "#00AA00", "dark_aqua": "#00AAAA",
    "dark_red": "#AA0000", "dark_purple": "#AA00AA", "gold": "#FFAA00", "gray": "#AAAAAA",
    "dark_gray": "#555555", "blue": "#5555FF", "green": "#55FF55", "aqua": "#55FFFF",
    "red": "#FF5555", "light_purple": "#FF55FF", "yellow": "#FFFF55", "white": "#FFFFFF",
}
CODES = dict(zip("0123456789abcdef", COLORS))
FORMATS = {"l": "bold", "o": "italic", "n": "underlined", "m": "strikethrough", "k": "obfuscated"}
STYLE_KEYS = ("color", *FORMATS.values())


def legacy_segments(text, style):
    segments, current, buffer = [], dict(style), []
    i = 0
    while i < len(text):
        if text[i] == "§" and i + 1 < len(text):
            if buffer:
                segments.append(("".join(buffer), current))
                buffer = []
            code = text[i + 1].lower()
            if code in CODES:
                current = {"color": CODES[code]}
            elif code in FORMATS:
                current = {**current, FORMATS[code]: True}
            elif code == "r":
                current = dict(style)
            i += 2
            continue
        buffer.append(text[i])
        i += 1
    if buffer:
        segments.append(("".join(buffer), current))
    return segments


def motd_segments(component, parent=None):
    parent = parent or {}
    if isinstance(component, str):
        return legacy_segments(component, parent)
    if isinstance(component, list):
        return [s for c in component for s in motd_segments(c, parent)]
    if not isinstance(component, dict):
        return []
    style = {**parent, **{k: component[k] for k in STYLE_KEYS if k in component}}
    segments = legacy_segments(str(component.get("text", "")), style)
    for child in component.get("extra", []):
        segments.extend(motd_segments(child, style))
    return segments


def motd_html(component):
    out = []
    for text, style in motd_segments(component):
        css = []
        color = style.get("color")
        color = COLORS.get(color, color)
        if isinstance(color, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
            css.append(f"color:{color}")
        if style.get("bold"):
            css.append("font-weight:700")
        if style.get("italic"):
            css.append("font-style:italic")
        decorations = [d for k, d in (("underlined", "underline"), ("strikethrough", "line-through"))
                       if style.get(k)]
        if decorations:
            css.append("text-decoration:" + " ".join(decorations))
        body = "<br>".join(html.escape(line) for line in text.split("\n"))
        cls = ' class="obf"' if style.get("obfuscated") else ""
        out.append(f'<span style="{";".join(css)}"{cls}>{body}</span>' if css or cls else body)
    return "".join(out)


def motd_text(component):
    return "".join(text for text, _ in motd_segments(component))


# --- servers.dat (uncompressed NBT) --------------------------------------------

def nbt_string(text):
    data = text.encode("utf-8")
    if len(data) > 0xFFFF:
        raise ValueError("NBT string too long")
    return struct.pack(">H", len(data)) + data


def servers_dat(entries):
    """A servers.dat with one Multiplayer entry per dict (name, ip, icon)."""
    out = bytearray(b"\x0a" + nbt_string(""))
    out += b"\x09" + nbt_string("servers") + b"\x0a" + struct.pack(">i", len(entries))
    for entry in entries:
        for key in ("name", "ip"):
            out += b"\x08" + nbt_string(key) + nbt_string(entry[key])
        icon = entry.get("icon")
        if icon and len(icon) <= 0xFFFF:
            out += b"\x08" + nbt_string("icon") + nbt_string(icon)
        # 1 = always accept the server's resource pack, without a prompt.
        out += b"\x01" + nbt_string("acceptTextures") + b"\x01"
        out += b"\x00"
    out += b"\x00"
    return bytes(out)


# --- pack helpers --------------------------------------------------------------

def safe_name(name):
    if not name or "/" in name or "\\" in name or name in (".", "..") or "\x00" in name:
        raise PortalError(f"Unsafe file name {name!r}")
    return name


def pack_file(path, file):
    hashes = file.get("hashes", {})
    if not {"sha1", "sha512"} <= hashes.keys() or not file["url"].startswith("https://"):
        raise PortalError(f"Incomplete download data for {file.get('filename')}")
    return {
        "path": path,
        "hashes": {"sha1": hashes["sha1"], "sha512": hashes["sha512"]},
        "env": {"client": "required", "server": "unsupported"},
        "downloads": [file["url"]],
        "fileSize": file["size"],
    }


def primary_file(version):
    files = version.get("files", [])
    chosen = next((f for f in files if f.get("primary")), files[0] if files else None)
    if not chosen:
        raise PortalError(f"{version.get('name', version['id'])} has no download")
    return chosen


def describe(project, **extra):
    return {
        "name": project["title"],
        "url": f"https://modrinth.com/{project.get('project_type', 'mod')}/{project['slug']}",
        "icon": project.get("icon_url"),
        "summary": project.get("description", ""),
        **extra,
    }


def preview(project):
    """A gallery screenshot for a shader, preferring the featured one."""
    images = [g for g in (project or {}).get("gallery") or []
              if str(g.get("url", "")).startswith("https://cdn.modrinth.com/")]
    if not images:
        return None
    image = sorted(images, key=lambda g: (not g.get("featured"), g.get("ordering", 0)))[0]
    return {"url": image["url"], "title": image.get("title") or ""}


def safe_override(name):
    path = PurePosixPath(name)
    return (not path.is_absolute() and ".." not in path.parts
            and path.parts[:1] in (("overrides",), ("client-overrides",)) and len(path.parts) > 1)


# --- the portal --------------------------------------------------------------

class Portal:
    def __init__(self, config, fetch=None, cache=None, feed=None, ping=status_ping, query=full_stat, docker=None):
        self.config = config
        # Busts browsers' cached add-on lists whenever the shipped config changes.
        self.version = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:12]
        self.servers = {s["id"]: s for s in config["servers"]}
        self.by_host = {h.lower(): s["id"] for s in config["servers"] for h in s["hosts"]}
        self.fetch = fetch or Fetcher()
        self.cache = Path(cache or os.environ.get("PORTAL_CACHE", "/cache"))
        self.feed = Path(feed or os.environ.get("PORTAL_FEED", "/feed"))
        self.ping, self.query = ping, query
        self.docker = docker or DockerStates()
        self._status = {}
        self._bases = {}
        self._locks = {s: threading.Lock() for s in self.servers}
        self._download = threading.Lock()
        self.builds = threading.BoundedSemaphore(2)

    # Modrinth -----------------------------------------------------------------

    def modrinth(self, path, ttl=3600):
        return self.fetch.json(MODRINTH + path, ttl)

    def latest(self, project, loader, game, any_game=False):
        query = {"loaders": json.dumps([loader])}
        if not any_game:
            query["game_versions"] = json.dumps([game])
        try:
            versions = self.modrinth(
                f"project/{urllib.parse.quote(project, safe='')}/version?{urllib.parse.urlencode(query)}",
                ttl=1800)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            raise
        versions = sorted(
            (v for v in versions if v.get("status", "listed") == "listed" and loader in v["loaders"]
             and (any_game or game in v["game_versions"])),
            key=lambda v: v["date_published"], reverse=True)
        for kind in ("release", "beta"):
            for version in versions:
                if version["version_type"] == kind:
                    return version
        return None

    def pinned(self, base, project):
        """The server's own version of a mod that is optional for players, so both sides match."""
        version_id = base["pinned"].get(project)
        return self.modrinth("version/" + urllib.parse.quote(version_id, safe=""), ttl=86400) if version_id else None

    def projects(self, ids):
        ids = sorted(set(ids))
        if not ids:
            return {}
        data = self.modrinth("projects?" + urllib.parse.urlencode({"ids": json.dumps(ids)}), ttl=86400)
        return {key: p for p in data for key in (p["id"], p["slug"])}

    def fabric_loader(self, game):
        loaders = [v for v in self.fetch.json(FABRIC_META + urllib.parse.quote(game), 3600)
                   if v["loader"]["stable"]]
        if not loaders:
            raise PortalError(f"Fabric has no stable loader for Minecraft {game}")
        return loaders[0]["loader"]["version"]

    # Base packs --------------------------------------------------------------

    def _feed_key(self, name):
        """What a server last published to the feed; it rewrites the file when it updates."""
        try:
            stat = (self.feed / name).stat()
        except FileNotFoundError:
            raise PortalError("The server hasn't published its release yet. It does on its next start.")
        return (name, stat.st_mtime_ns, stat.st_size)

    def base(self, server):
        source = server["source"]
        kind = source["type"]
        if kind == "matcha-feed":
            key = self._feed_key(source["path"])
        elif kind == "mrpack":
            key = self._feed_key(source["path"]) if "path" in source else source["url"]
        elif kind == "vanilla":
            key = self._feed_key(source["feed"]) if "feed" in source else source["minecraft"]
        else:
            raise ValueError(f"Unknown source type {kind}")
        cached = self._bases.get(server["id"])
        if cached and cached[0] == key:
            return cached[1]
        build = {"matcha-feed": self._feed_base, "mrpack": self._mrpack_base, "vanilla": self._vanilla_base}
        base = build[kind](server)
        self._bases[server["id"]] = (key, base)
        return base

    def _lookup(self, ids):
        try:
            return self.projects(ids)
        except (OSError, ValueError, PortalError) as error:
            log(f"Modrinth project lookup failed: {error}")
            return {}

    def _feed_base(self, server):
        release = json.loads((self.feed / server["source"]["path"]).read_text())
        jars = [a for a in release["artifacts"] if a["file"]["filename"].endswith(".jar")]
        info = self._lookup(a["project"] for a in jars)
        optional = set(release.get("client_optional", []))
        files, mods, server_mods, supported, projects, pinned = [], [], [], [], set(), {}
        for artifact in jars:
            project = info.get(artifact["project"])
            entry = (describe(project, version=artifact["version"]) if project
                     else {"name": artifact["file"]["filename"], "version": artifact["version"]})
            if artifact["project"] in optional:
                # Players add these as add-ons, matched to the server's exact version.
                supported.append(entry)
                pinned[artifact["project"]] = artifact["id"]
                if project:
                    pinned[project["slug"]] = artifact["id"]
                continue
            if project and project.get("client_side") == "unsupported":
                server_mods.append(entry)
                continue
            files.append(pack_file("mods/" + safe_name(artifact["file"]["filename"]), artifact["file"]))
            projects.add(artifact["project"])
            mods.append(entry)
        extras = [{"label": "Datapack", "value": release["datapack"]}]
        if release.get("resource_pack"):
            extras.append({"label": "Resource pack", "value": release["resource_pack"]["filename"]
                           + " (sent by the server when you join)"})
        return {
            "minecraft": release["minecraft"], "loader": "fabric", "addon_loader": "fabric",
            "loader_version": release["fabric_loader"],
            "dependencies": {"minecraft": release["minecraft"], "fabric-loader": release["fabric_loader"]},
            "version": f"{release['minecraft']}-{release['datapack']}",
            "files": files, "projects": projects, "mods": mods, "server_mods": server_mods,
            "supported": supported, "pinned": pinned, "extras": extras, "archive": None,
        }

    def _mrpack(self, url):
        path = self.cache / ("mrpack-" + hashlib.sha256(url.encode()).hexdigest()[:24] + ".mrpack")
        with self._download:
            if not path.exists():
                log(f"Downloading {url}")
                data = self.fetch.bytes(url, MAX_MRPACK)
                with zipfile.ZipFile(io.BytesIO(data)) as archive:
                    if archive.testzip() is not None:
                        raise PortalError("The server's modpack download is corrupt")
                self.cache.mkdir(parents=True, exist_ok=True)
                partial = path.with_suffix(".partial")
                partial.write_bytes(data)
                partial.replace(path)
        return path

    def _feed_mrpack(self, server):
        """A private copy of the published pack, so replacing it never changes an archive in use."""
        data = (self.feed / server["source"]["path"]).read_bytes()
        prefix = f"mrpack-{server['id']}-"
        path = self.cache / (prefix + hashlib.sha256(data).hexdigest()[:24] + ".mrpack")
        with self._download:
            if not path.exists():
                try:
                    with zipfile.ZipFile(io.BytesIO(data)) as archive:
                        if archive.testzip() is not None:
                            raise zipfile.BadZipFile
                except zipfile.BadZipFile:
                    raise PortalError("The server's published modpack is corrupt")
                self.cache.mkdir(parents=True, exist_ok=True)
                partial = path.with_suffix(".partial")
                partial.write_bytes(data)
                partial.replace(path)
                # Builds still reading a superseded pack get an hour to finish.
                for old in self.cache.glob(prefix + "*.mrpack"):
                    if old != path and time.time() - old.stat().st_mtime > 3600:
                        old.unlink(missing_ok=True)
        return path

    def _mrpack_base(self, server):
        source = server["source"]
        path = self._feed_mrpack(server) if "path" in source else self._mrpack(source["url"])
        with zipfile.ZipFile(path) as archive:
            index = json.loads(archive.read("modrinth.index.json"))
            names = archive.namelist()
        dependencies = dict(index["dependencies"])
        loader = next((LOADER_KEYS[k] for k in dependencies if k in LOADER_KEYS), None)
        files, projects, client, server_only, extras = [], set(), [], [], []
        for entry in index["files"]:
            match = next((CDN_PROJECT.match(d) for d in entry["downloads"] if CDN_PROJECT.match(d)), None)
            if entry.get("env", {}).get("client") == "unsupported":
                server_only.append((entry, match.group(1) if match else None))
                continue
            files.append(entry)
            if match:
                projects.add(match.group(1))
            client.append((entry, match.group(1) if match else None))
        info = self._lookup(p for _, p in client + server_only if p)

        def entry_info(entry, project):
            name = PurePosixPath(entry["path"]).name
            return describe(info[project], file=name) if project in info else {"name": name}

        mods = []
        for entry, project in client:
            folder = PurePosixPath(entry["path"]).parts[0]
            if folder == "mods":
                mods.append(entry_info(entry, project))
            else:
                extras.append({"label": folder.capitalize(), "value": PurePosixPath(entry["path"]).name})
        for name in names:
            path_ = PurePosixPath(name)
            if safe_override(name) and path_.parent.name == "mods" and name.endswith(".jar"):
                mods.append({"name": path_.name, "summary": "Bundled in the modpack"})
        return {
            "minecraft": dependencies["minecraft"], "loader": loader, "addon_loader": loader,
            "loader_version": next((dependencies[k] for k in dependencies if k in LOADER_KEYS), None),
            "dependencies": dependencies, "version": index.get("versionId", dependencies["minecraft"]),
            "pack_name": index.get("name"), "files": files, "projects": projects, "mods": mods,
            "server_mods": [entry_info(e, p) for e, p in server_only], "supported": [], "pinned": {},
            "extras": extras, "archive": path,
        }

    def _vanilla_base(self, server):
        source = server["source"]
        if "feed" in source:
            game = json.loads((self.feed / source["feed"]).read_text())["minecraft"]
        else:
            game = source["minecraft"]
        return {
            "minecraft": game, "loader": None, "addon_loader": source["addon_loader"],
            "loader_version": None, "dependencies": {"minecraft": game},
            "version": game, "files": [], "projects": set(), "mods": [],
            "server_mods": [], "supported": [], "pinned": {}, "extras": [], "archive": None,
        }

    # Live status ------------------------------------------------------------

    def status(self, server, max_age=STATUS_TTL):
        with self._locks[server["id"]]:
            cached = self._status.get(server["id"])
            if cached and time.monotonic() - cached[0] < max_age:
                return cached[1]
            result = self._probe(server)
            self._status[server["id"]] = (time.monotonic(), result)
            return result

    def _probe(self, server):
        result = {"online": False, "state": "offline", "motd_html": "", "motd_text": "", "version": None,
                  "protocol": None, "players": {"online": 0, "max": 0, "list": []}, "software": None,
                  "plugins": [], "favicon": None, "checked": int(time.time())}
        try:
            slp = self.ping(server["internal"], server["port"])
        except (OSError, ValueError) as error:
            log(f"{server['id']}: status ping failed: {error}")
            try:
                info = self.docker(server.get("container", server["internal"]))
            except (OSError, ValueError) as docker_error:
                log(f"{server['id']}: container lookup failed: {docker_error}")
                info = None
            result["state"] = container_state(info)
            return result
        players = slp.get("players") or {}
        sample = [p.get("name", "") for p in players.get("sample") or []]
        result.update({
            "online": True,
            "state": "online",
            "motd_html": motd_html(slp.get("description", "")),
            "motd_text": motd_text(slp.get("description", "")),
            "version": (slp.get("version") or {}).get("name"),
            "protocol": (slp.get("version") or {}).get("protocol"),
            "players": {"online": players.get("online", 0), "max": players.get("max", 0),
                        "list": [n for n in sample if USERNAME.fullmatch(n)]},
        })
        favicon = slp.get("favicon") or ""
        if favicon.startswith("data:image/png;base64,"):
            try:
                png = base64.b64decode(favicon.split(",", 1)[1], validate=True)
            except ValueError:
                png = b""
            if png.startswith(b"\x89PNG\r\n\x1a\n") and len(png) < 256 * 1024:
                result["favicon"] = png
                self._remember_icon(server, png)
        try:
            stat, names = self.query(server["internal"], server.get("query_port", server["port"]))
        except (OSError, ValueError) as error:
            log(f"{server['id']}: query failed: {error}")
        else:
            valid = [n for n in names if USERNAME.fullmatch(n)]
            if valid or not result["players"]["list"]:
                result["players"]["list"] = valid
            result["software"], result["plugins"] = parse_plugins(stat.get("plugins"))
        return result

    def _remember_icon(self, server, png):
        path = self.cache / f"icon-{server['id']}.png"
        try:
            if not path.exists() or path.read_bytes() != png:
                self.cache.mkdir(parents=True, exist_ok=True)
                partial = path.with_suffix(".partial")
                partial.write_bytes(png)
                partial.replace(path)
        except OSError as error:
            log(f"Could not cache {server['id']} icon: {error}")

    def icon(self, server):
        live = self.status(server).get("favicon")
        if live:
            return live
        for path in (self.cache / f"icon-{server['id']}.png", server.get("icon")):
            try:
                if path and Path(path).exists():
                    return Path(path).read_bytes()
            except OSError as error:
                log(f"{server['id']}: icon unreadable: {error}")
        return None

    def public_status(self, server):
        return {k: v for k, v in self.status(server).items() if k != "favicon"}

    def worlds(self, server):
        path = server.get("worlds")
        if not path:
            return []
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [{
            "name": world.get("alias", key), "command": "/" + key,
            "areas": [a["name"] for a in world.get("areas", []) if a.get("name")],
            "places": [{"command": "/" + name, "label": p.get("label", name)}
                       for name, p in world.get("places", {}).items()],
            "first": key == data.get("first_spawn"),
        } for key, world in data.get("worlds", {}).items()]

    # Add-ons -------------------------------------------------------------------

    def allowed(self, server, kind):
        catalog = self.config[kind]
        chosen = server.get(kind, [])
        ids = list(catalog) if chosen == "*" else [i for i in chosen if i in catalog]
        return [i for i in ids if i not in server.get("exclude", [])]

    def addon_options(self, server):
        base = self.base(server)
        loader, game = base["addon_loader"], base["minecraft"]
        addon_ids, shader_ids = self.allowed(server, "addons"), self.allowed(server, "shaders")

        def check(job):
            kind, ident = job
            try:
                if kind == "shader":
                    version = self.latest(ident, "iris", game)
                    return (version, False) if version else (self.latest(ident, "iris", game, any_game=True), True)
                return self.pinned(base, ident) or self.latest(ident, loader, game), False
            except (OSError, ValueError) as error:
                log(f"Add-on lookup {ident} failed: {error}")
                return None, False

        jobs = [("addon", a) for a in addon_ids] + [("shader", s) for s in shader_ids]
        if shader_ids:
            jobs.append(("addon", "iris"))
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            results = dict(zip(jobs, pool.map(check, jobs)))
        info = self._lookup(v["project_id"] for v, _ in results.values() if v)
        iris_ready = bool(results.get(("addon", "iris"), (None, False))[0])

        def option(ident, entry, version, untagged=False, shader=False):
            project = info.get(version["project_id"]) if version else None
            extra = {"preview": preview(project)} if shader else {}
            return {
                **extra,
                "id": ident, "name": entry["name"], "summary": entry["summary"],
                "group": entry.get("group"), "heavy": bool(entry.get("heavy") or shader),
                "exclusive": entry.get("exclusive"),
                "server": not shader and (ident in base["pinned"] or ident in server.get("server_supports", [])),
                "available": bool(version) and (not shader or iris_ready),
                "included": bool(version) and version["project_id"] in base["projects"],
                "version": version["version_number"] if version else None,
                "untagged": untagged,
                "icon": project.get("icon_url") if project else None,
                "url": describe(project)["url"] if project else None,
            }

        addons = [option(a, self.config["addons"][a], *results[("addon", a)]) for a in addon_ids]
        shaders = [option(s, self.config["shaders"][s], results[("shader", s)][0],
                          results[("shader", s)][1], shader=True) for s in shader_ids]
        usable = {a["id"] for a in addons if a["available"] and not a["included"]}
        presets = {name: [a for a in ids if a in usable] for name, ids in self.config["presets"].items()}
        presets["recommended"] = [a for a in server.get("recommended", []) if a in usable]
        return {
            "minecraft": game, "loader": loader, "groups": self.config["groups"], "addons": addons,
            "shaders": shaders, "presets": presets, "memory": server.get("memory", {}),
        }

    def resolve(self, server, base, addon_ids, shader_ids=()):
        """Pick Modrinth versions for the add-ons, their required dependencies and the shaders."""
        loader, game = base["addon_loader"], base["minecraft"]
        have = set(base["projects"])
        chosen = {}
        queue = [("project", a, self.config["addons"][a]["name"]) for a in addon_ids]
        if shader_ids:
            queue.append(("project", "iris", "Iris"))
        steps = 0
        while queue:
            steps += 1
            if steps > 200:
                raise PortalError("Too many dependencies to resolve")
            kind, ref, label = queue.pop(0)
            if ref in have or ref in chosen:
                continue
            version = None
            if kind == "version":
                candidate = self.modrinth("version/" + urllib.parse.quote(ref, safe=""), ttl=86400)
                if loader in candidate["loaders"] and game in candidate["game_versions"]:
                    version = candidate
                else:
                    ref = candidate["project_id"]
                    if ref in have or ref in chosen:
                        continue
            if version is None:
                version = self.pinned(base, ref) or self.latest(ref, loader, game)
            if version is None:
                raise PortalError(f"{label} has no {loader} build for Minecraft {game}")
            project = version["project_id"]
            if project in have or project in chosen:
                continue
            chosen[project] = version
            for dependency in version.get("dependencies", []):
                target = dependency.get("project_id")
                if dependency["dependency_type"] != "required" or not target:
                    continue
                if target in have or target in chosen:
                    continue
                if dependency.get("version_id"):
                    queue.append(("version", dependency["version_id"], f"A dependency of {version['name']}"))
                else:
                    queue.append(("project", target, f"A dependency of {version['name']}"))
        everything = have | set(chosen)
        for version in chosen.values():
            for dependency in version.get("dependencies", []):
                if dependency["dependency_type"] == "incompatible" and dependency.get("project_id") in everything:
                    raise PortalError(f"{version['name']} doesn't work with one of the other mods you picked")
        shaders = []
        for shader_id in shader_ids:
            shader = (self.latest(shader_id, "iris", game)
                      or self.latest(shader_id, "iris", game, any_game=True))
            if not shader:
                raise PortalError(f"{self.config['shaders'][shader_id]['name']} has no Iris download")
            shaders.append(shader)
        return list(chosen.values()), shaders

    def parse_choice(self, server, addons, shaders=""):
        allowed = set(self.allowed(server, "addons"))
        picked = sorted({a for a in (addons or "").split(",") if a})
        unknown = [a for a in picked if a not in allowed]
        if unknown:
            raise PortalError(f"Unknown add-ons: {', '.join(unknown)}")
        groups = [self.config["addons"][a].get("exclusive") for a in picked]
        groups = [g for g in groups if g]
        if len(groups) != len(set(groups)):
            raise PortalError("Pick only one zoom mod")
        # Order matters for shaders: the first one starts switched on.
        shaders = list(dict.fromkeys(s for s in (shaders or "").split(",") if s))
        unknown = [s for s in shaders if s not in self.allowed(server, "shaders")]
        if unknown:
            raise PortalError(f"Unknown shaders: {', '.join(unknown)}")
        return picked, shaders

    def build(self, server, addons=(), shaders=()):
        base = self.base(server)
        versions, shader_versions = self.resolve(server, base, addons, shaders)
        dependencies = dict(base["dependencies"])
        if base["loader"] is None and (versions or shader_versions):
            dependencies["fabric-loader"] = self.fabric_loader(base["minecraft"])
        files = list(base["files"])
        paths = {f["path"] for f in files}
        for version in versions:
            file = primary_file(version)
            path = "mods/" + safe_name(file["filename"])
            if path not in paths:
                files.append(pack_file(path, file))
                paths.add(path)
        own = {}
        for number, shader_version in enumerate(shader_versions):
            file = primary_file(shader_version)
            filename = safe_name(file["filename"])
            if "shaderpacks/" + filename in paths:
                continue
            files.append(pack_file("shaderpacks/" + filename, file))
            paths.add("shaderpacks/" + filename)
            if number == 0:
                own["overrides/config/iris.properties"] = (
                    f"enableShaders=true\nshaderPack={filename}\n").encode()
        icon = self.icon(server)
        own["overrides/servers.dat"] = servers_dat([{
            "name": server["name"], "ip": server["address"],
            "icon": base64.b64encode(icon).decode() if icon else None,
        }])
        if icon:
            own["icon.png"] = icon
        extras = [self.config["addons"][a]["name"] for a in addons]
        extras += [self.config["shaders"][s]["name"] for s in shaders]
        index = {
            "formatVersion": 1, "game": "minecraft",
            "versionId": base["version"] + ("+custom" if extras else ""),
            "name": server["name"],
            "summary": f"{server['address']}: {server['tagline']}"
                       + (f". Extras: {', '.join(extras)}" if extras else ""),
            "files": files, "dependencies": dependencies,
        }
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("modrinth.index.json", json.dumps(index, indent=2, ensure_ascii=False))
            for name, data in own.items():
                archive.writestr(name, data, zipfile.ZIP_STORED if name.endswith(STORED) else zipfile.ZIP_DEFLATED)
            if base["archive"]:
                skip = set(own) | {"overrides/icon.png", "client-overrides/icon.png",
                                   "client-overrides/servers.dat"}
                if shader_versions:
                    skip.add("client-overrides/config/iris.properties")
                with zipfile.ZipFile(base["archive"]) as source:
                    for item in source.infolist():
                        if item.is_dir() or item.filename in skip or not safe_override(item.filename):
                            continue
                        archive.writestr(item.filename, source.read(item),
                                         zipfile.ZIP_STORED if item.filename.endswith(STORED)
                                         else zipfile.ZIP_DEFLATED)
        filename = re.sub(r"[^A-Za-z0-9 ._-]+", "", server["name"]).strip() or server["id"]
        return filename + ".mrpack", buffer.getvalue()


# --- HTML -----------------------------------------------------------------------

def esc(value):
    return html.escape(str(value), quote=True)


def static_version():
    digest = hashlib.sha256()
    for path in sorted((HERE / "static").glob("*")):
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def layout(title, body, data, description=""):
    version = static_version()
    payload = json.dumps(data).replace("<", "\\u003c")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<meta name="theme-color" content="#2a0a4f">
{f'<link rel="icon" href="/{esc(data["server"])}/icon.png">' if data.get("server") else f'<link rel="icon" href="/static/favicon.svg?v={version}" type="image/svg+xml">'}
<link rel="preload" href="/static/monocraft.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/static/portal.css?v={version}">
<script src="/static/portal.js?v={version}" defer></script>
</head>
<body>
<canvas class="end-portal" aria-hidden="true"></canvas>
{body}
<script type="application/json" id="portal-data">{payload}</script>
</body>
</html>
"""


def status_badge(status):
    state = status["state"]
    return f'<span class="badge {state}" id="badge">{STATE_LABELS[state]}</span>'


PING_DETAILS = {**STATE_DETAILS, "online": "Pinging…", "offline": "Can't connect to server"}


def ping_bars(status):
    state = status["state"]
    label = STATE_LABELS[state] if state == "online" else STATE_DETAILS[state]
    return (f'<span class="ping {state}" role="img" aria-label="{esc(label)}">'
            f'<i></i><i></i><i></i><i></i><i></i>'
            f'<span class="tooltip" aria-hidden="true"><strong>{STATE_LABELS[state]}</strong>'
            f'<span class="eye-count">{esc(PING_DETAILS[state])}</span></span></span>')


def short_count(status):
    players = status["players"]
    return f"{players['online']}/{players['max']}" if status["online"] else STATE_LABELS[status["state"]]


def player_count(status):
    players = status["players"]
    return f"{players['online']} / {players['max']} players" if status["online"] else STATE_DETAILS[status["state"]]


def player_items(status):
    names = status["players"]["list"]
    if not names:
        return '<li class="muted">Nobody is online.</li>' if status["online"] else '<li class="muted">—</li>'
    return "".join(
        f'<li><img src="https://mc-heads.net/avatar/{esc(n)}/32" alt="" width="32" height="32" loading="lazy">'
        f'<span>{esc(n)}</span></li>' for n in names)


def mod_items(mods):
    items = []
    for mod in mods:
        icon = (f'<img src="{esc(mod["icon"])}" alt="" width="32" height="32" loading="lazy">'
                if mod.get("icon") else '<span class="noicon"></span>')
        name = (f'<a href="{esc(mod["url"])}" rel="noopener">{esc(mod["name"])}</a>'
                if mod.get("url") else esc(mod["name"]))
        version = f' <span class="muted">{esc(mod["version"])}</span>' if mod.get("version") else ""
        summary = f'<small>{esc(mod["summary"])}</small>' if mod.get("summary") else ""
        items.append(f"<li>{icon}<div>{name}{version}{summary}</div></li>")
    return "".join(items)


def server_page(portal, server):
    status = portal.public_status(server)
    try:
        base, pack_error = portal.base(server), None
    except (OSError, ValueError, KeyError, PortalError, zipfile.BadZipFile) as error:
        base, pack_error = None, str(error) if isinstance(error, PortalError) else "The modpack is unavailable right now."
        log(f"{server['id']}: base pack failed: {error}")
    game = base["minecraft"] if base else (status.get("version") or "?")
    index = portal.config.get("index_hosts", [])
    home = f'<a href="https://{esc(index[0])}/">← All servers</a>' if index else ""
    notes = "".join(f"<li>{esc(n)}</li>" for n in server.get("notes", []))
    links = " · ".join(f'<a href="{esc(link["url"])}" rel="noopener">{esc(link["label"])}</a>'
                       for link in server.get("links", []))
    loader = ""
    if base and base["loader"]:
        name = LOADER_NAMES.get(base["loader"], base["loader"])
        loader = f" with {esc(name)} {esc(base.get('loader_version') or '')}".rstrip()
    content = [f'<p>{esc(server["description"])}</p>']
    if base and base["mods"]:
        content.append(f'<h3>Mods in the pack</h3><ul class="mods">{mod_items(base["mods"])}</ul>')
    if base and base["server_mods"]:
        content.append(f'<h3>Server-only mods</h3><ul class="mods">{mod_items(base["server_mods"])}</ul>')
    if base and base["supported"]:
        content.append('<h3>Also on the server</h3><p class="muted">Optional for you. Add them below and '
                       'they match the server\'s version.</p>'
                       f'<ul class="mods">{mod_items(base["supported"])}</ul>')
    if base and base["extras"]:
        content.append("<dl class=\"extras\">" + "".join(
            f"<dt>{esc(e['label'])}</dt><dd>{esc(e['value'])}</dd>" for e in base["extras"]) + "</dl>")
    content.append(f'<div id="plugins"{"" if status["plugins"] else " hidden"}><h3>Plugins</h3>'
                   f'<p class="muted" id="software">{esc(status["software"] or "")}</p>'
                   f'<ul class="chips" id="plugin-list">'
                   + "".join(f"<li>{esc(p)}</li>" for p in status["plugins"]) + "</ul></div>")
    worlds = portal.worlds(server)
    if worlds:
        rows = []
        for world in worlds:
            start = ' <span class="muted">(you start here)</span>' if world["first"] else ""
            places = ""
            if world["places"]:
                places = "<small>Landmarks: " + ", ".join(
                    f'<code>{esc(p["command"])}</code> {esc(p["label"])}' for p in world["places"]) + "</small>"
            rows.append(f'<li><div><strong>{esc(world["name"])}</strong> <code>{esc(world["command"])}</code>'
                        f'{start}<small>{esc("; ".join(world["areas"]))}</small>{places}</div></li>')
        rows = "".join(rows)
        content.append(f'<h3>Worlds</h3><p class="muted">Type a city\'s command to go there. '
                       f'<code>/cities</code> lists the cities and <code>/places</code> lists every shortcut. '
                       f'A landmark command takes everyone online along, so tours stay together.</p>'
                       f'<ul class="worlds">{rows}</ul>')
    memory = server.get("memory", {})
    pack = (f'<p class="error">{esc(pack_error)}</p>' if pack_error else f"""
<form id="pack-form" class="pack-form">
  <div class="pack-bar">
    <div class="actions">
      <a class="button primary" id="download" href="/{esc(server['id'])}/pack.mrpack">Download for Prism Launcher</a>
      <button type="button" id="copy-import">Copy import link</button>
      <span class="muted" id="pack-summary">Just the server</span>
    </div>
    <p class="memory" id="memory">Give the game <strong id="memory-gb">{esc(memory.get("base", 4))} GB</strong> of memory<span id="memory-why"></span>.
      <span id="memory-note">{esc(memory.get("note", ""))}</span></p>
  </div>
  <p class="import"><code id="import-url">/{esc(server['id'])}/pack.mrpack</code></p>
  <p class="error" id="pack-error" hidden></p>
  <div id="addon-area"{' hidden' if not (portal.allowed(server, 'addons') or portal.allowed(server, 'shaders')) else ''}>
    <p class="presets" id="presets">Start from:
      <button type="button" data-preset="none">Just the server</button>
      <button type="button" data-preset="recommended">Recommended</button>
      <button type="button" data-preset="performance">Performance</button>
      <button type="button" data-preset="visual">Performance and looks</button>
    </p>
    <div id="addons"><p class="muted">Checking Modrinth for add-ons…</p></div>
    <fieldset id="shaders" hidden><legend>Shaders</legend>
      <p class="muted span">Tick as many as you like. Iris, the mod that runs them, comes with them. The first one you
        tick starts switched on; change packs in Options → Video Settings → Shader Packs.</p>
      <div class="shader-pick span">
        <div id="shader-list"></div>
        <figure id="shader-preview" hidden><img alt="" loading="lazy"><figcaption></figcaption></figure>
      </div>
    </fieldset>
  </div>
</form>""")
    body = f"""
<header class="hero">
  <div class="frame eye big"><img class="logo eye-icon" src="/{esc(server['id'])}/icon.png" alt="" width="64" height="64"></div>
  <div class="hero-text">
    <nav class="crumbs">{home}</nav>
    <h1>{esc(server['name'])}</h1>
    <p class="tagline">{esc(server['tagline'])}</p>
    <div class="motd" id="motd">{status['motd_html']}</div>
    <p class="status-line">{status_badge(status)} <span id="player-count">{esc(player_count(status))}</span>
      · <span id="version">Minecraft {esc(status.get('version') or game)}</span></p>
    {'<p><a class="button" href="#pack">Set up in Prism Launcher ↓</a></p>' if not pack_error else ''}
  </div>
</header>
<main class="grid">
  <section class="card panel join">
    <h2>Join</h2>
    <div class="address"><code>{esc(server['address'])}</code>
      <button type="button" data-copy="{esc(server['address'])}">Copy address</button></div>
    <p>In Minecraft: Java Edition {esc(game)}{loader}, open Multiplayer → Add Server and paste the address. No port needed.</p>
    <ul class="notes">{notes}</ul>
    <p class="links">{links}</p>
  </section>
  <section class="card panel">
    <h2>Players online</h2>
    <ul class="players" id="player-list">{player_items(status)}</ul>
  </section>
  <section class="card panel wide">
    <h2>What's on the server</h2>
    {''.join(content)}
  </section>
  <section class="card panel wide" id="pack">
    <h2>Get it in Prism Launcher</h2>
    <p>One file sets up a Prism Launcher instance with the right Minecraft version, the server's mods, its icon,
      and the server already in your Multiplayer list. Add extras if you like; they come from Modrinth.</p>
    {pack}
    <ol class="steps">
      <li>Install <a href="https://prismlauncher.org/download/" rel="noopener">Prism Launcher</a> and add your Microsoft account.</li>
      <li>Click <strong>Add Instance → Import</strong>, then pick the downloaded file or paste the import link.</li>
      <li>Edit the instance → <strong>Settings → Java</strong> and set the maximum memory as above. A pack can't set this for you.</li>
      <li id="dh-tip" hidden>For Distant Horizons, also tick <strong>JVM arguments</strong> there and add
        <code>-XX:+UseZGC</code> <button type="button" data-copy="-XX:+UseZGC">Copy</button> to stop stutter. In game, set
        <strong>Options → Video Settings → Render Distance</strong> to 8; Distant Horizons draws everything further out.</li>
      <li>Launch it, open <strong>Multiplayer</strong> and join <strong>{esc(server['name'])}</strong>.</li>
    </ol>
    <p class="muted">The Modrinth App and other launchers that open .mrpack files work too. To update, download the pack again and import it as a new instance; copy <code>saves</code>, <code>screenshots</code> and settings across if you want them.</p>
  </section>
</main>
<footer><a href="https://modrinth.com/" rel="noopener">Mods from Modrinth</a> · player heads from mc-heads.net ·
  <a href="/static/monocraft-OFL.txt">Monocraft font</a> (OFL)</footer>
"""
    data = {"page": "server", "server": server["id"], "memory": memory, "version": portal.version}
    return layout(f"{server['name']} · Minecraft server", body, data,
                  description=f"{server['tagline']}. Join at {server['address']}.")


RING = [(1, 2), (1, 3), (1, 4), (2, 5), (3, 5), (4, 5), (5, 4), (5, 3), (5, 2), (4, 1), (3, 1), (2, 1)]


def index_page(portal):
    servers = list(portal.servers.values())
    with concurrent.futures.ThreadPoolExecutor(len(servers) or 1) as pool:
        statuses = list(pool.map(portal.public_status, servers))
    # The servers are the eyes of ender, spread evenly around the twelve frame blocks from the top.
    eyes = {(1 + round(i * len(RING) / len(servers))) % len(RING): pair
            for i, pair in enumerate(zip(servers[:len(RING)], statuses))}
    frames = []
    for slot, (row, column) in enumerate(RING):
        place = f'style="grid-row:{row};grid-column:{column}"'
        if slot not in eyes:
            frames.append(f'<span class="frame" {place}></span>')
            continue
        server, status = eyes[slot]
        frames.append(f"""
<a class="frame eye{'' if status['online'] else ' down'}" {place} href="https://{esc(server['hosts'][0])}/" data-eye="{esc(server['id'])}">
  <img class="logo eye-icon" src="/{esc(server['id'])}/icon.png" alt="" width="64" height="64">
  <span class="tooltip"><strong>{esc(server['name'])}</strong><span class="eye-count">{esc(player_count(status))}</span></span>
</a>""")
    rows = []
    for server, status in zip(servers, statuses):
        rows.append(f"""
<a class="server-row panel" href="https://{esc(server['hosts'][0])}/" data-server="{esc(server['id'])}">
  <img class="logo row-icon" src="/{esc(server['id'])}/icon.png" alt="" width="64" height="64">
  <div class="row-main">
    <div class="row-head"><h2>{esc(server['name'])}</h2>
      <span class="row-status"><span class="count">{esc(short_count(status))}</span>{ping_bars(status)}</span></div>
    <div class="motd">{status['motd_html']}</div>
    <p class="row-meta">{esc(server['tagline'])} · <code>{esc(server['address'])}</code></p>
  </div>
</a>""")
    body = f"""
<header class="title"><h1>{esc(portal.config['title'])}</h1>
<p class="tagline">Step through an eye for its address, who's on and a one-click Prism Launcher pack.</p></header>
<nav class="ring" aria-label="Servers">
  <canvas class="portal-core" aria-hidden="true"></canvas>
  <a class="core-link" tabindex="-1" aria-hidden="true">
    <img class="core-icon" alt="" width="64" height="64"><span class="core-name"></span><span class="core-enter">Enter ▸</span>
  </a>
  {''.join(frames)}
</nav>
<main class="server-list">{''.join(rows)}</main>
<footer><a href="https://modrinth.com/" rel="noopener">Mods from Modrinth</a> ·
  <a href="/static/monocraft-OFL.txt">Monocraft font</a> (OFL)</footer>
"""
    return layout(portal.config["title"], body, {"page": "index"}, description="Minecraft servers at danteb.com")


# --- HTTP server ------------------------------------------------------------------

STATIC_TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8", ".svg": "image/svg+xml"}
CSP = ("default-src 'self'; img-src 'self' data: https://mc-heads.net https://cdn.modrinth.com; "
       "style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")


class Handler(BaseHTTPRequestHandler):
    portal = None
    server_version = "minecraft-portal"
    sys_version = ""

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        path = url.path
        host = (self.headers.get("Host") or "").lower()
        host = host[1:].split("]")[0] if host.startswith("[") else host.split(":")[0]
        portal = self.portal
        try:
            if path == "/healthz":
                return self.send(200, b"ok\n", "text/plain; charset=utf-8")
            if path.startswith("/static/"):
                return self.static(path[len("/static/"):])
            if path == "/":
                server_id = portal.by_host.get(host.rstrip("."))
                if server_id:
                    return self.html(server_page(portal, portal.servers[server_id]))
                return self.html(index_page(portal))
            match = re.fullmatch(r"/([a-z0-9-]+)/?", path)
            if match and match.group(1) in portal.servers:
                return self.html(server_page(portal, portal.servers[match.group(1)]))
            match = re.fullmatch(r"/api/([a-z0-9-]+)/(status|addons)", path)
            if match and match.group(1) in portal.servers:
                server = portal.servers[match.group(1)]
                if match.group(2) == "status":
                    return self.json(portal.public_status(server), cache="no-store")
                try:
                    return self.json(portal.addon_options(server), cache="public, max-age=300")
                except PortalError as error:
                    return self.json({"error": str(error)}, code=503, cache="no-store")
                except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
                    log(f"{server['id']}: add-on lookup failed: {error!r}")
                    return self.json({"error": "Modrinth or the server's modpack is unreachable right now."},
                                     code=503, cache="no-store")
            match = re.fullmatch(r"/([a-z0-9-]+)/icon\.png", path)
            if match and match.group(1) in portal.servers:
                icon = portal.icon(portal.servers[match.group(1)])
                if not icon:
                    return self.send(404, b"No icon\n", "text/plain; charset=utf-8")
                return self.send(200, icon, "image/png", cache="public, max-age=300")
            match = re.fullmatch(r"/([a-z0-9-]+)/pack\.mrpack", path)
            if match and match.group(1) in portal.servers:
                return self.pack(portal.servers[match.group(1)], urllib.parse.parse_qs(url.query))
            return self.send(404, b"Not found\n", "text/plain; charset=utf-8")
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as error:  # keep serving; the error is logged for the operator
            log(f"Error serving {self.path}: {error!r}")
            try:
                self.send(500, b"Something went wrong\n", "text/plain; charset=utf-8")
            except OSError:
                pass

    def pack(self, server, query):
        try:
            addons, shaders = self.portal.parse_choice(
                server, ",".join(query.get("addons", [])),
                ",".join(query.get("shaders", []) + query.get("shader", [])))
        except PortalError as error:
            return self.send(400, f"{error}\n".encode(), "text/plain; charset=utf-8")
        if not self.portal.builds.acquire(timeout=60):
            return self.send(503, b"Busy building other packs; try again in a minute\n", "text/plain; charset=utf-8")
        try:
            filename, data = self.portal.build(server, addons, shaders)
        except PortalError as error:
            return self.send(502, f"{error}\n".encode(), "text/plain; charset=utf-8")
        except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
            log(f"{server['id']}: pack build failed: {error!r}")
            return self.send(502, b"Couldn't build the pack right now; Modrinth or the server may be down.\n",
                             "text/plain; charset=utf-8")
        finally:
            self.portal.builds.release()
        quoted = urllib.parse.quote(filename)
        return self.send(200, data, "application/x-modrinth-modpack+zip", cache="no-store", headers={
            "Content-Disposition": f"attachment; filename=\"{filename}\"; filename*=UTF-8''{quoted}"})

    def static(self, name):
        path = HERE / "static" / name
        if "/" in name or path.suffix not in STATIC_TYPES or not path.is_file():
            return self.send(404, b"Not found\n", "text/plain; charset=utf-8")
        return self.send(200, path.read_bytes(), STATIC_TYPES[path.suffix], cache="public, max-age=86400")

    def html(self, text):
        return self.send(200, text.encode("utf-8"), "text/html; charset=utf-8", cache="no-cache")

    def json(self, value, code=200, cache="no-store"):
        return self.send(code, json.dumps(value).encode(), "application/json", cache=cache)

    def send(self, code, body, content_type, cache="no-store", headers=None):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Content-Security-Policy", CSP)
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def log_message(self, fmt, *args):
        log(f"{self.command} {urllib.parse.urlsplit(self.path).path} {args[1] if len(args) > 1 else ''}")


class DualStackServer(ThreadingHTTPServer):
    address_family = socket.AF_INET6
    daemon_threads = True

    def server_bind(self):
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()


def warm(portal):
    for server in portal.servers.values():
        try:
            portal.status(server)
            portal.addon_options(server)
        except Exception as error:  # warming is best effort
            log(f"{server['id']}: warm-up failed: {error!r}")


def main():
    portal = Portal(load_config())
    Handler.portal = portal
    port = int(os.environ.get("PORT", "8080"))
    threading.Thread(target=warm, args=(portal,), daemon=True).start()
    log(f"Listening on port {port} for {', '.join(portal.servers)}")
    DualStackServer(("::", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
