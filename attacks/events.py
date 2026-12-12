"""Conservative source-specific parsers. Never retain raw messages or credentials."""

from datetime import datetime, timezone
import hashlib
import ipaddress
import json
import math
import re
import shlex
from urllib.parse import unquote


KINDS = {
    "endlessh_open": ("endlessh", "Stuck in Endlessh", "observed"),
    "endlessh_close": ("endlessh", "Left Endlessh", "observed"),
    "ssh_failure": ("ssh", "SSH authentication failed", "failure"),
    "ssh_accepted": ("ssh", "SSH login accepted", "accepted"),
    "ssh_accepted_unknown": ("ssh", "SSH accepted: unregistered credential", "accepted"),
    "ssh_disconnect": ("ssh", "SSH disconnected before login", "incomplete"),
    "ssh_probe": ("ssh", "Targeted real SSH port", "unclassified"),
    "ssh_ban": ("ssh", "Banned by fail2ban", "blocked"),
    "auth_failure": ("authelia", "Authelia sign-in failed", "failure"),
    "http_probe": ("web", "Suspicious web request", "suspected"),
    "http_recon": ("web", "Web reconnaissance", "suspected"),
    "http_denied": ("web", "HTTP access denied", "unclassified"),
    "service_connection": ("service", "Service connection", "unclassified"),
    "port_scan": ("service", "Port scan", "suspected"),
    "game_ping": ("service", "Server-list ping", "observed"),
    "game_join": ("service", "Game join attempt", "observed"),
    "game_exploit": ("service", "Game protocol exploit attempt", "suspected"),
    "plex_client": ("plex", "Plex client request", "observed"),
    "plex_reachability": ("plex", "Probable Plex remote-access check", "observed"),
    "plex_public": ("plex", "Public Plex endpoint request", "observed"),
    "plex_probe": ("plex", "Unauthenticated Plex request", "suspected"),
    "hytale_rejected": ("hytale", "Hytale identity token rejected", "failure"),
}
# Evidence of hostile intent, lowest first. A pure function of the kind, so history is covered at read time.
SEVERITIES = ("info", "low", "suspicious", "high", "critical")
SEVERITY = {
    "endlessh_open": "suspicious", "endlessh_close": "low",
    "ssh_failure": "high", "ssh_accepted": "info", "ssh_accepted_unknown": "critical",
    "ssh_disconnect": "suspicious", "ssh_probe": "suspicious", "ssh_ban": "high",
    "auth_failure": "high", "http_probe": "high", "http_recon": "suspicious", "http_denied": "low", "service_connection": "low",
    "port_scan": "low", "game_ping": "low", "game_join": "low", "game_exploit": "high",
    "plex_client": "info", "plex_reachability": "info", "plex_public": "low", "plex_probe": "suspicious",
    "hytale_rejected": "suspicious",
}
REASONS = {
    "endlessh_open": "Endlessh logged ACCEPT on the decoy SSH service; this does not establish a human attacker's intent.",
    "endlessh_close": "Endlessh logged CLOSE and the completed connection duration.",
    "ssh_failure": "sshd reported an invalid username or a rejected authentication attempt.",
    "ssh_accepted": "sshd accepted this credential. A recognized public key identifies the credential, not the person using it.",
    "ssh_accepted_unknown": "sshd accepted a credential absent from this dashboard's Nix-managed key registry. Runtime authorized_keys files or certificates may legitimately authorize it; investigate rather than assuming compromise.",
    "ssh_disconnect": "sshd logged a pre-authentication disconnect. This alone does not establish a rejection or an attempted authentication method.",
    "ssh_probe": "An inbound packet targeted the real SSH port, or sshd logged a failed protocol handshake. This does not prove a successful connection or login.",
    "ssh_ban": "The sshd fail2ban jail recorded a ban under its configured retry threshold.",
    "auth_failure": "Authelia explicitly logged an unsuccessful authentication attempt, not an ordinary login-page redirect.",
    "http_probe": "The request matches a known exploit, secrets-hunting, web-shell, traversal, exposed-debug or login-hunting pattern; the technique says which.",
    "http_recon": "The request identifies software rather than attacking it: a version file, readme, discovery endpoint or port-scanner probe.",
    "http_denied": "NPM returned HTTP 401, 403, or 429. This can be legitimate unauthenticated traffic.",
    "service_connection": "An inbound TCP connection or UDP datagram reached a configured service port and looked like an ordinary client, or predates protocol labels.",
    "port_scan": "The connection behaved like a scanner, not a client; the technique says how.",
    "game_ping": "The client's first bytes were a game server status query: for Minecraft the status handshake, legacy ping, GS4 query or Bedrock ping; for Hytale a HyQuery, OneQuery or Steam (A2S) query, which need plugins this server doesn't run, so Hytale drops them; for Satisfactory its Lightweight Query. Server lists, status sites, players' clients and server scanners all send these.",
    "game_join": "The client's first bytes were a Minecraft login. A whitelisted player joining looks the same; the server refuses anyone not on its whitelist. The player name is not stored.",
    "game_exploit": "The Minecraft login carried a Log4Shell JNDI lookup (CVE-2021-44228) in the player name. The name itself is not stored.",
    "plex_client": "Plex logged a request carrying a Plex token (or an in-progress streaming session). Looks like a signed-in client; this does not identify the person.",
    "plex_reachability": "Unauthenticated GET /identity from an AWS-published address range. Plex.tv checks remote access this way, but any AWS customer can send the same request, so this is an inference.",
    "plex_public": "A request without a token for an endpoint Plex serves publicly (/identity, the web app, or a streaming session). These expose no library data.",
    "plex_probe": "A request without a Plex token for a path that is not a public endpoint. Plex normally answers these 401 or 403; consistent with internet scanners, not evidence of access.",
    "hytale_rejected": "Hytale refused the client's identity token (invalidIdentityToken). The client was not a signed-in player: it may be a server-list poller, a scanner speaking the game protocol, or an outdated client.",
}
# Every port the router forwards (WAN port forwarding and the IPv6 firewall list the same ones),
# except 80/443 and 22, whose NPM and Endlessh logs record each visitor. A port added on the router
# belongs here too, and so needs a NixOS rebuild as well as a collector rebuild.
PORTS = {
    28: ("ssh", "SSH"), 2222: ("git", "Forgejo SSH"),
    32400: ("plex", "Plex"),
    36676: ("minecraft", "Minecraft Cities"), 36677: ("minecraft", "Minecraft Earth"),
    36678: ("minecraft", "Minecraft Matcha"),
    5205: ("hytale", "Hytale"), 7778: ("satisfactory", "Satisfactory"),
    29778: ("satisfactory", "Satisfactory messaging"),
    3478: ("calls", "Coturn TURN"), 5349: ("calls", "Coturn TURN over TLS"),
    7881: ("calls", "LiveKit ICE over TCP"),
}
# The rest of Minecraft's forwarded range has nothing listening (docker/docs/MINECRAFT.md), so
# any contact there is a port scan. A new server takes its port out of this set.
UNUSED = frozenset(range(36679, 36688))
PORTS.update({port: ("minecraft", f"Unused Minecraft port {port}") for port in UNUSED})
# Forwarded for both protocols, but the service listens on one: Hytale's QUIC is UDP only.
CLOSED = frozenset({(5205, "tcp")})
# Call media: LiveKit's UDP mux and Coturn's relay range carry STUN, DTLS and RTP.
MEDIA = {**{port: "LiveKit media" for port in range(7882, 7914)}, **{port: "Coturn relay" for port in range(49152, 50000)}}
PORTS.update({port: ("calls", service) for port, service in MEDIA.items()})
# Ports whose ordinary traffic is not recorded: Matrix calls are someone's conversation, not an
# attack. Only scans and protocols foreign to a call show (see `ordinary`).
QUIET = frozenset({"calls"})
# Linux and Docker's NAT pick outgoing source ports from 32768-60999, which overlaps the Minecraft and
# Coturn relay ranges. A datagram from a server port (DNS, NTP, QUIC, STUN, WireGuard) to one of those
# is most likely the answer to this server's own request, not a contact: Quad9's DNS replies showed up
# as Minecraft connections before this.
EPHEMERAL = range(32768, 61000)
SERVER_PORTS = frozenset({53, 123, 443, 853, 3478, 5349, 19302, 51820})


