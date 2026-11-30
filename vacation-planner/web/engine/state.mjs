// State schema: defaults, migration and validation. See CONTRACT.md.
import { addDays, isDate, makeDate, parts, toDays, weekday, daysInMonth } from "./dates.mjs";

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
    holidays: [year, year + 1, year + 2].flatMap(holidayTemplate),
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

function nthWeekday(year, month, isoWeekday, n) {
  if (n > 0) {
    const first = makeDate(year, month, 1);
    return addDays(first, ((isoWeekday - weekday(first) + 7) % 7) + (n - 1) * 7);
  }
  const last = makeDate(year, month, daysInMonth(year, month));
  return addDays(last, -((weekday(last) - isoWeekday + 7) % 7));
}

// Saturday holidays are observed Friday, Sunday holidays Monday.
function observed(date) {
  const day = weekday(date);
  return day === 6 ? addDays(date, -1) : day === 7 ? addDays(date, 1) : date;
}

// Holidays that apply to one calendar year. Stored holidays are authoritative up to the
// latest year that has any; later years get the template, marked source "estimate",
// unless estimateHolidays is false or the year is in noHolidayYears. An empty list
// means no holidays at all.
export function holidaysFor(settings, year) {
  const stored = settings.holidays.filter((holiday) => holiday.date.startsWith(`${year}-`));
  const latest = settings.holidays.reduce((max, holiday) => Math.max(max, Number(holiday.date.slice(0, 4))), -Infinity);
  if (!settings.holidays.length || year <= latest || !settings.estimateHolidays || settings.noHolidayYears.includes(year)) return stored;
  const prefix = `${year}-`;
  const byDate = new Map();
  for (const holiday of [...holidayTemplate(year), ...holidayTemplate(year + 1)]) {
    if (holiday.date.startsWith(prefix) && !byDate.has(holiday.date)) byDate.set(holiday.date, { ...holiday, source: "estimate" });
  }
  return [...byDate.values()].sort((a, b) => (a.date < b.date ? -1 : 1));
}

// Unverified template: common US firm holidays plus PwC's two week-long
// firmwide shutdowns (July week of Independence Day, Dec 24-31). PwC does not
// publish exact dates; users should replace these with the firm calendar.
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
  for (let day = 24; day <= 31; day += 1) named.push([makeDate(year, 12, day), "December firmwide shutdown"]);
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

function clone(value) {
  return value === undefined ? undefined : JSON.parse(JSON.stringify(value));
}

// Upgrades any stored document (or null) to the current schema, filling
// missing fields with defaults. Throws on documents from a newer app version.
export function migrate(raw, today) {
  if (raw === null || raw === undefined) return defaultState(today);
  if (typeof raw !== "object" || Array.isArray(raw)) throw new TypeError("State must be an object");
  const version = raw.schemaVersion ?? 0;
  if (!Number.isInteger(version) || version < 0) throw new TypeError("Invalid schemaVersion");
  if (version > SCHEMA_VERSION) throw new RangeError(`State schemaVersion ${version} is newer than this app (${SCHEMA_VERSION})`);
  const base = defaultState(today);
  const state = clone(raw);
  const settings = { ...base.settings, ...(state.settings && typeof state.settings === "object" ? state.settings : {}) };
  const list = (value) => (Array.isArray(value) ? value : []);
  return {
    schemaVersion: SCHEMA_VERSION,
    settings: {
      ...settings,
      rateChanges: list(settings.rateChanges).map((item) => ({ id: item?.id ?? newId("rate"), ...item })),
      holidays: list(settings.holidays).map((item) => ({ source: "user", ...item })),
    },
    checkpoints: list(state.checkpoints).map((item) => ({ id: item?.id ?? newId("checkpoint"), note: "", ...item })),
    adjustments: list(state.adjustments).map((item) => ({ id: item?.id ?? newId("adjustment"), label: "", ...item })),
    vacations: list(state.vacations).map((item) => ({
      id: item?.id ?? newId("vacation"), label: "", status: "booked", kind: "vacation",
      hoursPerDay: null, totalHours: null, dayHours: {}, note: "", ...item,
    })),
  };
}

