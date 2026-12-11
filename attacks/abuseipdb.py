"""AbuseIPDB reputation lookups and strict, delayed abuse reports.

Only external, public source addresses are sent. Reports carry fixed comments:
no usernames, hostnames, paths or other attacker-controlled text.
"""

from datetime import datetime, timezone
import json
import logging
import re
import sqlite3
import threading
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from events import PROTOCOLS, public


LOG = logging.getLogger("attacks")
API = "https://api.abuseipdb.com/api/v2"
FRESH = 86400
DAILY_CAP = 900  # The free plan allows 1,000 checks and 1,000 reports a day.
REPORT_DELAY = 300  # Let other sources catch up, so a later successful login can still cancel a report.
REPORT_EVERY = 86400
WINDOW = 3600
COMMENT_LIMIT = 1000
# rule: (events within WINDOW, AbuseIPDB categories, public comment). A None comment is built from the
# hit's detail, which only ever holds this collector's own labels, never attacker-controlled text.
RULES = {
    "ssh_failure": (3, (18, 22), "Repeated failed SSH authentication against a key-only server."),
    # Host and Forgejo SSH only accept keys for known accounts, so a username that does not exist or may not
    # log in is a credential guess on its first try; failures for real accounts keep the threshold above.
    "ssh_guess": (1, (18, 22), "SSH login attempt with a guessed username against a key-only server."),
    "auth_failure": (5, (18, 21), "Repeated failed sign-in attempts against a single sign-on portal."),
    # Web requests collected before techniques existed.
    "http_probe": (2, (21,), "Requests for exploit, credential-file or administration paths on sites that do not serve them."),
    "web_exploit": (1, (15, 21), None),
    "web_secrets": (2, (21,), "Requests for credential, environment or source-control files (such as .env or .git) on sites that do not serve them."),
    "web_webshell": (2, (15, 21), "Requests for web shells or backdoor scripts that other attackers may have planted."),
    "web_traversal": (1, (21,), "Path traversal attempt to read system files."),
    "web_exposure": (2, (21,), "Requests for debug pages and unauthenticated admin APIs (such as phpinfo or Spring actuator)."),
    "web_login": (3, (21,), "Requests for administration and login pages of software this site does not run."),
    "web_bruteforce": (3, (18, 21), "Repeated sign-in submissions to WordPress endpoints on a site that does not run WordPress."),
    # Nothing legitimate is served on port 22; a sign-in within REPORT_DELAY (someone who forgot the real SSH port)
    # still cancels the report. Game-server status checks are not reported: status sites send those.
    "endlessh_open": (1, (14, 22), "Unsolicited SSH connection to a port that offers no SSH service."),
    # New connections to the real SSH port, or handshakes abandoned before authentication. A real user signs in on
    # the first connection, which trusts the address and cancels the report.
    "ssh_probe": (3, (14, 22), "Repeated SSH connections abandoned before authentication on a key-only server."),
    # Rejected sign-in form submissions. Other 401/403 responses (expired sessions, token refreshes) are not counted.
    "http_login_denied": (10, (18, 21), "Repeated rejected sign-in attempts against a web application."),
    # Half-open or raw-packet SYNs to this many distinct service ports. Status sites and players complete connections.
    "port_sweep": (2, (14,), "SYN port scan across several service ports; no connection was completed."),
    # A completed TCP connection (so not a spoofed source) that opened with the wrong protocol.
    "wrong_protocol": (1, (14,), None),
    "game_exploit": (1, (15,), "Log4Shell (CVE-2021-44228) JNDI payload sent as a Minecraft player name."),
}
SERVICES = {"minecraft": "Minecraft server", "hytale": "Hytale server", "satisfactory": "Satisfactory server",
            "calls": "call relay (TURN/WebRTC)", "game": "game server", "ssh": "SSH", "git": "SSH", "plex": "media server"}
