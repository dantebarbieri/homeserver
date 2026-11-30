import assert from "node:assert/strict";
import test from "node:test";
import { defaultState, holidaysFor, migrate } from "./engine/index.mjs";
import { writeHoliday } from "./calendar.mjs";

const today = "2026-11-30";
const days = (s,y) => holidaysFor(s,y).map(h => h.date).sort();
test("editing a generated holiday preserves intervening years, sibling estimates and edits on reload", () => {
  const state = defaultState(today), s = state.settings;
  const intervening = days(s,2029), original = days(s,2030);
  const from = original[0], to = "2030-01-03";
  writeHoliday(s,from,{date:to,name:"Rescheduled holiday"});
  writeHoliday(s,original[1],null);
  const restored = migrate(JSON.parse(JSON.stringify(state)),today).settings;
  assert.deepEqual(days(restored,2029),intervening);
  assert.deepEqual(days(restored,2030),[to,...original.slice(2)].sort());
  assert.equal(holidaysFor(restored,2031)[0].source,"estimate");
});
test("adding a new holiday to a later year keeps its other dates; an entirely empty calendar stays empty until edited", () => {
  const state = defaultState(today), s = state.settings;
  const same = days(s,2030), prior = days(s,2029);
  writeHoliday(s,null,{date:"2030-02-13",name:"Additional holiday"});
  assert.deepEqual(days(s,2030),[...same,"2030-02-13"].sort()); assert.deepEqual(days(s,2029),prior);
  s.holidays = [];
  assert.deepEqual(days(migrate(state,today).settings,2035),[]);
});
test("deleting the last holiday of a future year does not regenerate that year", () => {
  const state = defaultState(today), s = state.settings;
  for (const date of days(s,2029)) writeHoliday(s,date,null);
  assert.deepEqual(days(migrate(state,today).settings,2029),[]);
});
