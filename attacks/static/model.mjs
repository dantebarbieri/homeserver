export const TYPES = {
  endlessh: {label: "Endlessh", color: "#aab8ca"},
  ssh: {label: "Real SSH", color: "#f4f7ff"},
  authelia: {label: "Authelia", color: "#f397ad"},
  web: {label: "Web / NPM", color: "#71d5ed"},
  minecraft: {label: "Minecraft", color: "#94dfa5"},
  plex: {label: "Plex", color: "#efc477"},
  hytale: {label: "Hytale", color: "#bc9ceb"},
  satisfactory: {label: "Satisfactory", color: "#f59156"},
  calls: {label: "Matrix calls", color: "#cde06b"},
  git: {label: "Git SSH", color: "#82a8ff"},
};

export const OUTCOMES = [
  ["accepted", "Login accepted"], ["failure", "Sign-in rejected"], ["incomplete", "Pre-auth disconnect"],
  ["blocked", "Blocked / banned"], ["suspected", "Suspected probe"], ["observed", "Observed"],
  ["unclassified", "Unclassified connection"],
];

// Evidence of hostile intent, lowest first. Mirrors attacks/events.py; rows from the API carry their own level.
export const SEVERITIES = [
  ["info", "Info", "Looks routine: a signed-in session or an ordinary service check."],
  ["low", "Low", "Reached a port or public endpoint; unremarkable on its own."],
  ["suspicious", "Suspicious", "Unsolicited, unusual or unauthenticated, such as a decoy SSH connection, but nothing was rejected or exploited."],
  ["high", "High", "A rejected login, ban, or a request matching a known exploit pattern."],
  ["critical", "Critical", "A login succeeded with a credential this dashboard does not recognize."],
];
const SEVERITY_BY_KIND = {
  endlessh_open: "suspicious", endlessh_close: "low", ssh_failure: "high", ssh_accepted: "info", ssh_accepted_unknown: "critical",
  ssh_disconnect: "suspicious", ssh_probe: "suspicious", ssh_ban: "high", auth_failure: "high", http_probe: "high",
  http_recon: "suspicious", http_denied: "low", service_connection: "low", plex_client: "info", plex_reachability: "info",
  plex_public: "low", plex_probe: "suspicious", hytale_rejected: "suspicious", port_scan: "low", game_ping: "low",
  game_join: "low", game_exploit: "high",
};

// What an event was after. Mirrors TECHNIQUES in attacks/events.py.
export const TECHNIQUES = {
  exploit: {label: "Exploit attempt", hint: "Aimed at a specific vulnerability in software that may not even run here; the CVE says which."},
  secrets: {label: "Secrets hunting", hint: "Asked for credential, environment, source-control, key or backup files that no site here serves."},
  webshell: {label: "Web-shell hunting", hint: "Looked for a backdoor another attacker may have planted, such as a stray PHP file in a CGI or WordPress folder."},
  traversal: {label: "Path traversal", hint: "Used ../ sequences or absolute system paths to try to read files outside the web root."},
  exposure: {label: "Exposed debug or API", hint: "Asked for debug pages, logs or unauthenticated admin APIs (phpinfo, Spring actuator, Docker API) that leak configuration when left open."},
  login: {label: "Login hunting", hint: "Looked for an administration panel or login form of software that doesn't run here, often before guessing passwords."},
  fingerprint: {label: "Fingerprinting", hint: "Asked for version files, readmes or discovery endpoints that identify software, usually before choosing an exploit."},
  scanner: {label: "Service probe", hint: "A port scanner's generic probe, such as Nmap's, sent to learn what answers here."},
  crawler: {label: "Crawler file", hint: "robots.txt, a sitemap or security.txt: routine for search crawlers and scanners alike."},
  "syn-scan": {label: "SYN scan", hint: "Never completed a TCP connection: it reset it or never answered, or its SYN lacked the options every operating system sends. That is how mass scanners such as ZMap and Masscan find open ports."},
  connect: {label: "Connect only", hint: "Completed the TCP handshake, then sent nothing for 8 seconds. Port scanners do this, and so do uptime monitors; real clients speak first."},
  "wrong-protocol": {label: "Wrong protocol", hint: "Opened with a different protocol (HTTP, TLS, …) than this service speaks: a scanner learning what answers here."},
  "server-ping": {label: "Server-list ping", hint: "Asked a game server for its status, as server lists, status sites, players' clients and game server scanners do."},
  join: {label: "Join attempt", hint: "Started logging in to a game server. A whitelisted player looks the same; the server refuses anyone else."},
  "port-scan": {label: "Port scan", hint: "Reached a port no real client has a reason to contact."},
};

// First-bytes labels from the host capture. Mirrors PROTOCOLS in attacks/events.py.
export const PROTOCOLS = {
  "minecraft-status": "Minecraft status ping", "minecraft-login": "Minecraft login", "minecraft-transfer": "Minecraft transfer login",
  "minecraft-handshake": "Minecraft handshake", "minecraft-legacy-ping": "Minecraft legacy ping", "minecraft-query": "Minecraft query (GS4)",
  "bedrock-ping": "Minecraft Bedrock ping", http: "HTTP", tls: "TLS", ssh: "SSH", rdp: "RDP", smb: "SMB", redis: "Redis",
  jdwp: "Java debug (JDWP)", sip: "SIP", rtsp: "RTSP", mqtt: "MQTT", postgres: "PostgreSQL", telnet: "Telnet",
  "blank-lines": "Blank lines (Nmap probe)", quic: "QUIC", dns: "DNS", snmp: "SNMP", ssdp: "SSDP", ntp: "NTP", stun: "STUN",
  memcached: "memcached", text: "Unrecognized text", binary: "Unrecognized binary", hyquery: "HyQuery (Hytale status)",
  onequery: "OneQuery (Hytale status)", a2s: "Steam server query (A2S)", "satisfactory-query": "Satisfactory Lightweight Query",
  dtls: "DTLS", rtp: "RTP/RTCP media", "turn-channel": "TURN channel data",
};

