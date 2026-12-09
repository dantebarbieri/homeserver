#!/usr/bin/env python3
"""Offline checks for the bounded December 2026 proxy repair; never activates services."""

import importlib.util
import ipaddress
from pathlib import Path, PurePosixPath
import re


SPEC = importlib.util.spec_from_file_location("proxy_dotenv", Path(__file__).with_name("reconcile-env.py"))
dotenv = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(dotenv)
WIKI_IMAGE = "sha256:9a7131cea17be533c9b991592a47a6c697ac6d654f364b841b40403f96739a3c"
MAP_IMAGE = "sha256:6c9ff81b757568a91f754d581960b782ea5afef6ef1abf64d83026b2571e6059"
ENV_KEY = "MIRKLURK_TRUSTED_PROXY_CIDRS"
RUNTIME_ENV_KEY = "MW_TRUSTED_PROXY_CIDRS"
TARGETS = {"mirklurk": WIKI_IMAGE, "mirklurk-map": MAP_IMAGE}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def exact_peers(network, proxy, ipv4, ipv6):
    """Call with freshly inspected ownership under the common lock at each boundary."""
    addresses = [ipaddress.ip_address(value) for value in (ipv4, ipv6)]
    require([value.version for value in addresses] == [4, 6], "Two exact v4/v6 hosts required")
    require(network["Name"] == "compose_proxy", "Expected canonical proxy network")
    require(proxy["Name"] == "/nginxproxymanager" and proxy["State"]["Running"],
            "Expected running NPM container")
    require(re.fullmatch(r"[0-9a-f]{64}", proxy["Id"]), "Full NPM container ID required")
    for field, address in zip(("IPv4Address", "IPv6Address"), addresses):
        owners = [
            identifier for identifier, row in network["Containers"].items()
            if row[field] and ipaddress.ip_interface(row[field]).ip == address
        ]
        require(owners == [proxy["Id"]], "Requested peer is not exclusively owned by NPM")
        endpoint = proxy["NetworkSettings"]["Networks"][network["Name"]]
        actual = endpoint["IPAddress" if address.version == 4 else "GlobalIPv6Address"]
        require(ipaddress.ip_address(actual) == address, "NPM inspection disagrees with network")
    return ",".join(str(value) + ("/32" if value.version == 4 else "/128") for value in addresses)


def map_delta(before, candidate, ipv4, ipv6):
    old = re.findall(r"^\s*set_real_ip_from\s+([^;]+);$", before, re.MULTILINE)
    new = re.findall(r"^\s*set_real_ip_from\s+([^;]+);$", candidate, re.MULTILINE)
    require([ipaddress.ip_address(value).version for value in (ipv4, ipv6)] == [4, 6],
            "Exact replacement hosts required")
    require(len(old) == 2 and new == [ipv4, ipv6], "Only two reviewed exact peers permitted")
    require([ipaddress.ip_address(value).version for value in old] == [4, 6],
            "Unexpected predecessor peers")
    expected = before.replace("set_real_ip_from " + old[0] + ";", "set_real_ip_from " + ipv4 + ";")
    expected = expected.replace("set_real_ip_from " + old[1] + ";", "set_real_ip_from " + ipv6 + ";")
    require(expected == candidate, "Map candidate changes more than the two peers")


def dotenv_delta(before, old, new):
    """Prepare bytes privately; the caller must preserve metadata and recheck before replacement."""
    require(isinstance(before, bytes), "Use exact dotenv bytes")
    require(old != new and all(c not in old + new for c in "\r\n'\""), "Invalid or empty delta")
    peers = [ipaddress.ip_interface(value) for value in new.split(",")]
    require([value.version for value in peers] == [4, 6]
            and all(value.network.prefixlen == value.max_prefixlen for value in peers)
            and new == ",".join(str(value.ip) + "/" + str(value.max_prefixlen) for value in peers),
            "Private proxy delta requires exact /32 and /128 hosts")
    try:
        text = before.decode("utf-8")
        assignments = dotenv.assignments(text)
    except (UnicodeDecodeError, dotenv.ReconcileError):
        raise ValueError("Unsupported encoding, syntax or duplicate private assignments") from None
    require(ENV_KEY in assignments, "One existing top-level proxy assignment required")
    span = assignments[ENV_KEY]
    value = text[span.start:span.end]
    require(value in (old, "'" + old + "'", '"' + old + '"'),
            "Private proxy assignment differs from the frozen predecessor")
    start = span.start + int(value != old)
    return (text[:start] + new + text[start + len(old):]).encode("utf-8")


def restore_dotenv(current, original, candidate):
    require(all(isinstance(value, bytes) for value in (current, original, candidate)),
            "Use frozen exact dotenv bytes")
    require(current == candidate, "Private dotenv changed after the frozen repair candidate")
    return original


def native_candidate(main, fragment):
    include = "include /etc/nginx/conf.d/*.conf;"
    require(main.count(include) == 1, "Expected exactly one existing nginx HTTP include")
    return main.replace(include, fragment)


