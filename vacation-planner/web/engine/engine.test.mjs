import test from "node:test";
import assert from "node:assert/strict";
import {
  addDays, addMonths, diffDays, fromDays, isDate, toDays, weekday, MAX_DATE,
  defaultState, holidayTemplate, migrate, validate, SCHEMA_VERSION,
  accrualSchedule, forecast, holidaysFor, vacationDays, yearTotals,
} from "./index.mjs";

// Invented numbers throughout. 120 h/yr semimonthly = 5 h per credit.
function plan({ settings = {}, checkpoints = [{ id: "c1", date: "2027-01-01", hours: 40, note: "" }], adjustments = [], vacations = [] } = {}) {
  const state = defaultState("2027-01-01");
  Object.assign(state.settings, {
    hoursPerYear: 120, capHours: 100, holidays: [], reserveHours: 0, nearCapHours: 0, utilizationHorizonDays: 365,
  }, settings);
  return { ...state, checkpoints, adjustments, vacations };
}
const vacation = (id, start, end, extra = {}) => ({
  id, label: id, start, end, status: "booked", kind: "vacation", hoursPerDay: null, totalHours: null, dayHours: {}, note: "", ...extra,
});
const at = (result, date) => result.series.find((day) => day.date === date).balance;
const kinds = (result) => result.warnings.map((w) => w.kind);

test("date arithmetic round-trips and knows weekdays, leap years and month ends", () => {
  for (const date of ["1970-01-01", "2000-02-29", "2026-11-30", "2099-12-31"]) assert.equal(fromDays(toDays(date)), date);
  assert.equal(weekday("2026-11-30"), 1);
  assert.equal(weekday("2027-01-03"), 7);
  assert.equal(isDate("2028-02-29"), true);
  assert.equal(isDate("2027-02-29"), false);
  assert.equal(isDate("2027-13-01"), false);
  assert.equal(addDays("2027-12-31", 1), "2028-01-01");
  assert.equal(diffDays("2027-01-01", "2028-01-01"), 365);
  assert.equal(addMonths("2027-01-31", 1), "2027-02-28");
});

test("holiday template observes weekend holidays and covers both shutdown weeks", () => {
  const dates = new Map(holidayTemplate(2026).map((h) => [h.date, h.name]));
  assert.equal(dates.get("2026-07-03"), "Independence Day"); // July 4 2026 is a Saturday
  assert.equal(dates.get("2026-06-29"), "July firmwide shutdown");
  assert.equal(dates.get("2026-11-26"), "Thanksgiving");
  assert.equal(dates.get("2026-11-27"), "Day after Thanksgiving");
  assert.equal(dates.get("2026-12-25"), "Christmas Day");
  assert.equal(dates.get("2026-12-31"), "December firmwide shutdown");
  assert.equal(dates.has("2026-12-24"), false); // PwC works Christmas Eve
  assert.equal(dates.has("2026-12-26"), false); // Saturday
  assert.ok([...dates.keys()].every((d) => weekday(d) <= 5 && d.startsWith("2026-")));
  assert.ok(holidayTemplate(2027).every((h) => h.source === "template"));
  // Christmas 2027 is a Saturday, so it is observed on Friday Dec 24.
  assert.equal(new Map(holidayTemplate(2027).map((h) => [h.date, h.name])).get("2027-12-24"), "Christmas Day");
});

test("migration drops stale template Dec 24 shutdown days but keeps user entries", () => {
  const state = defaultState("2026-11-30");
  state.settings.holidays = [
    { date: "2026-12-24", name: "December firmwide shutdown", source: "template" },
    { date: "2027-12-24", name: "Christmas Day", source: "template" },
    { date: "2028-12-24", name: "December firmwide shutdown", source: "user" },
    { date: "2026-12-28", name: "December firmwide shutdown", source: "template" },
  ];
  assert.deepEqual(migrate(state, "2026-11-30").settings.holidays.map((h) => h.date), ["2027-12-24", "2028-12-24", "2026-12-28"]);
});

test("vacation hours skip weekends and holidays and honour per-day and total overrides", () => {
  const settings = plan({ settings: { holidays: [{ date: "2027-03-10", name: "Closure", source: "user" }] } }).settings;
  const week = vacation("v", "2027-03-08", "2027-03-14"); // Mon..Sun
  assert.equal(vacationDays(week, settings).hours, 32);
  assert.equal(vacationDays(week, settings).workdays, 4);
  assert.equal(vacationDays({ ...week, dayHours: { "2027-03-12": 4 } }, settings).hours, 28);
  assert.equal(vacationDays({ ...week, hoursPerDay: 6 }, settings).hours, 24);
  const total = vacationDays({ ...week, totalHours: 10 }, settings);
  assert.equal(total.hours, 10);
  assert.equal(total.days.find((d) => d.date === "2027-03-10").hours, 0);
  assert.equal(vacationDays(vacation("w", "2027-03-13", "2027-03-14"), settings).hours, 0);
});

