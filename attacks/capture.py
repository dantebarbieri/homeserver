"""Passive header observation on the physical uplink; no listener or packet files.

A new TCP connection is watched for up to HOLD seconds so its event can say how it went: the
client reset it, never answered, connected and sent nothing, or sent data. Its first data bytes
are matched against known protocol openings in memory and reduced to a label (plus, for
Minecraft, the protocol number and whether the server was addressed by name or IP address).
Payload bytes are never printed, stored or kept past the packet that carried them. UDP
datagrams are labelled the same way. Ordinary call traffic (events.ordinary) is not printed at all.
"""

from collections import OrderedDict
import ipaddress
import json
import os
from pathlib import Path
import re
import select
import struct
import subprocess
import time

from events import MEDIA, PORTS, home_networks, ordinary, reply


SNAPLEN = 256
HOLD = 8
PENDING = 20000
FIN, SYN, RST, ACK = 0x01, 0x02, 0x04, 0x10
# ZMap stamps every probe with this IPv4 identification value.
ZMAP_IP_ID = 54321
RAKNET_MAGIC = bytes.fromhex("00ffff00fefefefefdfdfdfd12345678")
STUN_COOKIE = bytes.fromhex("2112a442")


def interface_networks(content, interface):
    networks = []
    for line in content.splitlines():
        address, _, prefix, _, flags, name = line.split()
        ip = ipaddress.IPv6Address(int(address, 16))
        if name != interface or not ip.is_global or ip.is_multicast or int(flags, 16) & 0x48:
            continue
        networks.append(str(ipaddress.ip_network(f"{ip}/{int(prefix, 16)}", strict=False)))
    return home_networks(networks)


def options(raw):
    """The TCP option kinds present in a SYN, in order."""
    kinds, at = [], 0
    while at < len(raw):
        kind = raw[at]
        if kind == 0:
            break
        if kind == 1:
            kinds.append(1)
            at += 1
            continue
        if at + 1 >= len(raw) or raw[at + 1] < 2:
            break
        kinds.append(kind)
        at += raw[at + 1]
    return tuple(kinds)


def decode(data, linktype=1):
    """An inbound TCP segment or UDP datagram to a watched port, with its payload, or None."""
    if linktype != 1 or len(data) < 14:
        return None
    protocol = struct.unpack_from("!H", data, 12)[0]
    offset = 14
    while protocol in (0x8100, 0x88A8):
        if len(data) < offset + 4:
            return None
        protocol = struct.unpack_from("!H", data, offset + 2)[0]
        offset += 4
    ip_id = None
    if protocol == 0x0800:
        if len(data) < offset + 20 or data[offset] >> 4 != 4:
            return None
        length = (data[offset] & 15) * 4
        if length < 20 or struct.unpack_from("!H", data, offset + 6)[0] & 0x1FFF:
            return None
        # Short frames are padded to Ethernet's minimum; the IP length says where the packet ends.
        end = offset + struct.unpack_from("!H", data, offset + 2)[0]
        ip_id = struct.unpack_from("!H", data, offset + 4)[0]
        ip = ipaddress.ip_address(bytes(data[offset + 12:offset + 16]))
        protocol = data[offset + 9]
        offset += length
    elif protocol == 0x86DD:
        if len(data) < offset + 40 or data[offset] >> 4 != 6:
            return None
        end = offset + 40 + struct.unpack_from("!H", data, offset + 4)[0]
        ip = ipaddress.ip_address(bytes(data[offset + 8:offset + 24]))
        protocol = data[offset + 6]
        offset += 40
        for _ in range(8):
            if protocol not in (0, 43, 44, 60):
                break
            if len(data) < offset + 8:
                return None
            if protocol == 44:
                if struct.unpack_from("!H", data, offset + 2)[0] & 0xFFF8:
                    return None
                length = 8
            else:
                length = (data[offset + 1] + 1) * 8
            protocol = data[offset]
            offset += length
    else:
        return None
    if (not ip.is_global or ip.is_multicast or protocol not in (6, 17)
            or len(data) < offset + (20 if protocol == 6 else 8)):
        return None
    source, destination = struct.unpack_from("!HH", data, offset)
    if destination not in PORTS:
        return None
    end = min(len(data), end)
    if protocol == 17:
        return {"ip": str(ip), "sourcePort": source, "port": destination, "protocol": "udp",
                "size": max(0, struct.unpack_from("!H", data, offset + 4)[0] - 8),
                "payload": bytes(data[offset + 8:end])}
    header = (data[offset + 12] >> 4) * 4
    if header < 20:
        return None
    flags = data[offset + 13]
    return {"ip": str(ip), "sourcePort": source, "port": destination, "protocol": "tcp",
            "flags": flags, "ipId": ip_id,
            # Only a SYN's options say anything here; skip the work for established traffic.
            "options": options(bytes(data[offset + 20:min(end, offset + header)])) if flags & SYN else (),
            "payload": bytes(data[offset + header:end])}