export const HANDSHAKES = {
  data: "Completed, then sent data", reset: "Reset right after the server answered (half-open scan)",
  unanswered: "Never answered the server (half-open scan)", silent: "Completed, then sent nothing for 8 seconds",
  closed: "Completed, then closed without sending anything",
};

export function cvesOf(item) {
  return typeof item.cves === "string" ? item.cves.split(",").filter(cve => /^CVE-\d{4}-\d{4,7}$/.test(cve)) : [];
}

// Each CVE's platform, product and NVD publish date, as the server describes events (cveInfo).
export function cveDetails(item) {
  const info = item.cveInfo && typeof item.cveInfo === "object" ? item.cveInfo : {};
  return cvesOf(item).map(cve => ({cve, platform: "", product: "", published: "", ...info[cve]}));
}

// Whether a CVE (an event's, or a facet row) passes the platform, product and year filters. A
// described CVE without a date is reserved, not yet published; an undescribed one has no year.
export function cveAllowed(row, parameters) {
  return (!parameters.platform || row.platform === parameters.platform)
    && (!parameters.product || row.product === parameters.product)
    && (!parameters.year || list(parameters.year).includes(row.published ? String(row.published).slice(0, 4) : row.platform ? "unpublished" : ""));
}

// A short badge label: the CVE says more than "Exploit attempt" does.
export function techniqueLabel(item) {
  const technique = TECHNIQUES[item.technique];
  if (!technique) return "";
  const cves = cvesOf(item);
  if (cves.length) return `${cves[0]}${cves.length > 1 ? ` +${cves.length - 1}` : ""}`;
  if (item.technique === "wrong-protocol" && PROTOCOLS[item.payload]) return `Wrong protocol: ${PROTOCOLS[item.payload]}`;
  return technique.label;
}

export function severityOf(item) {
  return SEVERITIES.some(([level]) => level === item.severity) ? item.severity : SEVERITY_BY_KIND[item.kind] || "low";
}

const list = value => (value ? String(value).split(",") : []);

// AbuseIPDB grades for the filter, matching the badge colours. "reported" overlaps the others.
export const REPUTATIONS = [
  ["high", "High risk (50–100%)", "#ff6b6b"], ["medium", "Some reports (1–49%)", "#f2b84b"],
  ["clean", "No reports (0%)", "#9aa0ab"], ["unchecked", "Not checked yet", "#5d6370"],
  ["reported", "Reported by this server", "#7fd1ff"],
];

export function reputationGrade(item) {
  const score = item.reputation?.score;
  return score === undefined ? "unchecked" : score >= 50 ? "high" : score > 0 ? "medium" : "clean";
}

function reputationOk(grade, reported, selected) {
  return !selected.length || selected.includes(grade) || (reported && selected.includes("reported"));
}

// Mirrors the server's event query so synthetic and just-arrived events obey the same filters.
export function matchesFilters(item, parameters) {
  const levels = SEVERITIES.map(([level]) => level);
  const types = list(parameters.type), outcomes = list(parameters.outcome), techniques = list(parameters.technique);
  const cves = parameters.cve === "any" ? [] : list(parameters.cve);
  const described = parameters.platform || parameters.product || parameters.year;
  return (!types.length || types.includes(item.type)) && (!outcomes.length || outcomes.includes(item.verdict))
    && (!parameters.severity || levels.indexOf(severityOf(item)) >= levels.indexOf(parameters.severity))
    && (!techniques.length || techniques.includes(item.technique))
    && (!parameters.cve || cvesOf(item).length > 0)
    && (!(cves.length || described) || cveDetails(item).some(row => (!cves.length || cves.includes(row.cve)) && cveAllowed(row, parameters)))
    && (!parameters.ip || item.ip === parameters.ip) && (!parameters.country || item.countryCode === parameters.country)
    && (!parameters.asn || String(item.asn) === parameters.asn)
    && reputationOk(reputationGrade(item), !!item.reputation?.reportedAt, list(parameters.reputation))
    && (parameters.own === "1" || item.origin !== "own") && (parameters.pollers === "1" || item.origin !== "poller");
}

// Own traffic and status pollers are shown on request but never drawn or counted as attacks.
const hostile = item => item.origin !== "own" && item.origin !== "poller";

