// State schema: defaults, migration and validation. See CONTRACT.md.
import { MAX_DATE, addDays, isDate, makeDate, nthWeekday, observed, parts, toDays, weekday } from "./dates.mjs";

const MAX_YEAR = Number(MAX_DATE.slice(0, 4));

export const SCHEMA_VERSION = 1;
export const FREQUENCIES = Object.freeze(["semimonthly", "monthly", "first-friday", "biweekly"]);
export const VACATION_STATUSES = Object.freeze(["booked", "tentative"]);
export const VACATION_KINDS = Object.freeze(["vacation", "wedding", "honeymoon", "travel", "family", "other"]);
export const HOLIDAY_SOURCES = Object.freeze(["template", "user"]);

const LIMITS = Object.freeze({ items: 2000, text: 200, hours: 10000 });

// Defaults are PwC US values from docs/PTO-RULES.md. Anything not confirmed by
// a primary source is a setting the user can change.
export function defaultSettings(today) {
  const year = parts(today).year;
  return {
    hoursPerYear: 176,
    capHours: 176,
    accrualFrequency: "semimonthly",
    accrualDay: 31,
    accrualAnchor: null,
    rateChanges: [],
    hoursPerDay: 8,
    workdays: [1, 2, 3, 4, 5],
    holidays: [year, year + 1, year + 2].filter((y) => y <= MAX_YEAR).flatMap(holidayTemplate),
    estimateHolidays: true,
    noHolidayYears: [],
    reserveHours: 16,
    nearCapHours: 16,
    allowNegative: false,
    utilizationHorizonDays: 365,
    staleCheckpointDays: 45,
    approvalReminderWeekdays: 15,
  };
}

export function defaultState(today) {
  if (!isDate(today)) throw new RangeError("defaultState needs today as YYYY-MM-DD");
  return { schemaVersion: SCHEMA_VERSION, settings: defaultSettings(today), checkpoints: [], adjustments: [], vacations: [] };
}

// Holidays that apply to one calendar year. Stored holidays are authoritative up to the
// latest year that has any; later years get the template, marked source "estimate",
// unless estimateHolidays is false or the year is in noHolidayYears. An empty list
// means no holidays at all. `template` lets another calendar (Microsoft) reuse the rule.
export function holidaysFor(settings, year, template = holidayTemplate) {
  const stored = settings.holidays.filter((holiday) => holiday.date.startsWith(`${year}-`));
  const latest = settings.holidays.reduce((max, holiday) => Math.max(max, Number(holiday.date.slice(0, 4))), -Infinity);
  if (!settings.holidays.length || year <= latest || !settings.estimateHolidays || settings.noHolidayYears.includes(year)) return stored;
  return template(year).map((holiday) => ({ ...holiday, source: "estimate" }));
}

// Unverified template: common US firm holidays plus PwC's two week-long
// firmwide shutdowns (July week of Independence Day, and the weekdays after
// Christmas through Dec 31). Dec 24 is a workday unless Christmas is observed
// on it. PwC does not publish exact dates; users should replace these with the
// firm calendar.
export function holidayTemplate(year) {
  const named = [
    [observed(makeDate(year, 1, 1)), "New Year's Day"],
    [nthWeekday(year, 5, 1, -1), "Memorial Day"],
    [observed(makeDate(year, 7, 4)), "Independence Day"],
    [nthWeekday(year, 9, 1, 1), "Labor Day"],
    [nthWeekday(year, 11, 4, 4), "Thanksgiving"],
    [addDays(nthWeekday(year, 11, 4, 4), 1), "Day after Thanksgiving"],
    [observed(makeDate(year, 12, 25)), "Christmas Day"],
  ];
  const july = observed(makeDate(year, 7, 4));
  const monday = addDays(july, 1 - weekday(july));
  for (let i = 0; i < 5; i += 1) named.push([addDays(monday, i), "July firmwide shutdown"]);
  for (let day = 26; day <= 31; day += 1) named.push([makeDate(year, 12, day), "December firmwide shutdown"]);
  const seen = new Set();
  return named
    .filter(([date]) => date.startsWith(`${year}-`) && weekday(date) <= 5 && !seen.has(date) && seen.add(date))
    .sort(([a], [b]) => (a < b ? -1 : 1))
    .map(([date, name]) => ({ date, name, source: "template" }));
}

