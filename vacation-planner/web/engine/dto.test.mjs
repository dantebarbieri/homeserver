import test from "node:test";
import assert from "node:assert/strict";
import { defaultState } from "./index.mjs";
import { vacationDays } from "./forecast.mjs";
import {
  DTO_SCHEMA_VERSION, completedYears, dtoDefaultState, dtoHolidayTemplate, dtoHolidaysFor, dtoMigrate, dtoSummary,
  dtoTripDays, dtoValidate, dtoYearSeries, legacyCredits,
} from "./dto.mjs";

const today = "2026-06-15";
const trip = (id, start, end, extra = {}) => ({
  id, label: id, start, end, status: "booked", kind: "vacation", hoursPerDay: null, totalHours: null, dayHours: {}, note: "", linkId: null, ...extra,
});
function plan(vacations = [], settings = {}) {
  const state = dtoDefaultState(today);
  Object.assign(state.settings, settings);
  state.vacations = vacations;
  return state;
}
const dates = (year) => dtoHolidayTemplate(year).map((h) => h.date);
const row = (summary, year) => summary.years.find((r) => r.year === year);

test("the 2026 template matches holidays.microsoft.com, with Christmas Eve and no Juneteenth", () => {
  assert.deepEqual(dates(2026), [
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-05-25", "2026-07-03", "2026-09-07",
    "2026-11-26", "2026-11-27", "2026-12-24", "2026-12-25",
  ]);
  assert.equal(dtoHolidayTemplate(2026).find((h) => h.date === "2026-12-24").name, "Christmas Eve");
});

test("weekend Christmas and New Year's follow Microsoft's 2022, 2023 and 2027 calendars", () => {
  assert.deepEqual(dates(2022).slice(-2), ["2022-12-23", "2022-12-26"]); // Christmas on Sunday
  assert.deepEqual(dtoHolidayTemplate(2028).slice(-2).map((h) => `${h.date} ${h.name}`),
    ["2028-12-25 Christmas Day", "2028-12-26 Day after Christmas"]); // Monday, as in 2023
  assert.deepEqual(dates(2027), [ // the official 2027 list: Saturday Christmas and New Year's
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-05-31", "2027-07-05", "2027-09-06",
    "2027-11-25", "2027-11-26", "2027-12-24", "2027-12-27", "2027-12-31",
  ]);
  assert.equal(dates(2028).length, 9); // Jan 1, 2028 is observed in 2027
  assert.equal(dates(2022)[0], "2022-01-17"); // Jan 1, 2022 was observed in 2021
});

test("weekends and each employer's holidays cost no hours", () => {
  const dto = plan().settings;
  const longWeekend = dtoTripDays(trip("t", "2026-07-03", "2026-07-06"), dto);
  assert.equal(longWeekend.hours, 8);
  assert.deepEqual(longWeekend.days.map((d) => d.hours), [0, 0, 0, 8]);
  const eve = trip("eve", "2026-12-24", "2026-12-24");
  assert.equal(dtoTripDays(eve, dto).hours, 0);
  assert.equal(vacationDays(eve, defaultState(today).settings).hours, 8); // PwC works Dec 24
  assert.equal(dtoTripDays(trip("w", "2026-06-13", "2026-06-14"), dto).hours, 0);
});

test("legacy accrual is prorated from the hire date and steps up every sixth year", () => {
  const settings = plan().settings;
  const total = (from, to) => legacyCredits(settings, to).filter((c) => c.date >= from).reduce((sum, c) => sum + c.hours, 0);
  assert.equal(total("2022-01-01", "2022-12-31"), 50);
  assert.equal(total("2023-01-01", "2023-12-31"), 120);
  const credit = (date) => legacyCredits(settings, date).at(-1);
  assert.deepEqual(credit("2028-07-31"), { date: "2028-07-31", hours: 5 });
  assert.equal(credit("2028-08-15").hours.toFixed(4), (160 / 24).toFixed(4));
  assert.equal(completedYears("2022-08-01", "2028-07-31"), 5);
  const midPeriod = legacyCredits({ ...settings, hireDate: "2022-08-10" }, "2022-08-15");
  assert.deepEqual(midPeriod, [{ date: "2022-08-15", hours: 2 }]);
});

test("the summary splits taken, booked and tentative hours against the old policy", () => {
  const summary = dtoSummary(plan([
    trip("spring", "2026-03-09", "2026-03-13"),
    trip("now", "2026-06-15", "2026-06-16", { status: "tentative" }),
    trip("summer", "2026-08-03", "2026-08-07"),
    trip("fall", "2026-10-05", "2026-10-06", { status: "tentative" }),
  ]), { today });
  assert.equal(summary.ok, true);
  const year = summary.current;
  assert.deepEqual([year.takenHours, year.bookedHours, year.tentativeHours], [48, 40, 24]);
  assert.equal(year.legacyHours, 136);
  assert.equal(year.leftHours, 24);
  assert.equal(year.leftWithoutTentativeHours, 48);
  assert.deepEqual(summary.warnings.map((w) => w.kind), ["past-tentative"]);
  assert.equal(summary.legacy.nextTier.date, "2028-08-01");
  assert.equal(summary.legacy.nextTier.hoursPerYear, 160);
  const hireYear = row(summary, 2022);
  assert.equal(hireYear.policy, "legacy");
  assert.equal(hireYear.legacyHours, 56.71); // 50 h of vacation + 6.71 h of personal time
  assert.equal(row(summary, 2023).policy, "mixed");
});