// Faceted option counts: each picker counts against the other pickers' current choices,
// so a number always says how many events selecting that option (alone) would add or show.
// Severity is cumulative because its filter means "at least". Rows without a reputation
// grade (no AbuseIPDB key) only count while no reputation filter is set.
export function facetCounts(rows, parameters) {
  const levels = SEVERITIES.map(([level]) => level);
  const types = list(parameters.type), outcomes = list(parameters.outcome), grades = list(parameters.reputation);
  const techniques = list(parameters.technique);
  const floor = Math.max(0, levels.indexOf(parameters.severity || levels[0]));
  const result = {type: {}, outcome: {}, reputation: {}, technique: {}, severity: Object.fromEntries(levels.map(level => [level, 0]))};
  for (const {type, outcome, severity, technique = "", reputation, reported, count} of rows) {
    const typeOk = !types.length || types.includes(type), outcomeOk = !outcomes.length || outcomes.includes(outcome);
    const techniqueOk = !techniques.length || techniques.includes(technique);
    const gradeOk = reputationOk(reputation, reported, grades);
    const level = Math.max(0, levels.indexOf(severity));
    if (outcomeOk && techniqueOk && gradeOk && level >= floor) result.type[type] = (result.type[type] || 0) + count;
    if (typeOk && techniqueOk && gradeOk && level >= floor) result.outcome[outcome] = (result.outcome[outcome] || 0) + count;
    if (typeOk && outcomeOk && gradeOk && level >= floor && technique) result.technique[technique] = (result.technique[technique] || 0) + count;
    if (typeOk && outcomeOk && techniqueOk && gradeOk) for (let i = 0; i <= level; i++) result.severity[levels[i]] += count;
    if (typeOk && outcomeOk && techniqueOk && level >= floor && reputation) {
      result.reputation[reputation] = (result.reputation[reputation] || 0) + count;
      if (reported) result.reputation.reported = (result.reputation.reported || 0) + count;
    }
  }
  return result;
}

export const MAP_DEFAULTS = {keep: 7, fadeMinutes: 30, maxDots: 300};

export function mapSettings(input) {
  const result = {};
  for (const [key, min, max] of [["keep", 0, 1000], ["fadeMinutes", 1, 1440], ["maxDots", 1, 1000]]) {
    const value = Number(input?.[key]);
    if (input?.[key] === "" || input?.[key] == null || !Number.isInteger(value) || value < min || value > max)
      throw new Error(`Map setting ${key} must be a whole number between ${min} and ${max}.`);
    result[key] = value;
  }
  if (result.keep > result.maxDots) throw new Error("Keep newest cannot exceed the maximum map dots.");
  return result;
}

export function mapActivity(events, settings, now = Date.now() / 1000, history = false) {
  const sources = new Map(), held = new Set();
  const ordered = events.filter(item => hostile(item) && item.ip && Number.isFinite(item.observedAt))
    .sort((a, b) => b.observedAt - a.observedAt);
  // Replay oldest first so hits refresh their own IP, not a neighbor's fade timer.
  for (let i = ordered.length - 1; i >= 0; i--) {
    const item = ordered[i];
    const source = sources.get(item.ip) ?? {ip: item.ip, place: null, count: 0, types: {}, severities: {}};
    sources.delete(item.ip);
    sources.set(item.ip, source);
    source.latest = item;
    source.count++;
    source.types[item.type] = (source.types[item.type] || 0) + 1;
    const severity = severityOf(item);
    source.severities[severity] = (source.severities[severity] || 0) + 1;
    if (located(item)) source.place = item;
    if (!source.place) continue;
    held.delete(source);
    held.add(source);
    if (held.size > settings.keep) {
      const displaced = held.values().next().value;
      displaced.fadeStart = item.observedAt;
      held.delete(displaced);
    }
  }
  const visible = [];
  let expired = 0, unlocated = 0;
  for (const source of [...sources.values()].reverse()) {
    if (!source.place) { unlocated++; continue; }
    const opacity = held.has(source) ? 1 : Math.max(0, Math.min(1, 1 - (now - source.fadeStart) / (settings.fadeMinutes * 60)));
    if (opacity === 0) expired++;
    if (opacity > 0 || history) visible.push({...source, opacity: opacity || .12});
  }
  return {points: visible.slice(0, settings.maxDots), expired, omitted: Math.max(0, visible.length - settings.maxDots), unlocated};
}

// Loaded events bundled per source IP, newest source first; each group keeps its events newest first.
// Peak, mean and median of an events/minute timeline of [time, value] pairs. A trailing
// partial bucket is skipped: one event in a few seconds would read as a false peak.
export function rateSummary(timeline) {
  let rows = timeline.map(([at, value]) => [Number(at), Number(value)]).filter(([, value]) => Number.isFinite(value));
  if (rows.length > 2 && rows.at(-1)[0] - rows.at(-2)[0] < rows[1][0] - rows[0][0]) rows = rows.slice(0, -1);
  if (!rows.length) return null;
  const values = rows.map(([, value]) => value).sort((a, b) => a - b), middle = values.length >> 1;
  const peak = rows.reduce((best, row) => row[1] > best[1] ? row : best);
  return {peak: peak[1], peakAt: peak[0], mean: values.reduce((a, b) => a + b, 0) / values.length,
          median: values.length % 2 ? values[middle] : (values[middle - 1] + values[middle]) / 2};
}

export function groupBySource(events) {
  const groups = new Map();
  for (const item of events) {
    const key = item.ip || "";
    let group = groups.get(key);
    if (!group) groups.set(key, group = {ip: key, events: [], types: {}, severities: {}});
    group.events.push(item);
    group.types[item.type] = (group.types[item.type] || 0) + 1;
    const severity = severityOf(item);
    group.severities[severity] = (group.severities[severity] || 0) + 1;
  }
  return [...groups.values()].map(group => {
    group.events.sort((a, b) => b.timestamp - a.timestamp);
    return {...group, latest: group.events[0], first: group.events.at(-1), count: group.events.length};
  }).sort((a, b) => b.latest.timestamp - a.latest.timestamp);
}

// The sources the map leaves out and why. Silent when it draws everything it has.
export function notDrawn({faded = 0, farSide = 0, unlocated = 0, omitted = 0}) {
  const parts = [[faded, "faded"], [farSide, "on far side"], [unlocated, "unlocated"], [omitted, "over the dot limit"]]
    .filter(([count]) => count > 0).map(([count, label]) => `${count} ${label}`);
  return parts.length ? `Sources not drawn: ${parts.join(" · ")}` : "";
}