def varint(data, at):
    value = 0
    for shift in range(0, 35, 7):
        if at >= len(data):
            return None, at
        byte = data[at]
        at += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, at
    return None, at


def minecraft(data):
    """A Minecraft Java Edition handshake: what the client wants next, and how it found the server.
    The server address and any player name are read only to classify them."""
    length, start = varint(data, 0)
    if length is None or not 6 <= length <= 1100:
        return None
    packet, at = varint(data, start)
    version, at = varint(data, at) if packet == 0 else (None, at)
    size, at = varint(data, at) if version is not None else (None, at)
    if size is None or not 1 <= size <= 1020:
        return None
    raw = data[at:at + size]
    host = bytes(raw).split(b"\0", 1)[0].decode("utf-8", "replace")
    if not host or not host.isprintable() or "\ufffd" in host:
        return None
    try:
        ipaddress.ip_address(host.strip("[]").rstrip("."))
        addressed = "ip"
    except ValueError:
        addressed = "name"
    result = {"payload": "minecraft-handshake", "gameVersion": min(version, 2 ** 31 - 1), "gameAddress": addressed}
    if at + size + 2 >= len(data):
        # The rest was cut off by the capture length, so the packet can't be checked whole.
        return result if len(raw) == size or len(data) >= SNAPLEN - 80 else None
    state, after = varint(data, at + size + 2)
    if state not in (1, 2, 3) or after - start != length:
        return None
    result["payload"] = {1: "minecraft-status", 2: "minecraft-login", 3: "minecraft-transfer"}[state]
    if state != 1:
        # Login Start follows in the same segment: [length][0x00][name]. Only Log4Shell is looked for.
        _, at = varint(data, after)
        packet, at = varint(data, at)
        size, at = varint(data, at) if packet == 0 else (None, at)
        name = bytes(data[at:at + size]).lower() if size else b""
        if b"${" in name or b"jndi" in name:
            result["exploit"] = "log4shell"
    return result


HTTP = re.compile(rb"(?:GET|POST|HEAD|PUT|DELETE|OPTIONS|CONNECT|PATCH|TRACE|PROPFIND|PRI) \S")


def identify(data, protocol="tcp", size=None, media=False):
    """A short label for the protocol a client's first bytes open with. Nothing else is kept."""
    if not data:
        return {}
    if protocol == "udp":
        return {"payload": udp_label(data, len(data) if size is None else size, media)}
    found = minecraft(data)
    if found:
        return found
    if data[0] == 0xFE and (len(data) == 1 or data[1] == 0x01):
        return {"payload": "minecraft-legacy-ping"}
    return {"payload": tcp_label(data)}


def stun(data):
    """A STUN message (RFC 8489): two zero bits, then a type, a length and the magic cookie."""
    return len(data) >= 20 and data[0] < 4 and data[4:8] == STUN_COOKIE


def tcp_label(data):
    if len(data) >= 3 and data[0] == 0x16 and data[1] == 0x03 and data[2] <= 0x04:
        return "tls"
    # TURN over TCP sends STUN as is; ICE over TCP (LiveKit) adds a two-byte length (RFC 4571).
    if stun(data) or stun(data[2:]):
        return "stun"
    if data.startswith(b"SSH-"):
        return "ssh"
    if re.match(rb"[A-Z]{3,9} sips?:", data):
        return "sip"
    if re.match(rb"[A-Z]{3,13} rtsp://", data):
        return "rtsp"
    if HTTP.match(data):
        return "http"
    if len(data) >= 11 and data[0] == 3 and data[1] == 0 and data[5] == 0xE0:
        return "rdp"
    if len(data) >= 8 and data[0] == 0 and data[4:8] in (b"\xffSMB", b"\xfeSMB"):
        return "smb"
    if re.match(rb"\*[1-9]\d{0,2}\r\n\$\d", data) or data[:6] in (b"PING\r\n", b"INFO\r\n"):
        return "redis"
    if data.startswith(b"JDWP-Handshake"):
        return "jdwp"
    if data[0] == 0x10 and (b"MQTT" in data[2:12] or b"MQIsdp" in data[2:12]):
        return "mqtt"
    if len(data) >= 8 and data[4:8] in (b"\x00\x03\x00\x00", b"\x04\xd2\x16\x2f", b"\x04\xd2\x16\x30"):
        return "postgres"
    if len(data) >= 3 and data[0] == 0xFF and 0xFB <= data[1] <= 0xFE:
        return "telnet"
    if not data.strip(b"\r\n"):
        return "blank-lines"
    return "text" if all(32 <= byte < 127 or byte in (9, 10, 13) for byte in data[:32]) else "binary"


