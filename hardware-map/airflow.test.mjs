import test from "node:test";
import assert from "node:assert/strict";
import { acrossFace, driveFace, flowField, heatGrid, plumeWeights, samplePath, trailRate } from "./airflow.mjs";
import { nvmeFace, thermalField, thermalRange } from "./thermal.mjs";
import { LiveData } from "./live-data.mjs";

test("the drive face follows confirmed slots, leaving unlocated and unread bays blank", () => {
  const data = new LiveData({ enabled: true, clock: () => 1000 });
  data.snapshot = { capturedAt: new Date(1000).toISOString(), intervalSeconds: 5,
    metrics: { "temp-sdz": 37, "temp-sda": 31, "temp-sdb": 55, "temp-nvme0": 70, "temp-cpu": 80 } };
  const disks = [
    { id: "sda", slot: "cage-3-bay-4", kind: "hdd", mapping: "confirmed" },
    { id: "sdb", slot: "cage-1-bay-1", kind: "hdd", mapping: "provisional" },
    { id: "sdz", slot: "cage-3-bay-2", kind: "hdd", mapping: "confirmed" },
    { id: "sdy", slot: "cage-2-bay-3", kind: "hdd", mapping: "confirmed" },
    { id: "nvme0", slot: "cage-2-bay-1", kind: "nvme", mapping: "confirmed" },
  ];
  const face = () => driveFace(id => data.value(id), disks, false);
  assert.deepEqual(face().map(c => c.bays), [[null, null, null, null], [null, null, null, null], [null, 37, null, 31]]);
  assert.deepEqual(face().map(c => [c.count, c.value]), [[0, null], [0, null], [2, 34]]);
  data.clock = () => 30000;
  assert.ok(face().every(c => c.count === 0 && c.value === null));
});

test("synthetic placements are opt-in even when live inventory is entirely missing", () => {
  assert.ok(driveFace(() => 32, [], false).every(c => c.count === 0));
  assert.ok(driveFace(() => 32, [], true).every(c => c.count === 4 && c.value === 32));
});

test("the cross-face difference compares only matched heights, not two partial cage means", () => {
  const delta = (first, last) => acrossFace([{ bays: first }, {}, { bays: last }]);
  assert.deepEqual(delta([30, 32, null, 50], [35, 29, 28, null]), { value: 1, count: 2, total: 4 });
  assert.deepEqual(delta([30, null], [null, 35]), { value: null, count: 0, total: 2 });
});

test("paths resample to equal arc-length steps that end exactly on the path end", () => {
  const points = samplePath("M0 0 C10 0 90 0 110 0", 20);
  assert.deepEqual(points[0], { x: 0, y: 0 });
  assert.deepEqual(points.at(-1), { x: 110, y: 0 });
  const gaps = points.slice(1).map((p, i) => Math.hypot(p.x - points[i].x, p.y - points[i].y));
  assert.equal(gaps.length, 6);
  gaps.slice(0, -1).forEach(gap => assert.ok(Math.abs(gap - 20) < .01));
  assert.ok(Math.abs(gaps.at(-1) - 10) < .01);
  assert.deepEqual(samplePath("M0 0 Q50 0 100 0 S150 0 200 0", 50).map(p => Math.round(p.x)), [0, 50, 100, 150, 200]);
  assert.throws(() => samplePath("M0 0 L100 0"), /Unsupported path command L/);
});

const bounds = { x: 0, y: 0, width: 400, height: 200 };
const field = flowField([samplePath("M0 100 C100 100 300 100 400 100")], bounds, 10);

test("the flow field follows the drawn streams and its reach fades away from them", () => {
  const on = field.sample(200, 100), off = field.sample(200, 0);
  assert.ok(on.u > .99 && Math.abs(on.v) < .01);
  assert.ok(off.u > .99);
  assert.ok(on.reach > .99);
  assert.ok(off.reach > .45 && off.reach < .6);
});

test("a reading colours only the air downstream of its part", () => {
  const plume = plumeWeights(field, [{ x: 100, y: 90, width: 20, height: 20 }], { cell: 20, minimumX: 0 });
  const at = (x, y) => Math.floor((y - bounds.y) / plume.cell) * plume.columns + Math.floor((x - bounds.x) / plume.cell);
  assert.ok(plume.weights[0][at(310, 100)] > .3);
  assert.equal(plume.weights[0][at(50, 100)], 0);
  assert.ok(plume.weights[0][at(310, 10)] < .01);
  const heat = heatGrid(plume, [40]);
  assert.equal(heat.value[at(310, 100)], 40);
  assert.ok(Number.isNaN(heat.value[at(50, 100)]) && heat.strength[at(50, 100)] === 0);
  const unread = heatGrid(plume, [null]);
  assert.ok(unread.value.every(Number.isNaN) && unread.strength.every(s => s === 0));
});

test("a probe's weight scales its share, so a half-weight guess pulls the blend half as hard", () => {
  const spot = { x: 100, y: 90, width: 20, height: 20 };
  const plume = plumeWeights(field, [spot, { ...spot, weight: .5 }], { cell: 20, minimumX: 0 });
  const at = Math.floor((100 - bounds.y) / plume.cell) * plume.columns + Math.floor((310 - bounds.x) / plume.cell);
  assert.ok(Math.abs(plume.weights[1][at] - plume.weights[0][at] / 2) < 1e-6);
  assert.ok(Math.abs(heatGrid(plume, [30, 60]).value[at] - 40) < 1e-4);
});

test("trails stop at a reported 0 RPM and use the fixed speed only when the hub reading is unavailable", () => {
  assert.equal(trailRate(0), 0);
  for (const missing of [null, undefined, NaN, -1]) assert.equal(trailRate(missing), null);
  assert.equal(trailRate(1), .3);
  assert.equal(trailRate(850), .5);
  assert.equal(trailRate(5000), 1.6);
});

test("NVMe sockets read only from confirmed inventory, never by device order", () => {
  const read = id => ({ "temp-nvme0": 61, "temp-nvme9": 43 })[id] ?? null;
  const bindings = [
    { id: "nvme0n1", kind: "nvme", slot: "M2_1", mapping: "provisional" },
    { id: "nvme9n1", kind: "nvme", slot: "M2_2", mapping: "confirmed" },
  ];
  assert.deepEqual(nvmeFace(read, bindings), [
    { id: "drive-M2_1", device: null, value: null },
    { id: "drive-M2_2", device: "nvme9n1", value: 43 },
  ]);
  assert.ok(nvmeFace(read, []).every(item => item.value === null));
});

test("the thermal scale stretches to the readings in 5 °C steps with a 15 °C minimum span", () => {
  assert.equal(thermalRange([null, NaN]), null);
  assert.deepEqual(thermalRange([40, null, 71]), { low: 30, high: 75 });
  assert.deepEqual(thermalRange([40, 42]), { low: 30, high: 45 });
});

test("each part glows at its own reading and fades to the low end, never below it", () => {
  const range = { low: 30, high: 60 };
  const image = thermalField([{ x: 100, y: 80, width: 40, height: 40, value: 60 }, { x: 300, y: 80, width: 40, height: 40, value: null }], range, bounds, 10);
  const at = (x, y) => Math.floor(y / 10) * image.columns + Math.floor(x / 10);
  assert.ok(Math.abs(image.value[at(120, 100)] - 60) < 1e-4);
  assert.equal(image.value[at(320, 100)], 30);
  assert.equal(image.value[at(5, 5)], 30);
  assert.ok(image.value.every(t => t >= 30 && t <= 60));
});