export const TYPE_ORDER = Object.keys(TYPES);
export const SEVERITY_ORDER = SEVERITIES.map(([level]) => level).reverse();

// Splits a turn among counted keys in a fixed order, clockwise from the top. Each key gets one
// contiguous part, so like colors are always joined and a key never moves as counts change.
// Every present key keeps at least `minimum` of the turn so a single odd event stays visible.
export function slices(counts, order, minimum = .1) {
  const present = order.filter(key => counts[key] > 0);
  const total = present.reduce((sum, key) => sum + counts[key], 0);
  const floor = Math.min(minimum, 1 / present.length);
  let start = 0;
  return present.map((key, index) => {
    const end = index === present.length - 1 ? 1 : start + floor + (1 - floor * present.length) * counts[key] / total;
    const part = {key, count: counts[key], start, end};
    start = end;
    return part;
  });
}

const turnPoint = turn => {
  const angle = 2 * Math.PI * turn - Math.PI / 2;
  return `${Number(Math.cos(angle).toFixed(4))} ${Number(Math.sin(angle).toFixed(4))}`;
};

// Unit-radius SVG path for a part: a pie sector, or with `ring` an open arc for stroking.
export function slicePath({start, end}, ring = false) {
  if (end - start >= 1) return `M0 -1A1 1 0 1 1 0 1A1 1 0 1 1 0 -1${ring ? "" : "Z"}`;
  const arc = `A1 1 0 ${end - start > .5 ? 1 : 0} 1 ${turnPoint(end)}`;
  return ring ? `M${turnPoint(start)}${arc}` : `M0 0L${turnPoint(start)}${arc}Z`;
}

export function countryFlag(code) {
  if (typeof code !== "string" || !/^[A-Z]{2}$/.test(code) || ["ZZ", "XX"].includes(code)) return "";
  return [...code].map(letter => String.fromCodePoint(0x1f1e6 + letter.charCodeAt(0) - 65)).join("");
}

// Subdivisions with a flag of their own, shown instead of the country's. Texas has no emoji outside
// WhatsApp, so the page shows a drawing in the browser's emoji style (attacks/build_flags.py);
// England, Scotland and Wales are standard emoji tag sequences.
export const REGIONS = {"US-TX": "Texas", "GB-ENG": "England", "GB-SCT": "Scotland", "GB-WLS": "Wales"};
const DRAWN = {"US-TX": "/flag-us-tx"};

// The drawing for a region in an emoji style ("apple" or "noto"), or "".
export function regionFlagImage(region, style) {
  return DRAWN[region] && ["apple", "noto"].includes(style) ? `${DRAWN[region]}-${style}.svg` : "";
}

export function regionOf(item) {
  if (typeof item.region === "string" && /^[A-Z]{2}-[A-Z0-9]{1,3}$/.test(item.region)) return item.region;
  // Events from before regions were stored name a US state only in their location.
  const state = item.countryCode === "US" && /, ([A-Z]{2}), United States$/.exec(item.location || "");
  return state ? `US-${state[1]}` : "";
}

// A black flag, the ISO 3166-2 code in tag letters, then a cancel tag.
export function regionFlag(region) {
  if (!["GB-ENG", "GB-SCT", "GB-WLS"].includes(region)) return "";
  const tags = [...region.replace("-", "").toLowerCase()].map(letter => String.fromCodePoint(0xe0000 + letter.charCodeAt(0)));
  return `\u{1f3f4}${tags.join("")}\u{e007f}`;
}

export function mergeEvents(current, incoming, limit = 1000) {
  const all = new Map(current.map(item => [item.id, item]));
  for (const item of incoming) if (TYPES[item.type]) all.set(item.id, item);
  return [...all.values()].sort((a, b) => BigInt(a.cursor) > BigInt(b.cursor) ? -1 : BigInt(a.cursor) < BigInt(b.cursor) ? 1 : a.id.localeCompare(b.id)).slice(0, limit);
}

// Splits a fetched page into events not loaded yet and loaded ones that came back different. Polls overlap
// recent history, so most of a page is usually events already on screen that need no redraw.
export function diffEvents(current, incoming) {
  const known = new Map(current.map(item => [item.id, item]));
  const added = [], revised = [];
  for (const item of incoming) {
    if (!TYPES[item.type]) continue;
    const earlier = known.get(item.id);
    if (!earlier) added.push(item);
    else if (JSON.stringify(earlier) !== JSON.stringify(item)) revised.push(item);
  }
  return {added, revised};
}

export function equalEarth(longitude, latitude) {
  const radians = Math.PI / 180;
  const theta = Math.asin(Math.sqrt(3) / 2 * Math.sin(latitude * radians));
  // Equal Earth (Savric, Patterson & Jenny, 2018), spherical forward equations.
  const coefficients = [[1, 1.340264], [3, -.081106], [7, .000893], [9, .003796]];
  const vertical = coefficients.reduce((sum, [power, value]) => sum + value * theta ** power, 0);
  const derivative = coefficients.reduce((sum, [power, value]) => sum + power * value * theta ** (power - 1), 0);
  return [2 * longitude * radians * Math.cos(theta) / (Math.sqrt(3) * derivative), vertical];
}

const EQUAL_EARTH_EXTENT = [equalEarth(180, 0)[0], equalEarth(0, 90)[1]];

// Web Mercator: the poles are infinitely far away, so latitudes clamp at ±85.05° and the default
// frame shows 56° S to 80° N. Antarctica and the far Arctic sit outside it until panned to.
const mercatorY = latitude => Math.log(Math.tan(Math.PI / 4 + Math.max(-85.0511, Math.min(85.0511, latitude)) * Math.PI / 360));
const MERCATOR_FRAME = [mercatorY(-56), mercatorY(80)];

