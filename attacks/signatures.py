"""What a web request was after, recognized from its method, path, query and user agent.

The collector classifies each request once, in memory. Only the result is stored: the query
string is never written anywhere.

Three steps, most specific first:

1. SPECIFIC hand-written signatures: exploits whose evidence can be in the query, a header or
   the undecoded target, then web shells, secrets, traversal and exposed debug endpoints. They
   apply to every request, so each names something no site here serves.
2. cve-paths.json, generated from public CVE scanner templates (build_cve_paths.py). A path
   there says which CVE a scanner was probing for, but an app here could legitimately serve
   the same path (Forgejo serves /api/v1/repos/search). So the table only applies to
   requests nothing here served: 404s, the default site, and unauthenticated Plex probes.
3. GENERAL signatures: login pages, fingerprinting, scanner probes and crawler files.

A match says what the request was aimed at, not that it could have worked here.
"""

from dataclasses import dataclass
import json
from pathlib import Path
import re
from urllib.parse import parse_qsl, unquote, unquote_plus

from events import TECHNIQUES


CVE = re.compile(r"CVE-\d{4}-\d{4,7}")
TABLE = Path(__file__).with_name("cve-paths.json")


@dataclass(frozen=True)
class Signature:
    id: str
    technique: str
    label: str
    path: re.Pattern = None
    cves: tuple = ()
    query: re.Pattern = None
    raw: re.Pattern = None
    anywhere: re.Pattern = None
    methods: frozenset = None
    iot: bool = False
    services: frozenset = frozenset({"web", "plex"})
    tokens: bool = False  # also applies to Plex requests carrying a token
    skip_hosts: re.Pattern = None


@dataclass(frozen=True)
class Match:
    technique: str
    signature: str
    label: str
    cves: tuple = ()
    iot: bool = False
    kev: bool = False

    def fields(self):
        return {"technique": self.technique, "signature": self.signature, "signatureLabel": self.label,
                **({"cves": ",".join(self.cves)} if self.cves else {}),
                **({"kev": True} if self.kev else {}), **({"iot": True} if self.iot else {})}


def sig(id, technique, label, path=None, **options):
    compiled = {key: re.compile(value, re.I) for key, value in options.items()
                if key in ("query", "raw", "anywhere", "skip_hosts") and value}
    if "methods" in options:
        options["methods"] = frozenset(options["methods"])
    if "services" in options:
        options["services"] = frozenset(options["services"])
    return Signature(id, technique, label, re.compile(path, re.I) if path else None,
                     **{**options, **compiled})


