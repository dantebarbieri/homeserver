// Calendar dates as "YYYY-MM-DD" strings and integer day numbers (days since
// 1970-01-01). No Date objects, so no timezone or DST surprises.

const DATE = /^(\d{4})-(\d{2})-(\d{2})$/;

// Supported range for stored and forecast dates. Arithmetic below also works
// outside it so edge-of-range helpers such as "the day before" never throw.
export const MIN_DATE = "1900-01-01";
export const MAX_DATE = "2200-12-31";

function calendarParts(value) {
  if (typeof value !== "string") return null;
  const match = DATE.exec(value);
  if (!match) return null;
  const [y, m, d] = match.slice(1).map(Number);
  return m >= 1 && m <= 12 && d >= 1 && d <= daysInMonth(y, m) ? [y, m, d] : null;
}

export function isDate(value) {
  return calendarParts(value) !== null && value >= MIN_DATE && value <= MAX_DATE;
}

export function clampDate(date) {
  return date < MIN_DATE ? MIN_DATE : date > MAX_DATE ? MAX_DATE : date;
}

export function isLeapYear(year) {
  return (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;
}

export function daysInMonth(year, month) {
  return [31, isLeapYear(year) ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1];
}

// Howard Hinnant's days_from_civil / civil_from_days.
export function toDays(date) {
  const valid = calendarParts(date);
  if (!valid) throw new RangeError(`Invalid date: ${date}`);
  let [y, m, d] = valid;
  y -= m <= 2 ? 1 : 0;
  const era = Math.floor(y / 400);
  const yoe = y - era * 400;
  const doy = Math.floor((153 * (m + (m > 2 ? -3 : 9)) + 2) / 5) + d - 1;
  const doe = yoe * 365 + Math.floor(yoe / 4) - Math.floor(yoe / 100) + doy;
  return era * 146097 + doe - 719468;
}

export function fromDays(days) {
  const z = days + 719468;
  const era = Math.floor(z / 146097);
  const doe = z - era * 146097;
  const yoe = Math.floor((doe - Math.floor(doe / 1460) + Math.floor(doe / 36524) - Math.floor(doe / 146096)) / 365);
  const doy = doe - (365 * yoe + Math.floor(yoe / 4) - Math.floor(yoe / 100));
  const mp = Math.floor((5 * doy + 2) / 153);
  const d = doy - Math.floor((153 * mp + 2) / 5) + 1;
  const m = mp + (mp < 10 ? 3 : -9);
  return makeDate(yoe + era * 400 + (m <= 2 ? 1 : 0), m, d);
}

export function addDays(date, count) {
  return fromDays(toDays(date) + count);
}

export function diffDays(from, to) {
  return toDays(to) - toDays(from);
}

// ISO weekday: 1 = Monday ... 7 = Sunday. 1970-01-01 was a Thursday.
export function weekday(date) {
  return ((((toDays(date) + 3) % 7) + 7) % 7) + 1;
}

export function parts(date) {
  const [year, month, day] = date.split("-").map(Number);
  return { year, month, day };
}

export function makeDate(year, month, day) {
  return `${String(year).padStart(4, "0")}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

export function endOfMonth(date) {
  const { year, month } = parts(date);
  return makeDate(year, month, daysInMonth(year, month));
}

export function endOfYear(date) {
  return makeDate(parts(date).year, 12, 31);
}

export function addMonths(date, count) {
  const { year, month, day } = parts(date);
  const index = year * 12 + (month - 1) + count;
  const y = Math.floor(index / 12);
  const m = index - y * 12 + 1;
  return makeDate(y, m, Math.min(day, daysInMonth(y, m)));
}

export function addYears(date, count) {
  return addMonths(date, count * 12);
}

// The nth ISO weekday of a month; n = -1 is the last one.
export function nthWeekday(year, month, isoWeekday, n) {
  if (n > 0) {
    const first = makeDate(year, month, 1);
    return addDays(first, ((isoWeekday - weekday(first) + 7) % 7) + (n - 1) * 7);
  }
  const last = makeDate(year, month, daysInMonth(year, month));
  return addDays(last, -((weekday(last) - isoWeekday + 7) % 7));
}

// Saturday holidays are observed Friday, Sunday holidays Monday.
export function observed(date) {
  const day = weekday(date);
  return day === 6 ? addDays(date, -1) : day === 7 ? addDays(date, 1) : date;
}
