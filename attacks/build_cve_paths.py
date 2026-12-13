"""Build cve-paths.json: request paths that public CVE scanner templates send, by path.

Reads a checkout of projectdiscovery/nuclei-templates (MIT) and keeps, for every HTTP
template classified with a CVE, the paths it requests. A path several unrelated templates
share (such as /, /login or /wp-admin/admin-ajax.php) says nothing about which CVE a scanner
was after, so only paths with at most MAX_TEMPLATES templates are kept.

    git clone --depth 1 https://github.com/projectdiscovery/nuclei-templates /tmp/nuclei
    uv run --no-project --with pyyaml python attacks/build_cve_paths.py /tmp/nuclei /tmp/nvd

It also writes cve-info.json: for each CVE the collector can label, the platform and product it
targets (WordPress plugins grouped under WordPress) and NVD's publish date. NVD's yearly feeds
are downloaded into the second directory and reused from there.

The collector only applies this table to requests nothing here served (see signatures.py).
"""

import gzip
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import parse_qsl, unquote
from urllib.request import urlopen

import yaml


MAX_TEMPLATES = 6
OUTPUT = Path(__file__).with_name("cve-paths.json")
LICENSE = Path(__file__).with_name("cve-paths-LICENSE.txt")
INFO = Path(__file__).with_name("cve-info.json")
# Hosts whose plugins make up most of their CVEs: the filter groups those under the host.
PLATFORMS = {"wordpress": "wordpress", "joomla": "joomla", "drupal": "drupal", "prestashop": "prestashop",
             "magento": "magento", "typo3": "typo3", "jenkins": "jenkins"}
KNOWN_WORDS = {"wordpress": "WordPress", "php": "PHP", "api": "API", "cms": "CMS", "wp": "WP", "nas": "NAS", "dvr": "DVR",
               "ip": "IP", "http": "HTTP", "ftp": "FTP", "sql": "SQL", "ui": "UI", "vpn": "VPN"}