test("semimonthly credits land on the 15th and the last day, including leap February", () => {
  const settings = plan().settings;
  assert.deepEqual(accrualSchedule(settings, "2027-01-31", "2027-02-28").map((a) => a.date), ["2027-02-15", "2027-02-28"]);
  assert.deepEqual(accrualSchedule(settings, "2028-02-15", "2028-03-01").map((a) => a.date), ["2028-02-29"]);
  assert.equal(accrualSchedule(settings, "2027-01-15", "2027-01-15").length, 0); // after is exclusive
  assert.ok(accrualSchedule(settings, "2026-12-31", "2027-12-31").every((a) => a.hours === 5));
  assert.equal(accrualSchedule(settings, "2026-12-31", "2027-12-31").length, 24);
});

test("monthly accrual on day 31 clamps to short months; biweekly follows its anchor", () => {
  const monthly = plan({ settings: { accrualFrequency: "monthly", accrualDay: 31 } }).settings;
  assert.deepEqual(accrualSchedule(monthly, "2027-01-01", "2027-04-30").map((a) => a.date),
    ["2027-01-31", "2027-02-28", "2027-03-31", "2027-04-30"]);
  assert.equal(accrualSchedule(monthly, "2027-01-01", "2027-01-31")[0].hours, 10);
  const biweekly = plan({ settings: { accrualFrequency: "biweekly", accrualAnchor: "2027-01-08" } }).settings;
  assert.deepEqual(accrualSchedule(biweekly, "2027-01-01", "2027-02-05").map((a) => a.date), ["2027-01-08", "2027-01-22", "2027-02-05"]);
});

test("balance stops at the cap and the excess is reported as forfeited", () => {
  const result = forecast(plan({ checkpoints: [{ id: "c", date: "2027-01-01", hours: 98, note: "" }] }),
    { today: "2027-01-01", through: "2027-02-28" });
  assert.equal(at(result, "2027-01-15"), 100); // 2 of 5 credited
  assert.equal(result.series.find((d) => d.date === "2027-01-15").forfeited, 3);
  assert.equal(at(result, "2027-02-28"), 100);
  assert.equal(result.summary.forfeitedHours, 18);
  assert.equal(result.summary.capReachedDate, "2027-01-15");
  const warning = result.warnings.find((w) => w.kind === "cap-forfeit");
  assert.equal(warning.date, "2027-01-15");
  assert.equal(warning.useBy, "2027-01-14");
  assert.equal(warning.firstLossHours, 18);
  assert.equal(warning.nextLossHours, 3);
  assert.equal(warning.roomNeededHours, 3);
  assert.equal(warning.suggestedHours, 3);
  assert.equal(warning.aboveCapHours, 0);
  assert.ok(result.events.some((e) => e.type === "forfeit" && e.date === "2027-01-15" && e.hours === 3));
});

test("taking the suggested hours before the use-by date avoids forfeiture", () => {
  const result = forecast(plan({
    checkpoints: [{ id: "c", date: "2027-01-01", hours: 98, note: "" }],
    vacations: [vacation("v", "2027-01-14", "2027-01-14", { totalHours: 18 })],
  }), { today: "2027-01-01", through: "2027-02-28" });
  assert.equal(result.summary.forfeitedHours, 0);
  assert.ok(!kinds(result).includes("cap-forfeit"));
});

test("cap-forfeit separates total loss from the first avoidable run", () => {
  // Jan 15 loses 3 and Jan 31 loses 5; a day off on Feb 1 ends that run; Feb 28-Mar 31 lose 12 more.
  const result = forecast(plan({
    checkpoints: [{ id: "c", date: "2027-01-01", hours: 98, note: "" }],
    vacations: [vacation("v", "2027-02-01", "2027-02-01")],
  }), { today: "2027-01-01", through: "2027-03-31" });
  const warning = result.warnings.find((w) => w.kind === "cap-forfeit");
  assert.equal(warning.hours, 20);
  assert.equal(warning.firstLossHours, 8);
  assert.equal(warning.firstLossEnd, "2027-01-31");
  assert.equal(warning.suggestedHours, 3); // advice covers the next credit only
  // Taking the suggestion by useBy keeps that credit whole.
  const fixed = forecast(plan({
    checkpoints: [{ id: "c", date: "2027-01-01", hours: 98, note: "" }],
    vacations: [vacation("v", "2027-02-01", "2027-02-01"), vacation("w", warning.useBy, warning.useBy, { totalHours: 3 })],
  }), { today: "2027-01-01", through: "2027-03-31" });
  assert.equal(fixed.series.find((d) => d.date === "2027-01-15").forfeited, 0);
});

