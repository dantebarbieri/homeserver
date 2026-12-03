// Microsoft DTO tracker: schema and pure calculations, no I/O. See DTO.md.
// Imported directly (not through index.mjs) so its names stay separate from
// the PwC forecast.
import { MAX_DATE, addDays, addYears, daysInMonth, fromDays, isDate, isLeapYear, makeDate, nthWeekday, observed, parts, toDays, weekday } from "./dates.mjs";
import { holidayMap, vacationDays } from "./forecast.mjs";
import { checkCalendar, checkVacations, checker, holidaysFor, listOf, migrateVacation, newId, readDocument } from "./state.mjs";

export const DTO_SCHEMA_VERSION = 1;
// US salaried employees moved from accrued vacation to DTO on this date.
export const DTO_START = "2023-01-16";
export const DEFAULT_HIRE_DATE = "2022-08-01";

const MAX_YEAR = Number(MAX_DATE.slice(0, 4));
const round = (value) => {
  const result = Math.round((value + Number.EPSILON * Math.sign(value)) * 100) / 100;
  return Object.is(result, -0) ? 0 : result;
};
const yearLength = (year) => (isLeapYear(year) ? 366 : 365);

// Reported pre-DTO US vacation schedule: one more week after every sixth
// completed year. The 18-year tier is inferred. See docs/MICROSOFT-DTO.md.
export function defaultTiers() {
  return [[0, 120], [6, 160], [12, 200], [18, 240]].map(([afterYears, hoursPerYear]) => ({ id: newId("tier"), afterYears, hoursPerYear }));
}

// Estimated US Microsoft holidays: the ten on holidays.microsoft.com, with the
// weekend rules Microsoft has used (Saturday -> Friday, Sunday -> Monday). The
// Christmas pair follows the 2022, 2023 and 2027 calendars; see DTO.md.
// Juneteenth is not a Microsoft holiday.
export function dtoHolidayTemplate(year) {
  const day = weekday(makeDate(year, 12, 25));
  const [eveDay, eveName, xmasDay] = day === 6 ? [24, "Christmas Eve", 27]
    : day === 7 ? [23, "Christmas Eve", 26]
      : day === 1 ? [26, "Day after Christmas", 25]
        : [24, "Christmas Eve", 25];
  const thanksgiving = nthWeekday(year, 11, 4, 4);
  const named = [
    [observed(makeDate(year, 1, 1)), "New Year's Day"],
    [observed(makeDate(year + 1, 1, 1)), "New Year's Day"],
    [nthWeekday(year, 1, 1, 3), "Martin Luther King Jr. Day"],
    [nthWeekday(year, 2, 1, 3), "Presidents' Day"],
    [nthWeekday(year, 5, 1, -1), "Memorial Day"],
    [observed(makeDate(year, 7, 4)), "Independence Day"],
    [nthWeekday(year, 9, 1, 1), "Labor Day"],
    [thanksgiving, "Thanksgiving Day"],
    [addDays(thanksgiving, 1), "Day after Thanksgiving"],
    [makeDate(year, 12, eveDay), eveName],
    [makeDate(year, 12, xmasDay), "Christmas Day"],
  ];
  const seen = new Set();
  return named
    .filter(([date]) => date.startsWith(`${year}-`) && weekday(date) <= 5 && !seen.has(date) && seen.add(date))
    .sort(([a], [b]) => (a < b ? -1 : 1))
    .map(([date, name]) => ({ date, name, source: "template" }));
}

export function dtoHolidaysFor(settings, year) {
  return holidaysFor(settings, year, dtoHolidayTemplate);
}

export function dtoDefaultSettings(today) {
  const first = Math.min(parts(DEFAULT_HIRE_DATE).year, parts(today).year);
  const years = [];
  for (let year = first; year <= Math.min(MAX_YEAR, parts(today).year + 2); year += 1) years.push(year);
  return {
    hireDate: DEFAULT_HIRE_DATE,
    legacyTiers: defaultTiers(),
    legacyPersonalHours: 16,
    legacyCarryoverHours: null,
    hoursPerDay: 8,
    workdays: [1, 2, 3, 4, 5],
    holidays: years.flatMap(dtoHolidayTemplate),
    estimateHolidays: true,
    noHolidayYears: [],
  };
}

export function dtoDefaultState(today) {
  if (!isDate(today)) throw new RangeError("dtoDefaultState needs today as YYYY-MM-DD");
  return { schemaVersion: DTO_SCHEMA_VERSION, settings: dtoDefaultSettings(today), vacations: [] };
}