LOGIN_PATH = re.compile(r"/(?:log-?in|sign-?in|logon|session|auth(?:enticate)?(?:/(?:local|login|password))?)/?$", re.I)
GUESSED = frozenset({"Username does not exist", "Username does not exist; authentication rejected",
                     "Account is not permitted to log in over SSH"})
# A source that has signed in successfully is trusted, and is never reported.
TRUSTED = frozenset({"ssh_accepted", "ssh_accepted_unknown", "plex_client"})
TRUST_FOR = 30 * 86400
# Filter grades; the first three partition checked addresses and match the badge colours.
GRADES = ("high", "medium", "clean", "unchecked", "reported")


def rules_of(item):
    """The (rule, detail) pairs an event counts toward."""
    kind, technique = item["kind"], item.get("technique")
    if kind == "ssh_failure" and item.get("rejectionReason") in GUESSED:
        return [("ssh_guess", None)]
    if kind == "http_denied" and item.get("method") == "POST" and LOGIN_PATH.search(str(item.get("path", ""))):
        return [("http_login_denied", None)]
    if kind == "http_probe" and technique == "exploit":
        detail = {"label": str(item.get("signatureLabel", ""))[:160], "cves": str(item.get("cves", "")),
                  "iot": bool(item.get("iot"))}
        return [("web_exploit", json.dumps(detail, sort_keys=True))]
    if kind == "http_probe" and technique == "login" and item.get("method") == "POST":
        return [("web_bruteforce", None)]
    if kind == "http_probe" and technique:
        return [(f"web_{technique}", None)]
    rules = [(kind, None)]
    # A spoofed source can't complete a handshake, so only TCP counts for the connection rules below.
    if item.get("protocol") == "tcp" and technique in ("syn-scan", "port-scan"):
        rules.append(("port_sweep", str(item.get("port"))))
    if item.get("protocol") == "tcp" and technique == "wrong-protocol" and item.get("payload") in PROTOCOLS:
        rules.append(("wrong_protocol", f"{item['payload']}|{item.get('type', '')}"))
    return rules


def comment_of(rule, details):
    """The public comment for a rule, from fixed text or this collector's own labels."""
    if RULES[rule][2]:
        return [RULES[rule][2]]
    if rule == "web_exploit":
        result = []
        for detail in details:
            value = json.loads(detail)
            cves = f" ({', '.join(value['cves'].split(','))})" if value["cves"] else ""
            result.append(f"Exploit attempt: {value['label']}{cves}.")
        return result
    result = []
    for detail in details:
        payload, _, category = detail.partition("|")
        result.append(f"Opened a connection with {PROTOCOLS[payload]} on a {SERVICES.get(category, 'service')} port: a service scan.")
    return result


def categories_of(rule, details):
    categories = set(RULES[rule][1])
    for detail in details if rule == "web_exploit" else ():
        value = json.loads(detail)
        if value.get("iot"):
            categories.add(23)
        if "sql injection" in value["label"].lower():
            categories.add(16)
    return categories


def grade(score):
    return "high" if score >= 50 else "medium" if score > 0 else "clean"