export function project(longitude, latitude, width, height, projection = "equal-earth") {
  if (projection === "rectangular") {
    const scale = Math.min(width / 380, height / 190);
    return [width / 2 + longitude * scale, height / 2 - latitude * scale];
  }
  if (projection === "mercator") {
    const [south, north] = MERCATOR_FRAME;
    const scale = Math.min(width / (2 * Math.PI * 1.04), height / ((north - south) * 1.04));
    return [width / 2 + longitude * Math.PI / 180 * scale, height / 2 - (mercatorY(latitude) - (north + south) / 2) * scale];
  }
  const [x, y] = equalEarth(longitude, latitude);
  const scale = Math.min(width / (EQUAL_EARTH_EXTENT[0] * 2.12), height / (EQUAL_EARTH_EXTENT[1] * 2.12));
  return [width / 2 + x * scale, height / 2 - y * scale];
}

export function located(event) {
  return Number.isFinite(event.latitude) && Number.isFinite(event.longitude)
    && Math.abs(event.latitude) <= 90 && Math.abs(event.longitude) <= 180;
}

export function duration(seconds) {
  if (!Number.isFinite(seconds)) return "—";
  if (seconds >= 86400) return `${(seconds / 86400).toFixed(1)} d`;
  if (seconds >= 3600) return `${(seconds / 3600).toFixed(1)} h`;
  if (seconds >= 60) return `${Math.round(seconds / 60)} min`;
  return `${Math.round(seconds)} s`;
}

// A telemetry sample older than this is no longer trusted to say who is still connected.
const TRAP_STALE_MS = 90000;

// `seconds` is every open session's full age; `window` only counts time inside the selected window,
// where sessions opened before its start are already capped and stop growing.
export function liveTrapping(sample, elapsedMs) {
  if (!sample?.available || !Number.isFinite(sample.seconds) || !Number.isFinite(sample.connections)
    || elapsedMs > TRAP_STALE_MS) return null;
  const elapsed = Math.max(0, elapsedMs / 1000);
  const window = Number.isFinite(sample.windowSeconds)
    ? sample.windowSeconds + (sample.windowConnections ?? sample.connections) * elapsed : null;
  return {connections: sample.connections, seconds: sample.seconds + sample.connections * elapsed, window};
}

// Trapped time reads finer than the dashboard totals: a client held for 4 min 12 s was not held for "4 min".
export function trapDuration(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return "—";
  if (seconds > 0 && seconds < .05) return "<0.1 s";
  if (seconds < 10) return `${Math.round(seconds * 10) / 10} s`;
  const total = Math.round(seconds), days = Math.floor(total / 86400), hours = Math.floor(total % 86400 / 3600);
  const minutes = Math.floor(total % 3600 / 60), rest = total % 60;
  const parts = days ? [[days, "d"], [hours, "h"]] : hours ? [[hours, "h"], [minutes, "min"]]
    : minutes ? [[minutes, "min"], [rest, "s"]] : [[rest, "s"]];
  return parts.filter(([value]) => value).map(([value, unit]) => `${value} ${unit}`).join(" ");
}

const sessionIndexes = new WeakMap();

// Endlessh events grouped by connection (source address and port), oldest first.
function sessionIndex(events) {
  let index = sessionIndexes.get(events);
  if (!index) {
    index = new Map();
    for (const item of events) {
      if ((item.kind !== "endlessh_open" && item.kind !== "endlessh_close") || !Number.isFinite(item.sourcePort)) continue;
      const key = `${item.ip}|${item.sourcePort}`;
      if (!index.has(key)) index.set(key, []);
      index.get(key).push(item);
    }
    for (const sessions of index.values()) sessions.sort((a, b) => a.timestamp - b.timestamp || a.observedAt - b.observedAt);
    sessionIndexes.set(events, index);
  }
  return index;
}

// A source port can be reused, so a connection's end is the next event for its address and port, never just any.
function laterEvent(item, events) {
  if (!Number.isFinite(item.sourcePort)) return undefined;
  return sessionIndex(events).get(`${item.ip}|${item.sourcePort}`)?.find(other => other.id !== item.id
    && (other.timestamp > item.timestamp || (other.timestamp === item.timestamp && other.observedAt > item.observedAt)));
}

// How long Endlessh held this connection: null for anything else, "ended" with the final time, "active" while
// the client is still connected (ticking from `since`), or "unknown" when nothing says how it ended.
// `sample` is the latest stats `trapping` object and `elapsedMs` how long ago it arrived.
export function trapTime(item, events, sample, elapsedMs) {
  if (item.kind === "endlessh_close") return Number.isFinite(item.duration) ? {state: "ended", seconds: item.duration} : null;
  if (item.kind !== "endlessh_open") return null;
  const next = laterEvent(item, events);
  if (next?.kind === "endlessh_close" && Number.isFinite(next.duration)) return {state: "ended", seconds: next.duration};
  const unknown = {state: "unknown"};
  // A later event for the same connection means this open's own close was never logged. The collector does not
  // track our own connections, so it cannot say whether those are still open.
  if (next || item.origin === "own" || !liveTrapping(sample, elapsedMs) || !Number.isFinite(sample.asOf)) return unknown;
  const listed = sample.active?.find(row => row.ip === item.ip && row.sourcePort === item.sourcePort
    && Math.abs(row.since - item.timestamp) < .001);
  // The published list only covers what the collector had seen by `through`; a newer open has had no chance to close yet.
  const since = listed ? listed.since : item.observedAt > sample.through ? item.timestamp : null;
  return since === null ? unknown : {state: "active", seconds: trapSince(sample, elapsedMs, since), since};
}

