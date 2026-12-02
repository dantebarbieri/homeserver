import test from "node:test";
import assert from "node:assert/strict";
import { LiveData, historyValues } from "./live-data.mjs";

test("telemetry notices omit legacy context but preserve diagnostics, unknown messages and API failures", () => {
  const source = new LiveData({ enabled: true });
  assert.deepEqual(source.issues, []);
  const notes = [
    "Disk placement is provisional/serial-sorted, never physically confirmed.",
    "Cache occupancy is resident cached blocks, not filesystem fullness; a full cache can be normal.",
  ];
  source.snapshot = { issues: [...notes] };
  assert.deepEqual(source.issues, []);
  source.snapshot.issues.push("cache: kernel reports needs_check", "cpu-power: package energy source unavailable", "New source diagnostic");
  source.error = "ChasEx API returned HTTP 503";
  source.historyError = "120s: ChasEx API returned HTTP 502";
  assert.deepEqual(source.issues, ["cache: kernel reports needs_check", "cpu-power: package energy source unavailable",
    "New source diagnostic", source.error, source.historyError]);
  assert.deepEqual(source.snapshot.issues.slice(0, 2), notes);
});

test("the browser fetch implementation retains its required global receiver", async () => {
  const original = globalThis.fetch;
  globalThis.fetch = async function () {
    assert.equal(this, globalThis);
    return { ok: true, json: async () => ({ version: 1, mode: "live", capturedAt: new Date().toISOString(), intervalSeconds: 5, metrics: { cpu: 17 } }) };
  };
  try {
    const source = new LiveData({ enabled: true });
    await source.poll();
    assert.equal(source.error, "");
    assert.equal(source.value("cpu"), 17);
  } finally {
    globalThis.fetch = original;
  }
});

test("live zero remains valid while missing, failed and stale readings never become demo values", async () => {
  let now = 100000;
  let fail = false;
  const source = new LiveData({ enabled: true, clock: () => now, fetcher: async () => {
    if (fail) throw new Error("Offline");
    return { ok: true, json: async () => ({ version: 1, mode: "live", capturedAt: new Date(now).toISOString(), intervalSeconds: 5, metrics: { cpu: 0 } }) };
  } });
  await source.poll();
  assert.equal(source.value("cpu"), 0);
  assert.equal(source.value("gpu-3d"), null);
  now += 21000;
  assert.equal(source.value("cpu"), null);
  await source.poll();
  assert.equal(source.value("cpu"), 0);
  fail = true;
  await source.poll();
  assert.equal(source.value("cpu"), null);
  assert.equal(source.error, "Offline");
});

test("sparse real history preserves uncollected intervals instead of connecting or zero-filling them", () => {
  assert.deepEqual(historyValues([{ timestamp: 60, value: 0 }, { timestamp: 90, value: 42 }, { timestamp: 105, value: null }], 120, 60, 15), [0, null, 42, null, null]);
  assert.deepEqual(historyValues([], 120, 60, 15), [null, null, null, null, null]);
});

test("history requests include only server-advertised channels and failures clear old curves", async () => {
  let now = 100000, fail = false, requested;
  const source = new LiveData({ enabled: true, clock: () => now, fetcher: async url => {
    requested = url;
    return { ok: !fail, status: 502, json: async () => ({ capturedAt: new Date(now).toISOString(), seconds: 60, step: 15, series: { cpu: [{ timestamp: 100, value: 20 }] } }) };
  } });
  source.snapshot = { capturedAt: new Date(now).toISOString(), intervalSeconds: 5, channelKeys: { cpu: "cpu" } };
  await source.requestHistory([{ ids: ["cpu", "unsupported"], seconds: 60 }]);
  assert.ok(requested.includes("ids=cpu"));
  assert.ok(!requested.includes("unsupported"));
  assert.equal(source.series("cpu", 60).at(-1), 20);
  now += 16000;
  fail = true;
  await source.requestHistory([{ ids: ["cpu"], seconds: 60 }]);
  assert.deepEqual(source.series("cpu", 60), [null, null]);
  assert.match(source.historyError, /502/);
});

test("multiple history windows stay serialized even when subscribers request again during updates", async () => {
  let active = 0, maximum = 0, requests = 0;
  const now = 100000;
  const source = new LiveData({ enabled: true, clock: () => now, fetcher: async () => {
    active++;
    maximum = Math.max(maximum, active);
    requests++;
    await new Promise(resolve => setTimeout(resolve, 1));
    active--;
    return { ok: true, json: async () => ({ capturedAt: new Date(now).toISOString(), step: 15, series: {} }) };
  } });
  source.snapshot = { capturedAt: new Date(now).toISOString(), intervalSeconds: 5, channelKeys: { cpu: "cpu" } };
  const records = [60, 120, 300, 900, 7200].map(seconds => ({ ids: ["cpu"], seconds }));
  source.subscribe(() => { void source.requestHistory(records); });
  await source.requestHistory(records);
  assert.equal(requests, 5);
  assert.equal(maximum, 1);
});

test("a successful window does not hide another window's history failure", async () => {
  const now = 100000;
  const source = new LiveData({ enabled: true, clock: () => now, fetcher: async url => ({
    ok: !url.endsWith("seconds=60"), status: 502,
    json: async () => ({ capturedAt: new Date(now).toISOString(), step: 15, series: {} }),
  }) });
  source.snapshot = { capturedAt: new Date(now).toISOString(), intervalSeconds: 5, channelKeys: { cpu: "cpu" } };
  await source.requestHistory([60, 120].map(seconds => ({ ids: ["cpu"], seconds })));
  assert.match(source.historyError, /60s: .*502/);
});