let counter = 0;
export function newId(prefix = "id") {
  counter = (counter + 1) % 1e6;
  return `${prefix}-${Math.floor(Math.random() * 2 ** 32).toString(36)}${counter.toString(36)}`;
}


function finite(value) {
  return typeof value === "number" && Number.isFinite(value);
}

// A trip shared with the partner plan carries the same linkId in both. Older
// documents omit it, which means not linked.
export function validLinkId(value) {
  return value === null || value === undefined || (typeof value === "string" && value.length > 0 && value.length <= 100);
}

function clone(value) {
  return value === undefined ? undefined : JSON.parse(JSON.stringify(value));
}

// Shared by both plan schemas: checks the stored version and returns a
// mutable copy, or null for a missing document.
export function readDocument(raw, version) {
  if (raw === null || raw === undefined) return null;
  if (typeof raw !== "object" || Array.isArray(raw)) throw new TypeError("State must be an object");
  const stored = raw.schemaVersion ?? 0;
  if (!Number.isInteger(stored) || stored < 0) throw new TypeError("Invalid schemaVersion");
  if (stored > version) throw new RangeError(`State schemaVersion ${stored} is newer than this app (${version})`);
  return clone(raw);
}

export const listOf = (value) => (Array.isArray(value) ? value : []);

export function migrateVacation(item) {
  return { label: "", status: "booked", kind: "vacation", hoursPerDay: null, totalHours: null, dayHours: {}, note: "", linkId: null,
    ...item, id: item?.id ?? newId("vacation") };
}

// Upgrades any stored document (or null) to the current schema, filling
// missing fields with defaults. Throws on documents from a newer app version.
export function migrate(raw, today) {
  const state = readDocument(raw, SCHEMA_VERSION);
  if (state === null) return defaultState(today);
  const base = defaultState(today);
  const settings = { ...base.settings, ...(state.settings && typeof state.settings === "object" ? state.settings : {}) };
  // Earlier templates wrongly closed Dec 24; drop those untouched template copies.
  const staleShutdown = (item) => item?.source === "template" && item.name === "December firmwide shutdown"
    && typeof item.date === "string" && item.date.endsWith("-12-24");
  return {
    schemaVersion: SCHEMA_VERSION,
    settings: {
      ...settings,
      rateChanges: listOf(settings.rateChanges).map((item) => ({ ...item, id: item?.id ?? newId("rate") })),
      holidays: listOf(settings.holidays).filter((item) => !staleShutdown(item)).map((item) => ({ source: "user", ...item })),
    },
    checkpoints: listOf(state.checkpoints).map((item) => ({ note: "", ...item, id: item?.id ?? newId("checkpoint") })),
    adjustments: listOf(state.adjustments).map((item) => ({ label: "", ...item, id: item?.id ?? newId("adjustment") })),
    vacations: listOf(state.vacations).map(migrateVacation),
  };
}

// Validation helpers shared by both plan schemas. Each records errors and
// never throws.
export function checker() {
  const errors = [];
  const fail = (path, message) => errors.push({ path, message });
  const c = {
    errors, fail,
    text(value, path, required = false) {
      if (typeof value !== "string") fail(path, "Must be text");
      else if (value.length > LIMITS.text) fail(path, `At most ${LIMITS.text} characters`);
      else if (required && !value.trim()) fail(path, "Required");
    },
    hours(value, path, { min = 0, allowNull = false } = {}) {
      if (value === null && allowNull) return;
      if (!finite(value)) fail(path, "Must be a number");
      else if (value < min || Math.abs(value) > LIMITS.hours) fail(path, `Must be between ${min} and ${LIMITS.hours}`);
    },
    date: (value, path) => isDate(value) || fail(path, "Must be a date (YYYY-MM-DD)"),
    array(value, path) {
      if (!Array.isArray(value)) { fail(path, "Must be a list"); return []; }
      if (value.length > LIMITS.items) fail(path, `At most ${LIMITS.items} entries`);
      return value;
    },
    unique(items, path) {
      const ids = new Set();
      items.forEach((item, index) => {
        if (typeof item?.id !== "string" || !item.id || item.id.length > 100) fail(`${path}[${index}].id`, "Missing id");
        else if (ids.has(item.id)) fail(`${path}[${index}].id`, "Duplicate id");
        else ids.add(item.id);
      });
    },
  };
  return c;
}