test("suggested hours never exceed the balance available by the use-by date", () => {
  const result = forecast(plan({ checkpoints: [{ id: "c", date: "2027-01-01", hours: 100, note: "" }] }),
    { today: "2027-01-01", through: "2029-12-31" });
  const warning = result.warnings.find((w) => w.kind === "cap-forfeit");
  assert.equal(warning.hours, 360);
  assert.equal(warning.firstLossHours, 360);
  assert.equal(warning.nextLossHours, 5);
  assert.equal(warning.suggestedHours, 5); // one credit, not the whole streak
});

test("a balance above the cap needs room for the excess before the next credit", () => {
  const state = plan({
    checkpoints: [{ id: "c", date: "2027-01-01", hours: 100, note: "" }],
    adjustments: [{ id: "a", date: "2027-01-05", hours: 40, label: "correction" }],
  });
  const warning = forecast(state, { today: "2027-01-01", through: "2027-03-31" }).warnings.find((w) => w.kind === "cap-forfeit");
  assert.equal(warning.date, "2027-01-15");
  assert.equal(warning.nextLossHours, 5);
  assert.equal(warning.aboveCapHours, 40);
  assert.equal(warning.roomNeededHours, 45);
  assert.equal(warning.suggestedHours, 45);
  assert.match(warning.message, /40 h over the cap/);
  const take = (hours) => forecast({ ...state, vacations: [vacation("w", warning.useBy, warning.useBy, { totalHours: hours })] },
    { today: "2027-01-01", through: "2027-03-31" }).series.find((d) => d.date === "2027-01-15").forfeited;
  assert.equal(take(5), 5); // taking only the credit amount saves nothing
  assert.equal(take(45), 0);
});

test("today's balance ignores checkpoints dated after today", () => {
  const later = { id: "f", date: "2027-02-01", hours: 90, note: "" };
  const mixed = forecast(plan({ checkpoints: [{ id: "c", date: "2027-01-01", hours: 40, note: "" }, later] }),
    { today: "2027-01-10", through: "2027-01-31" });
  assert.equal(mixed.anchor.id, "c");
  assert.equal(mixed.summary.balanceToday, 40);
  assert.equal(mixed.warnings.find((w) => w.kind === "checkpoint-in-future").checkpointId, "f");
  const only = forecast(plan({ checkpoints: [later] }), { today: "2027-01-10", through: "2027-01-31" });
  assert.ok(only.anchor.implicit);
  assert.equal(only.summary.balanceToday, 0);
  assert.ok(kinds(only).includes("no-checkpoint") && kinds(only).includes("checkpoint-in-future"));
});

test("a checkpoint far older than the horizon limit still forecasts today", () => {
  const result = forecast(plan({ checkpoints: [{ id: "c", date: "1990-01-01", hours: 0, note: "" }] }),
    { today: "2027-01-04" });
  assert.equal(result.ok, true);
  assert.equal(result.summary.balanceToday, 100);
  assert.ok(result.through >= "2027-01-04");
  assert.equal(result.series.at(-1).date, result.through);
  assert.ok(result.warnings.some((w) => w.kind === "stale-checkpoint"));
});

test("calculated endpoints stay inside the supported date range", () => {
  const late = forecast(plan({
    checkpoints: [{ id: "c", date: "2200-11-30", hours: 40, note: "" }],
    vacations: [vacation("last", "2200-12-31", "2200-12-31")],
  }), { today: "2200-12-01" });
  assert.equal(late.ok, true);
  assert.equal(late.through, MAX_DATE);
  assert.ok(late.warnings.every((w) => w.date === null || isDate(w.date)));
  assert.ok(late.summary.keyDates.every((k) => isDate(k.date)));

  const capped = forecast(plan({ checkpoints: [{ id: "c", date: "2195-01-01", hours: 40, note: "" }] }),
    { today: "2195-01-01", through: "2200-12-31" });
  assert.equal(capped.through, MAX_DATE);

  const early = forecast(plan({
    checkpoints: [{ id: "c", date: "1900-01-01", hours: 40, note: "" }],
    vacations: [vacation("first", "1900-01-01", "1900-01-02")],
  }), { today: "1900-01-01" });
  assert.equal(early.ok, true);
  assert.equal(early.vacations[0].balanceBefore, null);
});

test("usage on a pay date is applied before that day's accrual", () => {
  const result = forecast(plan({
    checkpoints: [{ id: "c", date: "2027-01-01", hours: 100, note: "" }],
    vacations: [vacation("v", "2027-01-15", "2027-01-15")], // Friday
  }), { today: "2027-01-01", through: "2027-01-15" });
  assert.equal(at(result, "2027-01-15"), 97);
  assert.equal(result.summary.forfeitedHours, 0);
});

test("nearing the cap warns without forfeiture", () => {
  const result = forecast(plan({ settings: { nearCapHours: 10 }, checkpoints: [{ id: "c", date: "2027-01-01", hours: 85, note: "" }] }),
    { today: "2027-01-01", through: "2027-01-31" });
  assert.equal(at(result, "2027-01-31"), 95);
  const near = result.warnings.find((w) => w.kind === "near-cap");
  assert.equal(near.date, "2027-01-15");
});

