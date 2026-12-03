import assert from "node:assert/strict";
import test from "node:test";
import { defaultState, migrate, validate } from "./engine/index.mjs";
import { dtoDefaultState, dtoMigrate, dtoValidate } from "./engine/dto.mjs";
import { linkHooks, partnerPlan, sharedChanged } from "./link.mjs";

const today = "2026-11-30";
const trip = (over = {}) => ({ id: "vacation-a", label: "Japan", start: "2026-12-14", end: "2026-12-18", status: "booked", kind: "travel",
  note: "Mine", hoursPerDay: 6, totalHours: null, dayHours: {}, linkId: "link-1", ...over });

// A plan API with the server's revision check. `conflicts` makes the next PUTs lose a race.
function server(state, { conflicts = 0, status = 200 } = {}) {
  const store = { revision: 1, state: structuredClone(state), puts: 0 };
  store.fetch = async (url, init = {}) => {
    if (status !== 200) return { ok: false, status, json: async () => ({}) };
    if (!init.method) return { ok: true, status: 200, json: async () => ({ revision: store.revision, state: structuredClone(store.state) }) };
    store.puts += 1;
    const body = JSON.parse(init.body);
    if (conflicts > 0) { conflicts -= 1; store.revision += 1; return { ok: false, status: 409 }; }
    if (body.baseRevision !== store.revision) return { ok: false, status: 409 };
    store.state = body.state; store.revision += 1;
    return { ok: true, status: 200 };
  };
  return store;
}
const microsoft = (store, extra = {}) => partnerPlan({ api: "/api/microsoft/state", migrate: dtoMigrate, validate: dtoValidate, today: () => today, fetch: store.fetch, ...extra });
const withTrips = (base, ...vacations) => ({ ...base, vacations });

test("add copies only the shared fields, then updates instead of duplicating", async () => {
  const store = server(dtoDefaultState(today));
  const plan = microsoft(store);
  assert.equal(await plan.add(trip()), "saved");
  const [copy] = store.state.vacations;
  assert.deepEqual({ ...copy, id: undefined }, { id: undefined, linkId: "link-1", label: "Japan", start: "2026-12-14", end: "2026-12-18",
    status: "booked", kind: "travel", note: "", hoursPerDay: null, totalHours: null, dayHours: {} });
  assert.equal(await plan.add(trip({ label: "Japan and Korea" })), "saved");
  assert.equal(store.state.vacations.length, 1);
  assert.equal(store.state.vacations[0].label, "Japan and Korea");
});

test("add joins an unlinked trip with the same dates", async () => {
  const mine = { ...trip(), id: "vacation-b", linkId: null, label: "Tokyo", hoursPerDay: 8 };
  const store = server(withTrips(dtoDefaultState(today), mine));
  assert.equal(await microsoft(store).add(trip()), "linked");
  assert.equal(store.state.vacations.length, 1);
  assert.deepEqual([store.state.vacations[0].linkId, store.state.vacations[0].label, store.state.vacations[0].hoursPerDay], ["link-1", "Tokyo", 8]);
});

test("update moves the partner trip, keeps its own hours and drops day overrides outside the new dates", async () => {
  const theirs = { ...trip(), id: "vacation-b", hoursPerDay: 4, note: "Theirs", dayHours: { "2026-12-14": 2, "2026-12-18": 3 } };
  const store = server(withTrips(dtoDefaultState(today), theirs));
  const plan = microsoft(store);
  assert.equal(await plan.update(trip({ start: "2026-12-15", end: "2026-12-19", status: "tentative" })), "saved");
  const [moved] = store.state.vacations;
  assert.deepEqual([moved.start, moved.end, moved.status, moved.hoursPerDay, moved.note, moved.dayHours],
    ["2026-12-15", "2026-12-19", "tentative", 4, "Theirs", { "2026-12-18": 3 }]);
  assert.equal(await plan.update(trip({ linkId: "link-gone" })), "missing");
  assert.equal(store.puts, 1);
});

test("remove and unlink touch only the linked trip", async () => {
  const other = { ...trip(), id: "vacation-c", linkId: null, start: "2027-01-04", end: "2027-01-05" };
  const store = server(withTrips(defaultState(today), { ...trip(), id: "vacation-b" }, other));
  const pwc = partnerPlan({ api: "/api/state", migrate, validate, today: () => today, fetch: store.fetch });
  assert.equal(await pwc.unlink("link-1"), "saved");
  assert.deepEqual(store.state.vacations.map(v => v.linkId), [null, null]);
  assert.equal(await pwc.remove("link-1"), "missing");
  store.state.vacations[0].linkId = "link-1";
  assert.equal(await pwc.remove("link-1"), "saved");
  assert.deepEqual(store.state.vacations.map(v => v.id), ["vacation-c"]);
});

test("a lost race retries on a fresh copy; repeated races and HTTP errors throw", async () => {
  const racing = server(dtoDefaultState(today), { conflicts: 2 });
  assert.equal(await microsoft(racing).add(trip()), "saved");
  assert.equal(racing.puts, 3);
  assert.equal(racing.state.vacations.length, 1);
  await assert.rejects(microsoft(server(dtoDefaultState(today), { conflicts: 3 })).add(trip()), /kept changing/);
  await assert.rejects(microsoft(server(dtoDefaultState(today), { status: 502 })).add(trip()), /HTTP 502/);
});