test("device identity changes discard cached and in-flight histories for reused Linux aliases", async () => {
  let identity = "disk-old", finish;
  const now = 100000;
  const source = new LiveData({ enabled: true, clock: () => now, fetcher: async url => {
    if (url.includes("history")) return new Promise(resolve => { finish = resolve; });
    return { ok: true, json: async () => ({ version: 1, mode: "live", capturedAt: new Date(now).toISOString(), intervalSeconds: 5,
      metrics: { "disk-sda-read": 1 }, channelKeys: { "disk-sda-read": identity } }) };
  } });
  await source.poll();
  source.histories.set(60, { end: 100, step: 15, series: { "disk-sda-read": [{ timestamp: 100, value: 99 }] } });
  const pending = source.requestHistory([{ ids: ["disk-sda-read"], seconds: 60 }]);
  identity = "disk-new";
  await source.poll();
  finish({ ok: true, json: async () => ({ capturedAt: new Date(now).toISOString(), step: 15, series: { "disk-sda-read": [{ timestamp: 100, value: 99 }] } }) });
  await pending;
  assert.deepEqual(source.series("disk-sda-read", 60), [null, null]);
  assert.equal(source.historyError, "");
  assert.equal(source.requests.size, 0);
});

test("live inventory replaces provisional NVMe card bindings without depending on controller numbering", async () => {
  const { linuxSnapshot } = await import("./linux-snapshot.mjs");
  const { applyLiveSnapshot, metricCards, metricBadges, metrics, demoSensors } = await import("./metric-model.mjs?live-inventory-test");
  const snapshot = JSON.parse(JSON.stringify(linuxSnapshot).replaceAll("nvme0n1", "nvme9n1"));
  const data = {
    inventory: { snapshot, disks: [
      { id: "nvme9n1", kind: "nvme", role: "root", slot: "M2_2" },
      { id: "nvme1n1", kind: "nvme", role: "cache", slot: "M2_1" },
      { id: "sda", kind: "hdd", slot: "cage-1-bay-1" },
    ] },
    capacities: { "memory-used": 123.5 },
    metrics: { "temp-nvme9": 43, "temp-nvme9-secondary": null },
  };
  applyLiveSnapshot(data);
  const card = metricCards.find(item => item.id === "nvme-root");
  assert.equal(metricBadges.find(item => item.id === "temp-nvme-range").label, "NVMe group*");
  assert.equal(metricBadges.find(item => item.id === "temp-hdd-range").label, "HDD group*");
  assert.equal(card.anchor, "drive-M2_2");
  assert.equal(card.device, "nvme9n1");
  assert.match(card.label, /provisional/);
  assert.deepEqual(card.series, ["disk-nvme9n1-read", "disk-nvme9n1-write"]);
  assert.ok(metrics.has("disk-nvme9n1-read"));
  assert.ok(metrics.has("temp-nvme9"));
  assert.equal(metrics.get("memory-used").maximum, 123.5);
  assert.deepEqual(metricBadges.find(item => item.id === "temp-hdd-range").ids, ["temp-sda"]);
  assert.equal(metrics.get("temp-sda").label, "/dev/sda · cage-1-bay-1 · provisional");
  assert.equal(metrics.get("temp-sdb").label, "/dev/sdb · slot unavailable");
  assert.equal(metrics.get("temp-nvme9").label, "nvme9 · M2_2 · provisional · SMART composite");
  data.inventory.disks[0].mapping = "confirmed";
  data.inventory.disks[2].mapping = "confirmed";
  applyLiveSnapshot(data);
  assert.equal(metrics.get("temp-sda").label, "/dev/sda · cage-1-bay-1");
  assert.equal(demoSensors.find(item => item.id === "temp-sda").anchor, "drive-cage-1-bay-1");
  assert.doesNotMatch(demoSensors.find(item => item.id === "temp-sda").location, /PROVISIONAL|unknown/);
  assert.match(card.label, /M2_2/);
  assert.doesNotMatch(card.label, /provisional/);
  assert.equal(card.anchor, "drive-M2_2");
  applyLiveSnapshot({ inventory: { ...data.inventory, disks: [] } });
  assert.equal(card.device, undefined);
  assert.equal(card.anchor, "nvme-group");
  assert.match(card.label, /unavailable/);
});

test("live group badges drop the uncertainty marker only when every expected drive is confirmed", async () => {
  const { applyLiveSnapshot, metricBadges } = await import("./metric-model.mjs?confirmed-group-badges-test");
  const disks = [
    { id: "nvme0n1", kind: "nvme", role: "root", slot: "M2_2", mapping: "confirmed" },
    { id: "nvme1n1", kind: "nvme", role: "cache", slot: "M2_1", mapping: "confirmed" },
    ...Array.from({ length: 12 }, (_, index) => ({
      id: `sd${String.fromCharCode(97 + index)}`, kind: "hdd", slot: `cage-${Math.floor(index / 4) + 1}-bay-${index % 4 + 1}`, mapping: "confirmed",
    })),
  ];
  const data = { inventory: { disks } };
  applyLiveSnapshot(data);
  assert.equal(metricBadges.find(item => item.id === "temp-nvme-range").label, "NVMe group");
  assert.equal(metricBadges.find(item => item.id === "temp-hdd-range").label, "HDD group");

  disks[11].mapping = "provisional";
  applyLiveSnapshot(data);
  assert.equal(metricBadges.find(item => item.id === "temp-nvme-range").label, "NVMe group");
  assert.equal(metricBadges.find(item => item.id === "temp-hdd-range").label, "HDD group*");
});