export function dtoMigrate(raw, today) {
  const state = readDocument(raw, DTO_SCHEMA_VERSION);
  if (state === null) return dtoDefaultState(today);
  const settings = { ...dtoDefaultSettings(today), ...(state.settings && typeof state.settings === "object" ? state.settings : {}) };
  // Retired settings: the fixed yearly goal and the choice of target.
  delete settings.goalHours;
  delete settings.primaryTarget;
  return {
    schemaVersion: DTO_SCHEMA_VERSION,
    settings: {
      ...settings,
      legacyTiers: listOf(settings.legacyTiers).map((item) => ({ ...item, id: item?.id ?? newId("tier") })),
      holidays: listOf(settings.holidays).map((item) => ({ source: "user", ...item })),
    },
    vacations: listOf(state.vacations).map(migrateVacation),
  };
}

// Returns { ok, errors: [{ path, message }] }. Never throws.
export function dtoValidate(state) {
  if (!state || typeof state !== "object") return { ok: false, errors: [{ path: "", message: "State must be an object" }] };
  const c = checker();
  if (state.schemaVersion !== DTO_SCHEMA_VERSION) c.fail("schemaVersion", `Must be ${DTO_SCHEMA_VERSION}`);
  const s = state.settings;
  if (!s || typeof s !== "object") c.fail("settings", "Required");
  else {
    c.date(s.hireDate, "settings.hireDate");
    const tiers = c.array(s.legacyTiers, "settings.legacyTiers");
    c.unique(tiers, "settings.legacyTiers");
    const after = new Set();
    tiers.forEach((tier, i) => {
      if (!Number.isInteger(tier?.afterYears) || tier.afterYears < 0 || tier.afterYears > 60) c.fail(`settings.legacyTiers[${i}].afterYears`, "Whole years 0-60");
      else if (after.has(tier.afterYears)) c.fail(`settings.legacyTiers[${i}].afterYears`, "Duplicate year");
      after.add(tier?.afterYears);
      c.hours(tier?.hoursPerYear, `settings.legacyTiers[${i}].hoursPerYear`);
    });
    if (Array.isArray(s.legacyTiers) && !after.has(0)) c.fail("settings.legacyTiers", "Needs a tier starting at 0 years");
    c.hours(s.legacyPersonalHours, "settings.legacyPersonalHours");
    c.hours(s.legacyCarryoverHours, "settings.legacyCarryoverHours", { allowNull: true });
    checkCalendar(s, c);
  }
  checkVacations(state.vacations, c);
  return { ok: c.errors.length === 0, errors: c.errors };
}

export function dtoHolidayMap(settings) {
  return holidayMap(settings, (year) => dtoHolidaysFor(settings, year));
}

// Hours a trip costs, day by day. Weekends and holidays cost nothing unless a
// per-day override says otherwise.
export function dtoTripDays(vacation, settings, holidays = dtoHolidayMap(settings)) {
  return vacationDays(vacation, settings, holidays);
}

// Anniversaries completed on `date` (0 before the first one).
export function completedYears(hireDate, date) {
  if (date < hireDate) return 0;
  let years = parts(date).year - parts(hireDate).year;
  if (addYears(hireDate, years) > date) years -= 1;
  return Math.max(0, years);
}

export function tierOn(settings, date) {
  const years = completedYears(settings.hireDate, date);
  return [...settings.legacyTiers].sort((a, b) => a.afterYears - b.afterYears)
    .reduce((best, tier) => (tier.afterYears <= years ? tier : best), { afterYears: 0, hoursPerYear: 0 });
}

// Old-policy vacation credits from the hire date through `through`: on the
// 15th and the last day of each month at the tier rate / 24. The pay period
// that contains the hire date is prorated by the days employed.
export function legacyCredits(settings, through) {
  const hire = settings.hireDate;
  const credits = [];
  if (through < hire) return credits;
  let { year, month } = parts(hire);
  for (;;) {
    for (const [first, last] of [[1, 15], [16, daysInMonth(year, month)]]) {
      const date = makeDate(year, month, last);
      if (date < hire) continue;
      if (date > through) return credits;
      const start = makeDate(year, month, first);
      const share = hire > start ? (toDays(date) - toDays(hire) + 1) / (last - first + 1) : 1;
      credits.push({ date, hours: (tierOn(settings, date).hoursPerYear / 24) * share });
    }
    month += 1;
    if (month > 12) { month = 1; year += 1; }
  }
}