// Workweek and holiday calendar settings.
export function checkCalendar(s, c) {
  if (!finite(s.hoursPerDay) || s.hoursPerDay <= 0 || s.hoursPerDay > 24) c.fail("settings.hoursPerDay", "Between 0 and 24");
  if (!Array.isArray(s.workdays) || !s.workdays.length || s.workdays.some((d) => !Number.isInteger(d) || d < 1 || d > 7)
      || new Set(s.workdays).size !== s.workdays.length) c.fail("settings.workdays", "ISO weekdays 1 (Mon) to 7 (Sun)");
  const holidays = c.array(s.holidays, "settings.holidays");
  const holidayDates = new Set();
  holidays.forEach((holiday, i) => {
    c.date(holiday?.date, `settings.holidays[${i}].date`);
    if (holidayDates.has(holiday?.date)) c.fail(`settings.holidays[${i}].date`, "Duplicate date");
    holidayDates.add(holiday?.date);
    c.text(holiday?.name, `settings.holidays[${i}].name`);
    if (!HOLIDAY_SOURCES.includes(holiday?.source)) c.fail(`settings.holidays[${i}].source`, "template or user");
  });
  if (typeof s.estimateHolidays !== "boolean") c.fail("settings.estimateHolidays", "true or false");
  if (!Array.isArray(s.noHolidayYears) || s.noHolidayYears.some((y) => !Number.isInteger(y) || y < 1900 || y > 2200)
      || new Set(s.noHolidayYears).size !== s.noHolidayYears.length) c.fail("settings.noHolidayYears", "Distinct years 1900-2200");
}

export function checkVacations(value, c) {
  const vacations = c.array(value, "vacations");
  c.unique(vacations, "vacations");
  vacations.forEach((v, i) => {
    const p = `vacations[${i}]`;
    c.text(v?.label, `${p}.label`);
    c.text(v?.note, `${p}.note`);
    c.date(v?.start, `${p}.start`);
    c.date(v?.end, `${p}.end`);
    if (isDate(v?.start) && isDate(v?.end)) {
      if (v.end < v.start) c.fail(`${p}.end`, "End is before start");
      else if (toDays(v.end) - toDays(v.start) > 366) c.fail(`${p}.end`, "At most one year long");
    }
    if (!VACATION_STATUSES.includes(v?.status)) c.fail(`${p}.status`, VACATION_STATUSES.join(" or "));
    if (!VACATION_KINDS.includes(v?.kind)) c.fail(`${p}.kind`, `One of ${VACATION_KINDS.join(", ")}`);
    if (!validLinkId(v?.linkId)) c.fail(`${p}.linkId`, "Null or an id of at most 100 characters");
    if (v?.hoursPerDay !== null && (!finite(v?.hoursPerDay) || v.hoursPerDay < 0 || v.hoursPerDay > 24)) c.fail(`${p}.hoursPerDay`, "Null or 0-24");
    c.hours(v?.totalHours, `${p}.totalHours`, { allowNull: true });
    if (!v?.dayHours || typeof v.dayHours !== "object" || Array.isArray(v.dayHours)) c.fail(`${p}.dayHours`, "Must be an object");
    else Object.entries(v.dayHours).forEach(([day, hours]) => {
      if (!isDate(day) || (isDate(v.start) && isDate(v.end) && (day < v.start || day > v.end))) c.fail(`${p}.dayHours.${day}`, "Date inside the vacation");
      if (!finite(hours) || hours < 0 || hours > 24) c.fail(`${p}.dayHours.${day}`, "0-24 hours");
    });
  });
  const links = new Set();
  vacations.forEach((v, i) => {
    if (typeof v?.linkId !== "string") return;
    if (links.has(v.linkId)) c.fail(`vacations[${i}].linkId`, "Duplicate link");
    links.add(v.linkId);
  });
}