def reply(protocol, source_port, port):
    return protocol == "udp" and port in EPHEMERAL and source_port in SERVER_PORTS
# Ports a real client reaches only after contacting a companion port (Satisfactory's
# reliable-messaging port follows the game port); a lone connection is a port scan.
COMPANIONS = {29778: 7778}
COMPANION_WINDOW = 600
COMPANION_REASON = ("A connection reached the game's messaging port, but this address had not contacted the game port "
                    "in the previous 10 minutes. Real clients always reach the game port first, so this is consistent "
                    "with a port scanner.")
# Server-list and status trackers contact a game port on a fixed timer, which scanners
# don't: see Store.poll. Companion ports keep their port-scan rule instead.
GAMES = frozenset({"minecraft", "hytale", "satisfactory"})
POLLED_PORTS = frozenset(port for port, (category, _) in PORTS.items()
                         if category in GAMES and port not in COMPANIONS and port not in UNUSED)
# Only a status check's connection and Hytale's rejection of its handshake are polls; any
# other event from a poller's address (a probe, an exploit, another port) stays an attack.
POLL_KINDS = ("service_connection", "game_ping", "hytale_rejected")
POLL_GAPS = (120, 3600)
POLL_IDLE = 86400
POLL_KEEP = 31 * 86400
POLLERS_SHOWN = 64
TYPES = frozenset({"endlessh", "ssh", "authelia", "web", "git", "plex", "minecraft", "hytale", "satisfactory", "calls"})
# Before Hytale and Satisfactory had types of their own, both were "game"; Loki keeps such events
# for 30 days (server.py renames them as it reads). Remove after 2027-01-12.
LEGACY_TYPES = {"game": ("hytale", "satisfactory")}
VERDICTS = frozenset(value[2] for value in KINDS.values())
# Technique: (label, what it means). The web ones come from signatures.py, the rest from capture.py.
TECHNIQUES = {
    "exploit": ("Exploit attempt", "Aimed at a specific vulnerability in software that may not even run here; the CVE says which."),
    "secrets": ("Secrets hunting", "Asked for credential, environment, source-control, key or backup files that no site here serves."),
    "webshell": ("Web-shell hunting", "Looked for a backdoor another attacker may have planted, such as a stray PHP file in a CGI or WordPress folder."),
    "traversal": ("Path traversal", "Used ../ sequences or absolute system paths to try to read files outside the web root."),
    "exposure": ("Exposed debug or API", "Asked for debug pages, logs or unauthenticated admin APIs (phpinfo, Spring actuator, Docker API) that leak configuration when left open."),
    "login": ("Login hunting", "Looked for an administration panel or login form of software that doesn't run here, often before guessing passwords."),
    "fingerprint": ("Fingerprinting", "Asked for version files, readmes or discovery endpoints that identify software, usually before choosing an exploit."),
    "scanner": ("Service probe", "A port scanner's generic probe, such as Nmap's, sent to learn what answers here."),
    "crawler": ("Crawler file", "robots.txt, a sitemap or security.txt: routine for search crawlers and scanners alike."),
    "syn-scan": ("SYN scan", "Never completed a TCP connection: it reset it or never answered, or its SYN lacked the options every operating system sends. That is how mass scanners such as ZMap and Masscan find open ports."),
    "connect": ("Connect only", "Completed the TCP handshake, then sent nothing for 8 seconds. Port scanners do this, and so do uptime monitors; real clients speak first."),
    "wrong-protocol": ("Wrong protocol", "Opened with a different protocol (HTTP, TLS, …) than this service speaks: a scanner learning what answers here."),
    "server-ping": ("Server-list ping", "Asked a game server for its status, as server lists, status sites, players' clients and game server scanners do."),
    "join": ("Join attempt", "Started logging in to a game server. A whitelisted player looks the same; the server refuses anyone else."),
    "port-scan": ("Port scan", "Reached a port no real client has a reason to contact."),
}
# Request techniques that make a web request suspicious (High) or reconnaissance (Suspicious).
WEB_PROBES = frozenset({"exploit", "secrets", "webshell", "traversal", "exposure", "login"})
WEB_RECON = frozenset({"fingerprint", "scanner"})
# NPM responses that mean no app here handled the request.
NOT_SERVED = frozenset({400, 404, 405, 410, 414, 421, 444, 501, 502, 503, 504})
# First-bytes labels from capture.py.
PROTOCOLS = {
    "minecraft-status": "Minecraft status ping", "minecraft-login": "Minecraft login",
    "minecraft-transfer": "Minecraft transfer login", "minecraft-handshake": "Minecraft handshake",
    "minecraft-legacy-ping": "Minecraft legacy ping", "minecraft-query": "Minecraft query (GS4)",
    "bedrock-ping": "Minecraft Bedrock ping", "http": "HTTP", "tls": "TLS", "ssh": "SSH", "rdp": "RDP", "smb": "SMB",
    "redis": "Redis", "jdwp": "Java debug (JDWP)", "sip": "SIP", "rtsp": "RTSP", "mqtt": "MQTT", "postgres": "PostgreSQL",
    "telnet": "Telnet", "blank-lines": "Blank lines (Nmap probe)", "quic": "QUIC", "dns": "DNS", "snmp": "SNMP",
    "ssdp": "SSDP", "ntp": "NTP", "stun": "STUN", "memcached": "memcached", "text": "Unrecognized text",
    "binary": "Unrecognized binary", "hyquery": "HyQuery (Hytale status)", "onequery": "OneQuery (Hytale status)",
    "a2s": "Steam server query (A2S)", "satisfactory-query": "Satisfactory Lightweight Query", "dtls": "DTLS",
    "rtp": "RTP/RTCP media", "turn-channel": "TURN channel data",
}
# Each game's status queries. Hytale has none of its own: server lists use plugins (HyQuery, OneQuery,
# A2S) or a Minecraft-style ping over TCP, all of which this server leaves unanswered.
PINGS = {
    "minecraft": frozenset({"minecraft-status", "minecraft-legacy-ping", "minecraft-query", "bedrock-ping"}),
    "hytale": frozenset({"hyquery", "onequery", "a2s", "minecraft-status", "minecraft-legacy-ping"}),
    "satisfactory": frozenset({"satisfactory-query", "a2s"}),
}
GAME_JOINS = frozenset({"minecraft-login", "minecraft-transfer"})
# Labels that say only that nothing was recognised. Game status tools and media stacks send their
# own formats, so these are a wrong protocol only on TCP to a port whose protocol is fully known.
UNKNOWN = frozenset({"binary", "text"})
HANDSHAKES = frozenset({"data", "reset", "closed", "silent", "unanswered"})


