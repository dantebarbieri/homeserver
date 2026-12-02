import test from "node:test";
import assert from "node:assert/strict";
import { acrossFace, driveFace, proxyField } from "./airflow.mjs";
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

test("proxy influence blends locally and fades to direction-only outside reporting regions", () => {
  const a = { x: 0, y: 0, rx: 100, ry: 60, value: 30 }, b = { ...a, x: 100, value: 50 };
  assert.deepEqual(proxyField(0, 0, [a, b]), { value: 30, strength: 1 });
  assert.equal(proxyField(50, 0, [a, b]).value, 40);
  const edge = proxyField(80, 0, [a, { ...b, value: null }]);
  assert.ok(edge.strength > 0 && edge.strength < .2);
  assert.equal(edge.value, 30);
  assert.deepEqual(proxyField(50, 70, [a, b]), { value: null, strength: 0 });
});