// Seconds a connection has been held, counted on the collector's clock so a device with the wrong time still reads right.
export function trapSince(sample, elapsedMs, since) {
  return Math.max(0, sample.asOf + elapsedMs / 1000 - since);
}

export function ago(timestamp, now = Date.now() / 1000) {
  if (!Number.isFinite(timestamp)) return "";
  // Clock skew can put an event slightly in the future.
  const seconds = Math.max(0, Math.floor(now - timestamp));
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return `${Math.floor(seconds / 86400)}d ago`;
}

// The flash is a short celebration of "just detected"; only genuinely fresh events earn it.
export const FLASH = {seconds: 6, maxConcurrent: 12, liveWindow: 60, loadWindow: 30};

// Follow mode moves to fresh arrivals, then holds still so they can be read. Arrivals during the hold
// are batched into the next move, so busy periods move about once per hold instead of on every event.
export const FOLLOW = {holdMs: 4000, staleMs: 15000, zoom: 3, spread: .5, inner: .7, limbDegrees: 60, statusMs: 5000};

export function isFresh(item, window, now = Date.now() / 1000) {
  return Number.isFinite(item.observedAt) && now - item.observedAt < window;
}

const DEMO_PLACES = [[-74, 40.7, "New York, United States", "US"], [13.4, 52.5, "Berlin, Germany", "DE"],
  [103.8, 1.3, "Singapore", "SG"], [-46.6, -23.6, "São Paulo, Brazil", "BR"],
  [139.7, 35.7, "Tokyo, Japan", "JP"], [2.4, 48.9, "Paris, France", "FR"],
  [151.2, -33.9, "Sydney, Australia", "AU"], [77.2, 28.6, "New Delhi, India", "IN"],
  [3.4, 6.5, "Lagos, Nigeria", "NG"], [31.2, 30, "Cairo, Egypt", "EG"], [36.8, -1.3, "Nairobi, Kenya", "KE"],
  [28, -26.2, "Johannesburg, South Africa", "ZA"], [37.6, 55.8, "Moscow, Russia", "RU"], [55.3, 25.2, "Dubai, United Arab Emirates", "AE"],
  [127, 37.6, "Seoul, South Korea", "KR"], [106.8, -6.2, "Jakarta, Indonesia", "ID"], [-99.1, 19.4, "Mexico City, Mexico", "MX"],
  [-79.4, 43.7, "Toronto, Canada", "CA"], [-74.1, 4.7, "Bogotá, Colombia", "CO"], [-70.7, -33.4, "Santiago, Chile", "CL"],
  [21, 52.2, "Warsaw, Poland", "PL"], [29, 41, "Istanbul, Türkiye", "TR"], [116.4, 39.9, "Beijing, China", "CN"],
  [-0.1, 51.5, "London, United Kingdom", "GB"], [-118.2, 34.1, "Los Angeles, United States", "US"], [-77.5, 39, "Ashburn, United States", "US"],
  [4.9, 52.4, "Amsterdam, Netherlands", "NL"], [72.9, 19.1, "Mumbai, India", "IN"], [121, 14.6, "Manila, Philippines", "PH"],
  [30.5, 50.4, "Kyiv, Ukraine", "UA"], [-21.9, 64.1, "Reykjavik, Iceland", "IS"], [-149.9, 61.2, "Anchorage, United States", "US"],
  [-97.7, 30.3, "Austin, TX, United States", "US"], [-3.2, 55.95, "Edinburgh, United Kingdom", "GB", "GB-SCT"]];
const DEMO_PROVIDERS = ["AWS", "Azure", "Google Cloud", "Oracle Cloud", "Vercel", "Hetzner", "Cloudflare", "Example ISP"];
// A game-port status check, hidden unless status pollers are shown.
const DEMO_POLLER = 14;
// The demo's eight source slots; a slot's variants can switch to a related type (see demoEvent).
const DEMO_TYPES = ["endlessh", "ssh", "authelia", "web", "minecraft", "plex", "hytale", "git"];
const DEMO_KINDS = ["endlessh_open", "ssh_probe", "auth_failure", "http_probe", "service_connection", "service_connection", "service_connection", "service_connection"];
// Weighted like real traffic: most scanners hit Endlessh or the web.
const DEMO_MIX = [0, 0, 0, 0, 3, 3, 3, 1, 1, 2, 4, 5, 6, 7];