test("the old-policy balance lapses personal days and caps carryover at a year's accrual", () => {
  const summary = dtoSummary(plan(), { today });
  const first = row(summary, 2022), second = row(summary, 2023);
  assert.equal(first.balanceEnd, 50);
  assert.equal(first.forfeitedHours, 6.71); // unused personal days
  assert.equal(second.forfeitedHours, 66); // 170 h banked over the 120 h limit, plus 16 h personal
  assert.equal(second.balanceEnd, 120);
  const capped = dtoSummary(plan([], { legacyCarryoverHours: 40 }), { today });
  assert.equal(row(capped, 2023).balanceEnd, 40);
});

test("unused vacation starts next year's old-policy line, but time off beyond the balance isn't carried", () => {
  const state = plan([trip("long", "2024-06-03", "2024-08-30")]);
  const summary = dtoSummary(state, { today });
  assert.equal(row(summary, 2023).carriedInHours, 50); // 2022's prorated vacation
  const line = dtoYearSeries(state, 2023, { today });
  assert.equal(line[0].legacy, 66); // 50 h carried over + 16 h personal on Jan 1
  assert.equal(line.at(-1).legacy, 186);
  const used = summary.trips[0].hours, y2024 = row(summary, 2024);
  assert.equal(y2024.carriedInHours, 120);
  assert.equal(y2024.deficitHours, used - 256); // 120 h carried over + 136 h credited in 2024
  assert.equal(y2024.balanceEnd, 0);
  assert.equal(row(summary, 2025).carriedInHours, 0);
  assert.equal(dtoYearSeries(state, 2025, { today })[0].legacy, 16);
});

test("open workdays and the trailing year count only what is left", () => {
  const late = "2026-12-21";
  const summary = dtoSummary(plan([trip("xmas", "2026-12-22", "2026-12-23")]), { today: late });
  // Dec 22-31 has 6 non-holiday workdays; the trip covers two.
  assert.equal(summary.current.openWorkdays, 4);
  assert.equal(summary.current.leftHours, 136 - 16);
  assert.deepEqual(summary.warnings.map((w) => w.kind), ["not-enough-days"]);
  const trailing = dtoSummary(plan([trip("a", "2025-06-16", "2025-06-16"), trip("b", "2025-06-13", "2025-06-13")]), { today }).trailing;
  assert.equal(trailing.from, "2025-06-16");
  assert.equal(trailing.takenHours, 8);
  assert.equal(trailing.legacyHours, 136);
});

test("overlapping trips and days before the hire date are flagged", () => {
  const summary = dtoSummary(plan([trip("a", "2022-07-28", "2022-08-02"), trip("b", "2022-08-02", "2022-08-03")]), { today });
  assert.deepEqual(summary.warnings.map((w) => w.kind).sort(), ["before-hire", "overlap"]);
  assert.equal(summary.trips[0].hours, 16);
  assert.equal(summary.trips[0].beforeHireHours, 16);
});

test("the year series accumulates toward the old policy and stops actuals at today", () => {
  const state = plan([trip("spring", "2026-03-09", "2026-03-13"), trip("summer", "2026-08-03", "2026-08-07")]);
  const series = dtoYearSeries(state, 2026, { today });
  const last = series.at(-1), now = series.find((d) => d.date === today);
  assert.equal(series.length, 365);
  assert.equal(last.legacy, 256); // 120 h carried over (no earlier trips) + 136 h credited
  assert.equal(last.taken, null);
  assert.equal(last.planned, 80);
  assert.equal(now.taken, 40);
  assert.equal(now.planned, 40);
  assert.equal(series.find((d) => d.date === "2026-12-24").holiday, "Christmas Eve");
  assert.deepEqual(series.find((d) => d.date === "2026-08-04").trips, ["summer"]);
});

test("migration fills defaults, drops retired settings, keeps links and rejects newer documents", () => {
  const state = dtoMigrate({ schemaVersion: 1, settings: { hireDate: "2022-08-15", goalHours: 200, primaryTarget: "goal" }, vacations: [{ ...trip("x", "2026-01-05", "2026-01-05"), linkId: "link-1", id: undefined }] }, today);
  assert.equal(dtoValidate(state).ok, true);
  assert.equal(state.settings.legacyPersonalHours, 16);
  assert.equal("goalHours" in state.settings || "primaryTarget" in state.settings, false);
  assert.equal(state.vacations[0].linkId, "link-1");
  assert.ok(state.vacations[0].id);
  assert.equal(dtoHolidaysFor(state.settings, 2022).map((h) => h.date).at(-1), "2022-12-26");
  assert.equal(dtoMigrate(null, today).schemaVersion, DTO_SCHEMA_VERSION);
  assert.throws(() => dtoMigrate({ schemaVersion: 2 }, today), RangeError);
});

test("validation rejects broken tiers and duplicate links", () => {
  const paths = (state) => dtoValidate(state).errors.map((e) => e.path);
  const noBase = plan([], { legacyTiers: [{ id: "t", afterYears: 6, hoursPerYear: 160 }] });
  assert.deepEqual(paths(noBase), ["settings.legacyTiers"]);
  const linked = plan([trip("a", "2026-01-05", "2026-01-05", { linkId: "same" }), trip("b", "2026-02-02", "2026-02-02", { linkId: "same" })]);
  assert.deepEqual(paths(linked), ["vacations[1].linkId"]);
  assert.equal(dtoSummary(linked, { today }).ok, false);
});