def udp_label(data, size, media=False):
    if data[:2] == b"\xfe\xfd":
        return "minecraft-query"
    if (data[0] in (1, 2) and data[9:25] == RAKNET_MAGIC) or (data[0] == 5 and data[1:17] == RAKNET_MAGIC):
        return "bedrock-ping"
    # Hytale server-list plugins, matched by their magic (HyQuery V1 "HYQUERY\0", V2 "HYQUERY2").
    if data.startswith(b"HYQUERY"):
        return "hyquery"
    if data.startswith(b"ONEQUERY"):
        return "onequery"
    # Valve's server queries: info, players, rules, challenge, ping.
    if data[:4] == b"\xff\xff\xff\xff" and data[4:5] in (b"T", b"U", b"V", b"W", b"i"):
        return "a2s"
    # Satisfactory's Lightweight Query: magic 0xF6D5 (little-endian), then message type 0, Poll Server State.
    if data[:3] == b"\xd5\xf6\x00":
        return "satisfactory-query"
    if len(data) >= 5 and data[0] & 0xC0 == 0xC0 and size >= 1200:
        return "quic"
    if stun(data):
        return "stun"
    # A DTLS record: content type 20-23 and version 0xFExx. Before NTP, whose mode-7 test matches type 23.
    if len(data) >= 13 and 20 <= data[0] <= 23 and data[1] == 0xFE:
        return "dtls"
    if (len(data) >= 13 and not data[2] & 0xF8 and data[4:6] == b"\x00\x01" and data[6:10] == b"\x00\x00\x00\x00"
            and data[12] < 64):
        return "dns"
    if len(data) >= 10 and data[0] == 0x30 and data[2] == 0x02:
        return "snmp"
    if data.startswith(b"M-SEARCH"):
        return "ssdp"
    if b"stats" in data[:16] or data[8:13] == b"gets ":
        return "memcached"
    if re.match(rb"[A-Z]{3,9} sips?:", data):
        return "sip"
    # RFC 9443's first-byte ranges for call media; weak alone, so only on call ports, and after
    # the structured probes. NTP comes last: a 48-byte RTCP packet can pass its test.
    if media and len(data) >= 8 and 128 <= data[0] <= 191:
        return "rtp"
    if media and len(data) >= 4 and 64 <= data[0] <= 79:
        return "turn-channel"
    if size == 48 and data[0] & 0x07 in (3, 7) or (data[0] & 0x07 == 7 and data[0] >> 3 & 7 in (2, 3)):
        return "ntp"
    return "text" if all(32 <= byte < 127 or byte in (9, 10, 13) for byte in data[:32]) else "binary"


def runs(ports):
    """Consecutive ports as (first, last) pairs, so a BPF filter can use port ranges."""
    result = []
    for port in sorted(ports):
        if result and port == result[-1][1] + 1:
            result[-1][1] = port
        else:
            result.append([port, port])
    return [tuple(pair) for pair in result]


def bpf(ports, media):
    """tcpdump's filter: IPv4 to a watched port, and all of IPv6 (its extension headers are decoded below;
    port filters miss them). RTP, the bulk of a call, is left out of the IPv4 media ranges in the kernel."""
    def terms(selected):
        return " or ".join(f"dst port {a}" if a == b else f"dst portrange {a}-{b}" for a, b in runs(selected))
    return (f"(ip and (tcp or udp) and ({terms(ports)}) and not (udp and ({terms(media)}) and udp[8] & 0xc0 = 0x80))"
            " or ip6")


