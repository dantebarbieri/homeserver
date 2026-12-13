"""Read-only, same-origin UI API. No arbitrary LogQL/PromQL or upstream URLs."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import logging
import math
import mimetypes
import os
from pathlib import Path
import re
import threading
import time
from urllib.parse import parse_qs, urlsplit

from abuseipdb import GRADES
from common import UpstreamError, clients
from rdns import ReverseDNS
from events import LEGACY_TYPES, NOT_SERVED, OWN_NETWORKS, POLL_KINDS, POLLERS_SHOWN, SEVERITIES, SEVERITY, TECHNIQUES, TYPES, VERDICTS, home_networks, kinds_at_least, traffic_origin
from signatures import classify


ROOT = Path(__file__).parent / "static"
MAP_ASSETS = {path.name for path in ROOT.glob("world-*.json")
              if re.fullmatch(r"world-(110m|50m|10m)-[0-9a-f]{12}\.json", path.name)}
STATIC = {"index.html", "styles.css", "app.mjs", "model.mjs", "map-view.mjs", "pwa.mjs", "sw.js",
          "atlas.mjs", "favicon.svg", "flags.woff2", "flags-LICENSE.txt", "flag-us-tx-apple.svg", "flag-us-tx-noto.svg",
          "manifest.webmanifest",
          "apple-touch-icon.png", "icon-192.png", "icon-512.png", "globe.mjs", "globe-draw.mjs", "geo-vendor.mjs",
          "geo-vendor-LICENSE.txt", "atlas-worker.mjs"} | MAP_ASSETS
ALIASES = {"apple-touch-icon-precomposed.png": "apple-touch-icon.png"}
RANGES = {"1h": 3600, "6h": 21600, "24h": 86400, "7d": 604800, "30d": 2592000}
LIMIT = 250
SCAN_PAGE, SCAN_PAGES = 1000, 5
NANO = 1_000_000_000
CVE = re.compile(r"CVE-\d{4}-\d{4,7}")
CVES_SHOWN = 40
CVES_LISTED = 1000
YEAR = re.compile(r"(?:19|20)\d{2}")


def load_cve_info(path=Path(__file__).with_name("cve-info.json")):
    """Each known CVE's (platform, product, published), from build_cve_paths.py."""
    try:
        return {cve: tuple(row) for cve, row in json.loads(path.read_text(encoding="utf-8"))["cves"].items()}
    except (OSError, ValueError, KeyError, TypeError):
        logging.warning("cve-info.json unavailable: CVE products and dates are not shown")
        return {}


CVE_INFO = load_cve_info()
# Kinds whose stored path can be labelled at read time, for events collected before techniques existed.
WEB_KINDS = ("http_probe", "http_denied", "plex_probe")


class BadRequest(Exception):
    pass


def parameters(query):
    try:
        raw = parse_qs(query, keep_blank_values=True, max_num_fields=20, strict_parsing=True)
        if any(len(values) != 1 for values in raw.values()):
            raise ValueError()
        return {key: values[0] for key, values in raw.items()}
    except ValueError:
        raise BadRequest("Invalid query parameters") from None


def choices(value, allowed, label):
    values = value.split(",")
    if len(values) > len(allowed) or len(set(values)) != len(values) or not set(values) <= set(allowed):
        raise BadRequest(f"Unknown {label}")
    return values


def alternatives(values):
    return "|".join(re.escape(value) for value in values)


def reputation_of(grades):
    """Maps an address to its (grade, reported) pair. Unchecked means no high, medium or
    clean answer; reporting is independent of the grade, as in the browser's pickers."""
    known = {ip: grade for grade in ("clean", "medium", "high") for ip in grades.get(grade, ())}
    reported = set(grades.get("reported", ()))
    return lambda ip: (known.get(ip, "unchecked"), ip in reported)


def reputation_match(selected, grades):
    # Address sets stay out of LogQL: Loki evaluates `ip=~"a|b|…"` per line, and a few
    # hundred graded addresses turn a sub-second query into one that outlives the API.
    if grades is None:
        raise BadRequest("Reputation filtering needs an AbuseIPDB key")
    of = reputation_of(grades)

    def match(ip):
        grade, reported = of(ip)
        return grade in selected or (reported and "reported" in selected)
    return match