def expected(port, protocol):
    """The openings a real client uses on this port, or None when they aren't known."""
    category = PORTS.get(port, ("",))[0]
    if category == "minecraft":
        return PINGS["minecraft"] | GAME_JOINS | {"minecraft-handshake"}
    if category in ("ssh", "git"):
        return {"ssh"} if protocol == "tcp" else None
    if category == "plex" or port == 7778:
        return {"http", "tls"} if protocol == "tcp" else None
    if port == 5205:
        return {"quic"} if protocol == "udp" else None
    if port in MEDIA:
        return {"stun", "dtls", "rtp", "turn-channel"} if protocol == "udp" else None
    if category == "calls":
        # Coturn detects TLS and DTLS on its plain port, and plain STUN on its TLS port.
        return {"stun", "tls"} if protocol == "tcp" else {"stun", "dtls", "turn-channel"}
    return None


OWN_NETWORKS = ("10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16",
                "172.16.0.0/12", "192.168.0.0/16", "::1/128", "fc00::/7", "fe80::/10")
NPM = re.compile(
    r'^\[(?P<time>[^]]+)\] \S+ \S+ (?P<status>\d{3}) - '
    r'(?P<method>[A-Z]+) (?P<scheme>https?) (?P<host>\S+) "(?P<path>[^"]*)" '
    r'\[Client (?P<ip>[^]]+)\](?:.*?\[Sent-to [^]]*\] "(?P<agent>[^"]*)")?'
)
# NPM's default site (requests by IP address or an unknown name) logs nginx's combined format.
NPM_DEFAULT = re.compile(
    r'^(?P<ip>\S+) - \S+ \[(?P<time>[^]]+)\] "(?P<method>[A-Z]+) (?P<path>\S+)(?: [^"]*)?" (?P<status>\d{3}) \S+ '
    r'"[^"]*" "(?P<agent>[^"]*)"'
)
# Redirection hosts (danteb.com, www., chat.…) log a shorter line: one status, no upstream. They only ever
# redirect, so nothing there is served, and scanners sweep them like the default site.
NPM_REDIRECT = re.compile(
    r'^\[(?P<time>[^]]+)\] (?P<status>\d{3}) - (?P<method>[A-Z]+) (?P<scheme>https?) (?P<host>\S+) "(?P<path>[^"]*)" '
    r'\[Client (?P<ip>[^]]+)\](?:.*?\[Gzip [^]]*\] "(?P<agent>[^"]*)")?'
)
DEFAULT_WINDOW = 300