// Returns { ok, errors: [{ path, message }] }. Never throws.
export function validate(state) {
  const c = checker();
  const { errors, fail, text, hours, date, array, unique } = c;

  if (!state || typeof state !== "object") return { ok: false, errors: [{ path: "", message: "State must be an object" }] };
  if (state.schemaVersion !== SCHEMA_VERSION) fail("schemaVersion", `Must be ${SCHEMA_VERSION}`);
  const s = state.settings;
  if (!s || typeof s !== "object") {
    fail("settings", "Required");
  } else {
    hours(s.hoursPerYear, "settings.hoursPerYear");
    hours(s.capHours, "settings.capHours", { allowNull: true });
    if (!FREQUENCIES.includes(s.accrualFrequency)) fail("settings.accrualFrequency", `One of ${FREQUENCIES.join(", ")}`);
    if (!Number.isInteger(s.accrualDay) || s.accrualDay < 1 || s.accrualDay > 31) fail("settings.accrualDay", "Day 1-31");
    if (s.accrualFrequency === "biweekly") date(s.accrualAnchor, "settings.accrualAnchor");
    else if (s.accrualAnchor !== null && !isDate(s.accrualAnchor)) fail("settings.accrualAnchor", "Date or null");
    const rates = array(s.rateChanges, "settings.rateChanges");
    unique(rates, "settings.rateChanges");
    rates.forEach((rate, i) => {
      date(rate?.date, `settings.rateChanges[${i}].date`);
      hours(rate?.hoursPerYear, `settings.rateChanges[${i}].hoursPerYear`);
      hours(rate?.capHours, `settings.rateChanges[${i}].capHours`, { allowNull: true });
    });
    checkCalendar(s, c);
    hours(s.reserveHours, "settings.reserveHours");
    hours(s.nearCapHours, "settings.nearCapHours");
    if (typeof s.allowNegative !== "boolean") fail("settings.allowNegative", "true or false");
    if (!Number.isInteger(s.utilizationHorizonDays) || s.utilizationHorizonDays < 30 || s.utilizationHorizonDays > 1100)
      fail("settings.utilizationHorizonDays", "Whole days 30-1100");
    if (!Number.isInteger(s.staleCheckpointDays) || s.staleCheckpointDays < 1 || s.staleCheckpointDays > 1100)
      fail("settings.staleCheckpointDays", "Whole days 1-1100");
    if (!Number.isInteger(s.approvalReminderWeekdays) || s.approvalReminderWeekdays < 0 || s.approvalReminderWeekdays > 260)
      fail("settings.approvalReminderWeekdays", "Whole weekdays 0-260 (0 = off)");
  }

  const checkpoints = array(state.checkpoints, "checkpoints");
  unique(checkpoints, "checkpoints");
  checkpoints.forEach((item, i) => {
    date(item?.date, `checkpoints[${i}].date`);
    hours(item?.hours, `checkpoints[${i}].hours`, { min: -LIMITS.hours });
    text(item?.note, `checkpoints[${i}].note`);
  });
  const adjustments = array(state.adjustments, "adjustments");
  unique(adjustments, "adjustments");
  adjustments.forEach((item, i) => {
    date(item?.date, `adjustments[${i}].date`);
    hours(item?.hours, `adjustments[${i}].hours`, { min: -LIMITS.hours });
    text(item?.label, `adjustments[${i}].label`);
  });
  checkVacations(state.vacations, c);
  return { ok: errors.length === 0, errors };
}