def event_query(params, now, networks=(), pollers=()):
    if set(params) - {"range", "type", "outcome", "severity", "technique", "cve", "platform", "product", "year", "ip",
                      "country", "asn", "reputation", "before", "after", "own", "pollers"}:
        raise BadRequest("Unknown filter")
    period = params.get("range", "24h")
    if period not in RANGES:
        raise BadRequest("Unknown time range")
    labels = retyped = ""
    if params.get("type"):
        categories = choices(params["type"], TYPES, "event type")
        # Older streams carry a type since split up; read them too, then keep what they became.
        legacy = [old for old, new in LEGACY_TYPES.items() if set(new) & set(categories)]
        labels = ",type=~" + json.dumps(alternatives([*categories, *legacy]))
        if legacy:
            retyped = " | type=~" + json.dumps(alternatives(categories))
    selector = scope(params, networks, pollers, labels) + retyped
    if params.get("outcome"):
        outcomes = choices(params["outcome"], VERDICTS, "outcome")
        selector += " | verdict=~" + json.dumps(alternatives(outcomes))
    if params.get("severity"):
        if params["severity"] not in SEVERITIES:
            raise BadRequest("Unknown severity")
        if params["severity"] != SEVERITIES[0]:
            selector += " | kind=~" + json.dumps(alternatives(kinds_at_least(params["severity"])))
    if params.get("technique"):
        techniques = choices(params["technique"], TECHNIQUES, "technique")
        selector += " | technique=~" + json.dumps(alternatives(techniques))
    selector += cve_selector(params)
    if params.get("ip"):
        try:
            ip = str(ipaddress.ip_address(params["ip"]))
        except ValueError:
            raise BadRequest("Enter a complete IPv4 or IPv6 address") from None
        selector += " | ip=" + json.dumps(ip)
    if params.get("country"):
        if not re.fullmatch(r"[A-Z]{2}", params["country"]):
            raise BadRequest("Invalid country code")
        selector += " | countryCode=" + json.dumps(params["country"])
    if params.get("asn"):
        if not re.fullmatch(r"[1-9][0-9]{0,9}", params["asn"]):
            raise BadRequest("Invalid network number")
        selector += " | asn=" + json.dumps(params["asn"])
    if params.get("reputation"):
        choices(params["reputation"], GRADES, "reputation grade")
    start, end = int((now - RANGES[period]) * NANO), int(now * NANO)
    if "before" in params and "after" in params:
        raise BadRequest("Use one cursor direction")
    for key in ("before", "after"):
        if key in params:
            value = params[key]
            if not value.isdigit() or len(value) > 20:
                raise BadRequest("Invalid cursor")
            cursor = int(value)
            if not 0 < cursor <= end:
                raise BadRequest("Cursor outside supported range")
            if key == "before":
                # Loki's end is exclusive: a page before `cursor` stops just short of it.
                end = cursor
            else:
                start = max(start, cursor)
    return selector + ' | __error__=""', start, max(start, end)


def scope(params, networks, pollers, labels=""):
    """The parsed stream, without own traffic and status pollers unless asked for."""
    for key, label in (("own", "own-traffic"), ("pollers", "status-poller")):
        if params.get(key, "0") not in ("0", "1"):
            raise BadRequest(f"Unknown {label} setting")
    hidden = [origin for origin in ("own", "poller") if params.get("pollers" if origin == "poller" else origin) != "1"]
    if len(hidden) == 2:
        labels = ',origin!~"own|poller"' + labels
    elif hidden:
        labels = f",origin!={json.dumps(hidden[0])}" + labels
    selector = '{job="attacks"' + labels + "} | json" + RETYPE
    if "own" in hidden:
        selector += exclude_own(networks)
    if "poller" in hidden:
        selector += exclude_pollers(pollers)
    return selector


