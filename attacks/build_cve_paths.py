"""Build cve-paths.json: request paths that public CVE scanner templates send, by path.

Reads a checkout of projectdiscovery/nuclei-templates (MIT) and keeps, for every HTTP
template classified with a CVE, the paths it requests. A path several unrelated templates
share (such as /, /login or /wp-admin/admin-ajax.php) says nothing about which CVE a scanner
was after, so only paths with at most MAX_TEMPLATES templates are kept.

    git clone --depth 1 https://github.com/projectdiscovery/nuclei-templates /tmp/nuclei
    uv run --no-project --with pyyaml python attacks/build_cve_paths.py /tmp/nuclei

The collector only applies this table to requests nothing here served (see signatures.py).
"""

import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import parse_qsl, unquote

import yaml


MAX_TEMPLATES = 6
OUTPUT = Path(__file__).with_name("cve-paths.json")
LICENSE = Path(__file__).with_name("cve-paths-LICENSE.txt")
CVE = re.compile(r"CVE-\d{4}-\d{4,7}")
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


def main(root):
    root = Path(root)
    commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True,
                            check=True).stdout.strip()
    paths = {}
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
    LICENSE.write_text("cve-paths.json is derived from projectdiscovery/nuclei-templates at commit "
                       f"{commit}.\n\n" + (root / "LICENSE.md").read_text(encoding="utf-8"), encoding="utf-8")
    print(f"{len(table)} paths from commit {commit}")


if __name__ == "__main__":
    main(sys.argv[1])