# Hand-written signatures' CVEs, as (platform, product, name). These win over templates, which
# can be about another product carrying the flaw (Log4Shell templates mostly target Log4j users).
HAND_PRODUCTS = {
    **dict.fromkeys(("CVE-2021-44228", "CVE-2021-45046"), ("apache", "log4j", "Apache Log4j")),
    **dict.fromkeys(("CVE-2021-34473", "CVE-2021-34523", "CVE-2021-31207"), ("microsoft", "exchange server", "Microsoft Exchange Server")),
    **dict.fromkeys(("CVE-2018-10561", "CVE-2018-10562"), ("dasan", "gpon router", "Dasan GPON router")),
    "CVE-2014-8361": ("realtek", "realtek sdk", "Realtek SDK"),
    "CVE-2015-2051": ("dlink", "dir-645", "D-Link DIR-645"),
    "CVE-2016-20016": ("mvpower", "mvpower dvr", "MVPower DVR"),
    "CVE-2017-17215": ("huawei", "hg532", "Huawei HG532"),
    "CVE-2017-18368": ("zyxel", "p660hn", "Zyxel P660HN"),
    "CVE-2024-12847": ("netgear", "dgn1000", "Netgear DGN1000"),
    "CVE-2024-3721": ("tbk", "dvr-4104", "TBK DVR-4104"),
    "CVE-2025-34037": ("linksys", "e-series", "Linksys E-Series"),
    **{cve: ("plex", "plex media server", "Plex Media Server") for cve in (
        "CVE-2014-9181", "CVE-2014-9304", "CVE-2025-34158", "CVE-2026-96651", "CVE-2026-96652", "CVE-2026-96654",
        "CVE-2026-96655", "CVE-2026-96656")},
}
# Vendor names the templates spell as slugs.
PLATFORM_NAMES = {"Zohocorp": "Zoho", "Lfprojects": "LF Projects", "N8n": "n8n"}
# CVEs whose template has no product metadata, so their names come from a title that runs the
# vendor, product, versions and flaw together. Checked by hand, as (platform, product).
NAME_FIXES = {
    "CVE-2005-3128": ("SquirrelMail", "SquirrelMail"), "CVE-2007-2449": ("Apache", "Tomcat"),
    "CVE-2010-1871": ("Red Hat", "JBoss Seam"), "CVE-2018-11714": ("TP-Link", "TL-WR840N"),
    "CVE-2020-10532": ("WatchGuard", "Fireware AD Helper"), "CVE-2020-19363": ("Vtiger", "Vtiger CRM"),
    "CVE-2020-9039": ("Couchbase", "Couchbase Server"), "CVE-2021-28073": ("ntop", "ntopng"),
    "CVE-2021-33829": ("Drupal", "CKEditor"), "CVE-2021-38154": ("Canon", "Catwalk Server"),
    "CVE-2021-41691": ("OS4Ed", "OpenSIS"), "CVE-2024-51211": ("OS4Ed", "OpenSIS"),
    "CVE-2021-45027": ("Softlink", "Oliver Library Server"), "CVE-2022-28987": ("Zoho", "ManageEngine ADSelfService Plus"),
    "CVE-2023-33193": ("Emby", "Emby Server"), "CVE-2023-34990": ("Fortinet", "FortiWLM"),
    **dict.fromkeys(("CVE-2023-34092", "CVE-2025-31125", "CVE-2025-31486", "CVE-2025-46565"), ("Vite", "Vite")),
    **dict.fromkeys(("CVE-2023-49785", "CVE-2024-38514"), ("NextChat", "NextChat")),
    "CVE-2023-52163": ("Digiever", "DS-2105 Pro"), "CVE-2023-54391": ("Proxmox", "Proxmox VE"),
    "CVE-2024-13985": ("Dahua", "EIMS"), "CVE-2024-20439": ("Cisco", "Smart Licensing Utility"),
    "CVE-2024-21485": ("Plotly", "Dash"), "CVE-2024-2330": ("Netentsec", "NS-ASG Application Security Gateway"),
    "CVE-2024-27718": ("Smart", "S200 Management Platform"), "CVE-2024-28734": ("Coda", "Coda"),
    "CVE-2024-31750": ("F-logic", "DataCube3"), "CVE-2024-32735": ("CyberPower", "PowerPanel Enterprise"),
    **dict.fromkeys(("CVE-2024-3300", "CVE-2025-5086", "CVE-2025-6204", "CVE-2025-6205"), ("Dassault Systèmes", "DELMIA Apriso")),
    "CVE-2024-34470": ("HSC", "Mailinspector"), "CVE-2024-37393": ("SecurEnvoy", "SecurEnvoy"),
    "CVE-2024-37728": ("OfficeWeb365", "OfficeWeb365"), "CVE-2024-37881": ("WordPress", "SiteGuard"),
    "CVE-2024-38475": ("SonicWall", "SMA 100"), "CVE-2024-53704": ("SonicWall", "SonicOS SSL VPN"),
    "CVE-2024-40711": ("Veeam", "Backup & Replication"), "CVE-2024-4257": ("BlueNet Technology", "Clinical Browsing System"),
    **dict.fromkeys(("CVE-2024-4322", "CVE-2024-4841"), ("LoLLMS", "LoLLMS WebUI")),
    "CVE-2024-45488": ("One Identity", "Safeguard for Privileged Passwords"), "CVE-2024-47533": ("Cobbler", "Cobbler"),
    "CVE-2024-48248": ("NAKIVO", "Backup & Replication"), "CVE-2024-48455": ("Netis", "Wi-Fi Router"),
    "CVE-2024-50340": ("Symfony", "Symfony"), "CVE-2024-5082": ("Sonatype", "Nexus Repository 2"),
    "CVE-2024-51978": ("Brother", "Printers"), "CVE-2024-52875": ("GFI", "Kerio Control"),
    **dict.fromkeys(("CVE-2024-5420", "CVE-2024-5421"), ("SEH Computertechnik", "utnserver Pro")),
    "CVE-2024-54767": ("AVM", "FRITZ!Box 7530 AX"),
    **dict.fromkeys(("CVE-2024-55415", "CVE-2024-55416"), ("DevDojo", "Voyager")),
    "CVE-2024-55457": ("MasterSAM", "Star Gate"), "CVE-2024-6235": ("Citrix", "NetScaler Console"),
    "CVE-2026-3055": ("Citrix", "NetScaler"), "CVE-2024-7029": ("AVTECH", "IP Camera"),
    "CVE-2024-7120": ("Raisecom", "MSG Gateways"), "CVE-2024-7339": ("TVT", "DVR"),
    "CVE-2025-0107": ("Palo Alto Networks", "Expedition"), "CVE-2025-0674": ("Elber", "ESE DVB-S/S2"),
    "CVE-2025-10204": ("LG", "AC Smart II"),
    **dict.fromkeys(("CVE-2025-11371", "CVE-2025-14611"), ("Gladinet", "CentreStack & Triofox")),
    "CVE-2025-30406": ("Gladinet", "CentreStack"), "CVE-2025-12480": ("Gladinet", "Triofox"),
    **dict.fromkeys(("CVE-2025-11700", "CVE-2025-9316"), ("N-able", "N-central")),
    "CVE-2025-12055": ("MPDV", "HYDRA X"), "CVE-2025-1562": ("WordPress", "Cart Abandonment Recovery by FunnelKit"),
    "CVE-2025-15503": ("Sangfor", "OSM"), "CVE-2025-22214": ("Landray", "EIS"),
    **dict.fromkeys(("CVE-2025-22952", "CVE-2024-29028", "CVE-2024-29029", "CVE-2024-29030"), ("Memos", "Memos")),
    "CVE-2025-24963": ("Vitest", "Vitest"),
    **dict.fromkeys(("CVE-2025-2746", "CVE-2025-2747", "CVE-2025-2748"), ("Kentico", "Xperience")),
    "CVE-2025-29085": ("Vipshop", "Saturn Console"), "CVE-2025-34038": ("Weaver", "E-cology"),
    "CVE-2025-34040": ("Seeyon", "Zhiyuan OA"), "CVE-2025-34152": ("Shenzhen Aitemi", "M300 Wi-Fi Repeater"),
    "CVE-2025-34300": ("Sawtooth Software", "Lighthouse Studio"), "CVE-2025-36845": ("Eveo", "URVE Web Manager"),
    "CVE-2025-4009": ("Evertz", "SDVN 3080ipx-10G"), "CVE-2025-41242": ("VMware", "Spring Framework"),
    **dict.fromkeys(("CVE-2025-44136", "CVE-2025-44137"), ("MapTiler", "Tileserver-php")),
    "CVE-2025-44148": ("MailEnable", "MailEnable"), "CVE-2025-47188": ("Mitel", "SIP Phones"),
    "CVE-2025-48954": ("Discourse", "Discourse"), "CVE-2025-52665": ("Ubiquiti", "UniFi Access"),
    "CVE-2026-34908": ("Ubiquiti", "UniFi OS"), "CVE-2025-53118": ("Securden", "Unified PAM"),
    "CVE-2025-55190": ("Argo", "Argo CD"),
    **dict.fromkeys(("CVE-2025-57788", "CVE-2025-34028"), ("Commvault", "Command Center")),
    "CVE-2025-6197": ("Grafana", "Grafana"), "CVE-2025-6403": ("Code-Projects", "School Fees Payment System"),
    "CVE-2025-8868": ("Progress", "Chef Automate"), "CVE-2026-114509": ("Laravel", "TokenGuard"),
    "CVE-2026-21858": ("n8n", "n8n"), "CVE-2026-24423": ("SmarterTools", "SmarterMail"),
    "CVE-2026-26341": ("Tattile", "Camera"), "CVE-2026-27645": ("changedetection.io", "changedetection.io"),
    "CVE-2026-29014": ("MetInfo", "MetInfo CMS"), "CVE-2026-40887": ("Vendure", "Vendure"),
    "CVE-2026-41940": ("cPanel", "cPanel & WHM"), "CVE-2026-42031": ("CKAN", "CKAN"),
    "CVE-2026-44551": ("Open WebUI", "Open WebUI"), "CVE-2026-64849": ("LF Projects", "MLflow"),
    "CVE-2026-82329": ("JFrog", "Artifactory"), "CVE-2026-33478": ("WWBN", "AVideo"),
    "CVE-2025-54782": ("NestJS", "DevTools Integration"), "CVE-2026-120413": ("WordPress", "Yoast SEO"),
    "CVE-2014-5187": ("WordPress", "Tom M8te"), "CVE-2024-27956": ("WordPress", "WP Automatic"),
    "CVE-2024-9047": ("WordPress", "WordPress File Upload"), "CVE-2023-6389": ("WordPress", "WordPress Toolbar"),
    "CVE-2012-5913": ("WordPress", "WordPress Integrator"),
}
# Hosts whose plugin names templates often prefix or suffix with the host's own name.
HOST_AFFIXES = re.compile(r"^(?:wordpress|prestashop)\s+(?=\S)|\s+(?:wordpress\s+)?plugin$|(?<!\sfor)\s+wordpress$", re.I)
CVE = re.compile(r"CVE-\d{4}-\d{4,7}")
# Where a template name's product ends and its affected versions begin, such as
# "Solr 9.4.0-9.10.1", "Voyager <=1.8.0", "CodiMD <2.5.4" or "Pinot before 1.3.0".
VERSION = re.compile(r"\s*[<>]=?\s*v?\d|\s+v?\d+(?:\.\d+)+|\s+(?:before|prior to|through|up to|versions?)(?:\s|$)")
# Words of a flaw, not a product: "Brother Printers – Authentication Bypass" names the product first,
# "Unauthenticated Remote Code Execution – Bricks" last.
FLAW = re.compile(r"(?:^|(?<=\s))(?<!factor )(?:unauthenticated|authenticated|authentication|remote|code execution|rce|bypass|injection|xss|"
                  r"(?:memory |information )?disclosure|"
                  r"cross-site|disclosure|traversal|upload|ssrf|inclusion|command|default|password|vulnerability)\b", re.I)