class AbuseIPDB:
    def __init__(self, path, key, reporting="strict", clock=time.time, opener=None):
        self.key, self.clock = key or "", clock
        self.reporting = reporting if reporting in ("strict", "off") else "off"
        self.opener = opener or build_opener(ProxyHandler({}))
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS reputation (ip TEXT PRIMARY KEY, body TEXT NOT NULL, checked REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS pending (ip TEXT PRIMARY KEY, queued REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS hits (ip TEXT, kind TEXT, at REAL);
            CREATE INDEX IF NOT EXISTS hits_ip ON hits(ip, kind, at);
            CREATE TABLE IF NOT EXISTS trusted (ip TEXT PRIMARY KEY, at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS queue (ip TEXT PRIMARY KEY, kind TEXT NOT NULL, at REAL NOT NULL, queued REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS reported (ip TEXT PRIMARY KEY, at REAL NOT NULL, kind TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS reports (ip TEXT NOT NULL, at REAL NOT NULL, kind TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS reports_at ON reports(at);
            CREATE TABLE IF NOT EXISTS calls (kind TEXT, at REAL);
            CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        """)
        with self.db:
            # `reported` keeps only the latest report per address; seed the history from it once.
            if not self.db.execute("SELECT 1 FROM reports LIMIT 1").fetchone():
                self.db.execute("INSERT INTO reports SELECT ip, at, kind FROM reported")
            if "detail" not in {row[1] for row in self.db.execute("PRAGMA table_info(hits)")}:
                self.db.execute("ALTER TABLE hits ADD COLUMN detail TEXT")
        self.error, self.retry_at = None, 0

    @property
    def enabled(self):
        return bool(self.key)

    def meta(self, key, default=None):
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def want(self, ip):
        """Queue a lookup unless a fresh answer is cached. Safe to call often."""
        if not self.enabled or not public(ip):
            return
        with self.lock, self.db:
            row = self.db.execute("SELECT checked FROM reputation WHERE ip=?", (ip,)).fetchone()
            if not row or row[0] < self.clock() - FRESH:
                self.db.execute("INSERT OR IGNORE INTO pending VALUES (?,?)", (ip, self.clock()))

    def observe(self, item):
        """Called once per newly collected event."""
        ip = item["ip"]
        if not self.enabled or item.get("origin") != "external" or not public(ip):
            return
        self.want(ip)
        at = float(item["timestamp"])
        with self.lock, self.db:
            if item["kind"] in TRUSTED:
                self.db.execute("INSERT INTO trusted VALUES (?,?) ON CONFLICT(ip) DO UPDATE SET at=max(at, excluded.at)", (ip, at))
                self.db.execute("DELETE FROM queue WHERE ip=?", (ip,))
                return
            if self.reporting != "strict" or at < self.clock() - FRESH:
                return
            self.db.execute("DELETE FROM hits WHERE at<?", (self.clock() - FRESH - WINDOW,))
            for rule, detail in rules_of(item):
                if rule not in RULES:
                    continue
                self.db.execute("INSERT INTO hits (ip, kind, at, detail) VALUES (?,?,?,?)", (ip, rule, at, detail))
                if rule in self.met(ip, at - WINDOW) and not self.skip(ip):
                    self.db.execute("INSERT OR IGNORE INTO queue VALUES (?,?,?,?)", (ip, rule, at, self.clock()))

    def met(self, ip, since):
        """Rules whose thresholds this address met since `since`, with the details that met them."""
        result = {}
        for rule, count, distinct in self.db.execute(
                "SELECT kind, count(*), count(DISTINCT detail) FROM hits WHERE ip=? AND at>? GROUP BY kind", (ip, since)):
            # A port sweep counts distinct ports; every other rule counts events.
            if rule in RULES and (distinct if rule == "port_sweep" else count) >= RULES[rule][0]:
                result[rule] = [detail for (detail,) in self.db.execute(
                    "SELECT DISTINCT detail FROM hits WHERE ip=? AND kind=? AND at>? AND detail IS NOT NULL ORDER BY detail LIMIT 3",
                    (ip, rule, since))]
        return result

    def report(self, ip, at):
        """One report for everything this address did in the hour before its queued event:
        the union of the categories and each rule's comment, most specific first."""
        met = self.met(ip, at - WINDOW)
        order = sorted(met, key=lambda rule: (RULES[rule][2] is not None, list(RULES).index(rule)))
        categories = sorted(set().union(*(categories_of(rule, met[rule]) for rule in order)))
        comments = list(dict.fromkeys(text for rule in order for text in comment_of(rule, met[rule])))
        comment = ""
        for text in comments:
            if len(comment) + len(text) + 1 > COMMENT_LIMIT:
                break
            comment = f"{comment} {text}".strip()
        return order, categories, comment

    def skip(self, ip):
        now = self.clock()
        if self.db.execute("SELECT 1 FROM trusted WHERE ip=? AND at>?", (ip, now - TRUST_FOR)).fetchone():
            return True
        if self.db.execute("SELECT 1 FROM reported WHERE ip=? AND at>?", (ip, now - REPORT_EVERY)).fetchone():
            return True
        row = self.db.execute("SELECT body FROM reputation WHERE ip=?", (ip,)).fetchone()
        return bool(row and json.loads(row[0]).get("whitelisted"))

    def lookup(self, ips):
        """Cached answers for these addresses; missing ones are queued."""
        result = {}
        for ip in ips:
            self.want(ip)
        with self.lock:
            for ip in ips:
                row = self.db.execute("SELECT body FROM reputation WHERE ip=?", (ip,)).fetchone()
                sent = self.db.execute("SELECT at FROM reported WHERE ip=?", (ip,)).fetchone()
                if row or sent:
                    result[ip] = {**(json.loads(row[0]) if row else {}), **({"reportedAt": sent[0]} if sent else {})}
        return result

    def grades(self, since=0):
        """Addresses by grade, for filtering. Any event after `since` had its source checked
        no earlier than a day before it, so older answers cannot match those events."""
        result = {"high": [], "medium": [], "clean": []}
        with self.lock:
            for ip, score in self.db.execute(
                    "SELECT ip, coalesce(json_extract(body, '$.score'), 0) FROM reputation WHERE checked>?",
                    (since - FRESH,)):
                result[grade(score)].append(ip)
            result["reported"] = [ip for (ip,) in self.db.execute("SELECT ip FROM reported")]
        return result

    def summary(self, since=0):
        """Reports submitted since `since`, and the distinct addresses they covered."""
        with self.lock:
            reports, sources = self.db.execute("SELECT count(*), count(DISTINCT ip) FROM reports WHERE at>?",
                                               (since,)).fetchone()
        return {"reports": reports, "sources": sources}

    def budget(self, kind):
        with self.lock, self.db:
            self.db.execute("DELETE FROM calls WHERE at<?", (self.clock() - 86400,))
            used = self.db.execute("SELECT count(*) FROM calls WHERE kind=?", (kind,)).fetchone()[0]
            if used >= DAILY_CAP or self.meta(f"paused:{kind}", 0) > self.clock():
                return False
            self.db.execute("INSERT INTO calls VALUES (?,?)", (kind, self.clock()))
            return True

    def call(self, kind, path, params=None, form=None):
        url = API + path + ("?" + urlencode(params) if params else "")
        data = urlencode(form).encode() if form else None
        request = Request(url, data=data, headers={"Key": self.key, "Accept": "application/json",
                                                   "User-Agent": "homeserver-attacks/1.0"})
        try:
            with self.opener.open(request, timeout=10) as response:
                return response.status, json.loads(response.read(256 * 1024) or b"{}")
        except HTTPError as error:
            if error.code == 429:
                wait = error.headers.get("Retry-After", "")
                wait = int(wait) if wait.isdigit() else 3600
                with self.lock, self.db:
                    self.db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)",
                                    (f"paused:{kind}", json.dumps(self.clock() + min(wait, 86400))))
            with error:
                try:
                    body = json.loads(error.read(64 * 1024) or b"{}")
                except ValueError:
                    body = {}
            return error.code, body

    def check_one(self):
        with self.lock:
            row = self.db.execute("SELECT ip FROM pending ORDER BY queued LIMIT 1").fetchone()
        if not row or not self.budget("check"):
            return False
        ip = row[0]
        status, body = self.call("check", "/check", {"ipAddress": ip, "maxAgeInDays": 90})
        if status != 200 or not isinstance(body.get("data"), dict):
            if 400 <= status < 500 and status != 429:
                with self.lock, self.db:
                    self.db.execute("DELETE FROM pending WHERE ip=?", (ip,))
            raise OSError(f"AbuseIPDB check failed (HTTP {status})")
        data = body["data"]
        value = {"score": int(data.get("abuseConfidenceScore") or 0), "reports": int(data.get("totalReports") or 0),
                 "users": int(data.get("numDistinctUsers") or 0), "lastReportedAt": data.get("lastReportedAt"),
                 "usage": data.get("usageType"), "tor": bool(data.get("isTor")),
                 "whitelisted": bool(data.get("isWhitelisted")), "checkedAt": self.clock()}
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO reputation VALUES (?,?,?)", (ip, json.dumps(value), self.clock()))
            self.db.execute("DELETE FROM pending WHERE ip=?", (ip,))
        return True

    def report_one(self):
        if self.reporting != "strict":
            return False
        with self.lock, self.db:
            row = self.db.execute("SELECT ip, kind, at FROM queue WHERE queued<=? ORDER BY queued LIMIT 1",
                                  (self.clock() - REPORT_DELAY,)).fetchone()
            if not row:
                return False
            ip, kind, at = row
            if self.skip(ip) or kind not in RULES:
                self.db.execute("DELETE FROM queue WHERE ip=?", (ip,))
                return True
            rules, categories, comment = self.report(ip, at)
            if not rules:
                self.db.execute("DELETE FROM queue WHERE ip=?", (ip,))
                return True
        if not self.budget("report"):
            return False
        stamp = datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds")
        status, _ = self.call("report", "/report", form={
            "ip": ip, "categories": ",".join(map(str, categories)), "comment": comment, "timestamp": stamp})
        # 422 here means AbuseIPDB already has this address from us within 15 minutes.
        if status not in (200, 422):
            if 400 <= status < 500 and status != 429:
                with self.lock, self.db:
                    self.db.execute("DELETE FROM queue WHERE ip=?", (ip,))
            raise OSError(f"AbuseIPDB report failed (HTTP {status})")
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO reported VALUES (?,?,?)", (ip, self.clock(), ",".join(rules)))
            self.db.execute("INSERT INTO reports VALUES (?,?,?)", (ip, self.clock(), ",".join(rules)))
            self.db.execute("DELETE FROM queue WHERE ip=?", (ip,))
        return True

    def work(self):
        """One bounded step; returns True when there may be more to do."""
        if not self.enabled or self.clock() < self.retry_at:
            return False
        try:
            busy = self.check_one()
            busy = self.report_one() or busy
            self.error = None
            return busy
        except (OSError, ValueError, sqlite3.Error) as error:
            message = str(error) if isinstance(error, OSError) and str(error).startswith("AbuseIPDB") else type(error).__name__
            if message != self.error:
                LOG.error("abuseipdb: %s", message)
            self.error, self.retry_at = message, self.clock() + 60
            return False

    def status(self):
        if not self.enabled:
            return {"state": "disabled", "message": "No AbuseIPDB API key configured; reputation lookups and reports are off"}
        with self.lock:
            now = self.clock()
            checks = self.db.execute("SELECT count(*) FROM calls WHERE kind='check' AND at>?", (now - 86400,)).fetchone()[0]
            reports = self.db.execute("SELECT count(*) FROM reported WHERE at>?", (now - 86400,)).fetchone()[0]
            pending = self.db.execute("SELECT count(*) FROM pending").fetchone()[0]
            paused = max(self.meta("paused:check", 0), self.meta("paused:report", 0))
        mode = "strict reporting" if self.reporting == "strict" else "reporting off"
        message = f"{checks} lookups and {reports} reports in 24 h ({mode}); {pending} lookups queued"
        if paused > now:
            return {"state": "error", "message": f"Rate limited by AbuseIPDB; {message}"}
        if self.error:
            return {"state": "error", "message": f"{self.error}; {message}"}
        return {"state": "ready", "message": message}