// Days employed in a calendar year, from the hire date on.
function employedDays(hireDate, year) {
  const start = makeDate(year, 1, 1), end = makeDate(year, 12, 31);
  if (hireDate > end) return 0;
  return toDays(end) - toDays(hireDate > start ? hireDate : start) + 1;
}

function personalGrant(settings, year) {
  const days = employedDays(settings.hireDate, year);
  if (!days) return null;
  const date = settings.hireDate > makeDate(year, 1, 1) ? settings.hireDate : makeDate(year, 1, 1);
  return { date, hours: (settings.legacyPersonalHours * days) / yearLength(year) };
}

function policyFor(settings, year) {
  if (makeDate(year, 12, 31) < DTO_START) return "legacy";
  if (makeDate(year, 1, 1) >= DTO_START || settings.hireDate >= DTO_START) return "dto";
  return "mixed";
}

const tripName = (vacation) => vacation.label?.trim() || `Trip ${vacation.start}`;

// Day-by-day facts shared by the summary and the chart series.
function ledger(state, today) {
  const s = state.settings;
  const holidays = dtoHolidayMap(s);
  const hireYear = parts(s.hireDate).year;
  const todayYear = parts(today).year;
  const lastYear = Math.min(MAX_YEAR, Math.max(hireYear, todayYear + 1, ...state.vacations.map((v) => parts(v.end).year)));
  const usage = new Map();
  const covered = new Map();
  const trips = state.vacations.map((vacation) => {
    const cost = dtoTripDays(vacation, s, holidays);
    const years = {};
    let counted = 0, beforeHire = 0, estimatedHolidays = 0;
    for (const day of cost.days) {
      if (!covered.has(day.date)) covered.set(day.date, []);
      covered.get(day.date).push(vacation.id);
      if (day.holidayEstimated) estimatedHolidays += 1;
      if (!day.hours) continue;
      if (day.date < s.hireDate) { beforeHire += day.hours; continue; }
      const kind = day.date <= today ? "taken" : vacation.status;
      const entry = usage.get(day.date) ?? { taken: 0, booked: 0, tentative: 0 };
      entry[kind] += day.hours;
      usage.set(day.date, entry);
      const year = day.date.slice(0, 4);
      years[year] = round((years[year] ?? 0) + day.hours);
      counted += day.hours;
    }
    return {
      id: vacation.id, label: vacation.label, start: vacation.start, end: vacation.end, status: vacation.status,
      kind: vacation.kind, linkId: vacation.linkId ?? null, hours: round(counted), workdays: cost.workdays,
      years, beforeHireHours: round(beforeHire), estimatedHolidays,
      when: vacation.end <= today ? "past" : vacation.start <= today ? "now" : "future",
    };
  });
  const credits = new Map();
  for (const credit of legacyCredits(s, makeDate(lastYear, 12, 31))) credits.set(credit.date, credit.hours);
  const grants = new Map();
  for (let year = hireYear; year <= lastYear; year += 1) {
    const grant = personalGrant(s, year);
    if (grant) grants.set(grant.date, grant.hours);
  }
  return { holidays, hireYear, todayYear, lastYear, usage, covered, trips, credits, grants };
}