class Tracker:
    """Follows each new TCP connection to a watched port until it shows what it is."""

    def __init__(self, hold=HOLD, limit=PENDING):
        self.pending = OrderedDict()
        self.hold, self.limit = hold, limit
        self.dropped = 0

    def segment(self, item, now):
        """A finished record when this segment settles its connection, else None."""
        key = (item["ip"], item["sourcePort"], item["port"])
        flags = item["flags"]
        if flags & SYN and not flags & ACK:
            if key not in self.pending:
                if len(self.pending) >= self.limit:
                    self.dropped += 1
                    return None
                # Every operating system offers SACK and window scaling; raw-packet scanners don't bother.
                state = {"at": now, "stage": "syn", "syn": "os" if {3, 4} & set(item["options"]) else "raw"}
                if item.get("ipId") == ZMAP_IP_ID:
                    state["scanner"] = "ZMap"
                self.pending[key] = state
            if item["payload"]:
                return self.finish(key, "data", identify(item["payload"]))
            return None
        state = self.pending.get(key)
        if state is None:
            return None
        if item["payload"]:
            return self.finish(key, "data", identify(item["payload"]))
        if flags & RST:
            return self.finish(key, "reset" if state["stage"] == "syn" else "closed")
        if flags & FIN:
            return self.finish(key, "closed")
        if flags & ACK:
            state["stage"] = "open"
        return None

    def expire(self, now):
        records = []
        while self.pending:
            key, state = next(iter(self.pending.items()))
            if now - state["at"] < self.hold:
                break
            records.append(self.finish(key, "unanswered" if state["stage"] == "syn" else "silent"))
        return records

    def finish(self, key, handshake, label=None):
        state = self.pending.pop(key)
        ip, source, port = key
        record = {"schema": "attacks-flow-v1", "ip": ip, "sourcePort": source, "port": port, "protocol": "tcp",
                  "at": round(state["at"], 3), "handshake": handshake, "syn": state["syn"]}
        if "scanner" in state:
            record["scanner"] = state["scanner"]
        return {**record, **(label or {})}


def run():
    interface = os.environ.get("ATTACKS_INTERFACE", "bond0")
    command = ["tcpdump", "-i", interface, "-p", "-Q", "in", "-nn", "-U",
               "-s", str(SNAPLEN), "-w", "-", bpf(PORTS, MEDIA)]
    process = subprocess.Popen(command, stdout=subprocess.PIPE)
    tracker = Tracker()
    seen = OrderedDict()
    buffer = bytearray()
    endian = None
    suppressed = 0
    heartbeat = 0
    rate_second, rate = 0, 0

    def emit(record, now):
        nonlocal rate_second, rate, suppressed
        if ordinary(record):
            return
        if int(now) != rate_second:
            rate_second, rate = int(now), 0
        if rate >= 100:
            suppressed += 1
            return
        rate += 1
        print(json.dumps(record), flush=True)

    try:
        while True:
            now = time.time()
            if now - heartbeat >= 30:
                print(json.dumps({"schema": "attacks-flow-v1", "heartbeat": True,
                                  "suppressed": suppressed + tracker.dropped,
                                  "ownNetworks": interface_networks(
                                      Path("/proc/net/if_inet6").read_text(), interface)}), flush=True)
                heartbeat = now
            for record in tracker.expire(now):
                emit(record, now)
            ready, _, _ = select.select([process.stdout], [], [], 1)
            if not ready:
                if process.poll() is not None:
                    raise RuntimeError("tcpdump stopped")
                continue
            chunk = os.read(process.stdout.fileno(), 65536)
            if not chunk:
                raise RuntimeError("tcpdump pipe closed")
            buffer.extend(chunk)
            if endian is None:
                if len(buffer) < 24:
                    continue
                endian = {b"\xd4\xc3\xb2\xa1": "<", b"\xa1\xb2\xc3\xd4": ">"}.get(bytes(buffer[:4]))
                if not endian or struct.unpack_from(endian + "I", buffer, 20)[0] != 1:
                    raise RuntimeError("Expected Ethernet pcap input")
                del buffer[:24]
            while len(buffer) >= 16:
                length = struct.unpack_from(endian + "I", buffer, 8)[0]
                if length > SNAPLEN:
                    raise RuntimeError("Unexpected capture length")
                if len(buffer) < 16 + length:
                    break
                item = decode(buffer[16:16 + length])
                del buffer[:16 + length]
                if not item or reply(item["protocol"], item["sourcePort"], item["port"]):
                    continue
                tcp = item["protocol"] == "tcp"
                opening = not tcp or (item["flags"] & SYN and not item["flags"] & ACK)
                if opening:
                    # SYN retransmissions and a source's repeated datagrams are one observation a minute.
                    key = (item["ip"], item["port"], item["protocol"], item["sourcePort"] if tcp else 0)
                    while seen and next(iter(seen.values())) < now - 60:
                        seen.popitem(last=False)
                    if key in seen and (not tcp or (item["ip"], item["sourcePort"], item["port"]) not in tracker.pending):
                        suppressed += 1
                        continue
                    seen[key] = now
                    if len(seen) > 50000:
                        seen.popitem(last=False)
                if tcp:
                    record = tracker.segment(item, now)
                else:
                    record = {"schema": "attacks-flow-v1", "ip": item["ip"], "sourcePort": item["sourcePort"],
                              "port": item["port"], "protocol": "udp",
                              **identify(item["payload"], "udp", item["size"], item["port"] in MEDIA)}
                if record:
                    emit(record, now)
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


if __name__ == "__main__":
    run()
