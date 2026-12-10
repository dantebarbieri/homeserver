import copy
import importlib.util
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

import yaml


SPEC = importlib.util.spec_from_file_location(
    "proxy_plan", Path(__file__).resolve().parents[1] / "scripts/mirklurk-proxy-plan.py")
plan = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plan)


class ProxyRepairPlanTests(unittest.TestCase):
    def setUp(self):
        self.ipv4, self.ipv6 = "192.0.2.66", "2001:db8::42"
        self.proxy = {
            "Id": "a" * 64, "Name": "/nginxproxymanager", "State": {"Running": True},
            "NetworkSettings": {"Networks": {"compose_proxy": {
                "IPAddress": self.ipv4, "GlobalIPv6Address": self.ipv6}}},
        }
        self.network = {"Name": "compose_proxy", "Containers": {"a" * 64: {
            "IPv4Address": self.ipv4 + "/24", "IPv6Address": self.ipv6 + "/64"}}}
        self.containers = {"nginxproxymanager": self.proxy}
        for name, image in plan.TARGETS.items():
            self.containers[name] = {
                "Id": "b" * 64, "Image": image,
                "State": {"Running": True, "Health": {"Status": "healthy"}},
                "Config": {"Image": name + ":live", "Env": ["UNCHANGED=yes"], "User": "33",
                           "Hostname": "b" * 12, "Labels": {"com.docker.compose.service": name}},
                "HostConfig": {"ReadonlyRootfs": True}, "Mounts": [],
                "NetworkSettings": {"Networks": {"compose_proxy": {}}},
            }
        self.containers["mirklurk"]["Config"]["Env"].append(plan.RUNTIME_ENV_KEY + "=192.0.2.29/32")

    def test_exact_pins_and_only_wiki_env_override(self):
        result = plan.pinned_overrides(self.containers, self.network, self.ipv4, self.ipv6)
        self.assertEqual(set(result["services"]), {"mirklurk", "mirklurk-map"})
        self.assertEqual(result["services"]["mirklurk"]["environment"],
                         {plan.RUNTIME_ENV_KEY: self.ipv4 + "/32," + self.ipv6 + "/128"})
        self.assertNotIn("environment", result["services"]["mirklurk-map"])
        self.assertTrue(all(v["pull_policy"] == "never" for v in result["services"].values()))

    def test_reallocation_or_ambiguous_owner_stops_plan(self):
        self.network["Containers"]["b" * 64] = copy.deepcopy(self.network["Containers"]["a" * 64])
        with self.assertRaisesRegex(ValueError, "exclusively"):
            plan.exact_peers(self.network, self.proxy, self.ipv4, self.ipv6)
        del self.network["Containers"]["a" * 64]
        with self.assertRaisesRegex(ValueError, "exclusively"):
            plan.exact_peers(self.network, self.proxy, self.ipv4, self.ipv6)

    def test_subnets_and_inspection_disagreement_are_rejected(self):
        with self.assertRaises(ValueError):
            plan.exact_peers(self.network, self.proxy, self.ipv4 + "/24", self.ipv6)
        self.proxy["NetworkSettings"]["Networks"]["compose_proxy"]["IPAddress"] = "192.0.2.99"
        with self.assertRaisesRegex(ValueError, "disagrees"):
            plan.exact_peers(self.network, self.proxy, self.ipv4, self.ipv6)

    def test_new_runtime_cannot_enter_config_repair(self):
        self.containers["mirklurk"]["Image"] = "sha256:" + "f" * 64
        with self.assertRaisesRegex(ValueError, "runtime changed"):
            plan.pinned_overrides(self.containers, self.network, self.ipv4, self.ipv6)

    def test_map_allows_only_two_peer_edits(self):
        before = "set_real_ip_from 192.0.2.23;\nset_real_ip_from 2001:db8::17;\nreal_ip_recursive on;\n"
        after = before.replace("192.0.2.23", self.ipv4).replace("2001:db8::17", self.ipv6)
        plan.map_delta(before, after, self.ipv4, self.ipv6)
        with self.assertRaisesRegex(ValueError, "more than"):
            plan.map_delta(before, after.replace("on;", "off;"), self.ipv4, self.ipv6)
        with self.assertRaises(ValueError):
            plan.map_delta(before, after + "set_real_ip_from 10.0.0.0/8;\n", self.ipv4, self.ipv6)

    def test_tracked_wiki_and_map_trust_only_the_same_two_exact_hosts(self):
        root = Path(__file__).resolve().parents[1]
        compose = yaml.safe_load((root / "compose.websites.yml").read_text())
        value = compose["services"]["mirklurk"]["environment"][plan.RUNTIME_ENV_KEY]
        self.assertNotIn("$", value)
        hosts = [ipaddress.ip_interface(item) for item in value.split(",")]
        self.assertEqual([host.version for host in hosts], [4, 6])
        self.assertTrue(all(host.network.prefixlen == host.max_prefixlen for host in hosts))
        fragment = (root / "nginx" / "mirklurk-map.conf").read_text()
        self.assertEqual(re.findall(r"^\s*set_real_ip_from\s+([^;]+);$", fragment, re.MULTILINE),
                         [str(host.ip) for host in hosts])

    @unittest.skipUnless(shutil.which("docker"), "Docker Compose fixture requires Docker CLI")
    def test_tracked_value_wins_over_stale_synthetic_dotenv_env_file_and_shell(self):
        root = Path(__file__).resolve().parents[1]
        compose = yaml.safe_load((root / "compose.websites.yml").read_text())
        value = compose["services"]["mirklurk"]["environment"][plan.RUNTIME_ENV_KEY]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            private = path / "synthetic.env"
            private.write_text(f"{plan.ENV_KEY}=192.0.2.9/32\n"
                               f"{plan.RUNTIME_ENV_KEY}=192.0.2.10/32\nOTHER=unchanged\n")
            model = {"services": {"wiki": {"image": "fixture:never-run",
                     "env_file": [str(private)], "environment": {
                         plan.RUNTIME_ENV_KEY: value, "OTHER": "${OTHER:?fixture missing}"}}}}
            fixture = path / "compose.json"
            fixture.write_text(json.dumps(model))
            env = dict(os.environ, MIRKLURK_TRUSTED_PROXY_CIDRS="192.0.2.11/32",
                       MW_TRUSTED_PROXY_CIDRS="192.0.2.12/32", OTHER="unchanged")
            process = subprocess.run(
                ["docker", "compose", "--project-name", "proxy-precedence-fixture",
                 "--project-directory", str(path), "--env-file", str(private),
                 "--file", str(fixture), "config", "--format", "json"],
                env=env, capture_output=True, text=True, timeout=30, check=True)
            actual = json.loads(process.stdout)["services"]["wiki"]["environment"]
            self.assertEqual(actual[plan.RUNTIME_ENV_KEY], value)
            self.assertEqual(actual[plan.ENV_KEY], "192.0.2.9/32")
            self.assertEqual(actual["OTHER"], "unchanged")

    def test_private_dotenv_only_changes_exact_assignment_preserving_bytes(self):
        new = self.ipv4 + "/32," + self.ipv6 + "/128"
        for quote in ("", "'", '"'):
            before = (f"OTHER=untouched\r\n{plan.ENV_KEY}={quote}old{quote}\r\nTAIL=x\r\n").encode()
            after = plan.dotenv_delta(before, "old", new)
            self.assertEqual(after, before.replace(b"old", new.encode()))
        with self.assertRaises(ValueError):
            plan.dotenv_delta(b"OTHER=value\n", "old", new)
        with self.assertRaises(ValueError):
            plan.dotenv_delta((f"{plan.ENV_KEY}=old\n" * 2).encode(), "old", new)
        with self.assertRaises(ValueError):
            plan.dotenv_delta(f"{plan.ENV_KEY}=old\n  export {plan.ENV_KEY}=shadow\n".encode(),
                              "old", new)
        for value in ("unexpected", "unexpected=old"):
            with self.assertRaises(ValueError):
                plan.dotenv_delta(f"{plan.ENV_KEY}={value}\n".encode(), "old", new)
        with self.assertRaisesRegex(ValueError, "exact"):
            plan.dotenv_delta(f"{plan.ENV_KEY}=old\n".encode(), "old",
                              self.ipv4 + "/24," + self.ipv6 + "/64")

    def test_multiline_assignment_looking_text_is_never_the_proxy_variable(self):
        new = self.ipv4 + "/32," + self.ipv6 + "/128"
        for quote in ("'", '"'):
            other = f"OTHER={quote}first\n{plan.ENV_KEY}=old\nlast{quote}\n"
            with self.assertRaisesRegex(ValueError, "top-level"):
                plan.dotenv_delta(other.encode(), "old", new)
            before = (other + f"{plan.ENV_KEY}=old\n").encode()
            self.assertEqual(plan.dotenv_delta(before, "old", new),
                             (other + f"{plan.ENV_KEY}={new}\n").encode())

    def test_rollback_restores_single_peer_predecessor_only_if_candidate_unchanged(self):
        old = "192.0.2.29/32"
        before = f"OTHER=unchanged\n{plan.ENV_KEY}={old}\n".encode()
        candidate = plan.dotenv_delta(before, old, self.ipv4 + "/32," + self.ipv6 + "/128")
        self.assertEqual(plan.restore_dotenv(candidate, before, candidate), before)
        with self.assertRaisesRegex(ValueError, "changed"):
            plan.restore_dotenv(candidate.replace(b"OTHER=unchanged", b"OTHER=peer"),
                                before, candidate)

    def test_native_candidate_replaces_only_the_real_single_http_include(self):
        main = "pid /tmp/nginx.pid;\nevents {}\nhttp { include /etc/nginx/conf.d/*.conf; }\n"
        self.assertEqual(plan.native_candidate(main, "server { listen 8080; }"),
                         "pid /tmp/nginx.pid;\nevents {}\nhttp { server { listen 8080; } }\n")
        for invalid in ("http {}", main + main):
            with self.assertRaisesRegex(ValueError, "exactly one"):
                plan.native_candidate(invalid, "server {}")

    def test_post_recreation_contract_rejects_unrelated_env_or_mount_changes(self):
        before = self.containers["mirklurk"]
        after = copy.deepcopy(before)
        after["Id"] = "c" * 64
        after["Config"]["Hostname"] = "c" * 12
        after["Config"]["Image"] = plan.WIKI_IMAGE
        after["Config"]["Env"][-1] = plan.RUNTIME_ENV_KEY + "=new"
        generated = {"com.docker.compose.config-hash": "d" * 64,
                     "com.docker.compose.project.config_files": "/canonical.yml,/private.json",
                     "com.docker.compose.version": "5.8.0"}
        after["Config"]["Labels"].update(generated)
        plan.preserved_contract(before, after, "mirklurk", generated, "new")
        after["Mounts"] = [{"unexpected": True}]
        with self.assertRaisesRegex(ValueError, "mount"):
            plan.preserved_contract(before, after, "mirklurk", generated, "new")
        after["Mounts"] = []
        after["Config"]["Env"][0] = "UNCHANGED=no"
        with self.assertRaisesRegex(ValueError, "environment"):
            plan.preserved_contract(before, after, "mirklurk", generated, "new")
        after["Config"]["Env"][0] = "UNCHANGED=yes"
        after["Config"]["Labels"]["org.example.unrelated"] = "changed"
        with self.assertRaisesRegex(ValueError, "label"):
            plan.preserved_contract(before, after, "mirklurk", generated, "new")

    def test_explicit_generated_fields_keep_exact_raw_pairs_and_default_stays_strict(self):
        before, after, labels = self.generated_mount_fixture()
        with self.assertRaisesRegex(ValueError, "HostConfig"):
            plan.preserved_contract(before, after, "mirklurk", labels, "new")
        deltas = plan.preserved_contract(
            before, after, "mirklurk", labels, "new",
            approved_generated_fields={"empty_dns_arrays", "disjoint_bind_mount_order"})
        self.assertEqual(set(deltas), {"HostConfig.Dns", "HostConfig.DnsOptions", "HostConfig.DnsSearch",
                                       "HostConfig.Mounts"})
        self.assertEqual(deltas["HostConfig.Mounts"]["before"], before["HostConfig"]["Mounts"])
        self.assertEqual(before["HostConfig"]["Dns"], [])
        with self.assertRaisesRegex(ValueError, "Unknown"):
            plan.preserved_contract(before, after, "mirklurk", labels, "new",
                                    approved_generated_fields={"ignore_everything"})

    def test_generated_approval_never_accepts_dns_overrides_or_other_host_changes(self):
        before, after, labels = self.generated_mount_fixture()
        for key, value in (("Dns", ["192.0.2.1"]), ("DnsOptions", ["use-vc"]),
                           ("DnsSearch", ["example.invalid"]), ("ReadonlyRootfs", False)):
            changed = copy.deepcopy(after)
            changed["HostConfig"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                plan.preserved_contract(before, changed, "mirklurk", labels, "new",
                                        approved_generated_fields={"empty_dns_arrays", "disjoint_bind_mount_order"})

    def test_generated_mount_order_never_accepts_different_options_duplicates_or_overlap(self):
        before, after, labels = self.generated_mount_fixture()
        for field, key, value in (("HostConfig", "Source", "/different"),
                                   ("HostConfig", "ReadOnly", False), ("Mounts", "RW", True)):
            changed = copy.deepcopy(after)
            mounts = changed["HostConfig"]["Mounts"] if field == "HostConfig" else changed["Mounts"]
            mounts[0][key] = value
            with self.subTest(field=field, key=key), self.assertRaises(ValueError):
                plan.preserved_contract(before, changed, "mirklurk", labels, "new",
                                        approved_generated_fields={"empty_dns_arrays", "disjoint_bind_mount_order"})
        for targets in (("/data", "/data"), ("/data", "/data/nested"), ("/data", "//data")):
            mounts = [{"Type": "bind", "Target": value} for value in targets]
            with self.assertRaises(ValueError):
                plan.disjoint_bind_mounts(mounts, "Target")
        before["HostConfig"]["Mounts"] = before["HostConfig"]["Mounts"][:2]
        after["HostConfig"]["Mounts"] = list(reversed(before["HostConfig"]["Mounts"]))
        with self.assertRaisesRegex(ValueError, "eight"):
            plan.preserved_contract(before, after, "mirklurk", labels, "new",
                                    approved_generated_fields={"empty_dns_arrays", "disjoint_bind_mount_order"})

    def generated_mount_fixture(self):
        before = copy.deepcopy(self.containers["mirklurk"])
        before["HostConfig"].update({field: [] for field in ("Dns", "DnsOptions", "DnsSearch")})
        before["HostConfig"]["Mounts"] = [
            {"Type": "bind", "Source": "/source/" + name, "Target": "/" + name, "ReadOnly": True}
            for name in "abcdefgh"]
        before["Mounts"] = [{"Type": "bind", "Source": "/source/" + name, "Destination": "/" + name, "RW": False}
                            for name in "abcdefgh"]
        after = copy.deepcopy(before)
        after["Id"] = "c" * 64
        after["Config"].update({"Hostname": "c" * 12, "Image": plan.WIKI_IMAGE})
        after["Config"]["Env"][-1] = plan.RUNTIME_ENV_KEY + "=new"
        labels = {"com.docker.compose.config-hash": "d" * 64,
                  "com.docker.compose.project.config_files": "/canonical.yml,/private.json",
                  "com.docker.compose.version": "5.8.0"}
        after["Config"]["Labels"].update(labels)
        after["HostConfig"].update({field: None for field in ("Dns", "DnsOptions", "DnsSearch")})
        after["HostConfig"]["Mounts"].reverse()
        return before, after, labels


if __name__ == "__main__":
    unittest.main()