LOG4SHELL = ("CVE-2021-44228", "CVE-2021-45046")
VITE = ("CVE-2025-30208", "CVE-2025-31125", "CVE-2025-31486", "CVE-2025-32395", "CVE-2026-112947")
# Most specific first. Paths are matched decoded twice and lowercased.
SPECIFIC = (
    # Exploits whose evidence is in the query, a header or the undecoded request target.
    sig("log4shell", "exploit", "Log4Shell JNDI lookup (Apache Log4j)", cves=LOG4SHELL, tokens=True,
        anywhere=r"\$\{.{0,80}?(?:jndi|\$\{(?:lower|upper|::-|env|sys):)"),
    sig("spring4shell", "exploit", "Spring4Shell class loader manipulation (Spring Framework)", cves=("CVE-2022-22965",),
        query=r"class\.module\.classloader"),
    sig("confluence-ognl", "exploit", "Confluence OGNL injection in the URL", r"\$\{.*(?:@java\.|ognl|#[a-z_]+=|getruntime|@org\.apache)",
        cves=("CVE-2022-26134",)),
    sig("apache-traversal-2", "exploit", "Apache HTTP Server 2.4.50 double-encoded traversal", cves=("CVE-2021-42013",),
        raw=r"%%32%65|%%32%66"),
    sig("apache-traversal", "exploit", "Apache HTTP Server 2.4.49 path traversal", r"^/(?:cgi-bin|icons)/\.\./",
        cves=("CVE-2021-41773",)),
    sig("thinkphp-invoke", "exploit", "ThinkPHP invokefunction remote code execution", query=r"think.{0,3}app/invokefunction",
        cves=("CVE-2018-25270", "CVE-2019-9082")),
    sig("thinkphp-input", "exploit", "ThinkPHP Request/input remote code execution", query=r"think.{0,3}request/input",
        cves=("CVE-2018-20062",)),
    sig("php-cgi-2024", "exploit", "PHP-CGI argument injection (Windows soft hyphen)", r"/php-cgi(?:\.exe)?$",
        cves=("CVE-2024-4577",), raw=r"\?(?:.*[&+])?%ad"),
    sig("php-cgi-2024-path", "exploit", "PHP-CGI argument injection (Windows soft hyphen)", r"^/php-cgi/php-cgi\.exe$",
        cves=("CVE-2024-4577",)),
    sig("php-cgi", "exploit", "PHP-CGI query-string argument injection", query=r"allow_url_include", cves=("CVE-2012-1823",)),
    sig("vite-raw", "exploit", "Vite dev server file read (?raw??)", r"^(?:/[^/]+)?/@fs/", query=r"raw\?\?",
        cves=("CVE-2025-30208",)),
    sig("vite-inline", "exploit", "Vite dev server file read (?inline / ?raw?import)", r"^(?:/[^/]+)?/@fs/",
        query=r"inline|raw\?import", cves=("CVE-2025-31125",)),
    sig("vite-wasm", "exploit", "Vite dev server file read (.svg?.wasm?init)", r"^(?:/[^/]+)?/@fs/", query=r"wasm\?init|\.svg",
        cves=("CVE-2025-31486",)),
    sig("vite-instance", "exploit", "Vite dev server file read (vite-wasm-instance)", r"^(?:/[^/]+)?/@fs/",
        query=r"vite-wasm-instance", cves=("CVE-2026-112947",)),
    sig("vite-hash", "exploit", "Vite dev server file read (# in the request)", r"^(?:/[^/]+)?/@fs/", raw=r"/@fs/[^?]*#",
        cves=("CVE-2025-32395",)),
    sig("vite-fs", "exploit", "Vite dev server file read through /@fs/", r"^(?:/[^/]+)?/@fs/", cves=VITE),
    sig("phpunit", "exploit", "PHPUnit eval-stdin.php remote code execution", r"phpunit/(?:phpunit/)?(?:src/)?util/php/eval-stdin\.php$",
        cves=("CVE-2017-9841",)),
    sig("jolokia-logback", "exploit", "Spring Boot Jolokia logback JNDI reload", r"/jolokia/exec/ch\.qos\.logback"),
    sig("exchange-proxyshell", "exploit", "Microsoft Exchange ProxyShell", r"/autodiscover/autodiscover\.json$",
        query=r"powershell", cves=("CVE-2021-34473", "CVE-2021-34523", "CVE-2021-31207")),
    sig("laravel-ignition", "exploit", "Laravel Ignition remote code execution", r"/_ignition/execute-solution$", cves=("CVE-2021-3129",)),
    # Router, camera and DVR exploits spread by Mirai-style botnets.
    sig("gpon", "exploit", "Dasan GPON router authentication bypass and command injection", r"^/gponform/diag_form",
        cves=("CVE-2018-10561", "CVE-2018-10562"), iot=True),
    sig("huawei-hg532", "exploit", "Huawei HG532 router command injection", r"^/ctrlt/deviceupgrade_1", cves=("CVE-2017-17215",), iot=True),
    sig("realtek-miniigd", "exploit", "Realtek SDK miniigd UPnP command injection", r"^/picsdesc\.xml$", methods={"POST"},
        cves=("CVE-2014-8361",), iot=True),
    sig("dlink-hnap", "exploit", "D-Link HNAP command injection", r"^/hnap1/?$", methods={"POST"}, cves=("CVE-2015-2051",), iot=True),
    sig("tplink-ax21", "exploit", "TP-Link Archer AX21 command injection", r"^/cgi-bin/luci/;stok=/locale", cves=("CVE-2023-1389",), iot=True),
    sig("zyxel-viewlog", "exploit", "Zyxel P660HN router command injection", r"^/cgi-bin/viewlog\.asp$", cves=("CVE-2017-18368",), iot=True),
    sig("tbk-dvr-sys", "exploit", "TBK DVR command injection", r"^/device\.rsp$", query=r"opt=sys", cves=("CVE-2024-3721",), iot=True),
    sig("tbk-dvr-user", "exploit", "TBK DVR authentication bypass", r"^/device\.rsp$", query=r"opt=user", cves=("CVE-2018-9995",), iot=True),
    sig("hikvision", "exploit", "Hikvision camera command injection", r"^/sdk/weblanguage$", methods={"PUT"}, cves=("CVE-2021-36260",), iot=True),
    # Old IoT flaws numbered years after botnets began using them (VulnCheck assigned the last two in 2025).
    sig("dvr-shell", "exploit", "MVPower/JAWS DVR shell command execution", r"^/shell$", query=r"(?:cd|wget|curl|chmod|busybox|/tmp)",
        cves=("CVE-2016-20016",), iot=True),
    sig("netgear-setup", "exploit", "Netgear DGN setup.cgi command execution", r"^/setup\.cgi$", query=r"todo=syscmd",
        cves=("CVE-2024-12847",), iot=True),
    sig("linksys-themoon", "exploit", "Linksys E-series command injection (\u201cTheMoon\u201d)", r"^/(?:tm|hnd)unblock\.cgi$",
        cves=("CVE-2025-34037",), iot=True),
    sig("cgi-interpreter", "exploit", "Direct request for a CGI interpreter", r"^/cgi-bin/(?:sh|bash|perl|python\d?|php\d?|php-cgi)$"),
    # Plex Media Server. Plex2Shell's first steps need no token; its later ones use the owner's.
    sig("plex2shell-searchone", "exploit", "Plex2Shell: SSRF into the searchOne agent", r"^/player/timeline/subscribe",
        query=r"searchone", cves=("CVE-2026-96654", "CVE-2026-96652"), services={"plex"}, tokens=True),
    sig("plex2shell-timeline", "exploit", "Plex2Shell: companion timeline SSRF", r"^/player/(?:timeline/(?:subscribe|unsubscribe)|proxy/poll)",
        cves=("CVE-2026-96652",), services={"plex"}),
    sig("plex2shell-transcode", "exploit", "Plex2Shell: transcoder SSRF", r"^/video/:/transcode/universal/start", query=r"path=https?://",
        cves=("CVE-2026-96655",), services={"plex"}, tokens=True),
    sig("plex2shell-prefs", "exploit", "Plex2Shell: x264 options file write", r"^/:/prefs", query=r"transcoderh264options",
        methods={"PUT"}, cves=("CVE-2026-96656",), services={"plex"}, tokens=True),
    sig("plex-searchone", "exploit", "Plex searchOne agent call", r"^/system/agents/.*searchone", cves=("CVE-2026-96654",),
        services={"plex"}, tokens=True),
    sig("plex-media-get", "exploit", "Plex agent media path traversal", r"^/system/agents/media/get", query=r"\.\./",
        cves=("CVE-2026-96651",), services={"plex"}, tokens=True),
    sig("plex-myplex-account", "exploit", "Plex /myplex/account owner credentials", r"^/myplex/account", cves=("CVE-2025-34158",),
        services={"plex"}),
    sig("plex-system-proxy", "exploit", "Plex system/proxy request forgery", r"^/system/proxy", cves=("CVE-2014-9304",), services={"plex"}),
    sig("plex-traversal", "exploit", "Plex manage/web path traversal", r"^/(?:manage|web)/.*\.\./", cves=("CVE-2014-9181",), services={"plex"}),
    # WordPress's own login, so a copy anywhere else reads as a hidden web shell below.
    sig("login-wordpress", "login", "WordPress login", r"^(?:/(?:wp|wordpress|blog|cms|site|web|new|old|test|shop))?/wp-login\.php$"),
    # Backdoors other attackers may have left behind.
    sig("webshell-name", "webshell", "Known web-shell file name",
        r"(?:^|/)(?:alfa(?:-?rex|cgiapi|_data)?|wso\d*|c99|r57|b374k|xleet|marijuana|indoxploit|gel4y|lock360|wp-conflg|"
        r"class-wp-page-index|shell\d*|cmd|bypass|chosen|sym\d*)\.php\d?$|/alfa_data/"),
    sig("webshell-phpunit", "webshell", "Stray PHP file in PHPUnit's folder", r"phpunit/.*util/php/[^/]+\.php$"),
    sig("webshell-cgi-php", "webshell", "PHP file in a CGI folder", r"/cgi-bin/(?:.*/)?[^/]+\.php$"),
    sig("webshell-repeat", "webshell", "Script hidden in nested folders", r"/(images|cgi-bin|cache|uploads|assets|css|js)/(?:\1/)+"),
    sig("webshell-well-known", "webshell", "PHP file in .well-known", r"/\.well-known/.*\.php$"),
    sig("webshell-wp-plugins", "webshell", "PHP file loose in the WordPress plugins folder", r"/wp-content/plugins/[^/]+\.php$"),
    sig("webshell-wp-login", "webshell", "wp-login.php copy outside WordPress's root", r"/wp-login\.php"),
    # Credentials, source control, keys and backups.
    sig("secrets-env", "secrets", "Environment file (.env)", r"(?:^|/)\.env(?:$|[^a-z0-9/]|rc$)|(?:^|/)\.env/"),
    sig("secrets-vcs", "secrets", "Source-control metadata (.git, .svn)", r"(?:^|/)\.(?:git|svn|hg|bzr)(?:/|$)"),
    sig("secrets-dotfiles", "secrets", "Credential or tool config dotfile",
        r"(?:^|/)\.(?:aws|ssh|docker|kube|azure|gcloud|terraform|config/gcloud)(?:/|$)|(?:^|/)\.(?:npmrc|pypirc|netrc|pgpass|"
        r"my\.cnf|htpasswd|htaccess|bash_history|zsh_history|git-credentials|s3cfg|boto|dockercfg|ds_store)(?:$|[._~-])|"
        r"(?:^|/)\.vscode/sftp\.json$|(?:^|/)sftp-config\.json$"),
    sig("secrets-keys", "secrets", "SSH key or authorized_keys", r"(?:^|/)(?:id_(?:rsa|dsa|ecdsa|ed25519)(?:\.pub)?|authorized_keys|known_hosts)$"),
    sig("secrets-wp-config", "secrets", "WordPress configuration (wp-config.php)", r"(?:^|/)wp-config\.php"),
    sig("secrets-config-backup", "secrets", "Backup copy of a configuration file",
        r"(?:^|/)(?:config|configuration|settings|database|db|local\.settings|parameters|secrets?|credentials|web)\.\w+"
        r"(?:\.(?:bak|old|orig|save|swp|backup|txt|dist|copy|tmp|\d)|~|_)$"),
    sig("secrets-config-script", "secrets", "Configuration script", r"(?:^|/)(?:config|configuration|settings|database|db|conn|connection|"
        r"connect|dbconnect|db_connect|local)\.(?:php|inc|asp|aspx)$"),
    sig("secrets-cloud", "secrets", "Cloud or mail service credentials file",
        r"(?:^|/)(?:secrets?|credentials|service[-_]account|google-services|firebase|aws[-_]?(?:credentials|config|s3[-_]config|ses)?|"
        r"sendgrid|mailgun|mandrill|postmark|sparkpost|klaviyo|mailchimp|resend|smtp|ses|stripe|twilio)\.(?:json|env|ini|ya?ml|txt|properties)$|"
        r"(?:^|/)credentials$|(?:^|/)\.?aws_credentials(?:\.ini)?$"),
    sig("secrets-deploy", "secrets", "Deployment or app settings file",
        r"(?:^|/)(?:appsettings(?:\.\w+)?\.json|web\.config|docker-compose\.ya?ml|terraform\.tfstate(?:\.backup)?|[^/]*\.tfvars|"
        r"application\.(?:ya?ml|properties))$"),
    sig("secrets-dump", "secrets", "Database dump", r"^/[^/]+\.(?:sql|sqlite3?|mdb|dump)(?:\.(?:gz|zip|bz2|xz|7z|tar))?$"),
    sig("secrets-archive", "secrets", "Site backup archive", r"^/[^/]+\.(?:zip|rar|7z|tar|tgz|tar\.gz|tar\.bz2|bak|old|backup)$"),
    # File reads outside the web root.
    sig("traversal", "traversal", "Path traversal to system files",
        r"\.\./|\.\.\\|(?:^|/)etc/(?:passwd|shadow|hosts|group)\b|/proc/self/|win\.ini|boot\.ini|/windows/system32"),
    sig("traversal-query", "traversal", "Path traversal in a parameter",
        query=r"\.\./|\.\.\\|(?:^|[=/])etc/(?:passwd|shadow)|/proc/self/|win\.ini"),
    # Debug output and unauthenticated admin APIs.
    sig("exposure-phpinfo", "exposure", "phpinfo page", r"(?:^|/)(?:php)?info\.php$|(?:^|/)phpinfo$|/_profiler/phpinfo"),
    sig("exposure-profiler", "exposure", "Symfony profiler or PHP debug bar", r"/_profiler(?:/|$)|/_debugbar(?:/|$)"),
    sig("exposure-actuator", "exposure", "Spring Boot actuator", r"(?:^|/)actuator(?:/|$|;)"),
    sig("exposure-jolokia", "exposure", "Jolokia JMX bridge", r"(?:^|/)jolokia(?:/|$)"),
    sig("exposure-server-status", "exposure", "Apache server-status page", r"^/server-(?:status|info)$"),
    sig("exposure-dotnet", "exposure", "ASP.NET error or trace log", r"/(?:elmah|trace)\.axd$"),
    sig("exposure-cgi", "exposure", "CGI environment dump", r"^/cgi-bin/(?:printenv(?:\.pl)?|test-cgi|info\.cgi|env|test)$"),
    sig("exposure-logs", "exposure", "Application log file", r"(?:^|/)(?:debug|error|errors|laravel|application|access|php_errors?)\.log$"),
    sig("exposure-composer", "exposure", "Dependency list (Composer)", r"/vendor/composer/installed\.json$"),
    sig("exposure-docker", "exposure", "Docker Engine API", r"^/(?:v1\.\d+/)?(?:containers|images)/json$|^/v1\.\d+/(?:info|version)$"),
    sig("exposure-kubernetes", "exposure", "Kubernetes API", r"^/api/v1/(?:namespaces|pods|secrets|nodes)(?:/|$)"),
    sig("exposure-elasticsearch", "exposure", "Elasticsearch API", r"^/_(?:cat/indices|nodes|cluster/health|all/_search)(?:/|$)"),
    sig("exposure-registry", "exposure", "Container registry catalog", r"^/v2/_catalog$"),
    sig("exposure-laravel", "exposure", "Laravel Telescope or Horizon", r"^/(?:telescope/requests|horizon/api)"),
)
# After the CVE path table: a known vulnerability on one of these products says more than the family does.
GENERAL = (
    # Admin panels and login forms of software that doesn't run here.
    sig("login-wp-xmlrpc", "login", "WordPress XML-RPC sign-in", r"(?:^|/)xmlrpc\.php$", methods={"POST"}),
    sig("login-phpmyadmin", "login", "phpMyAdmin", r"(?:^|/)(?:phpmyadmin\d*|pma|myadmin|mysqladmin)(?:/|$)"),
    sig("login-adminer", "login", "Adminer database admin", r"(?:^|/)adminer(?:-[\d.]+)?(?:\.php)?/?$"),
    sig("login-tomcat", "login", "Tomcat manager", r"^/(?:host-)?manager/html"),
    sig("login-jboss", "login", "JBoss management console", r"^/(?:jmx|web|admin)-console(?:/|$)"),
    sig("login-joomla", "login", "Joomla administrator", r"^/administrator/(?:index\.php)?$"),
    sig("login-router", "login", "Fiber router admin login (Boa)", r"^/boaform/admin/formlogin$", iot=True),
    sig("login-luci", "login", "OpenWrt LuCI router login", r"^/cgi-bin/luci/?$", iot=True),
    sig("login-vpn", "login", "VPN appliance login page",
        r"^/(?:\+cscoe\+/logon\.html|remote/login|global-protect/login\.esp|dana-na/auth/|my\.policy$|vpn/index\.html$)"),
    sig("login-webmail", "login", "Webmail login", r"^/(?:owa/auth/logon\.aspx|roundcube|webmail)(?:/|$)"),
    # Software discovery.
    sig("fingerprint-wp-plugin", "fingerprint", "WordPress plugin or theme version check",
        r"/wp-content/(?:plugins|themes)/[^/]+/(?:readme\.txt|changelog\.txt|style\.css)$"),
    # A plugin script that no known vulnerability uses (the CVE table comes first): scanners ask for made-up
    # plugin folders, such as plugins/plugins/cache.php, where earlier attackers drop backdoors.
    sig("webshell-wp-plugin-script", "webshell", "PHP script in a WordPress plugin folder, not a known plugin flaw",
        r"/wp-content/plugins/[^/]+/.+\.php$"),
    sig("fingerprint-wordpress", "fingerprint", "WordPress discovery", r"(?:^|/)(?:wp-json(?:/|$)|wp-includes/wlwmanifest\.xml$|xmlrpc\.php$)"),
    sig("fingerprint-upnp", "fingerprint", "Router or UPnP device description",
        r"^/(?:hnap1/?|picsdesc\.xml|devicedesc\.xml|rootdesc\.xml|description\.xml|gatedesc\.xml|upnp/.*\.xml)$", iot=True),
    sig("fingerprint-exchange", "fingerprint", "Microsoft Exchange discovery", r"^/(?:autodiscover/autodiscover\.(?:xml|json)|owa|ecp)/?$"),
    sig("fingerprint-mcp", "fingerprint", "MCP (AI agent tool) server discovery", r"^/(?:api/)?(?:mcp|sse)/?$", skip_hosts=r"^mcp"),
    sig("fingerprint-solr", "fingerprint", "Apache Solr version check", r"^/solr/admin/(?:info|cores)"),
    sig("fingerprint-manifest", "fingerprint", "Package or version file",
        r"^/(?:package(?:-lock)?\.json|composer\.(?:json|lock)|version\.json|build\.json|readme\.(?:txt|md|html)|changelog\.(?:txt|md))$"),
    sig("fingerprint-cgi", "fingerprint", "CGI folder probe", r"^/cgi-bin(?:/|$)"),
    # Generic probes from port scanners and service fingerprinting tools.
    sig("scanner-nmap", "scanner", "Nmap HTTP service probe", r"^/nice ports,/trinity\.txt\.bak$"),
    sig("scanner-h2", "scanner", "HTTP/2 connection preface", methods={"PRI"}),
    sig("scanner-sip", "scanner", "SIP OPTIONS probe", raw=r"^sip:"),
    sig("crawler", "crawler", "Crawler file",
        r"^/(?:robots\.txt|sitemap(?:_index)?\.xml|favicon\.ico|apple-touch-icon(?:-precomposed)?\.png|ads\.txt|app-ads\.txt|"
        r"sellers\.json|humans\.txt|llms(?:-full)?\.txt|security\.txt|\.well-known/(?:security\.txt|robots\.txt|traffic-advice|"
        r"change-password|assetlinks\.json|apple-app-site-association))$"),
)
SIGNATURES = SPECIFIC + GENERAL
SIGNATURE_IDS = frozenset(item.id for item in SIGNATURES)
assert {item.technique for item in SIGNATURES} <= set(TECHNIQUES)
# Claimed by the user agent, which any client can forge; shown as a hint, never as proof.
TOOLS = tuple((re.compile(pattern, re.I), name) for pattern, name in (
    (r"nuclei", "Nuclei"), (r"zgrab", "ZGrab"), (r"masscan", "Masscan"), (r"\bnmap\b", "Nmap"), (r"nikto", "Nikto"),
    (r"sqlmap", "sqlmap"), (r"wpscan", "WPScan"), (r"gobuster", "Gobuster"), (r"dirbuster", "DirBuster"), (r"\bffuf\b", "ffuf"),
    (r"feroxbuster", "feroxbuster"), (r"projectdiscovery|\bhttpx\b", "ProjectDiscovery httpx"),
    (r"l9explore|l9tcpid|leakix", "LeakIX"), (r"censysinspect", "Censys"), (r"expanse", "Palo Alto Expanse"),
    (r"internet-?measurement|driftnet", "Driftnet"), (r"modatscanner", "Modat"), (r"keydrop", "Keydrop"),
    (r"go-http-client", "Go HTTP client"), (r"python-requests|python-urllib|aiohttp", "Python HTTP client"),
    (r"^curl/", "curl"), (r"^wget/", "Wget"),
))