RAW = re.compile(r"^\s*([A-Z]+)\s+(\S+)\s+HTTP/", re.M)
# Paths that say nothing about a specific product even when few templates use them.
GENERIC = frozenset({
    "/", "/admin", "/api", "/api/v1", "/api/v2", "/auth", "/config", "/console", "/dashboard", "/debug",
    "/download", "/graphql", "/health", "/home", "/index.asp", "/index.htm", "/index.html", "/index.jsp",
    "/index.php", "/info", "/login", "/login.php", "/login.html", "/logout", "/manager", "/mcp", "/metrics",
    "/register", "/search", "/signin", "/signup", "/sse", "/status", "/test", "/upload", "/user", "/users",
    "/version", "/ws", "/robots.txt", "/favicon.ico", "/sitemap.xml", "/.env", "/.git/config",
    "/wp-login.php", "/xmlrpc.php", "/wp-json", "/api/login", "/api/user", "/api/users", "/api/config",
    "/api/status", "/api/version", "/api/info", "/api/auth", "/cgi-bin", "/admin/login", "/user/login",
})
# WordPress core and other shared routes: a plugin's template using them doesn't name the plugin.
GENERIC_PREFIXES = ("/wp-json/wp/v2/", "/wp-json/oembed/", "/wp-admin/", "/wp-includes/")
# A path built only from these words (ignoring extensions) is what any scanner tries on any site,
# such as /config.php or /includes/config.php, whichever template happens to use it.
GENERIC_WORDS = frozenset("""
about account accounts add admin adminer administrator ajax api app application apps assets auth backup beta blog
cache calendar call cart cgi-bin changelog chat checkout cms composer conf config configuration console contact cron
css dashboard data database db debug default delete demo dev doc docs download downloads edit editor en env error
errors event events export favicon feed file files get graphql health healthz help home image images img import inc
include includes index info install item items job jobs js json keepalive lang lib library license list log login
logout logs mail manage management manager manifest media message messages metrics mobile module modules new news
oauth old openapi page pages panel password plugin plugins portal post posts preview print prod product products
profile public query readme register report reports reset reset-password rpc rss save sdk search server service
services set settings setup shop show signin signup site sitemap socket speedtest sso staging static status store
swagger system task tasks temp template templates test tests theme themes tmp tools type update upload uploads user
users v1 v2 v3 vendor version view web webmail webui workspace ws www xml
""".split())