# Gives "game" streams (LEGACY_TYPES) their game's type, so filters and counts see one set of types.
# The stream's own `type` wins over the parsed field, which Loki renames type_extracted.
RETYPE = (' | label_format type=`{{ if eq .type "game" }}{{ if eq .service "Hytale" }}hytale{{ else }}satisfactory'
          '{{ end }}{{ else }}{{ .type }}{{ end }}`')


def cve_filter(params):
    """The CVEs the cve, platform, product and year filters allow: None for any CVE at all
    (cve=any), False when none of them is set."""
    if not any(params.get(key) for key in ("cve", "platform", "product", "year")):
        return False
    allowed = None
    if params.get("cve") and params["cve"] != "any":
        cves = params["cve"].split(",")
        if len(cves) > CVES_SHOWN or len(set(cves)) != len(cves) or not all(CVE.fullmatch(cve) for cve in cves):
            raise BadRequest("Invalid CVE identifier")
        allowed = set(cves)
    if params.get("product") and not params.get("platform"):
        raise BadRequest("A product filter needs its platform")
    for key in ("platform", "product"):
        if params.get(key) and (len(params[key]) > 120 or not params[key].isprintable()):
            raise BadRequest(f"Invalid {key}")
    years = set(params["year"].split(",")) if params.get("year") else set()
    if years and not all(YEAR.fullmatch(year) or year == "unpublished" for year in years):
        raise BadRequest("Invalid year")
    if params.get("platform") or years:
        described = {cve for cve, (platform, product, published) in CVE_INFO.items()
                     if (not params.get("platform") or platform == params["platform"])
                     and (not params.get("product") or product == params["product"])
                     and (not years or (published[:4] or "unpublished") in years)}
        allowed = described if allowed is None else allowed & described
    return allowed


def cve_selector(params):
    allowed = cve_filter(params)
    if allowed is False:
        return ""
    if allowed is None:
        return ' | cves!=""'
    if not allowed:
        return ' | cves="-"'  # Nothing matches; still a valid query.
    # Events list their CVEs comma-separated; match any allowed one, whole.
    return " | cves=~" + json.dumps(f"(.*,)?({'|'.join(sorted(allowed))})(,.*)?")


def described(item):
    """An event with the platform, product and NVD publish date of each CVE it names."""
    found = {cve: CVE_INFO[cve] for cve in CVE.findall(item.get("cves") or "") if cve in CVE_INFO}
    return {**item, "cveInfo": {cve: dict(zip(("platform", "product", "published"), row)) for cve, row in found.items()}} \
        if found else item


def retyped(item):
    """A stored event with its current type: the same rule as RETYPE."""
    if item.get("type") in LEGACY_TYPES:
        return {**item, "type": "hytale" if item.get("service") == "Hytale" else "satisfactory"}
    return item


def labelled(item):
    """An older web event with the technique its stored path shows. Its query string was never
    stored, so only path signatures apply, and filters only match techniques stored at collection."""
    if "technique" in item or item.get("kind") not in WEB_KINDS or not isinstance(item.get("path"), str):
        return item
    plex = item.get("type") == "plex"
    served = not plex and item.get("status") not in NOT_SERVED
    found = classify(item.get("method") or "GET", item["path"], item.get("host") or "", served=served,
                     service="plex" if plex else "web")
    return {**item, **found.fields(), "techniqueInferred": True} if found else item


def origin_of(item, networks, pollers):
    if item.get("origin") == "own" or traffic_origin(item["ip"], networks) == "own":
        return "own"
    if item.get("origin") == "poller" or any(
            (ip, port) == (item["ip"], item.get("port")) and item["kind"] in POLL_KINDS
            and any((start is None or start <= item["timestamp"]) and item["timestamp"] < end for start, end in hidden)
            for ip, port, hidden in pollers):
        return "poller"
    return "external"


def exclude_own(networks):
    # Missing origin labels are pre-upgrade events, not missing history.
    return "".join(f" | ip != ip({json.dumps(cidr)})" for cidr in (*OWN_NETWORKS, *networks))


