"""Private normalizer: existing Loki + NPM files -> durable outbox -> Loki/Prometheus."""

from collections import Counter
from datetime import timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo
import maxminddb

from abuseipdb import AbuseIPDB
from common import Client, UpstreamError
from events import COMPANION_REASON, COMPANION_WINDOW, COMPANIONS, KINDS, PARSERS, POLL_GAPS, POLL_IDLE, POLL_KEEP, POLL_KINDS, POLLED_PORTS, POLLERS_SHOWN, address, home_networks, identity, parse_flow, parse_npm, parse_plex, parse_plex_done, public, refine, retag, text, traffic_origin
from networks import Networks
from ssh_keys import SSHKeys


LOG = logging.getLogger("attacks")
SSH_MESSAGES = ("Invalid user |Failed |Accepted .* for |not allowed because|maximum authentication attempts|"
                "Connection (closed|reset) by|Disconnected from|Timeout before authentication|"
                "Unable to negotiate|banner exchange:|kex_exchange_identification:|ssh_dispatch_run_fatal:")
SELECTORS = {
    "connections": '{security_source="connections"} |= "attacks-flow-v1"',
    "endlessh": '{container="endlessh"} |~ "(^| )(ACCEPT|CLOSE) host=|Listening on"',
    "authelia": '{container="authelia"} |= "Unsuccessful" |= "authentication attempt"',
    "ssh": '{security_source="ssh"} |~ "' + SSH_MESSAGES + '"',
    "fail2ban": '{security_source="fail2ban"} |= " Ban "',
    "forgejo": '{container="forgejo"} |~ "' + SSH_MESSAGES + '"',
    "hytale": '{container="hytale-server"} |= "Disconnecting QuicConnectionAddress" |= "invalidIdentityToken"',
}
NANO = 1_000_000_000
ACTIVE_SESSIONS_SHOWN = 200
US_STATES = {
    "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR", "California": "CA", "Colorado": "CO",
    "Connecticut": "CT", "Delaware": "DE", "Florida": "FL", "Georgia": "GA", "Hawaii": "HI", "Idaho": "ID",
    "Illinois": "IL", "Indiana": "IN", "Iowa": "IA", "Kansas": "KS", "Kentucky": "KY", "Louisiana": "LA",
    "Maine": "ME", "Maryland": "MD", "Massachusetts": "MA", "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS",
    "Missouri": "MO", "Montana": "MT", "Nebraska": "NE", "Nevada": "NV", "New Hampshire": "NH", "New Jersey": "NJ",
    "New Mexico": "NM", "New York": "NY", "North Carolina": "NC", "North Dakota": "ND", "Ohio": "OH",
    "Oklahoma": "OK", "Oregon": "OR", "Pennsylvania": "PA", "Rhode Island": "RI", "South Carolina": "SC",
    "South Dakota": "SD", "Tennessee": "TN", "Texas": "TX", "Utah": "UT", "Vermont": "VT", "Virginia": "VA",
    "Washington": "WA", "West Virginia": "WV", "Wisconsin": "WI", "Wyoming": "WY", "District of Columbia": "DC",
}
# DB-IP names the United Kingdom's nations as its subdivisions; ISO 3166-2 codes for their flags.
GB_NATIONS = {"England": "GB-ENG", "Scotland": "GB-SCT", "Wales": "GB-WLS", "Northern Ireland": "GB-NIR"}


def window(client, query, start, end, budget=None):
    budget = [128] if budget is None else budget
    budget[0] -= 1
    if budget[0] < 0:
        raise UpstreamError("Log window exceeds query budget; checkpoint retained")
    rows = client.query(query, start, end)
    if len(rows) < 1000:
        return rows
    if start >= end:
        raise UpstreamError("A single log timestamp exceeds the page limit; refusing to skip events")
    middle = (start + end) // 2
    return window(client, query, start, middle, budget) + window(client, query, middle + 1, end, budget)