def product_of(info, name):
    metadata = info.get("metadata") if isinstance(info.get("metadata"), dict) else {}
    return str(metadata.get("product") or name.split(" - ", 1)[0]).strip().lower()


def normalize(path):
    """The form events store: decoded twice, lowercased, without a trailing slash."""
    path = unquote(unquote(path)).lower()
    return path.rstrip("/") or "/"


def generic(key):
    words = [segment.split(".", 1)[0] for segment in key.strip("/").split("/")]
    return all(word in GENERIC_WORDS or word.isdigit() for word in words)


def targets(template):
    for block in template.get("http") or template.get("requests") or []:
        if not isinstance(block, dict):
            continue
        for path in block.get("path") or []:
            match = re.match(r"\{\{(?:BaseURL|RootURL)\}\}(/\S*)?$", str(path).strip())
            if match:
                yield match[1] or "/"
        for raw in block.get("raw") or []:
            for _, target in RAW.findall(str(raw))[:1]:
                yield target


def main(root, nvd):
    root = Path(root)
    commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True,
                            check=True).stdout.strip()
    paths, products = {}, {}
    for file in sorted((root / "http").rglob("*.yaml")):
        try:
            template = yaml.safe_load(file.read_text(encoding="utf-8"))
        except (yaml.YAMLError, UnicodeDecodeError):
            continue
        info = template.get("info") if isinstance(template, dict) else None
        if not isinstance(info, dict):
            continue
        raw_cves = (info.get("classification") or {}).get("cve-id") or ""
        cves = sorted(set(CVE.findall(" ".join(raw_cves) if isinstance(raw_cves, list) else str(raw_cves).upper())))
        cves = cves or CVE.findall(str(template.get("id", "")).upper())
        if not cves:
            continue
        tags = {tag.strip() for tag in str(info.get("tags") or "").split(",")}
        name = str(info.get("name", "")).strip()
        entry = [str(template.get("id")), name[:120], cves, str(info.get("severity", "")).lower(), "kev" in tags]
        for target in targets(template):
            path, _, query = target.partition("?")
            path = path.split("#", 1)[0]
            if "{{" in path or not path.startswith("/"):
                continue
            key = normalize(path)
            if (key in GENERIC or len(key) < 4 or key.startswith(GENERIC_PREFIXES) or "../" in key
                    or generic(key)):
                continue
            names = sorted({name.lower() for name, _ in parse_qsl(query, keep_blank_values=True)
                            if name and "{{" not in name})[:8]
            rows = paths.setdefault(key, {})
            rows.setdefault(entry[0], entry + [names, product_of(info, name)])
        for cve in cves:
            products.setdefault(cve, []).append(identity(info, name))

    def specific(key, rows):
        # Several templates may share a path only when they target the same product (or plugin).
        products = {row[6] for row in rows}
        plugin = re.match(r"/wp-content/(?:plugins|themes)/[^/]+/", key)
        return len(rows) <= MAX_TEMPLATES and (len(products) == 1 or plugin)
    table = {key: sorted(row[:6] for row in rows.values()) for key, rows in sorted(paths.items())
             if specific(key, list(rows.values()))}
    OUTPUT.write_text(json.dumps({
        "source": "https://github.com/projectdiscovery/nuclei-templates", "commit": commit,
        "fields": ["template", "name", "cves", "severity", "kev", "query"], "paths": table,
    }, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")
    LICENSE.write_text("cve-paths.json and cve-info.json are derived from projectdiscovery/nuclei-templates at commit "
                       f"{commit}.\n\ncve-info.json's publish dates come from the NVD data feeds. This product uses "
                       "data from the NVD API but is not endorsed or certified by the NVD.\n\n" + (root / "LICENSE.md").read_text(encoding="utf-8"), encoding="utf-8")
    print(f"{len(table)} paths from commit {commit}")
    write_info(table, products, nvd)


def write_info(table, products, nvd):
    """cve-info.json: each CVE the collector can label, with its product and NVD publish date."""
    from signatures import GENERAL, SPECIFIC
    wanted = {cve for rows in table.values() for row in rows for cve in row[2]}
    wanted |= {cve for item in (*SPECIFIC, *GENERAL) for cve in item.cves}
    for cve in wanted & HAND_PRODUCTS.keys():
        products[cve] = [HAND_PRODUCTS[cve]]
    # A product named without its vendor ("Apache Pinot") goes under a vendor other templates name.
    vendors = {platform for candidates in products.values() for platform, product, _ in candidates if platform != product}
    for candidates in products.values():
        for index, (platform, product, name) in enumerate(candidates):
            first = product.split(" ", 1)[0]
            if platform == product and first != product and first in vendors:
                candidates[index] = (first, product[len(first):].strip(), name)
    names = display_names(products)
    published = nvd_dates(Path(nvd), wanted)
    cves, missing = {}, []
    for cve in sorted(wanted):
        candidates = products.get(cve)
        if not candidates:
            missing.append(cve)
            continue
        platform, product = most_common(candidates)[:2]
        if not published.get(cve):
            missing.append(cve)
        platform, product = names.get(platform, platform), names.get(product, product)
        platform, product = PLATFORM_NAMES.get(platform, platform), PLATFORM_NAMES.get(product, product)
        if platform in ("WordPress", "PrestaShop") and product != platform:
            product = HOST_AFFIXES.sub("", product) or product
        platform, product = NAME_FIXES.get(cve, (platform, product))
        cves[cve] = [platform, product, published.get(cve, "")]
    INFO.write_text(json.dumps({
        "sources": ["https://github.com/projectdiscovery/nuclei-templates", "https://nvd.nist.gov/vuln/data-feeds"],
        "fields": ["platform", "product", "published"], "cves": cves,
    }, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")
    print(f"{len(cves)} CVEs described; without a product or publish date: {', '.join(missing) or 'none'}")


def nvd_dates(cache, wanted):
    """Publish dates from NVD's yearly JSON 2.0 feeds, grouped by the year in the CVE ID (the 2002 one holds earlier IDs)."""
    cache.mkdir(parents=True, exist_ok=True)
    dates = {}
    for year in sorted({max(cve.split("-")[1], "2002") for cve in wanted}):
        file = cache / f"nvdcve-2.0-{year}.json.gz"
        if not file.exists():
            with urlopen(f"https://nvd.nist.gov/feeds/json/cve/2.0/nvdcve-2.0-{year}.json.gz", timeout=300) as response:
                file.write_bytes(response.read())
        with gzip.open(file, "rt", encoding="utf-8") as feed:
            for item in json.load(feed).get("vulnerabilities", ()):
                cve = item.get("cve", {})
                if cve.get("id") in wanted and cve.get("published"):
                    dates[cve["id"]] = cve["published"][:10]
    return dates


def display_names(products):
    """Each vendor and product slug as templates write it most often, such as dlink -> D-Link."""
    votes = {}
    for candidates in products.values():
        for platform, product, name in candidates:
            for slug in (platform, product):
                spelled = spelling(slug, name)
                if spelled:
                    votes.setdefault(slug, []).append(spelled)
    names = {slug: most_common(found) for slug, found in votes.items()}
    for candidates in products.values():
        for platform, product, _ in candidates:
            for slug in (platform, product):
                names.setdefault(slug, " ".join(KNOWN_WORDS.get(word, word.capitalize())
                                                for word in re.split(r"[\s_-]+", slug) if word))
    return names


def most_common(values):
    # Ties go to the first in sort order, so rebuilding gives the same file.
    return max(sorted(set(values)), key=values.count)


def spelling(slug, name):
    letters = [character for character in slug.lower() if character.isalnum()]
    if len(letters) < 2:
        return None
    match = re.search(r"(?<![a-z0-9])" + r"[\W_]{0,3}".join(map(re.escape, letters)) + r"(?![a-z0-9])", name, re.I)
    return match[0].replace("'", "") if match and match[0] != match[0].lower() else None


def identity(info, name):
    metadata = info.get("metadata") if isinstance(info.get("metadata"), dict) else {}
    framework = str(metadata.get("framework") or "").strip().lower().rstrip("!")
    tags = {tag.strip() for tag in str(info.get("tags") or "").split(",")}
    framework = framework if framework in PLATFORMS else next((tag for tag in PLATFORMS if tag in tags), "")
    vendor, product = (re.sub(r"[_-](?:project|team)$", "", str(metadata.get(key) or "").replace("\\", "").strip().lower())
                       for key in ("vendor", "product"))
    # Without metadata the name's first part is the product, minus any version range.
    parts = [part.strip() for part in re.split(r"\s+[-\u2013]\s+", name) if part.strip()] or [name]
    first = next((part for part in parts if not FLAW.match(part)), parts[0])
    first = FLAW.split(first, 1)[0].strip() or first
    fallback = VERSION.split(re.sub(r"\s*\([^)]*\)|'", "", first).lower(), 1)[0].strip()
    product = re.sub(r"[_-]firmware$", "", product.split(",", 1)[0]) or fallback
    platform = framework if framework in PLATFORMS else vendor or product
    return PLATFORMS.get(platform, platform), product, name


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "/tmp/nvd")