test("the latest checkpoint anchors the forecast and earlier activity is ignored", () => {
  const state = plan({
    checkpoints: [
      { id: "old", date: "2027-01-01", hours: 10, note: "" },
      { id: "new", date: "2027-02-01", hours: 50, note: "statement" },
    ],
    adjustments: [{ id: "a1", date: "2027-01-20", hours: 40, label: "before anchor" }, { id: "a2", date: "2027-02-10", hours: 8, label: "award" }],
    vacations: [vacation("past", "2027-01-11", "2027-01-12"), vacation("split", "2027-02-01", "2027-02-02")],
  });
  const result = forecast(state, { today: "2027-02-20", through: "2027-02-28" });
  assert.equal(result.anchor.id, "new");
  assert.equal(result.series[0].date, "2027-02-01");
  // 50 - 8 (Feb 2 only) + 8 award + 5 (Feb 15) = 55
  assert.equal(result.summary.balanceToday, 55);
  assert.equal(result.vacations.find((v) => v.id === "split").countedHours, 8);
  assert.ok(kinds(result).includes("vacation-partly-counted"));
  assert.equal(result.summary.accruedSinceAnchor, 5);
  assert.equal(result.summary.usedSinceAnchor, 8);
});

test("a vacation that overdraws the balance is critical and names the vacation", () => {
  const state = plan({
    checkpoints: [{ id: "c", date: "2027-03-01", hours: 20, note: "" }],
    vacations: [vacation("honeymoon", "2027-03-08", "2027-03-19", { kind: "honeymoon", label: "Honeymoon" })], // 10 workdays
  });
  const result = forecast(state, { today: "2027-03-01", through: "2027-03-31" });
  const warning = result.warnings.find((w) => w.kind === "negative-balance");
  assert.equal(warning.vacationId, "honeymoon");
  assert.equal(warning.severity, "critical");
  assert.equal(warning.hours, -55); // 20 + 5 (Mar 15) - 80
  assert.match(warning.message, /Honeymoon/);
  assert.equal(result.warnings[0].kind, "negative-balance"); // critical sorts first
  state.settings.allowNegative = true;
  assert.equal(forecast(state, { today: "2027-03-01", through: "2027-03-31" }).warnings.find((w) => w.kind === "negative-balance").severity, "warning");
});

test("dropping below the reserve warns with the resulting balance", () => {
  const state = plan({
    settings: { reserveHours: 16 },
    checkpoints: [{ id: "c", date: "2027-03-01", hours: 40, note: "" }],
    vacations: [vacation("wedding", "2027-03-02", "2027-03-05", { kind: "wedding", label: "Wedding", status: "tentative" })],
  });
  const result = forecast(state, { today: "2027-03-01", through: "2027-03-31" });
  const warning = result.warnings.find((w) => w.kind === "below-reserve");
  assert.equal(warning.vacationId, "wedding");
  assert.equal(warning.hours, 8);
  assert.match(warning.message, /Wedding \(tentative\) leaves 8 h/);
  const vacationResult = result.vacations[0];
  assert.equal(vacationResult.balanceBefore, 40);
  assert.equal(vacationResult.balanceAfter, 8);
  const booked = forecast(state, { today: "2027-03-01", through: "2027-03-31", includeTentative: false });
  assert.ok(!kinds(booked).includes("below-reserve"));
});

test("rate changes step up accrual and cap on their effective date", () => {
  const state = plan({ settings: { rateChanges: [{ id: "r", date: "2027-02-01", hoursPerYear: 240, capHours: 200 }] } });
  const credits = accrualSchedule(state.settings, "2027-01-01", "2027-02-28").map((a) => a.hours);
  assert.deepEqual(credits, [5, 5, 10, 10]);
});

test("year boundaries produce key dates and continuous series", () => {
  const result = forecast(plan({ checkpoints: [{ id: "c", date: "2027-12-20", hours: 10, note: "" }] }),
    { today: "2027-12-20", through: "2028-01-20" });
  assert.equal(at(result, "2027-12-31"), 15);
  assert.equal(at(result, "2028-01-15"), 20);
  assert.equal(result.series.length, 32);
  assert.ok(result.summary.keyDates.some((k) => k.kind === "year-end" && k.date === "2027-12-31" && k.balance === 15));
  assert.equal(result.summary.nextAccrual.date, "2027-12-31");
});