class Templates:
    """The generated CVE path table, loaded on first use."""

    def __init__(self, path=TABLE):
        self.path, self.paths, self.commit = Path(path), None, None

    def load(self):
        if self.paths is None:
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                self.paths, self.commit = data["paths"], data.get("commit")
            except (OSError, ValueError, KeyError):
                self.paths = {}
        return self.paths

    def match(self, path, names):
        rows = self.load().get(path.rstrip("/") or "/")
        if not rows:
            return None
        # A template's own query parameters narrow which of several it was.
        narrowed = [row for row in rows if row[5] and set(row[5]) <= names]
        rows = narrowed or rows
        cves = tuple(sorted({cve for row in rows for cve in row[2]}))[:6]
        names_seen = [row[1] for row in rows]
        products = {name.split(" - ", 1)[0].strip() for name in names_seen}
        label = names_seen[0] if len(rows) == 1 else (
            f"{products.pop()} ({len(rows)} known vulnerabilities)" if len(products) == 1
            else f"{names_seen[0]} and {len(rows) - 1} more")
        return Match("exploit", "cve:" + rows[0][0], label[:160], cves, kev=any(row[4] for row in rows))


TEMPLATES = Templates()


def tool(agent):
    for pattern, name in TOOLS:
        if pattern.search(agent or ""):
            return name
    return None