// Returns { ok, errors: [{ path, message }] }. Never throws.
export function validate(state) {
  const errors = [];
  const fail = (path, message) => errors.push({ path, message });
  const text = (value, path, required = false) => {
    if (typeof value !== "string") fail(path, "Must be text");
    else if (value.length > LIMITS.text) fail(path, `At most ${LIMITS.text} characters`);
    else if (required && !value.trim()) fail(path, "Required");
  };
  const hours = (value, path, { min = 0, allowNull = false } = {}) => {
    if (value === null && allowNull) return;
    if (!finite(value)) fail(path, "Must be a number");
    else if (value < min || Math.abs(value) > LIMITS.hours) fail(path, `Must be between ${min} and ${LIMITS.hours}`);
  };
  const date = (value, path) => isDate(value) || fail(path, "Must be a date (YYYY-MM-DD)");
  const array = (value, path) => {
    if (!Array.isArray(value)) { fail(path, "Must be a list"); return []; }
    if (value.length > LIMITS.items) fail(path, `At most ${LIMITS.items} entries`);
    return value;
  };
  const unique = (items, path) => {
    const ids = new Set();
    items.forEach((item, index) => {
      if (typeof item?.id !== "string" || !item.id || item.id.length > 100) fail(`${path}[${index}].id`, "Missing id");
      else if (ids.has(item.id)) fail(`${path}[${index}].id`, "Duplicate id");
      else ids.add(item.id);
    });
  };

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
    if (!finite(s.hoursPerDay) || s.hoursPerDay <= 0 || s.hoursPerDay > 24) fail("settings.hoursPerDay", "Between 0 and 24");
    if (!Array.isArray(s.workdays) || !s.workdays.length || s.workdays.some((d) => !Number.isInteger(d) || d < 1 || d > 7)
        || new Set(s.workdays).size !== s.workdays.length) fail("settings.workdays", "ISO weekdays 1 (Mon) to 7 (Sun)");
    const holidays = array(s.holidays, "settings.holidays");
    const holidayDates = new Set();
    holidays.forEach((holiday, i) => {
      date(holiday?.date, `settings.holidays[${i}].date`);
      if (holidayDates.has(holiday?.date)) fail(`settings.holidays[${i}].date`, "Duplicate date");
      holidayDates.add(holiday?.date);
      text(holiday?.name, `settings.holidays[${i}].name`);
      if (!HOLIDAY_SOURCES.includes(holiday?.source)) fail(`settings.holidays[${i}].source`, "template or user");
    });
    if (typeof s.estimateHolidays !== "boolean") fail("settings.estimateHolidays", "true or false");
    if (!Array.isArray(s.noHolidayYears) || s.noHolidayYears.some((y) => !Number.isInteger(y) || y < 1900 || y > 2200)
        || new Set(s.noHolidayYears).size !== s.noHolidayYears.length) fail("settings.noHolidayYears", "Distinct years 1900-2200");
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
  const vacations = array(state.vacations, "vacations");
  unique(vacations, "vacations");
  vacations.forEach((v, i) => {
    const p = `vacations[${i}]`;
    text(v?.label, `${p}.label`);
    text(v?.note, `${p}.note`);
    date(v?.start, `${p}.start`);
    date(v?.end, `${p}.end`);
    if (isDate(v?.start) && isDate(v?.end)) {
      if (v.end < v.start) fail(`${p}.end`, "End is before start");
      else if (toDays(v.end) - toDays(v.start) > 366) fail(`${p}.end`, "At most one year long");
    }
    if (!VACATION_STATUSES.includes(v?.status)) fail(`${p}.status`, VACATION_STATUSES.join(" or "));
    if (!VACATION_KINDS.includes(v?.kind)) fail(`${p}.kind`, `One of ${VACATION_KINDS.join(", ")}`);
    if (v?.hoursPerDay !== null && (!finite(v?.hoursPerDay) || v.hoursPerDay < 0 || v.hoursPerDay > 24)) fail(`${p}.hoursPerDay`, "Null or 0-24");
    hours(v?.totalHours, `${p}.totalHours`, { allowNull: true });
    if (!v?.dayHours || typeof v.dayHours !== "object" || Array.isArray(v.dayHours)) fail(`${p}.dayHours`, "Must be an object");
    else Object.entries(v.dayHours).forEach(([day, value]) => {
      if (!isDate(day) || (isDate(v.start) && isDate(v.end) && (day < v.start || day > v.end))) fail(`${p}.dayHours.${day}`, "Date inside the vacation");
      if (!finite(value) || value < 0 || value > 24) fail(`${p}.dayHours.${day}`, "0-24 hours");
    });
  });
  return { ok: errors.length === 0, errors };
}