def pinned_overrides(containers, network, ipv4, ipv6):
    """Minimal main-entry overrides, not a standalone Compose project or activation permission."""
    trusted = exact_peers(network, containers["nginxproxymanager"], ipv4, ipv6)
    services = {}
    for name, image in TARGETS.items():
        live = containers[name]
        require(live["Image"] == image and live["State"]["Running"]
                and live["State"]["Health"]["Status"] == "healthy", "Pinned healthy runtime changed")
        environment = live["Config"]["Env"]
        require(len({item.split("=", 1)[0] for item in environment}) == len(environment),
                "Duplicate runtime environment keys")
        services[name] = {"image": image, "pull_policy": "never"}
    require(sum(item.startswith(RUNTIME_ENV_KEY + "=")
                for item in containers["mirklurk"]["Config"]["Env"]) == 1,
            "Existing wiki proxy environment required")
    services["mirklurk"]["environment"] = {RUNTIME_ENV_KEY: trusted}
    return {"services": services}


def disjoint_bind_mounts(items, destination):
    require(isinstance(items, list), "Expected raw bind mount list")
    result = {}
    for item in items:
        require(item.get("Type") == "bind" and isinstance(item.get(destination), str),
                "Only the reviewed bind mount representation is supported")
        name = item[destination]
        path = PurePosixPath(name)
        require(path.is_absolute() and not name.startswith("//") and str(path) == name and ".." not in path.parts
                and name not in result, "Invalid or duplicate bind mount destination")
        require(not any(path in PurePosixPath(other).parents or PurePosixPath(other) in path.parents
                        for other in result), "Overlapping bind mount order is not interchangeable")
        result[name] = item
    return result


def preserved_contract(before, after, service, generated_labels, proxy_value=None, *,
                       approved_generated_fields=frozenset()):
    """Compare raw inspections after one frontend change; never normalize unreviewed drift."""
    require(service in TARGETS and before["Image"] == after["Image"] == TARGETS[service],
            "Frontend image changed")
    require(before["Config"]["Hostname"] == before["Id"][:12]
            and after["Config"]["Hostname"] == after["Id"][:12], "Unexpected generated hostname")
    allowed_labels = {
        "com.docker.compose.config-hash",
        "com.docker.compose.project.config_files",
        "com.docker.compose.version",
    }
    require(set(generated_labels) == allowed_labels
            and re.fullmatch(r"[0-9a-f]{64}", generated_labels["com.docker.compose.config-hash"]),
            "Frozen rendered hash, exact config paths and actual Compose version required")
    labels = dict(before["Config"]["Labels"])
    labels.update(generated_labels)
    require(after["Config"]["Labels"] == labels, "Unexpected frontend label delta")
    allowed = {"Image", "Hostname", "Labels"}
    if service == "mirklurk":
        require(proxy_value is not None, "Explicit wiki proxy value required")
        expected = [RUNTIME_ENV_KEY + "=" + proxy_value if item.startswith(RUNTIME_ENV_KEY + "=")
                    else item for item in before["Config"]["Env"]]
        observed = after["Config"]["Env"]
        require(len({item.split("=", 1)[0] for item in observed}) == len(observed)
                and sorted(observed) == sorted(expected), "Unexpected wiki environment delta")
        allowed.add("Env")
    require(after["Config"]["Image"] == TARGETS[service], "Compose did not use the exact image ID")
    require({k: v for k, v in before["Config"].items() if k not in allowed}
            == {k: v for k, v in after["Config"].items() if k not in allowed},
            "Unexpected frontend Config delta")
    require(approved_generated_fields <= {"empty_dns_arrays", "disjoint_bind_mount_order"},
            "Unknown generated runtime field approval")
    expected_host = dict(before["HostConfig"])
    generated_deltas = {}
    if "empty_dns_arrays" in approved_generated_fields:
        for field in ("Dns", "DnsOptions", "DnsSearch"):
            if expected_host.get(field) == after["HostConfig"].get(field):
                continue
            require(field in expected_host and field in after["HostConfig"]
                    and ((expected_host[field] == [] and after["HostConfig"][field] is None)
                         or (expected_host[field] is None and after["HostConfig"][field] == [])),
                    "Only exact empty-array/null DNS representations are approved")
            generated_deltas["HostConfig." + field] = {
                "before": expected_host[field], "after": after["HostConfig"][field]}
            expected_host[field] = after["HostConfig"][field]
    if "disjoint_bind_mount_order" in approved_generated_fields:
        old, new = before["HostConfig"].get("Mounts"), after["HostConfig"].get("Mounts")
        if old != new:
            require(service == "mirklurk" and isinstance(old, list) and isinstance(new, list)
                    and len(old) == len(new) == 8, "Only the reviewed eight wiki binds may change order")
            require(disjoint_bind_mounts(old, "Target") == disjoint_bind_mounts(new, "Target"),
                    "Bind mount identity or options changed")
            generated_deltas["HostConfig.Mounts"] = {"before": old, "after": new}
            expected_host["Mounts"] = new
    require(expected_host == after["HostConfig"] and before["Mounts"] == after["Mounts"],
            "Unexpected frontend HostConfig or mount delta")
    require(set(before["NetworkSettings"]["Networks"]) == set(after["NetworkSettings"]["Networks"]),
            "Unexpected frontend network membership delta")
    return generated_deltas