// Yearly totals against what the old policy would have given, the trailing
// 12 months, and the old policy's balance. See DTO.md for the output shape.
export function dtoSummary(state, { today } = {}) {
  if (!isDate(today)) throw new RangeError("dtoSummary needs today as YYYY-MM-DD");
  const check = dtoValidate(state);
  if (!check.ok) return { ok: false, errors: check.errors };
  const s = state.settings;
  const L = ledger(state, today);
  const rows = new Map();
  for (let year = L.hireYear; year <= L.lastYear; year += 1) {
    rows.set(year, {
      year, policy: policyFor(s, year), employedDays: employedDays(s.hireDate, year),
      legacyVacationHours: 0, legacyPersonalHours: personalGrant(s, year)?.hours ?? 0,
      takenHours: 0, bookedHours: 0, tentativeHours: 0, openWorkdays: 0,
    });
  }
  const first = toDays(makeDate(L.hireYear, 1, 1)), last = toDays(makeDate(L.lastYear, 12, 31)), todayN = toDays(today);
  for (let n = first; n <= last; n += 1) {
    const date = fromDays(n);
    const row = rows.get(parts(date).year);
    row.legacyVacationHours += L.credits.get(date) ?? 0;
    const used = L.usage.get(date);
    if (used) { row.takenHours += used.taken; row.bookedHours += used.booked; row.tentativeHours += used.tentative; }
    if (n > todayN && s.workdays.includes(weekday(date)) && !L.holidays.has(date) && !L.covered.has(date) && date >= s.hireDate) row.openWorkdays += 1;
  }
  const balance = legacyBalance(s, L, today);
  for (const [year, result] of balance.years) Object.assign(rows.get(year), result);
  const years = [...rows.values()].map((row) => {
    const legacyHours = row.legacyVacationHours + row.legacyPersonalHours;
    const planned = row.takenHours + row.bookedHours;
    const total = planned + row.tentativeHours;
    return {
      ...row,
      legacyVacationHours: round(row.legacyVacationHours), legacyPersonalHours: round(row.legacyPersonalHours),
      legacyHours: round(legacyHours),
      takenHours: round(row.takenHours), bookedHours: round(row.bookedHours), tentativeHours: round(row.tentativeHours),
      plannedHours: round(planned), totalHours: round(total),
      leftHours: round(Math.max(0, legacyHours - total)), leftWithoutTentativeHours: round(Math.max(0, legacyHours - planned)),
      overHours: round(Math.max(0, total - legacyHours)), openHours: round(row.openWorkdays * s.hoursPerDay),
      carriedInHours: round(row.carriedInHours), forfeitedHours: round(row.forfeitedHours),
      deficitHours: round(row.deficitHours), balanceEnd: round(row.balanceEnd),
      lowestBalance: row.lowestBalance && { date: row.lowestBalance.date, hours: round(row.lowestBalance.hours) },
    };
  });
  const current = years.find((row) => row.year === L.todayYear) ?? null;
  const pace = current && paceToDate(L, today);
  const trailing = trailingYear(s, L, today);
  const tiers = [...s.legacyTiers].sort((a, b) => a.afterYears - b.afterYears);
  const nextTier = tiers.map((tier) => ({ date: addYears(s.hireDate, tier.afterYears), hoursPerYear: tier.hoursPerYear, afterYears: tier.afterYears }))
    .find((tier) => tier.date > today && tier.afterYears > 0) ?? null;
  const tierToday = tierOn(s, today < s.hireDate ? s.hireDate : today);
  return {
    ok: true, today, hireDate: s.hireDate, hoursPerDay: s.hoursPerDay,
    years, current, pace, trailing,
    legacy: {
      tierToday: { afterYears: tierToday.afterYears, hoursPerYear: tierToday.hoursPerYear },
      nextTier, balanceToday: round(balance.today),
      carryoverHours: s.legacyCarryoverHours ?? tierToday.hoursPerYear,
    },
    trips: L.trips,
    warnings: warnings(state, L, today, current),
  };
}

// The old-policy balance, day by day from Jan 1 of the hire year. Each day
// adds its credits, then charges trip hours to personal hours first and
// vacation after. On Dec 31 personal hours lapse, vacation above the
// carryover limit is forfeited, and a negative balance is dropped rather
// than charged to next year, since DTO covered that time.
function legacyBalance(s, L, today) {
  const years = new Map(), todayN = toDays(today);
  let bank = 0, personal = 0, balanceToday = 0;
  for (let year = L.hireYear; year <= L.lastYear; year += 1) {
    const row = { carriedInHours: bank, forfeitedHours: 0, deficitHours: 0, balanceEnd: 0, lowestBalance: null };
    years.set(year, row);
    for (let n = toDays(makeDate(year, 1, 1)), end = toDays(makeDate(year, 12, 31)); n <= end; n += 1) {
      const date = fromDays(n);
      bank += L.credits.get(date) ?? 0;
      if (L.grants.has(date)) personal = L.grants.get(date);
      const used = L.usage.get(date);
      if (used) {
        const hours = used.taken + used.booked + used.tentative;
        const fromPersonal = Math.min(personal, hours);
        personal -= fromPersonal;
        bank -= hours - fromPersonal;
      }
      if (date >= s.hireDate && (row.lowestBalance === null || bank + personal < row.lowestBalance.hours)) {
        row.lowestBalance = { date, hours: bank + personal };
      }
      if (n === todayN) balanceToday = bank + personal;
    }
    const cap = s.legacyCarryoverHours ?? tierOn(s, makeDate(year, 12, 31)).hoursPerYear;
    row.forfeitedHours = personal + Math.max(0, bank - cap);
    row.deficitHours = Math.max(0, -bank);
    bank = Math.min(Math.max(bank, 0), cap);
    personal = 0;
    row.balanceEnd = bank;
  }
  return { years, today: balanceToday };
}