test("year totals count every vacation day but balances only from the anchor", () => {
  const result = forecast(plan({
    settings: { capHours: 34 },
    checkpoints: [{ id: "c", date: "2027-11-30", hours: 40, note: "" }],
    vacations: [vacation("old", "2026-06-01", "2026-06-01"), vacation("before", "2027-11-01", "2027-11-01"),
      vacation("done", "2027-12-06", "2027-12-06"), vacation("next", "2027-12-13", "2027-12-13"),
      vacation("later", "2028-01-04", "2028-01-04", { status: "tentative" })],
  }), { today: "2027-12-08", through: "2028-01-31" });
  const none = { from: null, to: null, earned: null, accrued: null, adjusted: null, forfeited: null, endBalance: null };
  // 40 − 16 + 10 = 34 at 2027's end, exactly the cap; 2028's second credit finds 31 h and loses 2 h of 5.
  assert.deepEqual(yearTotals(result), [
    { year: 2026, taken: 8, planned: 0, tentative: 0, ...none },
    { year: 2027, taken: 16, planned: 8, tentative: 0, from: "2027-11-30", to: "2027-12-31", earned: 10, accrued: 10, adjusted: 0, forfeited: 0, endBalance: 34 },
    { year: 2028, taken: 0, planned: 8, tentative: 8, from: "2028-01-01", to: "2028-01-31", earned: 10, accrued: 8, adjusted: 0, forfeited: 2, endBalance: 34 },
  ]);
});

test("under-utilization compares planned use with accrual over the horizon", () => {
  const state = plan({ vacations: [vacation("v", "2027-03-01", "2027-03-05")] });
  const result = forecast(state, { today: "2027-01-01" });
  const warning = result.warnings.find((w) => w.kind === "under-utilization");
  assert.equal(warning.accruedHours, 120);
  assert.equal(warning.plannedHours, 40);
  assert.equal(warning.hours, 80);
  state.vacations.push(vacation("w", "2027-06-07", "2027-06-18"));
  assert.ok(!kinds(forecast(state, { today: "2027-01-01" })).includes("under-utilization"));
});

test("overlaps, missing and stale checkpoints are flagged", () => {
  const overlap = forecast(plan({ vacations: [vacation("a", "2027-05-03", "2027-05-07"), vacation("b", "2027-05-07", "2027-05-10")] }),
    { today: "2027-01-01" });
  assert.equal(overlap.warnings.find((w) => w.kind === "vacation-overlap").id, "vacation-overlap:a+b");
  const none = forecast(plan({ checkpoints: [] }), { today: "2027-01-01", through: "2027-01-31" });
  assert.ok(none.anchor.implicit);
  assert.ok(kinds(none).includes("no-checkpoint"));
  const stale = forecast(plan(), { today: "2027-04-01", through: "2027-04-30" });
  assert.ok(kinds(stale).includes("stale-checkpoint"));
});

test("warnings have stable ids and the required fields", () => {
  const state = plan({ checkpoints: [{ id: "c", date: "2027-01-01", hours: 98, note: "" }], vacations: [vacation("v", "2027-02-06", "2027-02-07")] });
  const first = forecast(state, { today: "2027-01-01" });
  const second = forecast(state, { today: "2027-01-01" });
  assert.deepEqual(first.warnings.map((w) => w.id), second.warnings.map((w) => w.id));
  for (const warning of first.warnings) {
    for (const key of ["id", "kind", "severity", "date", "vacationId", "message"]) assert.ok(key in warning, key);
  }
});

test("validate reports precise paths and forecast refuses invalid state", () => {
  const state = plan({ vacations: [vacation("v", "2027-03-10", "2027-03-01")] });
  state.settings.accrualFrequency = "weekly";
  const { ok, errors } = validate(state);
  assert.equal(ok, false);
  assert.deepEqual(errors.map((e) => e.path).sort(), ["settings.accrualFrequency", "vacations[0].end"]);
  assert.equal(forecast(state, { today: "2027-01-01" }).ok, false);
  assert.equal(validate(plan()).ok, true);
});

test("migrate fills defaults, keeps data and rejects newer schemas", () => {
  const migrated = migrate({ checkpoints: [{ date: "2027-01-01", hours: 12 }], vacations: [{ start: "2027-02-01", end: "2027-02-02" }] }, "2027-01-01");
  assert.equal(migrated.schemaVersion, SCHEMA_VERSION);
  assert.equal(validate(migrated).ok, true);
  assert.equal(migrated.checkpoints[0].hours, 12);
  assert.equal(migrated.vacations[0].status, "booked");
  assert.deepEqual(migrate(null, "2027-01-01").vacations, []);
  assert.throws(() => migrate({ schemaVersion: SCHEMA_VERSION + 1 }, "2027-01-01"), RangeError);
  assert.equal(validate(defaultState("2027-01-01")).ok, true);
});

test("first-friday schedule credits once a month on the first Friday", () => {
  const settings = plan({ settings: { accrualFrequency: "first-friday" } }).settings;
  const credits = accrualSchedule(settings, "2026-12-31", "2027-03-31");
  assert.deepEqual(credits.map((a) => a.date), ["2027-01-01", "2027-02-05", "2027-03-05"]);
  assert.ok(credits.every((a) => a.hours === 10));
  assert.equal(validate(plan({ settings: { accrualFrequency: "first-friday" } })).ok, true);
  assert.equal(validate(plan({ settings: { approvalReminderWeekdays: -1 } })).ok, false);
});