# A file page in a public repository on the Forgejo host (git.danteb.com): Forgejo serves every
# file in a public repo, so a repo's docker-compose.yml or .env.example is not secrets hunting.
GIT_HOST = re.compile(r"^git\.", re.I)
REPO_FILE = re.compile(r"^/[^/]+/[^/]+/(?:src|raw|blame|media|commits?|history|tree)/")


def classify(method, target, host="", agent="", served=True, service="web", token=False):
    """The most specific technique a request shows, or None.

    `target` is the raw request target (path and query). `served` is False when no app here
    handled the request, which lets the CVE path table apply. `token` marks a Plex request
    from a signed-in client: only the exploit signatures a token doesn't excuse apply."""
    raw_path, _, raw_query = str(target).partition("?")
    raw_path = raw_path.split("#", 1)[0]
    request = {"path": unquote(unquote(raw_path)).lower(), "query": unquote_plus(unquote_plus(raw_query)).lower(),
               "raw": str(target).lower(), "method": str(method).upper(), "host": host or ""}
    request["everything"] = f"{request['path']}?{request['query']} {agent}".lower()

    browsing = served and GIT_HOST.search(request["host"]) and REPO_FILE.search(request["path"])

    def first(items):
        for item in items:
            if browsing and item.technique == "secrets":
                continue
            if service in item.services and (item.tokens or not token) and applies(item, request):
                return Match(item.technique, item.id, item.label, item.cves, item.iot)
        return None
    # Hand-written signatures know more (query, method, which family a generic path belongs
    # to) than a path table, so the table only outranks the broad families after it.
    found = first(SPECIFIC)
    if not found and not served and not token:
        found = TEMPLATES.match(request["path"], {name.lower() for name, _ in parse_qsl(raw_query, keep_blank_values=True)})
    return found or first(GENERAL)


def applies(item, request):
    if not (item.path or item.query or item.raw or item.anywhere or item.methods):
        return False
    return ((not item.methods or request["method"] in item.methods)
            and not (item.skip_hosts and item.skip_hosts.search(request["host"]))
            and (not item.path or item.path.search(request["path"]))
            and (not item.query or item.query.search(request["query"]))
            and (not item.raw or item.raw.search(request["raw"]))
            and (not item.anywhere or item.anywhere.search(request["everything"])))