def poll_windows(started, since, confirmed):
    """When a poller's polls carry the external label: before classification existed, and
    its confirming cadence. Everything else from it was judged by the collector."""
    start = since - 5  # a rejection can be logged just before its flow
    return ((None, confirmed),) if start <= started else ((None, started), (start, confirmed))


def exclude_pollers(pollers):
    # The collector lists at most POLLERS_SHOWN pairs, so this stays a short filter rather
    # than the address sets reputation_match keeps out of LogQL.
    kinds = json.dumps("|".join(POLL_KINDS))
    clauses = []
    for ip, port, hidden in pollers:
        if len(hidden) == 1:
            keep = f"timestamp >= {hidden[0][1]:.6f}"
        else:
            (_, started), (start, end) = hidden
            keep = f"(timestamp >= {started:.6f} and (timestamp < {start:.6f} or timestamp >= {end:.6f}))"
        clauses.append(f' | (ip != {json.dumps(ip)} or port != "{port}" or kind !~ {kinds} or {keep})')
    return "".join(clauses)


class API:
    def __init__(self, loki, prometheus, collector, rdns=None):
        self.loki, self.prometheus, self.collector, self.rdns = loki, prometheus, collector, rdns
        self.slots = threading.BoundedSemaphore(6)

    def grades(self, params):
        """Reputation grades for the range, or None without an AbuseIPDB key."""
        since = time.time() - RANGES.get(params.get("range", "24h"), 0)
        data = self.collector.request("/reputation/grades", {"since": f"{since:.0f}"})
        return data.get("grades") if data.get("enabled") else None

    def events(self, params):
        networks, pollers = self.context(self.collector.request("/status"))
        query, start, end = event_query(params, time.time(), networks, pollers)
        forward = "after" in params
        position = None
        if params.get("reputation"):
            match = reputation_match(params["reputation"].split(","), self.grades(params))
            expected = self.matching(query, start, end, match)
            rows, position = self.scan(query, start, end, forward, (networks, pollers),
                                       lambda item: match(item["ip"]), expected) if expected else ([], None)
        else:
            rows = self.page(query, start, end, forward, (networks, pollers), LIMIT + 1)
        more = len(rows) > LIMIT
        # Do not silently drop events sharing a pagination timestamp.
        if more and rows[LIMIT - 1]["cursor"] == rows[LIMIT]["cursor"]:
            raise UpstreamError("Event timestamp exceeds page capacity; narrow the filters")
        rows = rows[:LIMIT]
        following = rows[-1]["cursor"] if rows else None
        if not more and position is not None:
            # The scan stopped before the range ended: resume at the timestamp it left unread.
            # Backward pages end just before `before`; forward polls start at `next + 1`.
            more, following = True, str(position + 1 if not forward else position - 1)
        unique = {item["id"]: item for item in rows}
        # Poller addresses are public and graded too; the reputation filter and facets match them.
        ips = sorted({item["ip"] for item in unique.values() if item["origin"] != "own"})
        try:
            reputation = self.collector.request("/reputation", [("ip", ip) for ip in ips]) if ips else {}
        except UpstreamError:
            reputation = {}
        names = self.rdns.get((ip for ip in ips if ipaddress.ip_address(ip).is_global), wait=1.5) if self.rdns else {}
        for item in unique.values():
            if isinstance(reputation.get(item["ip"]), dict) and item["origin"] != "own":
                item["reputation"] = reputation[item["ip"]]
            if item["ip"] in names and item["origin"] != "own":
                item["rdns"] = names[item["ip"]]
        return {"events": sorted(unique.values(), key=lambda item: int(item["cursor"]), reverse=True),
                "more": more, "next": following,
                "latest": str(max((int(item["cursor"]) for item in rows), default=end)),
                "queriedAt": time.time()}

    def names(self, params):
        """Confirmed hostnames for up to 64 public addresses, for names the events call missed."""
        if set(params) != {"ip"}:
            raise BadRequest("Expected ip")
        values = params["ip"].split(",")
        if len(values) > 64 or len(set(values)) != len(values):
            raise BadRequest("Too many addresses")
        try:
            ips = [str(ipaddress.ip_address(value)) for value in values]
        except ValueError:
            raise BadRequest("Invalid address") from None
        public = [ip for ip in ips if ipaddress.ip_address(ip).is_global]
        return {"names": self.rdns.get(public, wait=3) if self.rdns and public else {}}

    def page(self, query, start, end, forward, context, limit):
        """Up to `limit` normalized events in [start, end), ordered in the paging direction."""
        data = self.loki.request("/loki/api/v1/query_range", {
            "query": query, "start": start, "end": end,
            "direction": "forward" if forward else "backward", "limit": limit,
        })
        if data.get("status") != "success" or data.get("data", {}).get("resultType") != "streams":
            raise UpstreamError("Invalid event response from Loki")
        rows = []
        for stream in data["data"]["result"]:
            for ns, line in stream["values"]:
                item = json.loads(line)
                if isinstance(item, dict):
                    item = retyped(item)
                if (not isinstance(item, dict) or item.get("type") not in TYPES
                        or not isinstance(item.get("id"), str) or not isinstance(item.get("ip"), str)):
                    raise UpstreamError("Invalid normalized event")
                origin = origin_of(item, *context)
                rows.append({**described(labelled(item)), "origin": origin, "cursor": ns,
                             "severity": SEVERITY.get(item.get("kind"), "low")})
        rows.sort(key=lambda item: int(item["cursor"]), reverse=not forward)
        return rows

    def matching(self, query, start, end, match):
        """About how many events in [start, end) come from addresses passing `match`. Rounding
        the window up only overcounts; zero is the only answer trusted without a scan."""
        seconds = max(1, -(-(end - start) // NANO))
        rows = self.loki_metrics(f"sum by (ip) (count_over_time({query} | keep ip [{seconds}s]))", time=str(end))
        return sum(float(row["value"][1]) for row in rows if match(row["metric"].get("ip", "")))

    def scan(self, query, start, end, forward, context, keep, expected):
        """Events passing `keep`, read in bounded Loki pages. Returns up to LIMIT + 1 matches and,
        unless the range was read to its end, the oldest (or newest) timestamp left unread.
        Reaching the `expected` count stops early but still returns a cursor: events
        delivered after the count could be newer than ones not read yet."""
        matches = []
        for _ in range(SCAN_PAGES):
            rows = self.page(query, start, end, forward, context, SCAN_PAGE)
            if len(rows) < SCAN_PAGE:
                return matches + [item for item in rows if keep(item)], None
            # The page may have cut the last timestamp short: re-read it whole on the next page.
            boundary = int(rows[-1]["cursor"])
            whole = [item for item in rows if int(item["cursor"]) != boundary]
            if not whole:
                raise UpstreamError("Event timestamp exceeds page capacity; narrow the filters")
            matches += [item for item in whole if keep(item)]
            if len(matches) > LIMIT:
                return matches, None
            if len(matches) >= expected:
                break
            if forward:
                start = boundary
            else:
                end = boundary + 1
        return matches, boundary

    def prometheus_query(self, query, **params):
        endpoint = "/api/v1/query_range" if "start" in params else "/api/v1/query"
        data = self.prometheus.request(endpoint, {"query": query, "timeout": "8s", **params})
        if data.get("status") != "success" or not isinstance(data.get("data", {}).get("result"), list):
            raise UpstreamError("Invalid metrics response from Prometheus")
        return data["data"]["result"]

    @staticmethod
    def context(status):
        """Own networks, and known status pollers as (ip, port, poll_windows) from the collector's status."""
        own = status.get("ownTraffic", {})
        if own.get("state") != "ready":
            raise UpstreamError("Own-traffic classification unavailable; check host capture health")
        pollers = set()
        for item in status.get("pollers", ())[:POLLERS_SHOWN]:
            try:
                times = [float(value) for value in (status["pollersStarted"], item["since"], item["confirmed"])]
                if not all(map(math.isfinite, times)):
                    raise ValueError
                pollers.add((str(ipaddress.ip_address(item["ip"])), int(item["port"]), poll_windows(*times)))
            except (KeyError, TypeError, ValueError):
                raise UpstreamError("Invalid status-poller list") from None
        return home_networks(own["networks"]), tuple(sorted(pollers))

    def loki_metrics(self, query, **params):
        ranged = "start" in params
        endpoint = "/loki/api/v1/query_range" if ranged else "/loki/api/v1/query"
        data = self.loki.request(endpoint, {"query": query, **params})
        if (data.get("status") != "success"
                or data.get("data", {}).get("resultType") != ("matrix" if ranged else "vector")):
            raise UpstreamError("Invalid statistics response from Loki")
        return data["data"]["result"]

    def sources(self, params):
        period = params.get("range", "24h")
        if set(params) - {"range", "own", "pollers"} or period not in RANGES:
            raise BadRequest("Unknown source range")
        base = scope(params, *self.context(self.collector.request("/status")))
        instant = {"time": str(int(time.time() * NANO))}

        def top(labels):
            query = f'topk(12, sum by ({labels}) (count_over_time({base} | keep {labels} | __error__="" [{period}])))'
            rows = []
            for row in self.loki_metrics(query, **instant):
                count = float(row["value"][1])
                if not math.isfinite(count):
                    raise UpstreamError("Source statistics contain an invalid value")
                rows.append({**row["metric"], "count": count})
            return sorted(rows, key=lambda row: -row["count"])

        with ThreadPoolExecutor(2) as pool:
            countries, asns = pool.map(top, ("countryCode", "asn,networkOrganization"))
        countries = [row for row in countries if re.fullmatch(r"[A-Z]{2}", row.get("countryCode", ""))]
        asns = [row for row in asns if re.fullmatch(r"[1-9][0-9]{0,9}", row.get("asn", ""))]
        return {"range": period, "countries": countries, "networks": asns, "queriedAt": time.time()}

    def facets(self, params):
        # Type, outcome, severity, technique and reputation filters are applied by the browser, so
        # each picker can count its options against the others without another round trip. CVE
        # filters (CVE, platform, product, year) are a scope like a source: they filter the
        # counts, and the CVE list ignores them so the browser can offer the rest.
        if set(params) - {"range", "ip", "country", "asn", "cve", "platform", "product", "year", "own", "pollers"}:
            raise BadRequest("Unknown facet filter")
        context = self.context(self.collector.request("/status"))
        now = time.time()
        query, _, _ = event_query(params, now, *context)
        unscoped, _, _ = event_query({key: value for key, value in params.items()
                                      if key not in ("cve", "platform", "product", "year")}, now, *context)
        period = params.get("range", "24h")
        try:
            grades = self.grades(params)
        except UpstreamError:
            grades = None
        # With a key, one query counts per source address and Python joins the grades, so the
        # cost doesn't grow with the number of graded addresses (see reputation_match).
        labels = "type,verdict,kind,technique" + (",ip" if grades is not None else "")
        instant = {"time": str(int(now * NANO))}
        with ThreadPoolExecutor(2) as pool:
            rows = pool.submit(self.loki_metrics,
                               f"sum by ({labels}) (count_over_time({query} | keep {labels} [{period}]))", **instant)
            listed = pool.submit(self.loki_metrics,
                                 f'sum by (cves) (count_over_time({unscoped} | cves!="" | keep cves [{period}]))', **instant)
            rows, listed = rows.result(), listed.result()
        of = reputation_of(grades) if grades is not None else None
        merged = {}
        for row in rows:
            value = float(row["value"][1])
            if not math.isfinite(value):
                raise UpstreamError("Facet counts contain an invalid value")
            metric = row["metric"]
            if metric.get("type") not in TYPES or metric.get("verdict") not in VERDICTS:
                continue
            technique = metric.get("technique") if metric.get("technique") in TECHNIQUES else ""
            key = (metric["type"], metric["verdict"], SEVERITY.get(metric.get("kind"), "low"), technique,
                   of(metric.get("ip", "")) if of else None)
            merged[key] = merged.get(key, 0) + value
        counts = [{"type": t, "outcome": v, "severity": s, "technique": q, "count": c,
                   **({"reputation": grade[0], "reported": grade[1]} if grade else {})}
                  for (t, v, s, q, grade), c in merged.items()]
        cves = {}
        for row in listed:
            value = float(row["value"][1])
            if not math.isfinite(value):
                raise UpstreamError("CVE counts contain an invalid value")
            for cve in set(CVE.findall(row["metric"].get("cves", ""))):
                cves[cve] = cves.get(cve, 0) + value
        top = sorted(cves.items(), key=lambda pair: (-pair[1], pair[0]))[:CVES_LISTED]
        return {"range": period, "queriedAt": now, "reputation": grades is not None, "counts": counts,
                "cves": [{"cve": cve, "count": count, **dict(zip(("platform", "product", "published"), CVE_INFO.get(cve, ())))}
                         for cve, count in top]}

    def stats(self, params):
        period = params.get("range", "24h")
        if set(params) - {"range"} or period not in RANGES:
            raise BadRequest("Unknown statistics range")
        now, seconds = time.time(), RANGES[period]
        status = self.collector.request("/status")
        trapping = dict(status["trapping"])
        # Time held inside the window: open sessions count from the window start at the
        # earliest, and a close counts only the part of its duration after that start.
        window_start = now - seconds
        opened = trapping.pop("opened", None) or []
        if trapping.get("asOf") is not None:
            inside = [since for since in opened if since > window_start]
            trapping["windowConnections"] = len(inside)
            trapping["windowSeconds"] = (sum(max(0, trapping["asOf"] - since) for since in inside)
                                         + (len(opened) - len(inside)) * max(0, trapping["asOf"] - window_start))
        query = scope({}, *self.context(status))
        query += f' | observedAt <= {float(trapping["through"]):.6f} | __error__=""'
        instant = {"time": str(int(now * NANO))}
        counts = query + " | keep type,kind"
        step = max(60, seconds // 120)
        # Loki aligns range samples to the step grid. Query full buckets on that
        # grid, then evaluate the current partial bucket without future timestamps.
        end = int(now) // step * step
        start = end - seconds + step
        partial = int(now) - end

        def abuse_summary():
            try:
                return self.collector.request("/reputation/summary", {"since": f"{now - seconds:.0f}"})
            except UpstreamError:
                return {"enabled": True, "error": "Report history unavailable"}

        # The queries are independent; waiting on each in turn made the card as slow as their sum.
        with ThreadPoolExecutor(7) as pool:
            totals = pool.submit(self.loki_metrics, f"sum by (type,kind) (count_over_time({counts}[{period}]))", **instant)
            trapped = pool.submit(self.loki_metrics,
                f'sum(sum_over_time({query} | kind="endlessh_close"'
                f' | label_format held=`{{{{ maxf 0 (minf .duration (subf .timestamp {window_start:.6f})) }}}}`'
                f' | keep held | unwrap held | __error__="" [{period}]))',
                **instant)
            lifetime_trapped = pool.submit(self.prometheus_query, 'sum(attacks_endlessh_seconds_total{origin="external"})')
            sources = pool.submit(self.loki_metrics, f'count(sum by (ip) (count_over_time({query} | keep ip [{period}])))', **instant)
            abuse = pool.submit(abuse_summary)
            timeline = pool.submit(self.loki_metrics, f"sum(count_over_time({counts}[{step}s])) * 60 / {step}",
                                   start=str(start * NANO), end=str(end * NANO), step=step)
            tail = pool.submit(self.loki_metrics, f"sum(count_over_time({counts}[{partial}s])) * 60 / {partial}",
                               **instant) if partial else None
            totals, trapped, lifetime_trapped, sources, abuse, timeline = (
                future.result() for future in (totals, trapped, lifetime_trapped, sources, abuse, timeline))
            tail = tail.result() if tail else None

        def value(row):
            result = float(row["value"][1])
            if not math.isfinite(result):
                raise UpstreamError("Statistics contain an invalid value")
            return result
        points = {int(float(at)): number for row in timeline for at, number in row["values"]}
        timeline = [[at, points.get(at, "0")] for at in range(start, end + 1, step)]
        if partial:
            timeline.append([int(now), str(value(tail[0])) if tail else "0"])
        return {"range": period, "totals": [{**row["metric"], "value": value(row)} for row in totals],
                "trappedSeconds": value(trapped[0]) if trapped else 0,
                "lifetimeTrappedSeconds": value(lifetime_trapped[0]) if lifetime_trapped else None,
                "trapping": trapping,
                "sources": int(value(sources[0])) if sources else 0, "abuse": abuse,
                "timeline": timeline,
                "available": True, "queriedAt": now}


def serve(host="127.0.0.1", port=8080):
    api = API(*clients(), rdns=ReverseDNS() if os.environ.get("ATTACKS_RDNS", "on") != "off" else None)

    class Handler(BaseHTTPRequestHandler):
        def do_HEAD(self):
            self.do_GET(head=True)

        def do_GET(self, head=False):
            url = urlsplit(self.path)
            status, content_type, body = 200, "application/json", b""
            asset = False
            try:
                if url.path.startswith("/api/"):
                    if not api.slots.acquire(blocking=False):
                        raise UpstreamError("Query capacity exhausted; retry shortly")
                    try:
                        params = parameters(url.query)
                        if url.path == "/api/events":
                            result = api.events(params)
                        elif url.path == "/api/stats":
                            result = api.stats(params)
                        elif url.path == "/api/sources":
                            result = api.sources(params)
                        elif url.path == "/api/rdns":
                            result = api.names(params)
                        elif url.path == "/api/facets":
                            result = api.facets(params)
                        elif url.path == "/api/status" and not params:
                            result = api.collector.request("/status")
                            result.get("trapping", {}).pop("opened", None)
                        else:
                            raise BadRequest("Unknown API route")
                        body = json.dumps(result, allow_nan=False).encode()
                    finally:
                        api.slots.release()
                elif url.path == "/healthz":
                    body = b'{"status":"ok"}'
                else:
                    name = "index.html" if url.path == "/" else url.path.removeprefix("/")
                    # iOS also probes the legacy precomposed name before reading the page's link.
                    name = ALIASES.get(name, name)
                    if name not in STATIC:
                        status, body = 404, b'{"error":"Not found"}'
                    else:
                        compressed = ROOT / (name + ".gz")
                        gzip = "gzip" in self.headers.get("Accept-Encoding", "").lower().replace(" ", "").split(",") and compressed.is_file()
                        body = (compressed if gzip else ROOT / name).read_bytes()
                        asset = True
                        content_type = ("text/javascript" if name.endswith((".mjs", ".js"))
                                        else "application/manifest+json" if name.endswith(".webmanifest")
                                        else "font/woff2" if name.endswith(".woff2")
                                        else "application/geo+json" if name.endswith(".geojson")
                                        else mimetypes.guess_type(name)[0] or "application/octet-stream")
            except BadRequest as error:
                status, body = 400, json.dumps({"error": str(error)}).encode()
            except (UpstreamError, OSError, ValueError, KeyError, TypeError) as error:
                logging.error("API unavailable: %s", type(error).__name__)
                message = str(error) if isinstance(error, UpstreamError) else "Telemetry response unavailable"
                status, body = 503, json.dumps({"error": message}).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "public, max-age=31536000, immutable" if asset and name in MAP_ASSETS else "no-store")
            if asset:
                self.send_header("X-Attacks-Asset", "1")
                self.send_header("Vary", "Accept-Encoding")
                if gzip:
                    self.send_header("Content-Encoding", "gzip")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
                             "connect-src 'self'; font-src 'self'; worker-src 'self'; manifest-src 'self'; "
                             "base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
            self.end_headers()
            if not head:
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        def log_message(self, *_):
            # Request queries can include IPs/usernames; don't echo them to logs.
            pass

    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    serve(args.host, args.port)
