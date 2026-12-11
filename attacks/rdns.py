"""Forward-confirmed reverse DNS for source addresses, resolved in the background.

A PTR record is whatever the address's owner chooses to publish, so a name only counts
when it resolves back to the same address. Only confirmed names can match the
well-known list, which keeps a spoofed `crawl-1.googlebot.com` PTR from earning a badge.
"""

from concurrent.futures import ThreadPoolExecutor, wait as futures_wait
import ipaddress
import socket
import threading
import time


# Suffix -> (label, homepage). Matched on whole labels, longest suffix first.
KNOWN = {
    "googlebot.com": ("Googlebot", "https://developers.google.com/search/docs/crawling-indexing/googlebot"),
    "google.com": ("Google", "https://www.google.com/"),
    "googleusercontent.com": ("Google Cloud", "https://cloud.google.com/"),
    "search.msn.com": ("Bingbot", "https://www.bing.com/webmasters/help/which-crawlers-does-bing-use-8c184ec0"),
    "applebot.apple.com": ("Applebot", "https://support.apple.com/en-us/119829"),
    "crawl.yahoo.net": ("Yahoo Slurp", "https://help.yahoo.com/kb/SLN22600.html"),
    "yandex.com": ("Yandex", "https://yandex.com/support/webmaster/robot-workings/check-yandex-robots.html"),
    "yandex.ru": ("Yandex", "https://yandex.com/support/webmaster/robot-workings/check-yandex-robots.html"),
    "yandex.net": ("Yandex", "https://yandex.com/support/webmaster/robot-workings/check-yandex-robots.html"),
    "baidu.com": ("Baidu", "https://www.baidu.com/"),
    "baidu.jp": ("Baidu", "https://www.baidu.com/"),
    "shodan.io": ("Shodan", "https://www.shodan.io/"),
    "censys-scanner.com": ("Censys", "https://censys.com/"),
    "censys.io": ("Censys", "https://censys.com/"),
    "shadowserver.org": ("Shadowserver", "https://www.shadowserver.org/"),
    "binaryedge.ninja": ("BinaryEdge", "https://www.binaryedge.io/"),
    "stretchoid.com": ("Stretchoid", "https://stretchoid.com/"),
    "internet-measurement.com": ("Driftnet", "https://internet-measurement.com/"),
    "onyphe.net": ("Onyphe", "https://www.onyphe.io/"),
    "criminalip.com": ("Criminal IP", "https://www.criminalip.io/"),
    "alphastrike.io": ("Alpha Strike Labs", "https://alphastrike.io/"),
    "leakix.org": ("LeakIX", "https://leakix.net/"),
    "leakix.net": ("LeakIX", "https://leakix.net/"),
    "rapid7.com": ("Rapid7", "https://www.rapid7.com/research/project-sonar/"),
    "ipip.net": ("IPIP.net", "https://en.ipip.net/"),
    "netsystemsresearch.com": ("Net Systems Research", "https://www.netsystemsresearch.com/"),
    "recyber.net": ("ReCyber", "https://recyber.net/"),
    "bitsight.net": ("BitSight", "https://www.bitsight.com/"),
    "academyforinternetresearch.org": ("Academy for Internet Research", "https://academyforinternetresearch.org/"),
    "palo-alto-networks.com": ("Palo Alto Cortex Xpanse", "https://www.paloaltonetworks.com/cortex/cortex-xpanse"),
    "internettl.org": ("InterNeTTL", "https://internettl.org/"),
    "plex.tv": ("Plex", "https://www.plex.tv/"),
    "uptimerobot.com": ("UptimeRobot", "https://uptimerobot.com/"),
    "amazonaws.com": ("AWS", "https://aws.amazon.com/"),
    "linode.com": ("Akamai Linode", "https://www.linode.com/"),
    "ip.linodeusercontent.com": ("Akamai Linode", "https://www.linode.com/"),
    "your-server.de": ("Hetzner", "https://www.hetzner.com/"),
    "ovh.net": ("OVHcloud", "https://www.ovhcloud.com/"),
    "vultrusercontent.com": ("Vultr", "https://www.vultr.com/"),
}
POSITIVE_TTL, NEGATIVE_TTL = 86400, 6 * 3600
CAPACITY = 20000


def known(name):
    labels = name.lower().rstrip(".").split(".")
    for start in range(len(labels)):
        match = KNOWN.get(".".join(labels[start:]))
        if match:
            return {"label": match[0], "url": match[1]}
    return None


def lookup(ip):
    """The confirmed hostname for `ip`, or None. Blocking; call from a worker."""
    try:
        name = socket.gethostbyaddr(ip)[0].rstrip(".")
    except (OSError, UnicodeError):
        return None
    if not name or len(name) > 253:
        return None
    family = socket.AF_INET6 if ":" in ip else socket.AF_INET
    try:
        forward = {info[4][0] for info in socket.getaddrinfo(name, None, family, socket.SOCK_STREAM)}
    except (OSError, UnicodeError):
        return None
    address = ipaddress.ip_address(ip)
    return name if any(ipaddress.ip_address(value.split("%")[0]) == address for value in forward) else None


class ReverseDNS:
    """Answers only from cache and queues misses, so the event API never waits on DNS."""

    def __init__(self, resolve=lookup, workers=16, clock=time.monotonic):
        self.resolve, self.clock = resolve, clock
        self.cache, self.pending = {}, set()
        self.lock = threading.Lock()
        self.pool = ThreadPoolExecutor(workers, thread_name_prefix="rdns")

    def get(self, ips, wait=0):
        """Cached names for `ips`. Misses are queued; up to `wait` seconds are spent on them,
        and slower ones fill in for later requests."""
        now, found, misses = self.clock(), {}, []
        with self.lock:
            for ip in ips:
                entry = self.cache.get(ip)
                if entry and entry[0] > now:
                    if entry[1]:
                        found[ip] = entry[1]
                elif ip not in self.pending:
                    self.pending.add(ip)
                    misses.append(ip)
        futures = {self.pool.submit(self.fill, ip): ip for ip in misses}
        if futures and wait > 0:
            done, _ = futures_wait(futures, timeout=wait)
            for future in done:
                if future.result():
                    found[futures[future]] = future.result()
        return found

    def fill(self, ip):
        try:
            name = self.resolve(ip)
        except Exception:
            name = None
        result = {"name": name, **({"known": known(name)} if known(name) else {})} if name else None
        with self.lock:
            self.pending.discard(ip)
            if len(self.cache) >= CAPACITY:
                now = self.clock()
                self.cache = {key: value for key, value in self.cache.items() if value[0] > now}
                while len(self.cache) >= CAPACITY:
                    self.cache.pop(next(iter(self.cache)))
            self.cache[ip] = (self.clock() + (POSITIVE_TTL if name else NEGATIVE_TTL), result)
        return result