def cadence(contacts, at):
    """Follow an unconfirmed timer: the last contacts, and its interval once three agree."""
    if contacts and at - contacts[-1] < POLL_GAPS[0]:
        return [at], None
    contacts = (contacts + [at])[-3:]
    gaps = [b - a for a, b in zip(contacts, contacts[1:])]
    if len(gaps) == 2 and all(POLL_GAPS[0] <= value <= POLL_GAPS[1] for value in gaps) \
            and abs(gaps[0] - gaps[1]) <= max(30, 0.2 * max(gaps)):
        return contacts, gaps[1]
    return contacts, None


def on_cadence(since, interval):
    """Whether a contact `since` seconds after a poll lands on one of the poller's later
    polls. Measured pollers stay within 10 s (300 s timer) and 43 s (673 s, p99)."""
    beats = round(since / interval)
    return beats >= 1 and abs(since - beats * interval) <= max(20, 0.1 * interval)


class Store:
    def __init__(self, path, clock=time.time):
        self.lock = threading.RLock()
        self.clock = clock
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA synchronous=FULL;
            CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS seen (id TEXT PRIMARY KEY, at REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS seen_at ON seen(at);
            CREATE TABLE IF NOT EXISTS outbox (id TEXT PRIMARY KEY, ns INTEGER, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS counters
              (kind TEXT, category TEXT, country TEXT, origin TEXT, count INTEGER, seconds REAL,
               PRIMARY KEY(kind,category,country,origin));
            CREATE TABLE IF NOT EXISTS trapped
              (ip TEXT, port INTEGER, since REAL, changed REAL, PRIMARY KEY(ip,port));
            CREATE TABLE IF NOT EXISTS pollers
              (ip TEXT, port INTEGER, contacts TEXT NOT NULL, candidates TEXT NOT NULL, interval REAL,
               since REAL, confirmed REAL, last REAL NOT NULL, polled INTEGER NOT NULL, PRIMARY KEY(ip,port));
        """)
        # Old counters cannot be split by IP. Preserve them, explicitly unclassified.
        if "origin" not in {row[1] for row in self.db.execute("PRAGMA table_info(counters)")}:
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                self.db.execute("ALTER TABLE counters RENAME TO legacy_counters")
                self.db.execute("""CREATE TABLE counters
                    (kind TEXT, category TEXT, country TEXT, origin TEXT, count INTEGER, seconds REAL,
                     PRIMARY KEY(kind,category,country,origin))""")
                self.db.execute("INSERT INTO counters SELECT kind,category,country,'legacy',count,seconds FROM legacy_counters")
                self.db.execute("DROP TABLE legacy_counters")
        if self.get("started") is None:
            self.set("started", clock())
        if self.get("origins_started") is None:
            self.set("origins_started", clock())
        if self.get("pollers_started") is None:
            self.set("pollers_started", clock())

    def get(self, key, default=None):
        with self.lock:
            row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
            return json.loads(row[0]) if row else default

    def set(self, key, value):
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, json.dumps(value)))

    def known(self, source, key):
        with self.lock:
            return self.db.execute("SELECT 1 FROM seen WHERE id=?", (identity(source, key),)).fetchone() is not None

    def enqueue(self, item, source, key):
        with self.lock, self.db:
            observed = max(self.clock(), self.get("last_observed", 0) + .000001,
                           self.get("published", {}).get("through", 0) + .000001)
            item = {**item, "id": identity(source, key), "source": source, "observedAt": observed,
                    "origin": item.get("origin", traffic_origin(item["ip"]))}
            country = item.get("countryCode", "ZZ")
            if self.db.execute("SELECT 1 FROM seen WHERE id=?", (item["id"],)).fetchone():
                return False
            if self.db.execute("SELECT count(*) FROM outbox").fetchone()[0] >= 50000:
                raise UpstreamError("Outbox full; source checkpoint has not advanced")
            self.db.execute("INSERT INTO seen VALUES (?,?)", (item["id"], self.clock()))
            self.db.execute("INSERT INTO outbox VALUES (?,?,?)",
                            (item["id"], int(observed * NANO), json.dumps(item, allow_nan=False)))
            self.db.execute("INSERT OR REPLACE INTO meta VALUES ('last_observed',?)", (json.dumps(observed),))
            self.db.execute("""
                INSERT INTO counters VALUES (?,?,?,?,1,?)
                ON CONFLICT(kind,category,country,origin) DO UPDATE SET
                    count=count+1, seconds=seconds+excluded.seconds
            """, (item["kind"], item["type"], country, item["origin"], item.get("duration", 0)))
            if item["kind"] == "endlessh_close" or (item["origin"] == "external" and item["kind"] == "endlessh_open"):
                self.track(item)
        return True

    def track(self, item):
        timestamp = item["timestamp"]
        if timestamp < max(self.get("origins_started"), self.get("endlessh_restart", 0)):
            return
        self.db.execute("""INSERT INTO trapped VALUES (?,?,?,?)
            ON CONFLICT(ip,port) DO UPDATE SET since=excluded.since, changed=excluded.changed
            WHERE excluded.changed > changed OR (excluded.changed = changed AND excluded.since IS NULL)""",
                        (item["ip"], item["sourcePort"],
                         timestamp if item["kind"] == "endlessh_open" else None, timestamp))
        if self.db.execute("SELECT count(*) FROM trapped WHERE since IS NOT NULL").fetchone()[0] > 4096:
            raise UpstreamError("Endlessh active-session limit exceeded; checkpoint retained")
        self.db.execute("DELETE FROM trapped WHERE since IS NULL AND changed<?", (self.clock() - 172800,))

    def poll(self, ip, port, at):
        """Whether this contact is a regular status poller's poll. Three contacts whose two
        gaps fall within POLL_GAPS and agree to within 20% (or 30 s) confirm one; after that
        only contacts on its timer (a whole number of intervals after the last poll, so a
        missed poll is fine) are polls. Anything else from the address, such as a scanner's
        retry or a one-off exploit attempt, stays an attack and doesn't move the timer. If
        the timer drifts, three rejected contacts forming a fresh cadence re-anchor it. A day
        of silence starts over; `since` and `confirmed` keep the first confirming cadence,
        which the server hides retroactively. History lives in the database so a restart
        doesn't relabel a known poller."""
        with self.lock, self.db:
            row = self.db.execute("""SELECT contacts,candidates,interval,since,confirmed,last,polled
                FROM pollers WHERE ip=? AND port=?""", (ip, port)).fetchone()
            contacts, candidates, interval, since, confirmed, last, polled = \
                (json.loads(row[0]), json.loads(row[1]), *row[2:]) if row else ([], [], None, None, None, None, False)
            if last is not None and at <= last + 5:
                # Duplicates, replayed log windows and a contact's trailing packets share the
                # verdict of the contact just judged.
                return bool(polled)
            if contacts and at - contacts[-1] > POLL_IDLE:
                contacts, candidates, interval = [], [], None
            if interval is None:
                contacts, interval = cadence(contacts, at)
                if interval is not None and confirmed is None:
                    since, confirmed = contacts[0], at
                poller = interval is not None
            elif on_cadence(at - contacts[-1], interval):
                beats = round((at - contacts[-1]) / interval)
                interval = 0.75 * interval + 0.25 * (at - contacts[-1]) / beats
                contacts, candidates, poller = (contacts + [at])[-3:], [], True
            else:
                candidates, fresh = cadence(candidates, at)
                poller = fresh is not None
                if poller:
                    contacts, candidates, interval = candidates, [], fresh
            self.db.execute("INSERT OR REPLACE INTO pollers VALUES (?,?,?,?,?,?,?,?,?)",
                            (ip, port, json.dumps(contacts), json.dumps(candidates), interval, since, confirmed,
                             at, poller))
            # Loki keeps 30 days, so a lapsed confirmation older than that hides nothing.
            self.db.execute("""DELETE FROM pollers WHERE (confirmed IS NULL AND last<?) OR last<?
                OR (interval IS NULL AND confirmed<?)""", (at - 2 * POLL_GAPS[1], at - POLL_KEEP, at - POLL_KEEP))
            return poller

    def polling(self, ip, port, at):
        """Whether `at` belongs to a confirmed poller's poll: it trails the last poll, or lands
        on its timer. Sources are read separately, so a rejection can be judged before its
        own flow; retries, scanner contacts and other one-offs in between are not polls."""
        with self.lock:
            row = self.db.execute("SELECT contacts,interval FROM pollers WHERE ip=? AND port=?", (ip, port)).fetchone()
        if not row or row[1] is None:
            return False
        since = at - json.loads(row[0])[-1]
        return abs(since) <= 5 or on_cadence(since, row[1])

    def pollers(self):
        with self.lock:
            rows = self.db.execute("""SELECT ip,port,interval,since,confirmed,last FROM pollers
                WHERE confirmed IS NOT NULL ORDER BY last DESC LIMIT ?""", (POLLERS_SHOWN,)).fetchall()
        return [{"ip": ip, "port": port, "interval": interval, "since": since, "confirmed": confirmed, "lastSeen": last}
                for ip, port, interval, since, confirmed, last in rows]

    def restart(self, timestamp):
        with self.lock, self.db:
            if timestamp > self.get("endlessh_restart", 0):
                self.db.execute("DELETE FROM trapped WHERE changed<=?", (timestamp,))
                self.db.execute("INSERT OR REPLACE INTO meta VALUES ('endlessh_restart',?)", (json.dumps(timestamp),))

    def publish(self):
        # Publish the open set only when all preceding closes are visible in Loki.
        # The API bounds its completed-duration query by the same watermark.
        if self.db.execute("SELECT 1 FROM outbox LIMIT 1").fetchone():
            return
        sessions = [row[0] for row in self.db.execute("SELECT since FROM trapped WHERE since IS NOT NULL")]
        # The newest sessions identify which loaded "stuck" events are still open.
        active = [list(row) for row in self.db.execute(
            "SELECT ip, port, since FROM trapped WHERE since IS NOT NULL ORDER BY since DESC LIMIT ?",
            (ACTIVE_SESSIONS_SHOWN,))]
        value = {"through": max(self.clock(), self.get("last_observed", 0)), "sessions": sessions, "active": active}
        self.db.execute("INSERT OR REPLACE INTO meta VALUES ('published',?)", (json.dumps(value),))

    def trapping(self):
        with self.lock:
            published = self.get("published", {"through": 0, "sessions": []})
        now = self.clock()
        active = [{"ip": ip, "sourcePort": port, "since": since} for ip, port, since in published.get("active", [])]
        return {"connections": len(published["sessions"]),
                "seconds": sum(max(0, now - since) for since in published["sessions"]),
                "opened": sorted(published["sessions"]),
                "active": active, "activeTruncated": len(active) < len(published["sessions"]),
                "asOf": now, "through": published["through"], "since": self.get("origins_started")}

    def flush(self, client):
        with self.lock:
            rows = self.db.execute("SELECT id,ns,body FROM outbox ORDER BY ns,id LIMIT 1000").fetchall()
        if not rows:
            with self.lock, self.db:
                self.publish()
            return
        streams = {}
        for _, ns, body in rows:
            item = json.loads(body)
            key = (item["source"], item["type"], item["kind"], item.get("origin", "legacy"))
            streams.setdefault(key, []).append([str(ns), body])
        client.request("/loki/api/v1/push", payload={"streams": [
            {"stream": {"job": "attacks", "source": key[0], "type": key[1], "kind": key[2], "origin": key[3]},
             "values": values} for key, values in streams.items()
        ]})
        # A crash after delivery may replay IDs. The UI deduplicates those IDs.
        with self.lock, self.db:
            self.db.executemany("DELETE FROM outbox WHERE id=?", ((row[0],) for row in rows))
            self.db.execute("DELETE FROM seen WHERE at<? AND id NOT IN (SELECT id FROM outbox)",
                            (self.clock() - 172800,))
            self.publish()

    def metrics(self):
        with self.lock:
            rows = self.db.execute("SELECT kind,category,country,origin,count,seconds FROM counters").fetchall()
            queued = self.db.execute("SELECT count(*) FROM outbox").fetchone()[0]
            active = [row[0] for row in self.db.execute("SELECT since FROM trapped WHERE since IS NOT NULL")]
        result = ["# TYPE attacks_events_total counter", "# TYPE attacks_endlessh_seconds_total counter",
                  f"attacks_outbox_events {queued}", f"attacks_started_seconds {self.get('started')}",
                  f"attacks_origins_started_seconds {self.get('origins_started')}",
                  "# TYPE attacks_endlessh_trapped_connections gauge",
                  f"attacks_endlessh_trapped_connections {len(active)}",
                  "# TYPE attacks_endlessh_trapped_now_seconds gauge",
                  f"attacks_endlessh_trapped_now_seconds {sum(max(0, self.clock() - since) for since in active)}"]
        present = {(row[0], row[3]) for row in rows}
        for kind, (category, _, _) in KINDS.items():
            for origin in ("own", "external", "poller"):
                if (kind, origin) not in present:
                    rows.append((kind, category, "ZZ", origin, 0, 0))
        for kind, category, country, origin, count, seconds in rows:
            labels = f'kind="{kind}",type="{category}",country="{country}",origin="{origin}"'
            result.append(f"attacks_events_total{{{labels}}} {count}")
            if kind == "endlessh_close":
                result.append(f'attacks_endlessh_seconds_total{{country="{country}",origin="{origin}"}} {seconds}')
        return "\n".join(result) + "\n"


class Geo:
    def __init__(self, path):
        self.path, self.reader, self.modified = Path(path), None, None
        self.status = {"state": "unavailable", "message": "Local GeoIP database not installed"}

    def reload(self):
        try:
            modified = self.path.stat().st_mtime
            if modified != self.modified:
                reader = maxminddb.open_database(str(self.path))
                if self.reader:
                    self.reader.close()
                self.reader, self.modified = reader, modified
            built = self.reader.metadata().build_epoch
            stale = time.time() - built > 62 * 86400
            self.status = {"state": "stale" if stale else "ready",
                           "message": "Local GeoIP database is over 62 days old" if stale else "Offline IP geolocation",
                           "updatedAt": built}
        except (OSError, ValueError, maxminddb.InvalidDatabaseError) as error:
            if self.reader:
                self.reader.close()
            self.reader, self.modified = None, None
            self.status = {"state": "unavailable", "message": f"GeoIP unavailable ({type(error).__name__})"}
            LOG.warning(self.status["message"])

    def enrich(self, item):
        if not public(item["ip"]):
            return {**item, "location": "Private / reserved network"}
        if not self.reader:
            return {**item, "location": "Location unavailable"}
        try:
            record = self.reader.get(item["ip"])
        except (ValueError, maxminddb.InvalidDatabaseError) as error:
            self.reader.close()
            self.reader, self.modified = None, None
            self.status = {"state": "unavailable", "message": f"GeoIP lookup failed ({type(error).__name__})"}
            LOG.error(self.status["message"])
            return {**item, "location": "Location unavailable"}
        if not record:
            return {**item, "location": "Location unknown"}
        country = record.get("country", {}).get("iso_code", "ZZ")
        if len(country) != 2 or any(letter not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" for letter in country):
            country = "ZZ"
        place = record.get("city", {}).get("names", {}).get("en")
        nation = record.get("country", {}).get("names", {}).get("en", country)
        state = (record.get("subdivisions") or [{}])[0].get("names", {}).get("en")
        # US city names repeat across states, so US places read "City, ST". DB-IP carries the state's name but no code;
        # territories such as Puerto Rico are countries of their own there and already read unambiguously.
        if country == "US" and place:
            place = ", ".join(filter(None, (place, US_STATES.get(state, state))))
        region = (f"US-{US_STATES[state]}" if country == "US" and state in US_STATES
                  else GB_NATIONS.get(state) if country == "GB" else None)
        result = {**item, "countryCode": country, "location": text(", ".join(filter(None, (place, nation)))),
                  **({"region": region} if region else {})}
        location = record.get("location", {})
        lat, lon = location.get("latitude"), location.get("longitude")
        if isinstance(lat, (int, float)) and isinstance(lon, (int, float)) and -90 <= lat <= 90 and -180 <= lon <= 180:
            result.update(latitude=lat, longitude=lon)
        return result


class Collector:
    def __init__(self, store, loki, geo, npm, keys=None, networks=None, plex="/plex-logs", plex_zone=None, reputation=None):
        self.store, self.loki, self.geo, self.npm = store, loki, geo, Path(npm)
        self.reputation = reputation
        self.contacts = {}
        zone = os.environ.get("PLEX_LOG_TZ", "UTC")
        self.plex, self.plex_zone = Path(plex), plex_zone or (timezone.utc if zone == "UTC" else ZoneInfo(zone))
        self.status = {name: {"state": "waiting"} for name in (*SELECTORS, "npm", "plex", "delivery")}
        self.last_tick = 0
        self.last_geo = 0
        self.capture = store.get("capture", {})
        self.keys = keys or SSHKeys(os.environ.get("SSH_KEYS_PATH", "/keys/ssh-keys.json"))
        self.networks = networks or Networks(os.environ.get("NETWORK_DATA_DIR", "/geo"))

    def enrich(self, item):
        own = self.own_traffic()
        if own["state"] != "ready":
            raise UpstreamError(own["message"])
        item = self.companion(item)
        origin = traffic_origin(item["ip"], own["networks"])
        if origin == "external" and self.polled(item):
            origin = "poller"
        return {**refine(self.keys.annotate(self.networks.enrich(self.geo.enrich(item)))), "origin": origin}

    def polled(self, item):
        """Contacts from a regular status poller, and Hytale's rejection of its handshake."""
        if item.get("port") not in POLLED_PORTS or item["kind"] not in POLL_KINDS:
            return False
        if item["kind"] in ("service_connection", "game_ping"):
            return self.store.poll(item["ip"], item["port"], item["timestamp"])
        return item["kind"] == "hytale_rejected" and self.store.polling(item["ip"], item["port"], item["timestamp"])

    def companion(self, item):
        """Relabel a companion-port connection with no recent game-port contact as a scan."""
        if item["kind"] != "service_connection":
            return item
        port, at = item["port"], item["timestamp"]
        if port in COMPANIONS.values():
            if len(self.contacts) > 20000:
                self.contacts = {key: value for key, value in self.contacts.items() if value > at - COMPANION_WINDOW}
            self.contacts[(item["ip"], port)] = max(at, self.contacts.get((item["ip"], port), at))
        elif port in COMPANIONS:
            last = self.contacts.get((item["ip"], COMPANIONS[port]))
            if last is None or not at - COMPANION_WINDOW <= last <= at + 5:
                return {**retag(item, "port_scan"), "technique": "port-scan", "reason": COMPANION_REASON}
        return item

    def collect(self, item, source, key):
        if self.store.enqueue(item, source, key) and self.reputation:
            try:
                self.reputation.observe(item)
            except sqlite3.Error as error:
                LOG.error("abuseipdb: %s", type(error).__name__)

    def own_traffic(self):
        ready = "ownNetworks" in self.capture and time.time() - self.capture.get("timestamp", 0) <= 90
        return {"state": "ready" if ready else "error",
                "message": "LAN, tailnet and home IPv6 traffic excluded from attack totals" if ready
                else "Fresh host network metadata unavailable; source checkpoints retained",
                "networks": home_networks(self.capture.get("ownNetworks", []))}

    def refresh_capture(self, now):
        query = SELECTORS["connections"] + ' |= "heartbeat"'
        for ns, line, _ in self.loki.query(query, int((now - 90) * NANO), int((now - 3) * NANO)):
            item = parse_flow(line, ns / NANO)
            if item and item.get("heartbeat") and item["timestamp"] >= self.capture.get("timestamp", 0):
                self.capture = item
                self.store.set("capture", item)

    def raw(self, source, now):
        cursor = self.store.get("cursor:" + source, int((now - 600) * NANO))
        end = min(cursor + 60 * NANO, int((now - 3) * NANO))
        if cursor < (now - 29 * 86400) * NANO:
            raise UpstreamError("Checkpoint predates Loki retention; explicit operator recovery required")
        start = max(0, cursor - 120 * NANO)
        counts = Counter()
        for ns, line, labels in window(self.loki, SELECTORS[source], start, end):
            item = PARSERS[source](line, ns / NANO)
            if not item:
                continue
            if item.get("heartbeat"):
                if item["timestamp"] >= self.capture.get("timestamp", 0):
                    self.capture = item
                    self.store.set("capture", item)
                continue
            if item.get("restart"):
                self.store.restart(item["timestamp"])
                continue
            key = json.dumps([ns, labels, line], sort_keys=True)
            counts[key] += 1
            self.collect(self.enrich(item), source, f"{key}:{counts[key]}")
        self.store.set("cursor:" + source, end)
        return {"lagSeconds": max(0, now - end / NANO)}

    def files(self, now):
        return self.tail(now, "npm", self.npm, "*_access.log*", parse_npm, "NPM access")

    def plex_logs(self, now):
        parse = lambda line: parse_plex(line, self.plex_zone)
        return self.tail(now, "plex", self.plex, "Plex Media Server*.log*", parse, "Plex", answer=parse_plex_done)

    def tail(self, now, name, directory, pattern, parse, label, answer=None):
        """Reads new log lines. With `answer`, a request waits for the line that logs its
        response status, up to the end of the current read."""
        if not directory.is_dir():
            raise UpstreamError(f"{label} log directory is unavailable")
        paths = sorted(directory.glob(pattern))
        paths = [path for path in paths if not path.name.endswith(".gz") and not path.is_symlink()]
        if not paths:
            raise UpstreamError(f"No readable {label} logs found")
        if len(paths) > 1024:
            raise UpstreamError(f"Unexpected number of {label} log files")
        positions = self.store.get(f"{name}_positions", {})
        bootstrap = self.store.get("started") - 600
        skipped = self.store.get(f"{name}_bootstrap_bytes", 0)
        for path in paths:
            held = {}
            with path.open("rb") as stream:
                stat = os.fstat(stream.fileno())
                key = f"{stat.st_dev}:{stat.st_ino}"
                saved = positions.get(key)
                if saved is None:
                    if stat.st_mtime < bootstrap:
                        continue
                    offset = max(0, stat.st_size - 1024 * 1024)
                    skipped += offset
                else:
                    offset = saved["offset"] if saved["offset"] <= stat.st_size else 0
                stream.seek(offset)
                if saved is None and offset:
                    stream.readline(65537)
                for _ in range(5000):
                    offset = stream.tell()
                    line = stream.readline(65537)
                    if not line:
                        break
                    if not line.endswith(b"\n"):
                        stream.seek(offset)
                        if len(line) > 65536:
                            raise UpstreamError(f"{label} line exceeds limit; checkpoint retained")
                        break
                    decoded = line.decode("utf-8", errors="replace")
                    done = answer(decoded) if answer else None
                    if done:
                        waiting = held.pop(done[0], None)
                        if waiting:
                            self.collect(self.enrich({**waiting[0], "status": done[1]}), name, waiting[1])
                        continue
                    item = parse(decoded)
                    if not item or item["timestamp"] < bootstrap:
                        continue
                    event_key = f"{key}:{offset}:{line!r}"
                    request = item.pop("requestId", None)
                    throttle = item.pop("throttle", None)
                    if throttle:
                        # Summarised classes share one key per window, so repeats skip enrichment entirely.
                        event_key = throttle
                        if self.store.known(name, event_key):
                            continue
                    if answer and request and item["kind"] != "plex_client":
                        if request in held:
                            # A reused request number: the earlier request's answer was not logged.
                            self.collect(self.enrich(held[request][0]), name, held[request][1])
                        held[request] = (item, event_key)
                        continue
                    self.collect(self.enrich(item), name, event_key)
                positions[key] = {"offset": stream.tell(), "seen": now}
            # Responses logged after this read are not waited for.
            for item, event_key in held.values():
                self.collect(self.enrich(item), name, event_key)
        positions = {key: value for key, value in positions.items() if value["seen"] >= now - 7 * 86400}
        self.store.set(f"{name}_positions", positions)
        self.store.set(f"{name}_bootstrap_bytes", skipped)
        return {"bootstrapSkippedBytes": skipped}

    def tick(self):
        now = time.time()
        try:
            self.refresh_capture(now)
        except (UpstreamError, OSError, ValueError) as error:
            LOG.error("Host network metadata refresh failed: %s", type(error).__name__)
        if now - self.last_geo >= 60:
            self.geo.reload()
            self.keys.reload()
            self.networks.reload()
            self.last_geo = now
        for name in (*SELECTORS, "npm", "plex", "delivery"):
            try:
                if name in SELECTORS:
                    detail = self.raw(name, now)
                elif name == "npm":
                    detail = self.files(now)
                elif name == "plex":
                    detail = self.plex_logs(now)
                else:
                    self.store.flush(self.loki)
                    detail = {}
                self.status[name] = {"state": "ready", "lastSuccess": time.time(), **(detail or {})}
            except (UpstreamError, OSError, ValueError, sqlite3.Error) as error:
                previous = self.status[name]
                message = str(error) if isinstance(error, UpstreamError) else type(error).__name__
                if previous.get("message") != message:
                    LOG.error("%s: %s", name, message)
                self.status[name] = {**previous, "state": "error", "message": message}
        self.last_tick = time.time()

    def snapshot(self):
        sources = {key: dict(value) for key, value in self.status.items()}
        if time.time() - self.capture.get("timestamp", 0) > 90:
            sources["connections"] = {**sources["connections"], "state": "error",
                                      "message": "Host capture heartbeat missing or stale"}
        own = self.own_traffic()
        trapping = {**self.store.trapping(), "available": own["state"] == "ready" and all(
            sources[name]["state"] == "ready" and sources[name].get("lagSeconds", 0) <= 90
            and time.time() - sources[name].get("lastSuccess", 0) <= 90 for name in ("endlessh", "delivery"))}
        return {"sources": sources, "geo": self.geo.status,
                **({"abuseipdb": self.reputation.status()} if self.reputation else {}), "sshKeys": self.keys.status, "networks": self.networks.status,
                "ownTraffic": own, "pollers": self.store.pollers(),
                "pollersStarted": self.store.get("pollers_started"), "trapping": trapping,
                "lastTick": self.last_tick, "capture": self.capture,
                "startedAt": self.store.get("started")}


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    state = Path(os.environ.get("STATE_DIR", "/state"))
    state.mkdir(parents=True, exist_ok=True)
    store = Store(state / "collector.sqlite")
    reputation = AbuseIPDB(state / "abuseipdb.sqlite", os.environ.get("ABUSEIPDB_API_KEY", "").strip(),
                           os.environ.get("ABUSEIPDB_REPORTING", "strict").strip().lower())
    collector = Collector(store, Client(os.environ.get("LOKI_URL", "http://loki:3100")),
                          Geo(os.environ.get("GEOIP_PATH", "/geo/GeoIP.mmdb")),
                          os.environ.get("NPM_LOG_DIR", "/npm"), plex=os.environ.get("PLEX_LOG_DIR", "/plex-logs"),
                          reputation=reputation)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == "/reputation":
                ips = [ip for ip in parse_qs(url.query).get("ip", [])[:300] if address(ip) == ip]
                body = json.dumps(reputation.lookup(ips))
                content_type, code = "application/json", 200
            elif url.path in ("/reputation/grades", "/reputation/summary"):
                since = parse_qs(url.query).get("since", ["0"])[0]
                since = float(since) if re.fullmatch(r"\d{1,12}(\.\d+)?", since) else 0
                summary = url.path.endswith("summary")
                body = json.dumps(({"enabled": True, **reputation.summary(since)} if summary
                                   else {"enabled": True, "grades": reputation.grades(since)})
                                  if reputation.enabled else {"enabled": False})
                content_type, code = "application/json", 200
            elif self.path == "/metrics":
                status = collector.snapshot()
                body = store.metrics()
                for name, value in status["sources"].items():
                    body += f'attacks_source_ready{{source="{name}"}} {int(value["state"] == "ready")}\n'
                body += f'attacks_source_ready{{source="own_traffic"}} {int(status["ownTraffic"]["state"] == "ready")}\n'
                body += f'attacks_capture_suppressed_total {collector.capture.get("suppressed", 0)}\n'
                content_type = "text/plain; version=0.0.4"
                code = 200
            elif self.path in ("/status", "/healthz"):
                body = json.dumps(collector.snapshot())
                content_type = "application/json"
                code = 200 if time.time() - collector.last_tick < 90 else 503
            else:
                self.send_error(404)
                return
            raw = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *_):
            pass

    http = ThreadingHTTPServer(("0.0.0.0", 9108), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()

    def reputation_worker():
        while True:
            time.sleep(0.2 if reputation.work() else 2)
    threading.Thread(target=reputation_worker, daemon=True).start()
    while True:
        collector.tick()
        time.sleep(2)


if __name__ == "__main__":
    main()