def text(value, limit=160):
    return re.sub(r"[\x00-\x1f\x7f]", "", str(value))[:limit]


def address(value):
    try:
        ip = ipaddress.ip_address(str(value).strip("[]"))
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        return str(ip)
    except ValueError:
        return None


def public(value):
    ip = ipaddress.ip_address(value)
    return ip.is_global and not ip.is_multicast


def home_networks(values):
    if not isinstance(values, list) or len(values) > 16:
        raise ValueError("Expected a bounded list of home IPv6 networks")
    result = []
    for value in values:
        network = ipaddress.ip_network(value)
        if network.version != 6 or network.prefixlen != 64 or not public(str(network.network_address)):
            raise ValueError("Expected global home IPv6 /64 networks")
        result.append(str(network))
    return sorted(set(result))


def traffic_origin(ip, networks=()):
    value = ipaddress.ip_address(ip)
    return "own" if any(value in ipaddress.ip_network(cidr) for cidr in (*OWN_NETWORKS, *networks)) else "external"


def event(kind, ip, timestamp, **fields):
    ip = address(ip)
    if not ip or kind not in KINDS or not math.isfinite(timestamp):
        return None
    category, title, verdict = KINDS[kind]
    return {"timestamp": timestamp, "kind": kind, "type": category, "reason": REASONS[kind],
            "title": title, "verdict": verdict, "ip": ip, **fields}