test("a change the partner plan rejects is never written", async () => {
  const store = server(dtoDefaultState(today));
  await assert.rejects(microsoft(store).add(trip({ start: "2026-12-20", end: "2026-12-14" })), /rejected/);
  assert.equal(store.puts, 0);
});

test("sharedChanged ignores per-person fields", () => {
  assert.equal(sharedChanged(trip(), trip({ hoursPerDay: 2, note: "x", dayHours: { "2026-12-14": 1 } })), false);
  assert.equal(sharedChanged(trip(), trip({ kind: "family" })), true);
});

function hooks(answers = []) {
  const calls = [], links = [], notes = [];
  const partner = Object.fromEntries(["add", "update", "remove", "unlink"].map(name => [name, async (arg) => {
    calls.push([name, typeof arg === "string" ? arg : arg.linkId]);
    return partner.outcomes?.[name] ?? "saved";
  }]));
  const asked = [];
  const ask = async (q) => { asked.push(q); return answers.shift() ?? q.actions[0][0]; };
  const link = linkHooks({ partner, owner: "Dante's Microsoft plan", setLinkId: (id, linkId) => links.push([id, linkId]),
    notify: (message, error = false) => notes.push([message, error]), ask });
  return { link, partner, calls, links, notes, asked };
}

test("checking the box adds the trip and stores the new link", async () => {
  const h = hooks();
  await h.link.closed(null, trip({ linkId: null }), true);
  assert.equal(h.calls[0][0], "add");
  assert.match(h.calls[0][1], /^link-/);
  assert.deepEqual(h.links, [["vacation-a", h.calls[0][1]]]);
  assert.deepEqual(h.notes, [["Added to Dante's Microsoft plan.", false]]);
  assert.equal(h.link.label, "Also on Dante's Microsoft plan");
});

test("unchecking asks whether to delete or keep the partner copy", async () => {
  const cancelled = hooks();
  await cancelled.link.closed(trip(), trip(), false);
  assert.deepEqual([cancelled.calls, cancelled.links], [[], []]);
  const keep = hooks(["unlink"]);
  await keep.link.closed(trip(), trip(), false);
  assert.deepEqual([keep.calls, keep.links], [[["unlink", "link-1"]], [["vacation-a", null]]]);
  const drop = hooks(["remove"]);
  await drop.link.closed(trip(), trip(), false);
  assert.deepEqual(drop.calls, [["remove", "link-1"]]);
});

test("shared edits ask before updating; per-person edits don't", async () => {
  const quiet = hooks();
  await quiet.link.closed(trip(), trip({ hoursPerDay: 4 }), true);
  assert.deepEqual([quiet.asked, quiet.calls], [[], []]);
  const declined = hooks();
  await declined.link.closed(trip(), trip({ end: "2026-12-19" }), true);
  assert.deepEqual([declined.asked.length, declined.calls], [1, []]);
  const yes = hooks(["update"]);
  await yes.link.closed(trip(), trip({ end: "2026-12-19" }), true);
  assert.deepEqual(yes.calls, [["update", "link-1"]]);
  assert.deepEqual(yes.notes, [["Updated on Dante's Microsoft plan too.", false]]);
});

test("a missing partner copy can be added back, or the link is dropped", async () => {
  const back = hooks(["update", "add"]);
  back.partner.outcomes = { update: "missing" };
  await back.link.closed(trip(), trip({ label: "Kyoto" }), true);
  assert.deepEqual([back.calls.map(c => c[0]), back.links], [["update", "add"], []]);
  const gone = hooks(["update", "skip"]);
  gone.partner.outcomes = { update: "missing" };
  await gone.link.closed(trip(), trip({ label: "Kyoto" }), true);
  assert.deepEqual(gone.links, [["vacation-a", null]]);
  const interrupted = hooks(["update", "superseded"]);
  interrupted.partner.outcomes = { update: "missing" };
  await interrupted.link.closed(trip(), trip({ label: "Kyoto" }), true);
  assert.deepEqual([interrupted.links, interrupted.notes], [[], []]);
});

test("the selected deletion scope removes or unlinks without another question; failures say what was kept", async () => {
  const plain = hooks();
  await plain.link.removed(trip({ linkId: null }));
  assert.deepEqual([plain.asked, plain.calls], [[], []]);
  const keep = hooks();
  await keep.link.removed(trip(), "local");
  assert.deepEqual([keep.asked, keep.calls], [[], [["unlink", "link-1"]]]);
  const drop = hooks();
  await drop.link.removed(trip(), "both");
  assert.deepEqual([drop.asked, drop.calls], [[], [["remove", "link-1"]]]);
  const broken = hooks();
  broken.partner.remove = async () => { throw new Error("Couldn't save the other plan (HTTP 502)."); };
  await broken.link.removed(trip(), "both");
  assert.deepEqual(broken.notes, [["Couldn't save the other plan (HTTP 502). Your plan is saved; the trip on Dante's Microsoft plan wasn't changed.", true]]);
});