function paceToDate(L, today) {
  const start = makeDate(L.todayYear, 1, 1);
  let legacy = 0, taken = 0;
  for (const [date, hours] of L.credits) if (date >= start && date <= today) legacy += hours;
  for (const [date, hours] of L.grants) if (date >= start && date <= today) legacy += hours;
  for (const [date, used] of L.usage) if (date >= start && date <= today) taken += used.taken;
  return { legacyHours: round(legacy), takenHours: round(taken) };
}

// The 12 months ending today: hours taken against what the old policy would
// have credited over the same span.
function trailingYear(s, L, today) {
  const from = addDays(addYears(today, -1), 1);
  const start = from > s.hireDate ? from : s.hireDate;
  const days = today < start ? 0 : toDays(today) - toDays(start) + 1;
  const span = toDays(today) - toDays(from) + 1;
  let taken = 0, legacy = 0;
  for (const [date, used] of L.usage) if (date >= from && date <= today) taken += used.taken;
  for (const [date, hours] of L.credits) if (date >= from && date <= today) legacy += hours;
  return {
    from, to: today, takenHours: round(taken),
    legacyHours: round(legacy + (s.legacyPersonalHours * days) / span),
  };
}

function warnings(state, L, today, current) {
  const list = [];
  const byId = new Map(state.vacations.map((v) => [v.id, v]));
  for (const trip of L.trips) {
    const name = tripName(byId.get(trip.id));
    if (trip.status === "tentative" && trip.start <= today) {
      list.push({ severity: "warning", kind: "past-tentative", vacationId: trip.id,
        message: `${name} has started but is still tentative. Its past days count as taken. Mark it booked, or delete it if it didn't happen.` });
    }
    if (trip.beforeHireHours) {
      list.push({ severity: "warning", kind: "before-hire", vacationId: trip.id,
        message: `${trip.beforeHireHours} h of ${name} fall before your hire date and aren't counted.` });
    }
  }
  const sorted = [...state.vacations].sort((a, b) => (a.start < b.start ? -1 : a.start > b.start ? 1 : 0));
  for (let i = 0; i < sorted.length; i += 1) {
    for (let j = i + 1; j < sorted.length && sorted[j].start <= sorted[i].end; j += 1) {
      list.push({ severity: "warning", kind: "overlap", vacationIds: [sorted[i].id, sorted[j].id],
        message: `${tripName(sorted[i])} and ${tripName(sorted[j])} overlap, so shared days are counted twice.` });
    }
  }
  if (current && current.leftHours > current.openHours) {
    list.push({ severity: "critical", kind: "not-enough-days",
      message: `There aren't enough open workdays left in ${current.year} to take what the old policy would have given. You'd need ${current.leftHours} h but only ${current.openHours} h of workdays remain.` });
  }
  return list;
}

// Cumulative hours through each day of one year, for the chart. Taken stops
// at today; planned (booked) and possible (with tentative) start there.
// Legacy starts at the old-policy vacation carried into the year.
export function dtoYearSeries(state, year, { today } = {}) {
  if (!isDate(today)) throw new RangeError("dtoYearSeries needs today as YYYY-MM-DD");
  const L = ledger(state, today);
  const series = [];
  let taken = 0, planned = 0, possible = 0;
  let legacy = legacyBalance(state.settings, L, today).years.get(year)?.carriedInHours ?? 0;
  for (let n = toDays(makeDate(year, 1, 1)), end = toDays(makeDate(year, 12, 31)); n <= end; n += 1) {
    const date = fromDays(n);
    const used = L.usage.get(date) ?? { taken: 0, booked: 0, tentative: 0 };
    taken += used.taken;
    planned += used.taken + used.booked;
    possible += used.taken + used.booked + used.tentative;
    legacy += (L.credits.get(date) ?? 0) + (L.grants.get(date) ?? 0);
    const holiday = L.holidays.get(date) ?? null;
    series.push({
      date, taken: date <= today ? round(taken) : null,
      planned: date >= today ? round(planned) : null, possible: date >= today ? round(possible) : null,
      legacy: round(legacy),
      holiday, holidaySource: holiday === null ? null : L.holidays.source(date),
      trips: L.covered.get(date) ?? [],
    });
  }
  return series;
}