def parse_endlessh(line, timestamp):
    if re.search(r"\bListening on (?:\[ipv[46]\]|\S+):\d+", line):
        return {"restart": True, "timestamp": timestamp}
    match = re.search(r"\b(ACCEPT|CLOSE) host=(\S+) port=(\d+)(.*)", line)
    if not match:
        return None
    action, ip, port, tail = match.groups()
    ip = address(ip)
    if not ip or not public(ip):
        return None
    fields = {"service": "Endlessh", "port": 22, "sourcePort": int(port)}
    if action == "CLOSE":
        duration = re.search(r"\btime=([\d.]+)\b", tail)
        if duration:
            value = float(duration[1])
            if math.isfinite(value) and value >= 0:
                fields["duration"] = value
    return event("endlessh_open" if action == "ACCEPT" else "endlessh_close", ip, timestamp, **fields)


def kinds_at_least(level):
    floor = SEVERITIES.index(level)
    return sorted(kind for kind, value in SEVERITY.items() if SEVERITIES.index(value) >= floor)


def retag(item, kind):
    category, title, verdict = KINDS[kind]
    return {**item, "kind": kind, "title": title, "verdict": verdict, "reason": REASONS[kind]}


def refine(item):
    """Reclassify using enrichment that the raw parser did not have."""
    if (item["kind"] == "plex_public" and item.get("path") in ("/identity", "/identity/")
            and "AWS" in str(item.get("networkProvider", "")).split(" / ")):
        return retag(item, "plex_reachability")
    return item


SSH_LINE = re.compile(
    r"(?:error: |fatal: )?(?:Accepted |Failed |Invalid user |User \S+ from \S+ not allowed because |"
    r"Connection (?:closed|reset) by |Disconnected from |Timeout before authentication for connection from |"
    r"Unable to negotiate with |maximum authentication attempts|banner exchange:|kex_exchange_identification:|"
    r"ssh_dispatch_run_fatal: Connection from )")


def parse_ssh(line, timestamp, service="SSH", port=28, category=None):
    where = {"service": service, "port": port, **({"type": category} if category else {})}
    accepted = re.search(r"Accepted (\S+) for (.+?) from (\S+) port (\d+)", line)
    if accepted:
        fingerprint = re.search(r"\b(SHA256:[A-Za-z0-9+/=]+|MD5:[a-f0-9:]+)", line)
        return event("ssh_accepted", accepted[3], timestamp, **where,
                     user=text(accepted[2], 64), sourcePort=int(accepted[4]),
                     authMethod=text(accepted[1], 32),
                     keyFingerprint=fingerprint[1] if fingerprint else None)
    invalid = re.search(r"Invalid user (.+?) from (\S+) port (\d+)", line)
    if invalid:
        return event("ssh_failure", invalid[2], timestamp, **where,
                     user=text(invalid[1], 64), sourcePort=int(invalid[3]),
                     rejectionReason="Username does not exist", authMethod="unknown")
    failed = re.search(r"Failed (\S+) for (invalid user )?(.+?) from (\S+) port (\d+)", line)
    if failed:
        reason = "Username does not exist; authentication rejected" if failed[2] else {
            "publickey": "Public key rejected", "password": "Password authentication rejected",
            "keyboard-interactive/pam": "Interactive authentication rejected",
        }.get(failed[1], "Authentication rejected")
        return event("ssh_failure", failed[4], timestamp, **where,
                     user=text(failed[3], 64), sourcePort=int(failed[5]),
                     authMethod=text(failed[1], 32), rejectionReason=reason)
    exceeded = re.search(r"maximum authentication attempts exceeded for (?:invalid user )?(.+?) from (\S+) port (\d+)", line)
    if exceeded:
        return event("ssh_failure", exceeded[2], timestamp, **where,
                     user=text(exceeded[1], 64), sourcePort=int(exceeded[3]),
                     rejectionReason="Maximum authentication attempts exceeded", authMethod="unknown")
    not_allowed = re.search(r"User (.+?) from (\S+) not allowed because", line)
    if not_allowed:
        return event("ssh_failure", not_allowed[2], timestamp, **where,
                     user=text(not_allowed[1], 64), authMethod="unknown",
                     rejectionReason="Account is not permitted to log in over SSH")
    disconnected = re.search(r"(?:Connection (?:closed|reset) by|Disconnected from) (?:(?:invalid|authenticating) user (.+?) )?(\S+) port (\d+).*\[preauth\]", line)
    if disconnected:
        return event("ssh_disconnect", disconnected[2], timestamp, **where,
                     user=text(disconnected[1], 64) if disconnected[1] else None,
                     sourcePort=int(disconnected[3]), authMethod="unknown")
    timeout = re.search(r"Timeout before authentication for connection from (\S+) to ", line)
    if timeout:
        return event("ssh_disconnect", timeout[1], timestamp, **where, authMethod="unknown")
    # Generic established-session disconnects and PQ warnings are not failures.
    match = re.search(r"(?:banner exchange|kex_exchange_identification):.*(?:from|with) (\S+) port (\d+)", line)
    match = match or re.search(r"(?:Unable to negotiate with|ssh_dispatch_run_fatal: Connection from) (\S+) port (\d+)", line)
    if match:
        return event("ssh_probe", match[1], timestamp, **where, sourcePort=int(match[2]))
    return None