test("cap advice on the default schedule uses unrounded balances so the suggestion saves the credit", () => {
  const state = defaultState("2026-11-30");
  state.settings.holidays = [];
  state.checkpoints = [{ id: "c", date: "2026-11-30", hours: 100, note: "" }];
  const options = { today: "2026-11-30", through: "2027-05-15" };
  const cap = forecast(state, options).warnings.find((w) => w.kind === "cap-forfeit");
  assert.ok(cap.suggestedHours >= cap.nextLossHours && cap.suggestedHours > 4.66);
  const fixed = forecast({ ...state, vacations: [vacation("v", cap.useBy, cap.useBy, { totalHours: cap.suggestedHours })] }, options);
  assert.equal(fixed.series.find((d) => d.date === cap.date).forfeited, 0);
  assert.equal(kinds(fixed).includes("cap-forfeit"), false);
  const reached = forecast(state, options).summary.capReachedDate;
  assert.equal(forecast(state, options).series.find((d) => d.date === reached).balance, 176);
});

test("cap-reached key date marks the first day at the cap, including today", () => {
  const upcoming = forecast(plan({ checkpoints: [{ id: "c", date: "2027-01-01", hours: 92, note: "" }] }), { today: "2027-01-01", through: "2027-03-01" });
  assert.equal(upcoming.summary.capReachedDate, "2027-01-31");
  assert.deepEqual(upcoming.summary.keyDates.find((k) => k.kind === "cap-reached"), { date: "2027-01-31", kind: "cap-reached", label: "Reaches the cap", vacationId: null, balance: 100 });
  const capped = forecast(plan({ checkpoints: [{ id: "c", date: "2027-01-01", hours: 100, note: "" }] }), { today: "2027-01-01", through: "2027-03-01" });
  assert.equal(capped.summary.keyDates.find((k) => k.kind === "cap-reached").label, "At the cap");
  assert.equal(forecast(plan(), { today: "2027-01-01", through: "2027-03-01" }).summary.keyDates.some((k) => k.kind === "cap-reached"), false);
});

test("long-absence reminder joins trips across weekends and holidays and can be turned off", () => {
  const options = { today: "2027-01-01", through: "2027-06-30" };
  const settings = { hoursPerYear: 1000, capHours: 1000 };
  const one = forecast(plan({ settings, vacations: [vacation("a", "2027-03-01", "2027-03-19")] }), options);
  const warning = one.warnings.find((w) => w.kind === "long-absence");
  assert.equal(warning.id, "long-absence:a");
  assert.equal(warning.weekdays, 15);
  assert.equal(warning.severity, "info");
  const split = forecast(plan({ settings, vacations: [vacation("a", "2027-03-01", "2027-03-05"), vacation("b", "2027-03-08", "2027-03-19")] }), options);
  assert.deepEqual(split.warnings.find((w) => w.kind === "long-absence").vacationIds, ["a", "b"]);
  const holiday = { ...settings, holidays: [{ date: "2027-03-08", name: "Closure", source: "user" }] };
  const bridged = forecast(plan({ settings: holiday, vacations: [vacation("a", "2027-03-01", "2027-03-05"), vacation("b", "2027-03-09", "2027-03-19")] }), options);
  assert.equal(bridged.warnings.find((w) => w.kind === "long-absence").weekdays, 15);
  assert.equal(kinds(forecast(plan({ settings, vacations: [vacation("a", "2027-03-01", "2027-03-18")] }), options)).includes("long-absence"), false);
  const off = { ...settings, approvalReminderWeekdays: 0 };
  assert.equal(kinds(forecast(plan({ settings: off, vacations: [vacation("a", "2027-03-01", "2027-03-19")] }), options)).includes("long-absence"), false);
});

test("default forecast reaches the end of the year after next", () => {
  const state = defaultState("2026-11-30");
  state.checkpoints = [{ id: "c", date: "2026-11-30", hours: 50, note: "" }];
  assert.equal(forecast(state, { today: "2026-11-30" }).through, "2028-12-31");
  assert.equal(forecast(state, { today: "2027-01-01" }).through, "2029-12-31");
});