// Titles and outcomes for the kinds that demoEvent varies by variant.
const DEMO_TITLES = {
  plex_client: ["Plex client request", "observed"], plex_probe: ["Unauthenticated Plex request", "suspected"],
  plex_reachability: ["Probable Plex remote-access check", "observed"], plex_public: ["Public Plex endpoint request", "observed"],
  hytale_rejected: ["Hytale identity token rejected", "failure"], ssh_failure: ["SSH authentication failed", "failure"],
  ssh_disconnect: ["SSH disconnected before login", "incomplete"], ssh_probe: ["Targeted real SSH port", "unclassified"],
  port_scan: ["Port scan", "suspected"], game_ping: ["Server-list ping", "observed"], game_join: ["Game join attempt", "observed"],
  http_recon: ["Web reconnaissance", "suspected"], http_probe: ["Suspicious web request", "suspected"],
};
// Web and Minecraft demo variants: what each looked like and which technique it showed.
const DEMO_WEB = [
  {path: "/.env", technique: "secrets", signature: "secrets-env", signatureLabel: "Environment file (.env)"},
  {path: "/vendor/phpunit/phpunit/src/Util/PHP/eval-stdin.php", method: "POST", technique: "exploit", signature: "phpunit",
    signatureLabel: "PHPUnit eval-stdin.php remote code execution", cves: "CVE-2017-9841", kev: true,
    cveInfo: {"CVE-2017-9841": {platform: "PHPUnit", product: "PHPUnit", published: "2017-06-27"}}},
  {path: "/login/hostinfo.cgi", technique: "exploit", signature: "cve:CVE-2024-54763", signatureLabel: "ipTIME A2004 - Unauthorized Access",
    cves: "CVE-2024-54763", cveInfo: {"CVE-2024-54763": {platform: "ipTIME", product: "A2004", published: "2025-01-06"}},
    service: "NPM default site", host: undefined, port: undefined},
  {path: "/wp-content/plugins/hunk-companion/import/app/app.php", technique: "exploit", signature: "cve:CVE-2024-11972",
    signatureLabel: "Hunk Companion < 1.9.0 - Unauthenticated Plugin Installation", cves: "CVE-2024-11972",
    cveInfo: {"CVE-2024-11972": {platform: "WordPress", product: "Hunk Companion", published: "2024-12-31"}}},
  {path: "/geonetwork/srv/api/records", technique: "exploit", signature: "cve:CVE-2026-57582", signatureLabel: "GeoNetwork - Unauthenticated Access",
    cves: "CVE-2026-57582", cveInfo: {"CVE-2026-57582": {platform: "GeoNetwork", product: "Core Geonetwork", published: ""}}},
  {path: "/wp-content/plugins/hippoo/readme.txt", kind: "http_recon", technique: "fingerprint", signature: "fingerprint-wp-plugin",
    signatureLabel: "WordPress plugin or theme version check"},
];
const DEMO_MINECRAFT = [
  {kind: "game_ping", technique: "server-ping", handshake: "data", syn: "os", payload: "minecraft-status", gameVersion: 767, gameAddress: "name"},
  {kind: "port_scan", technique: "syn-scan", handshake: "reset", syn: "raw", scanner: "ZMap"},
  {kind: "port_scan", technique: "wrong-protocol", handshake: "data", syn: "os", payload: "http"},
  {kind: "game_join", technique: "join", handshake: "data", syn: "os", payload: "minecraft-login", gameVersion: 773, gameAddress: "name"},
];
// Demo events that repeat an earlier event's source (same IP, place and network), so mixed dots show on load.
const DEMO_SHARED = {10: 0, 31: 0, 11: 3, 19: 3, 21: 3};
// Sources placed in Texas and Scotland so the preview shows their own flags.
const DEMO_REGIONAL = {6: 32, 7: 33};
// Endlessh connections that already ended (index into the events below, seconds held). The newest one, 0, is still open.
const DEMO_TRAPPED = [[24, 312.6], [16, 41.2], [8, 2.4]];
export function demoEvents(now = Date.now()) {
  const events = Array.from({length: 32}, (_, i) => {
    const host = DEMO_SHARED[i] ?? i;
    const item = demoEvent(i, (now - i * 17000) / 1000, `demo-${i}`, `192.0.2.${host + 1}`,
      DEMO_PLACES[DEMO_REGIONAL[host] ?? (host * 3) % 8], host);
    if (item.kind === "endlessh_open") item.sourcePort = 40000 + (i * 7919) % 10000;
    return item;
  });
  return mergeEvents([], [...events, ...DEMO_TRAPPED.map(([i, seconds]) => demoCloseEvent(events[i], seconds))]);
}

// The "Left Endlessh" event that ends a demo connection `seconds` after it opened.
export function demoCloseEvent(open, seconds) {
  const timestamp = open.timestamp + seconds;
  return {...open, id: open.id.replace("demo-", "demo-close-"), cursor: String(BigInt(Math.floor(timestamp * 1000)) * 1000000n + 999999n),
    timestamp, observedAt: timestamp, kind: "endlessh_close", title: "Left Endlessh", duration: seconds};
}

// The stats `trapping` sample a collector would publish for demo events: an external open without a close is still connected.
export function demoTrapping(events, now) {
  const active = events.filter(item => item.kind === "endlessh_open" && hostile(item) && !laterEvent(item, events))
    .map(item => ({ip: item.ip, sourcePort: item.sourcePort, since: item.timestamp}));
  return {available: true, connections: active.length, seconds: active.reduce((total, row) => total + Math.max(0, now - row.since), 0),
    active, activeTruncated: false, asOf: now, through: now, since: now - 3600};
}

// One synthetic arrival for the simulated live stream. Addresses stay inside the RFC 5737 documentation ranges.
export function demoLiveEvent(sequence, now = Date.now(), random = Math.random) {
  const type = DEMO_MIX[Math.floor(random() * DEMO_MIX.length)];
  const variants = {1: [0, 0, 0, 0, 1, 2, 3], 3: [0, 0, 0, 1, 2, 3], 4: [0, 0, 1, 2, 3], 5: [0, 1, 1, 2, 3, 4], 6: [0, 0, 1, 1], 7: [0, 1, 1, 2, 3]}[type];
  const variant = variants ? variants[Math.floor(random() * variants.length)] : 0;
  const place = DEMO_PLACES[Math.floor(random() * DEMO_PLACES.length)];
  const prefix = ["192.0.2", "198.51.100", "203.0.113"][Math.floor(random() * 3)];
  const item = demoEvent(type + 8 * variant, now / 1000, `demo-live-${sequence}`, `${prefix}.${1 + Math.floor(random() * 254)}`, place);
  item.cursor = String(BigInt(Math.floor(now)) * 1000000n + BigInt(sequence % 1000000));
  if (item.kind === "endlessh_open") item.sourcePort = 50000 + (sequence * 7919) % 10000;
  return item;
}