def parse_forgejo_ssh(line, timestamp):
    # The container also logs application lines that can echo request text; only accept bare sshd messages.
    if not SSH_LINE.match(line):
        return None
    return parse_ssh(line, timestamp, "Forgejo SSH", 2222, "git")


HYTALE = re.compile(
    r"Disconnecting QuicConnectionAddress\{connId=[0-9a-f]*\} \(/(?P<ip>\[[0-9a-fA-F:.]+\]|[0-9.]+):(?P<port>\d+)"
    r"(?:, streamId=\d+)?\)(?: \(SNI: (?P<sni>[^)]*)\))? with the message: (?P<message>[\w.]+)")


def parse_hytale(line, timestamp):
    match = HYTALE.search(line)
    if not match or match["message"] != "client.general.disconnect.invalidIdentityToken":
        return None
    ip = address(match["ip"])
    if not ip or not public(ip):
        return None
    return event("hytale_rejected", ip, timestamp, service="Hytale", port=5205, protocol="udp",
                 sourcePort=int(match["port"]), rejectionReason="Identity token rejected",
                 **({"sni": text(match["sni"], 253)} if match["sni"] else {}))


PLEX = re.compile(
    r"^(?P<time>[A-Z][a-z]{2} \d{1,2}, \d{4} \d{2}:\d{2}:\d{2}\.\d{3}) \[\d+\] DEBUG - "
    r"Request: \[(?P<ip>\S+?):(?P<port>\d+) \(WAN\)\] (?P<method>[A-Z*]+) (?P<target>\S+) \(\d+ live\) #(?P<request>\w+)(?P<flags>.*)$")
# Plex logs its answer on a separate line with the same request number.
PLEX_DONE = re.compile(r"\] DEBUG - Completed: \[\S+?:\d+\] (?P<status>\d{3}) [A-Z*]+ \S+ \(\d+ live\) #(?P<request>\w+)")
PLEX_SESSION = "/video/:/transcode/universal/session/"
# Browsers send these CORS preflights without a token before a signed-in Plex Web request.
PLEX_PREFLIGHT = re.compile(r"^/(?::/|library/|hubs/|playqueues|media/providers|playlists|status/sessions)", re.I)


def parse_plex(line, zone=timezone.utc):
    """One Plex WAN request. Tokens, query strings and account names are never retained."""
    from signatures import classify  # Imported here: the host capture service ships events.py without it.
    match = PLEX.match(line)
    if not match:
        return None
    ip = address(match["ip"])
    if not ip or not public(ip):
        return None
    timestamp = datetime.strptime(match["time"], "%b %d, %Y %H:%M:%S.%f").replace(tzinfo=zone).timestamp()
    path = unquote(unquote(match["target"].split("?", 1)[0].split("#", 1)[0]))
    if path.startswith(PLEX_SESSION):
        path = PLEX_SESSION + "[session]"
    path = text(re.sub(r"[A-Za-z0-9_=-]{40,}", "[redacted]", path), 240)
    method = text(match["method"], 16)
    token = bool(re.search(r"\bToken \(", match["flags"]))
    found = classify(method, match["target"], served=False, service="plex", token=token)
    served_publicly = path in ("/identity", "/identity/") or path == "/web" or path.startswith(("/web/", PLEX_SESSION)) or (
        method == "OPTIONS" and PLEX_PREFLIGHT.match(path))
    if served_publicly and found and found.signature.startswith("cve:"):
        # Exploit templates also fetch Plex's own public endpoints along the way.
        found = None
    technique = found.technique if found else None
    if technique in WEB_PROBES:
        kind, bucket, window = "http_probe", f"{ip} {method} {path}", 300
    elif token:
        kind, bucket, window = "plex_client", ip, 1800
    elif served_publicly:
        kind, bucket, window = "plex_public", f"{ip} {path}", 1800
    elif technique in WEB_RECON:
        kind, bucket, window = "http_recon", f"{ip} {method} {path}", 300
    else:
        kind, bucket, window = "plex_probe", f"{ip} {method} {path}", 300
    fields = {} if kind == "plex_client" else {"method": method, "path": path, **(found.fields() if found else {})}
    item = event(kind, ip, timestamp, type="plex", service="Plex", port=32400, protocol="tcp",
                 sourcePort=int(match["port"]), **fields)
    # Busy clients and scanners are summarised: one event per source and request class per window.
    return {**item, "requestId": match["request"], "throttle": f"{kind}:{bucket}:{int(timestamp // window)}"} if item else None