test("years after the stored calendar get estimated holidays; stored edits stay authoritative", () => {
  const state = defaultState("2026-11-30"); // stores 2026-2028
  state.checkpoints = [{ id: "c", date: "2026-11-30", hours: 50, note: "" }];
  state.vacations = [vacation("july", "2029-07-02", "2029-07-06", { status: "tentative" })];
  const options = { today: "2026-11-30", through: "2029-12-31" };
  const result = forecast(state, options);
  assert.equal(result.vacations[0].hours, 0); // July 2029 shutdown week
  assert.ok(vacationDays(state.vacations[0], state.settings).days.every((d) => d.holidayEstimated));
  assert.ok(result.holidays.filter((h) => h.date >= "2029-01-01").every((h) => h.source === "estimate"));
  assert.ok(result.holidays.filter((h) => h.date < "2029-01-01").every((h) => h.source !== "estimate"));
  // Observed New Year's 2033 (a Saturday) falls in 2032 and is still estimated.
  assert.ok(holidaysFor(state.settings, 2032).some((h) => h.date === "2032-12-31"));
  // A date removed from a stored year stays removed.
  const removed = { ...state.settings, holidays: state.settings.holidays.filter((h) => h.date !== "2028-07-03") };
  assert.equal(holidaysFor(removed, 2028).some((h) => h.date === "2028-07-03"), false);
  // No holidays in an estimated year, no estimates at all, or an empty calendar.
  assert.equal(holidaysFor({ ...state.settings, noHolidayYears: [2029] }, 2029).length, 0);
  assert.equal(holidaysFor({ ...state.settings, noHolidayYears: [2029] }, 2030).length > 0, true);
  assert.equal(forecast({ ...state, settings: { ...state.settings, estimateHolidays: false } }, options).vacations[0].hours, 40);
  assert.equal(forecast({ ...state, settings: { ...state.settings, holidays: [] } }, options).vacations[0].hours, 40);
  assert.equal(validate({ ...state, settings: { ...state.settings, noHolidayYears: [2029, 2029] } }).ok, false);
});

test("saved states without the new holiday settings migrate and estimate later years", () => {
  const state = defaultState("2026-11-30");
  delete state.settings.estimateHolidays; delete state.settings.noHolidayYears;
  const migrated = migrate(state, "2026-11-30");
  assert.equal(migrated.settings.estimateHolidays, true);
  assert.deepEqual(migrated.settings.noHolidayYears, []);
  assert.ok(holidaysFor(migrated.settings, 2031).length > 0);
});

test("holiday key dates join holidays across weekends and the year boundary", () => {
  const holidays = [
    { date: "2026-11-26", name: "Thanksgiving", source: "user" },
    { date: "2026-11-27", name: "Day after Thanksgiving", source: "user" },
    { date: "2026-12-24", name: "December shutdown", source: "user" },
    { date: "2026-12-25", name: "Christmas Day", source: "user" },
    ...["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31"].map((date) => ({ date, name: "December shutdown", source: "template" })),
    { date: "2027-01-01", name: "New Year's Day", source: "template" },
  ];
  const state = plan({ settings: { holidays }, checkpoints: [{ id: "c", date: "2026-11-01", hours: 40, note: "" }] });
  const result = forecast(state, { today: "2026-11-20", through: "2027-02-01" });
  const blocks = result.summary.keyDates.filter((k) => k.kind === "holiday");
  assert.deepEqual(blocks.map((b) => [b.date, b.end, b.label]), [
    ["2026-11-26", "2026-11-27", "Thanksgiving"],
    ["2026-12-24", "2027-01-01", "December shutdown"],
  ]);
  const december = blocks[1];
  assert.deepEqual(december.names, ["December shutdown", "Christmas Day", "New Year's Day"]);
  assert.deepEqual([december.offStart, december.offEnd, december.daysOff], ["2026-12-24", "2027-01-03", 11]);
  assert.deepEqual(december.sources, ["user", "template"]);
  assert.equal(december.estimated, false);
  assert.deepEqual([blocks[0].offStart, blocks[0].offEnd, blocks[0].daysOff], ["2026-11-26", "2026-11-29", 4]);
  assert.equal(typeof december.balance, "number");
  // A block in progress (today is the Saturday inside it) reports its next holiday.
  const during = forecast(state, { today: "2026-12-26", through: "2027-02-01" }).summary.keyDates.find((k) => k.kind === "holiday");
  assert.deepEqual([during.date, during.end, during.offStart], ["2026-12-28", "2027-01-01", "2026-12-24"]);
  // Key dates stay sorted, with existing kinds intact.
  const dates = result.summary.keyDates.map((k) => k.date);
  assert.deepEqual(dates, [...dates].sort());
  assert.ok(result.summary.keyDates.some((k) => k.kind === "year-end"));
});

test("holiday key dates use estimated years and flag them", () => {
  const state = defaultState("2026-11-30"); // stores 2026-2028
  state.checkpoints = [{ id: "c", date: "2026-11-30", hours: 50, note: "" }];
  const keys = forecast(state, { today: "2028-06-01", through: "2029-08-01" }).summary.keyDates.filter((k) => k.kind === "holiday");
  const july = (year) => keys.find((k) => k.date.startsWith(`${year}-0`) && k.names.includes("July firmwide shutdown"));
  assert.equal(july(2028).estimated, false);
  assert.equal(july(2029).estimated, true);
  assert.deepEqual(july(2029).sources, ["estimate"]);
});