function demoEvent(i, timestamp, id, ip, place, network = i) {
  const type = DEMO_TYPES[i % 8], n = network % 8;
  const item = {id, cursor: String(BigInt(Math.floor(timestamp * 1000)) * 1000000n),
    timestamp, observedAt: timestamp, origin: i === 9 ? "own" : i === DEMO_POLLER ? "poller" : "external", type, kind: DEMO_KINDS[i % 8],
    title: ["Stuck in Endlessh", "Targeted real SSH port", "Authelia sign-in failed", "Suspicious web request", "Service connection"][Math.min(i % 8, 4)],
    verdict: type === "authelia" ? "failure" : type === "web" ? "suspected" : type === "endlessh" ? "observed" : "unclassified",
    ip, port: [22, 28, 443, 443, 36676, 32400, 5205, 2222][i % 8],
    service: TYPES[type].label, source: "synthetic", user: type === "authelia" ? "example-user" : undefined,
    path: type === "web" ? "/.env" : undefined,
    longitude: place[0], latitude: place[1], location: place[2], countryCode: place[3], ...(place[4] ? {region: place[4]} : {}),
    networkLookup: "ready", networkProvider: DEMO_PROVIDERS[n], asn: 64512 + n,
    networkOrganization: "Synthetic example network (private-use ASN)", networkEvidence: "Synthetic preview association, not a real IP lookup",
    reputation: i === 9 || i === DEMO_POLLER ? undefined : {score: [100, 0, 37, 88, 0, 12, 100, 64][n], reports: [412, 0, 6, 91, 0, 2, 1503, 30][n],
      users: [180, 0, 4, 52, 0, 1, 611, 19][n], usage: "Synthetic preview", lastReportedAt: n % 4 === 1 ? null : new Date((timestamp - 3600) * 1000).toISOString(),
      tor: n === 3, whitelisted: false, checkedAt: timestamp, ...(n === 6 ? {reportedAt: timestamp} : {})},
    privacyServices: n > 0 && n < 4 ? [{
      name: ["", "Mullvad", "NordVPN", "Tor"][n], kind: n === 3 ? "tor_exit" : "vpn_server",
      evidence: "Synthetic association for preview only; not a real VPN or Tor lookup", updatedAt: timestamp,
    }] : []};
  if (type === "ssh") {
    const variant = Math.floor(i / 8);
    item.user = variant === 0 ? "root123" : "example-user";
    if (variant === 0) Object.assign(item, {kind: "ssh_failure", title: "SSH authentication failed", verdict: "failure", authMethod: "unknown", rejectionReason: "Username does not exist"});
    else if (variant < 3) Object.assign(item, {kind: variant === 1 ? "ssh_accepted" : "ssh_accepted_unknown",
      title: variant === 1 ? "SSH login accepted" : "SSH accepted: unregistered credential", verdict: "accepted",
      authMethod: "publickey", keyStatus: variant === 1 ? "recognized" : "unregistered",
      keyLabel: variant === 1 ? "Example desktop (synthetic)" : undefined, keyFingerprint: "SHA256:synthetic-demo-fingerprint"});
    else Object.assign(item, {kind: "ssh_disconnect", title: "SSH disconnected before login", verdict: "incomplete", authMethod: "unknown"});
  }
  const variant = Math.floor(i / 8);
  const set = (kind, extra = {}) => Object.assign(item, {kind, title: DEMO_TITLES[kind][0], verdict: DEMO_TITLES[kind][1], ...extra});
  if (type === "plex" && variant > 0) {
    const kind = ["plex_client", "plex_probe", "plex_reachability", "plex_public"][(variant - 1) % 4];
    set(kind, {method: "GET", status: kind === "plex_probe" ? 403 : 200, path: {plex_client: undefined, plex_probe: "/robots.txt", plex_reachability: "/identity", plex_public: "/web/index.html"}[kind]});
  } else if (type === "hytale" && variant === 0) {
    set("game_ping", {service: "Hytale", protocol: "udp", port: 5205, technique: "server-ping", payload: "hyquery"});
  } else if (type === "hytale" && variant === 1) {
    set("hytale_rejected", {service: "Hytale", protocol: "udp", port: 5205});
  } else if (type === "hytale" && variant === 2) {
    set("port_scan", {type: "satisfactory", service: "Satisfactory messaging", protocol: "tcp", port: 29778});
  } else if (type === "hytale") {
    set("port_scan", {type: "calls", service: "Coturn relay", protocol: "udp", port: 49160, technique: "wrong-protocol", payload: "dns"});
  } else if (type === "git" && variant > 0) {
    const kind = ["ssh_failure", "ssh_disconnect", "ssh_probe"][(variant - 1) % 3];
    set(kind, {service: "Forgejo SSH", port: 2222, user: kind === "ssh_failure" ? "root" : undefined, protocol: "tcp"});
  } else if (type === "web") {
    const {kind = "http_probe", ...fields} = DEMO_WEB[variant % DEMO_WEB.length];
    set(kind, {method: "GET", status: 404, userAgent: "Mozilla/5.0 (synthetic preview)", ...fields});
  } else if (type === "minecraft") {
    const {kind, ...fields} = DEMO_MINECRAFT[variant % DEMO_MINECRAFT.length];
    set(kind, {service: "Minecraft Cities", protocol: "tcp", ...fields});
  }
  return item;
}