def parse_plex_done(line):
    """Plex's response to a request: (request number, HTTP status), or None."""
    match = PLEX_DONE.search(line)
    return (match["request"], int(match["status"])) if match else None


def parse_fail2ban(line, timestamp):
    match = re.search(r"\[sshd\]\s+Ban (\S+)", line)
    return event("ssh_ban", match[1], timestamp, port=28, service="SSH") if match else None


def parse_authelia(line, timestamp):
    try:
        if line.startswith("{"):
            fields = json.loads(line)
        else:
            fields = dict(item.split("=", 1) for item in shlex.split(line) if "=" in item)
    except (ValueError, TypeError):
        return None
    if not isinstance(fields, dict):
        return None
    message = str(fields.get("msg", fields.get("message", "")))
    # Authorization redirects to the login page are NOT failed sign-ins.
    match = re.search(r"Unsuccessful (.+?) authentication attempt by user ['\"](.*?)['\"]", message, re.I)
    if not match:
        return None
    return event("auth_failure", fields.get("remote_ip"), timestamp,
                 service="Authelia", port=443, user=text(match[2], 64),
                 factor=text(match[1], 32))


def parse_npm(line):
    """One NPM access-log line. The query string is read to classify the request, never kept."""
    from signatures import classify, tool  # Imported here: the host capture service ships events.py without it.
    match = NPM.match(line)
    redirect = match is None and NPM_REDIRECT.match(line)
    default = match is None and not redirect
    match = match or redirect or NPM_DEFAULT.match(line)
    if not match:
        return None
    fields = match.groupdict()
    ip = address(fields["ip"])
    if not ip or not public(ip):
        return None
    status = int(fields["status"])
    host = "" if default else fields["host"]
    agent = "" if fields.get("agent") in (None, "-") else fields["agent"]
    found = classify(fields["method"], fields["path"], host, agent,
                     served=not default and not redirect and status not in NOT_SERVED)
    technique = found.technique if found else None
    if technique in WEB_PROBES:
        kind = "http_probe"
    elif technique in WEB_RECON:
        kind = "http_recon"
    elif status in (401, 403, 429) and not default:
        kind = "http_denied"
    else:
        return None
    timestamp = datetime.strptime(fields["time"], "%d/%b/%Y:%H:%M:%S %z").timestamp()
    path = unquote(unquote(fields["path"].split("?", 1)[0].split("#", 1)[0]))
    # Long capability/token-like path components are not useful on this page.
    path = re.sub(r"[A-Za-z0-9_=-]{40,}", "[redacted]", path)
    where = ({"service": "NPM default site"} if default else
             {"service": "NPM", "port": 443 if fields["scheme"] == "https" else 80, "host": text(fields["host"], 253)})
    claimed = tool(agent)
    item = event(kind, ip, timestamp, **where, path=text(path, 240), method=fields["method"], status=status,
                 **({"userAgent": text(agent, 200)} if agent else {}), **({"tool": claimed} if claimed else {}),
                 **(found.fields() if found else {}))
    if item and (default or redirect):
        # Scanners send thousands of these a day: one event per source, signature and window.
        where = "default" if default else "redirect"
        item["throttle"] = f"{where}:{ip}:{found.signature}:{int(timestamp // DEFAULT_WINDOW)}"
    return item


def flow_observations(data):
    """The capture's connection labels, validated: it reaches the collector through the journal."""
    result = {}
    if data.get("handshake") in HANDSHAKES:
        result["handshake"] = data["handshake"]
    if data.get("syn") in ("raw", "os"):
        result["syn"] = data["syn"]
    if data.get("scanner") == "ZMap":
        result["scanner"] = "ZMap"
    if data.get("payload") in PROTOCOLS:
        result["payload"] = data["payload"]
    version = data.get("gameVersion")
    if isinstance(version, int) and not isinstance(version, bool) and 0 <= version < 2 ** 31:
        result["gameVersion"] = version
    if data.get("gameAddress") in ("ip", "name"):
        result["gameAddress"] = data["gameAddress"]
    return result