test("zero-reached key date marks the first day at or below 0", () => {
  const options = { today: "2027-01-01", through: "2027-06-30" };
  const zero = (result) => result.summary.keyDates.filter((k) => k.kind === "zero-reached");
  const none = forecast(plan(), options);
  assert.equal(none.summary.zeroReachedDate, null);
  assert.deepEqual(zero(none), []);

  const long = forecast(plan({ vacations: [vacation("long", "2027-03-01", "2027-03-26")] }), options);
  const first = long.series.find((d) => d.date >= options.today && d.balance <= 0).date;
  assert.ok(first > "2027-03-01" && first < "2027-03-26");
  assert.equal(long.summary.zeroReachedDate, first);
  assert.deepEqual(zero(long), [{ date: first, kind: "zero-reached", label: "Reaches 0", vacationId: null, balance: at(long, first) }]);

  // Exactly 0 counts, and on a trip's last day it comes before "After <trip>".
  const exact = forecast(plan({ vacations: [vacation("trip", "2027-01-05", "2027-01-05", { totalHours: 40 })] }), options);
  assert.equal(exact.summary.zeroReachedDate, "2027-01-05");
  const sameDay = exact.summary.keyDates.filter((k) => k.date === "2027-01-05").map((k) => k.kind);
  assert.deepEqual(sameDay, ["zero-reached", "vacation-end"]);
  assert.equal(zero(exact)[0].balance, 0);

  // Tentative trips drop out with includeTentative: false.
  const tentative = plan({ vacations: [vacation("t", "2027-01-05", "2027-01-05", { totalHours: 40, status: "tentative" })] });
  assert.equal(forecast(tentative, options).summary.zeroReachedDate, "2027-01-05");
  assert.equal(forecast(tentative, { ...options, includeTentative: false }).summary.zeroReachedDate, null);
});

test("zero-reached today is At 0 or Below 0, and is skipped without a real balance", () => {
  const options = { today: "2027-01-04", through: "2027-03-01" };
  const label = (state) => forecast(state, options).summary.keyDates.find((k) => k.kind === "zero-reached")?.label;
  assert.equal(label(plan({ checkpoints: [{ id: "c", date: "2027-01-01", hours: 0, note: "" }] })), "At 0");
  assert.equal(label(plan({ checkpoints: [{ id: "c", date: "2027-01-01", hours: 0, note: "" }], vacations: [vacation("v", "2027-01-04", "2027-01-04")] })), "Below 0");
  const implicit = forecast(plan({ checkpoints: [], vacations: [vacation("v", "2027-01-05", "2027-01-05")] }), options);
  assert.equal(implicit.anchor.implicit, true);
  assert.equal(implicit.summary.zeroReachedDate, null);
  assert.equal(implicit.summary.keyDates.some((k) => k.kind === "zero-reached"), false);
});

test("balanceBefore is null for a vacation after an explicit through", () => {
  const result = forecast(plan({ vacations: [vacation("late", "2027-06-07", "2027-06-08")] }), { today: "2027-01-01", through: "2027-03-01" });
  assert.equal(result.vacations[0].balanceBefore, null);
  assert.equal(result.vacations[0].balanceAfter, null);
});

test("migrate replaces null ids so the result validates", () => {
  const migrated = migrate({
    schemaVersion: 1,
    settings: { rateChanges: [{ id: null, date: "2027-06-01", hoursPerYear: 120, capHours: 100 }] },
    checkpoints: [{ id: null, date: "2027-01-01", hours: 10 }],
    adjustments: [{ id: null, date: "2027-01-05", hours: 1 }],
    vacations: [{ id: null, start: "2027-02-01", end: "2027-02-02" }],
  }, "2027-01-10");
  for (const item of [migrated.settings.rateChanges[0], migrated.checkpoints[0], migrated.adjustments[0], migrated.vacations[0]]) {
    assert.equal(typeof item.id, "string");
  }
  assert.deepEqual(validate(migrated), { ok: true, errors: [] });
});

test("negative-balance from adjustments reports the lowest point", () => {
  const result = forecast(plan({
    checkpoints: [{ id: "c1", date: "2027-01-01", hours: 5, note: "" }],
    adjustments: [{ id: "a1", date: "2027-01-04", hours: -10, label: "" }, { id: "a2", date: "2027-01-05", hours: -50, label: "" }],
  }), { today: "2027-01-01", through: "2027-01-10" });
  const warning = result.warnings.find((w) => w.kind === "negative-balance");
  assert.equal(warning.date, "2027-01-05");
  assert.equal(warning.hours, -55);
});

test("defaults and summary dates stay within the supported range", () => {
  assert.equal(validate(defaultState("2199-06-01")).ok, true);
  assert.equal(validate(migrate(null, "2200-03-01")).ok, true);
  const state = defaultState("2200-12-31");
  state.checkpoints = [{ id: "c1", date: "2200-12-31", hours: 10, note: "" }];
  const next = forecast(state, { today: "2200-12-31" }).summary.nextAccrual;
  assert.ok(next === null || next.date <= MAX_DATE);
});