def flow_kind(port, protocol, seen, exploit=None):
    """What a connection's labels say it was: (kind, technique)."""
    payload, handshake = seen.get("payload"), seen.get("handshake")
    category = PORTS[port][0]
    minecraft = category == "minecraft"
    if exploit == "log4shell" and minecraft:
        return "game_exploit", "exploit"
    if port in UNUSED or (port, protocol) in CLOSED:
        return "port_scan", "port-scan"
    if payload in PINGS.get(category, ()):
        return "game_ping", "server-ping"
    if minecraft and payload in GAME_JOINS:
        return "game_join", "join"
    allowed = expected(port, protocol)
    if (payload and allowed is not None and payload not in allowed
            and not (payload in UNKNOWN and (protocol == "udp" or category in QUIET))):
        return "port_scan", "wrong-protocol"
    if protocol == "tcp" and (handshake in ("reset", "unanswered") or seen.get("syn") == "raw"):
        return "port_scan", "syn-scan"
    if handshake in ("silent", "closed"):
        return "service_connection", "connect"
    return "service_connection", None


def flow_reason(technique, seen, service):
    payload, handshake = seen.get("payload"), seen.get("handshake")
    if technique == "wrong-protocol":
        return (f"The client opened with {PROTOCOLS[payload]}, which {service} does not speak: a scanner learning "
                "what answers on this port. Only this label was kept, never the bytes.")
    if technique == "syn-scan":
        how = {"reset": "reset the connection as soon as the server answered",
               "unanswered": "never answered the server's reply",
               }.get(handshake, "sent a SYN without the options every operating system includes")
        tool = " Its SYN carried ZMap's fixed IP identification." if seen.get("scanner") else ""
        raw = " Its SYN also lacked the options every operating system sends." if seen.get("syn") == "raw" and handshake in (
            "reset", "unanswered") else ""
        return f"The client {how}, so no connection was made: a half-open port scan.{raw}{tool}"
    if technique == "connect":
        return ("The client completed the TCP handshake, then " + ("closed it" if handshake == "closed" else "sent nothing for 8 seconds")
                + " without speaking. Port scanners and uptime monitors do this; real clients speak first.")
    if technique == "port-scan":
        return f"{service} is a forwarded port with nothing listening, so no real client has a reason to contact it."
    return None


def closed_reason(service, protocol):
    other = "UDP" if protocol == "tcp" else "TCP"
    return (f"{service} listens only on {other}. Nothing answers {protocol.upper()} on this port, so no real client "
            "has a reason to try it.")


def ordinary(data):
    """Whether a capture record is ordinary traffic on a quiet port (a call), and so not recorded."""
    port, protocol = data.get("port"), data.get("protocol")
    if PORTS.get(port, ("",))[0] not in QUIET or protocol not in ("tcp", "udp"):
        return False
    kind, technique = flow_kind(port, protocol, flow_observations(data))
    return kind == "service_connection" and technique != "connect"


def parse_flow(line, timestamp):
    try:
        data = json.loads(line)
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("schema") != "attacks-flow-v1":
        return None
    if data.get("heartbeat") is True:
        result = {"heartbeat": True, "timestamp": timestamp,
                  "suppressed": max(0, int(data.get("suppressed", 0)))}
        if "ownNetworks" in data:
            result["ownNetworks"] = home_networks(data["ownNetworks"])
        return result
    port, ip, protocol = data.get("port"), address(data.get("ip")), data.get("protocol")
    if port not in PORTS or not ip or not public(ip) or protocol not in ("tcp", "udp"):
        return None
    category, service = PORTS[port]
    # The capture reports a TCP connection once it settles; `at` is when its SYN arrived.
    at = data.get("at")
    if isinstance(at, (int, float)) and not isinstance(at, bool) and timestamp - 120 <= at <= timestamp:
        timestamp = float(at)
    if ordinary(data) or reply(protocol, data.get("sourcePort"), port):
        return None
    seen = flow_observations(data)
    kind, technique = flow_kind(port, protocol, seen, data.get("exploit"))
    fields = {"type": category, "service": service, "port": port, "protocol": protocol,
              "sourcePort": int(data["sourcePort"]), **seen}
    if technique:
        fields["technique"] = technique
        reason = (closed_reason(service, protocol) if (port, protocol) in CLOSED
                  else flow_reason(technique, seen, service))
        if reason:
            fields["reason"] = reason
    if kind == "game_exploit":
        fields.update(signature="minecraft-log4shell", signatureLabel="Log4Shell JNDI lookup in a Minecraft player name",
                      cves="CVE-2021-44228,CVE-2021-45046")
    return event("ssh_probe" if port == 28 else kind, ip, timestamp, **fields)


PARSERS = {"endlessh": parse_endlessh, "authelia": parse_authelia,
           "ssh": parse_ssh, "fail2ban": parse_fail2ban, "connections": parse_flow,
           "forgejo": parse_forgejo_ssh, "hytale": parse_hytale}


def identity(source, key):
    return hashlib.sha256(f"{source}\0{key}".encode()).hexdigest()[:32]
