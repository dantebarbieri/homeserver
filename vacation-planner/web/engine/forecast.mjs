// PTO forecast: pure functions, no I/O. See CONTRACT.md for the output shape.
import { MAX_DATE, MIN_DATE, addDays, addYears, clampDate, diffDays, daysInMonth, endOfYear, isDate, makeDate, parts, toDays, weekday } from "./dates.mjs";
import { holidaysFor, validate } from "./state.mjs";

const MAX_DAYS = 4000;
const SEVERITY = { critical: 0, warning: 1, info: 2 };

const round = (value, digits = 4) => {
  const factor = 10 ** digits;
  const result = Math.round((value + Number.EPSILON * Math.sign(value)) * factor) / factor;
  return Object.is(result, -0) ? 0 : result;
};
const r2 = (value) => (value === null || value === undefined ? value : round(value, 2));
const fmt = (hours) => `${r2(hours)} h`;
// Simulation keeps 9 digits; cap comparisons tolerate float drift (e.g. 24 x 176/24 = 175.999999992).
const fine = (value) => round(value, 9);
const EPS = 1e-6;
const ceil2 = (value) => (value <= 0 ? 0 : Math.ceil(round(value * 100, 6)) / 100);
const floor2 = (value) => (value <= 0 ? 0 : Math.floor(round(value * 100, 6)) / 100);

function sortedRates(settings) {
  return [...settings.rateChanges].sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));
}

// Effective { hoursPerYear, capHours } on a date, after any rate changes.
export function rateOn(settings, date, rates = sortedRates(settings)) {
  let current = { hoursPerYear: settings.hoursPerYear, capHours: settings.capHours };
  for (const rate of rates) {
    if (rate.date > date) break;
    current = { hoursPerYear: rate.hoursPerYear, capHours: rate.capHours };
  }
  return current;
}

function periodsPerYear(frequency) {
  return { semimonthly: 24, monthly: 12, "first-friday": 12, biweekly: 26 }[frequency];
}

function isAccrualDay(settings, date) {
  const { year, month, day } = parts(date);
  const last = daysInMonth(year, month);
  if (settings.accrualFrequency === "semimonthly") return day === 15 || day === last;
  if (settings.accrualFrequency === "monthly") return day === Math.min(settings.accrualDay, last);
  if (settings.accrualFrequency === "first-friday") return day <= 7 && weekday(date) === 5;
  const offset = toDays(date) - toDays(settings.accrualAnchor);
  return ((offset % 14) + 14) % 14 === 0;
}

// Accrual credits strictly after `after` and on or before `through`.
export function accrualSchedule(settings, after, through) {
  const rates = sortedRates(settings);
  const result = [];
  const end = toDays(through);
  for (let n = toDays(after) + 1, date = addDays(after, 1); n <= end; n += 1, date = addDays(date, 1)) {
    if (!isAccrualDay(settings, date)) continue;
    const { hoursPerYear, capHours } = rateOn(settings, date, rates);
    result.push({ date, hours: fine(hoursPerYear / periodsPerYear(settings.accrualFrequency)), capHours });
  }
  return result;
}

// Date -> name, filled one year at a time (stored, or estimated from the template).
// `forYear` lets another calendar (Microsoft) supply its own holidays.
export function holidayMap(settings, forYear = (year) => holidaysFor(settings, year)) {
  const names = new Map();
  const loaded = new Set();
  const load = (date) => {
    const year = Number(date.slice(0, 4));
    if (loaded.has(year)) return;
    loaded.add(year);
    for (const holiday of forYear(year)) names.set(holiday.date, holiday);
  };
  return {
    get: (date) => { load(date); return names.get(date)?.name; },
    has: (date) => { load(date); return names.has(date); },
    estimated: (date) => { load(date); return names.get(date)?.source === "estimate"; },
    source: (date) => { load(date); return names.get(date)?.source ?? null; },
  };
}

// Hours a vacation draws from PTO, day by day. Weekends (non-workdays) and
// holidays cost nothing unless a per-day override says otherwise; a manual
// totalHours overrides everything and is spread evenly over the workdays.
export function vacationDays(vacation, settings, holidays = holidayMap(settings)) {
  const perDay = vacation.hoursPerDay ?? settings.hoursPerDay;
  const days = [];
  for (let date = vacation.start; date <= vacation.end; date = addDays(date, 1)) {
    const holiday = holidays.get(date) ?? null;
    const workday = settings.workdays.includes(weekday(date)) && holiday === null;
    const override = Object.hasOwn(vacation.dayHours ?? {}, date) ? vacation.dayHours[date] : null;
    days.push({ date, workday, holiday, holidayEstimated: holiday !== null && holidays.estimated(date),
      override: override !== null, hours: override ?? (workday ? perDay : 0) });
  }
  if (vacation.totalHours !== null && vacation.totalHours !== undefined) {
    const targets = days.filter((day) => day.workday);
    const spread = targets.length ? targets : [days[0]];
    days.forEach((day) => { day.hours = 0; day.override = false; });
    let remaining = vacation.totalHours;
    spread.forEach((day, index) => {
      const share = index === spread.length - 1 ? remaining : round(vacation.totalHours / spread.length);
      day.hours = round(share);
      remaining = round(remaining - day.hours);
    });
  }
  return {
    hours: round(days.reduce((sum, day) => sum + day.hours, 0)),
    workdays: days.filter((day) => day.workday).length,
    days,
  };
}

// Latest checkpoint on or before `today`; later-dated ones only count once their date arrives.
function latestCheckpoint(checkpoints, today) {
  let best = null;
  for (const checkpoint of checkpoints) {
    if (checkpoint.date <= today && (!best || checkpoint.date >= best.date)) best = checkpoint;
  }
  return best;
}

function defaultThrough(state, today) {
  // End of the year after next: always at least two years ahead.
  let through = endOfYear(addYears(today, 2));
  for (const vacation of state.vacations) {
    const after = addDays(vacation.end, 31);
    if (after > through) through = after;
  }
  return clampDate(through);
}

const vacationName = (vacation) => vacation.label?.trim() || `Vacation ${vacation.start}`;

// Holiday blocks (holidays joined across non-workdays) whose first holiday on/after today
// is within through, with the surrounding run of days off. See CONTRACT.md "Holiday key dates".
function holidayKeyDates(settings, holidays, today, through) {
  const workday = (date) => settings.workdays.includes(weekday(date)) && !holidays.has(date);
  const off = (date) => !workday(date);
  const inRange = (date) => date >= MIN_DATE && date <= MAX_DATE;
  const offRun = (start, end) => {
    while (inRange(addDays(start, -1)) && off(addDays(start, -1))) start = addDays(start, -1);
    while (inRange(addDays(end, 1)) && off(addDays(end, 1))) end = addDays(end, 1);
    return { start, end };
  };
  // Start the scan early enough to find a block already in progress.
  let date = today;
  while (inRange(addDays(date, -1)) && off(addDays(date, -1))) date = addDays(date, -1);
  const result = [];
  for (; date <= through; date = addDays(date, 1)) {
    if (!holidays.has(date)) continue;
    const dates = [date];
    let end = date;
    for (let next = addDays(end, 1); inRange(next) && off(next); next = addDays(next, 1)) {
      if (holidays.has(next)) { dates.push(next); end = next; }
    }
    date = end;
    const first = dates.find((d) => d >= today);
    if (!first || first > through) continue;
    const counts = new Map();
    for (const d of dates) counts.set(holidays.get(d), (counts.get(holidays.get(d)) ?? 0) + 1);
    const names = [...counts.keys()];
    const label = names.reduce((best, name) => (counts.get(name) > counts.get(best) ? name : best), names[0]);
    const run = offRun(dates[0], end);
    result.push({
      date: first, kind: "holiday", label, vacationId: null, names, end,
      estimated: dates.some((d) => holidays.estimated(d)),
      sources: [...new Set(dates.map((d) => holidays.source(d)))],
      offStart: run.start, offEnd: run.end, daysOff: diffDays(run.start, run.end) + 1,
    });
  }
  return result;
}

// Every holiday (stored or estimated) in the calendar years from..through.
function holidayList(settings, from, through) {
  const years = [];
  for (let year = Number(from.slice(0, 4)); year <= Number(through.slice(0, 4)); year += 1) years.push(year);
  return years.flatMap((year) => holidaysFor(settings, year));
}

/**
 * forecast(state, { today, through?, includeTentative? }) -> see CONTRACT.md.
 * `today` is the caller's local date; the engine never reads the clock.
 */
export function forecast(state, options = {}) {
  const { today } = options;
  if (!isDate(today)) throw new RangeError("forecast needs options.today as YYYY-MM-DD");
  const check = validate(state);
  if (!check.ok) return { ok: false, errors: check.errors };
  const includeTentative = options.includeTentative ?? true;
  const { settings } = state;
  const holidays = holidayMap(settings);
  const warnings = [];
  const warn = (warning) => warnings.push({ date: null, vacationId: null, ...warning });

  const latest = latestCheckpoint(state.checkpoints, today);
  const futureCheckpoints = state.checkpoints.filter((checkpoint) => checkpoint.date > today)
    .sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));
  const anchor = latest
    ? { id: latest.id, date: latest.date, hours: latest.hours, implicit: false }
    : { id: null, date: today, hours: 0, implicit: true };
  let through = options.through ?? defaultThrough(state, today);
  if (!isDate(through)) throw new RangeError("options.through must be YYYY-MM-DD");
  if (through < today) through = today;
  // The anchor is never after today; clamping from today keeps today simulated for old checkpoints.
  if (toDays(through) - toDays(today) > MAX_DAYS) through = clampDate(addDays(today, MAX_DAYS));

  // Per-date inputs after the anchor (the checkpoint already reflects its own day).
  const usage = new Map();
  const vacations = state.vacations
    .filter((vacation) => includeTentative || vacation.status === "booked")
    .map((vacation) => {
      const detail = vacationDays(vacation, settings, holidays);
      let countedHours = 0;
      for (const day of detail.days) {
        if (day.date <= anchor.date || day.date > through || day.hours === 0) continue;
        const entry = usage.get(day.date) ?? [];
        entry.push({ vacationId: vacation.id, hours: day.hours });
        usage.set(day.date, entry);
        countedHours += day.hours;
      }
      return { vacation, detail, countedHours: round(countedHours) };
    });
  const adjustments = new Map();
  for (const adjustment of state.adjustments) {
    if (adjustment.date <= anchor.date || adjustment.date > through) continue;
    adjustments.set(adjustment.date, [...(adjustments.get(adjustment.date) ?? []), adjustment]);
  }
  const accruals = new Map(accrualSchedule(settings, anchor.date, through).map((item) => [item.date, item]));

  // Daily simulation. Order within a day: adjustments, usage, then accrual,
  // so time taken before a pay date makes room under the cap.
  const series = [{ date: anchor.date, balance: r2(anchor.hours), accrued: 0, used: 0, adjusted: 0, forfeited: 0,
    cap: rateOn(settings, anchor.date).capHours }];
  const events = [];
  const byDate = new Map([[anchor.date, series[0]]]);
  const raw = new Map([[anchor.date, { balance: anchor.hours, before: anchor.hours, accrual: 0, forfeited: 0 }]]);
  let balance = anchor.hours;
  for (let date = addDays(anchor.date, 1); date <= through; date = addDays(date, 1)) {
    const day = { date, balance: 0, accrued: 0, used: 0, adjusted: 0, forfeited: 0, cap: rateOn(settings, date).capHours };
    for (const adjustment of adjustments.get(date) ?? []) {
      balance = fine(balance + adjustment.hours);
      day.adjusted = fine(day.adjusted + adjustment.hours);
      events.push({ type: "adjustment", date, hours: r2(adjustment.hours), adjustmentId: adjustment.id, label: adjustment.label });
    }
    for (const use of usage.get(date) ?? []) {
      balance = fine(balance - use.hours);
      day.used = fine(day.used + use.hours);
    }
    const before = balance;
    const accrual = accruals.get(date);
    if (accrual) {
      const room = accrual.capHours === null ? Infinity : Math.max(0, accrual.capHours - balance);
      const credited = accrual.hours <= room + EPS ? accrual.hours : room < EPS ? 0 : fine(room);
      const forfeited = fine(accrual.hours - credited);
      balance = fine(balance + credited);
      if (accrual.capHours !== null && Math.abs(balance - accrual.capHours) < EPS) balance = accrual.capHours;
      day.accrued = credited;
      day.forfeited = forfeited;
      events.push({ type: "accrual", date, hours: r2(accrual.hours), credited: r2(credited), forfeited: r2(forfeited) });
      if (forfeited > EPS) events.push({ type: "forfeit", date, hours: r2(forfeited) });
    }
    day.balance = balance;
    raw.set(date, { balance, before, accrual: accrual?.hours ?? 0, forfeited: day.forfeited });
    series.push(day);
    byDate.set(date, day);
  }
  for (const item of series) {
    item.balance = r2(item.balance); item.accrued = r2(item.accrued); item.used = r2(item.used);
    item.adjusted = r2(item.adjusted); item.forfeited = r2(item.forfeited);
  }
  const balanceAt = (date) => (byDate.has(date) ? byDate.get(date).balance : date < anchor.date ? null : series.at(-1).balance);

  // Per-vacation results and the warnings they cause.
  const vacationResults = vacations.map(({ vacation, detail, countedHours }) => {
    const counted = detail.days.filter((day) => day.date > anchor.date && day.date <= through);
    const minimum = counted.reduce((min, day) => {
      const value = byDate.get(day.date)?.balance;
      return value !== undefined && (min === null || value < min.balance) ? { date: day.date, balance: value } : min;
    }, null);
    const before = addDays(vacation.start, -1);
    const result = {
      id: vacation.id, label: vacation.label, status: vacation.status, kind: vacation.kind,
      start: vacation.start, end: vacation.end, hours: r2(detail.hours), countedHours: r2(countedHours),
      workdays: detail.workdays,
      balanceBefore: before >= anchor.date && before <= through ? balanceAt(before) : null,
      balanceAfter: vacation.end >= anchor.date && vacation.end <= through ? balanceAt(vacation.end) : null,
      minBalance: minimum?.balance ?? null,
      days: detail.days.map((day) => ({ ...day, hours: r2(day.hours) })),
    };
    const name = vacationName(vacation);
    const tentative = vacation.status === "tentative" ? " (tentative)" : "";
    if (detail.hours === 0) {
      warn({ id: `vacation-no-hours:${vacation.id}`, kind: "vacation-no-hours", severity: "info", date: vacation.start,
        vacationId: vacation.id, message: `${name} falls on weekends or holidays and uses no PTO.` });
    } else if (vacation.start <= anchor.date && vacation.end > anchor.date) {
      warn({ id: `vacation-partly-counted:${vacation.id}`, kind: "vacation-partly-counted", severity: "info",
        date: vacation.start, vacationId: vacation.id,
        message: `${name} started before your ${anchor.date} balance; only later days (${fmt(countedHours)}) are deducted.` });
    }
    if (minimum && minimum.balance < 0) {
      warn({ id: `negative-balance:${vacation.id}`, kind: "negative-balance", severity: settings.allowNegative ? "warning" : "critical",
        date: minimum.date, vacationId: vacation.id, hours: minimum.balance,
        message: `${name}${tentative} takes the balance to ${fmt(minimum.balance)} on ${minimum.date}.` });
    } else if (minimum && settings.reserveHours > 0 && minimum.balance < settings.reserveHours) {
      warn({ id: `below-reserve:${vacation.id}`, kind: "below-reserve", severity: "warning", date: minimum.date,
        vacationId: vacation.id, hours: minimum.balance,
        message: `${name}${tentative} leaves ${fmt(minimum.balance)}, below your ${fmt(settings.reserveHours)} reserve.` });
    }
    return result;
  });

  // Overlapping vacations would double-count the same days.
  const sorted = [...vacations].sort((a, b) => (a.vacation.start < b.vacation.start ? -1 : 1));
  for (let i = 0; i < sorted.length; i += 1) {
    for (let j = i + 1; j < sorted.length && sorted[j].vacation.start <= sorted[i].vacation.end; j += 1) {
      const [a, b] = [sorted[i].vacation, sorted[j].vacation];
      warn({ id: `vacation-overlap:${[a.id, b.id].sort().join("+")}`, kind: "vacation-overlap", severity: "warning",
        date: b.start, vacationId: b.id, otherVacationId: a.id,
        message: `${vacationName(b)} overlaps ${vacationName(a)}; shared days are counted twice.` });
    }
  }

  // Long absences: back-to-back vacations separated only by weekends or holidays count as one.
  // The threshold is the household's experience of needing partner approval, not published policy.
  if (settings.approvalReminderWeekdays > 0) {
    const isWorkday = (date) => settings.workdays.includes(weekday(date));
    const offOnly = (from, to) => {
      for (let date = from; date <= to; date = addDays(date, 1)) if (isWorkday(date) && !holidays.has(date)) return false;
      return true;
    };
    const blocks = [];
    for (const { vacation } of sorted) {
      const last = blocks.at(-1);
      if (last && (vacation.start <= addDays(last.end, 1) || offOnly(addDays(last.end, 1), addDays(vacation.start, -1)))) {
        last.items.push(vacation);
        if (vacation.end > last.end) last.end = vacation.end;
      } else {
        blocks.push({ start: vacation.start, end: vacation.end, items: [vacation] });
      }
    }
    for (const block of blocks) {
      if (block.end < today) continue;
      let weekdays = 0;
      for (let date = block.start; date <= block.end; date = addDays(date, 1)) if (isWorkday(date)) weekdays += 1;
      if (weekdays < settings.approvalReminderWeekdays) continue;
      const first = block.items[0];
      warn({ id: `long-absence:${first.id}`, kind: "long-absence", severity: "info", date: block.start, vacationId: first.id,
        vacationIds: block.items.map((v) => v.id), start: block.start, end: block.end, weekdays,
        message: `${block.items.map(vacationName).join(" + ")} is ${weekdays} weekdays away (${block.start} to ${block.end}). ` +
          `Absences this long have needed partner approval before; check with your team.` });
    }
  }

  // Negative balance not caused by a vacation (e.g. a negative adjustment).
  if (!warnings.some((w) => w.kind === "negative-balance")) {
    const negative = series.reduce((low, day) => (day.date > anchor.date && day.balance < 0 && (!low || day.balance < low.balance) ? day : low), null);
    if (negative) {
      warn({ id: `negative-balance:${negative.date}`, kind: "negative-balance", severity: settings.allowNegative ? "warning" : "critical",
        date: negative.date, hours: negative.balance, message: `Balance goes negative (${fmt(negative.balance)}) on ${negative.date}.` });
    }
  }

  // Cap: forfeiture from today on, and approach.
  const future = series.filter((day) => day.date >= today);
  const forfeitDays = future.filter((day) => raw.get(day.date).forfeited > EPS);
  const forfeitedHours = r2(forfeitDays.reduce((sum, day) => sum + raw.get(day.date).forfeited, 0));
  const firstForfeitDate = forfeitDays[0]?.date ?? null;
  // Unrounded balances: 175.996 is not at a 176 cap even though it displays as 176.
  const capReached = future.find((day) => day.cap !== null && raw.get(day.date).balance >= day.cap - EPS);
  // First day at or below 0, unrounded; meaningless when today's 0 h is only assumed.
  const zeroReached = anchor.implicit ? null : future.find((day) => raw.get(day.date).balance <= EPS) ?? null;
  const nearCap = future.find((day) => day.cap !== null && raw.get(day.date).balance >= day.cap - settings.nearCapHours - EPS);
  if (forfeitedHours > 0) {
    const useBy = addDays(firstForfeitDate, -1) >= today ? addDays(firstForfeitDate, -1) : today;
    // The first run of consecutive capped accruals. Taking its loss before it starts saves
    // exactly that much and leaves the balance after the run unchanged.
    const accrualEvents = events.filter((event) => event.type === "accrual" && event.date >= firstForfeitDate);
    let firstLossHours = 0;
    let firstLossEnd = firstForfeitDate;
    for (const event of accrualEvents) {
      if (event.forfeited <= 0) break;
      firstLossHours += event.forfeited;
      firstLossEnd = event.date;
    }
    firstLossHours = r2(firstLossHours);
    // Advice targets the next capped credit only. Saving it needs enough room under the cap
    // before it posts, which includes any balance already above the cap (e.g. an adjustment).
    // Computed unrounded, then rounded up so taking the figure really keeps the whole credit.
    const lossDay = byDate.get(firstForfeitDate);
    const loss = raw.get(firstForfeitDate);
    const nextLossHours = r2(loss.forfeited);
    const aboveCapHours = ceil2(loss.before - lossDay.cap);
    const roomNeededHours = ceil2(loss.before + loss.accrual - lossDay.cap);
    const available = floor2((raw.get(useBy) ?? raw.get(series.at(-1).date)).balance);
    const suggestedHours = Math.min(roomNeededHours, available);
    warn({ id: "cap-forfeit", kind: "cap-forfeit", severity: "warning", date: firstForfeitDate, hours: forfeitedHours,
      firstLossHours, firstLossEnd, useBy, suggestedHours, nextLossHours, roomNeededHours, aboveCapHours,
      message: `${fmt(forfeitedHours)} lost at the cap through ${through}. ` +
        `The ${firstForfeitDate} credit loses ${fmt(nextLossHours)}; ` +
        (suggestedHours < roomNeededHours
          ? `keeping it needs ${fmt(roomNeededHours)} off by ${useBy}, more than the ${fmt(suggestedHours)} available.`
          : `taking ${fmt(roomNeededHours)} off by ${useBy} keeps it` +
            (aboveCapHours > 0 ? ` (the balance is ${fmt(aboveCapHours)} over the cap).` : ".")) });
  } else if (nearCap) {
    warn({ id: "near-cap", kind: "near-cap", severity: "info", date: nearCap.date, hours: nearCap.balance,
      message: `Balance reaches ${fmt(nearCap.balance)} on ${nearCap.date}, within ${fmt(settings.nearCapHours)} of the ${fmt(nearCap.cap)} cap.` });
  }

  // Under-utilization: planned use vs. accrual over the next N days, measured
  // from today regardless of the forecast window.
  const horizonEnd = clampDate(addDays(today, settings.utilizationHorizonDays - 1));
  const horizonDays = toDays(horizonEnd) - toDays(today) + 1;
  const horizonAccrual = round(accrualSchedule(settings, addDays(today, -1), horizonEnd).reduce((sum, item) => sum + item.hours, 0));
  let horizonPlanned = 0;
  for (const { detail } of vacations) {
    for (const day of detail.days) if (day.date >= today && day.date <= horizonEnd) horizonPlanned += day.hours;
  }
  horizonPlanned = round(horizonPlanned);
  const shortfall = round(horizonAccrual - horizonPlanned);
  if (shortfall >= settings.hoursPerDay) {
    warn({ id: "under-utilization", kind: "under-utilization", severity: forfeitedHours > 0 ? "warning" : "info", date: horizonEnd,
      hours: r2(shortfall), plannedHours: r2(horizonPlanned), accruedHours: r2(horizonAccrual),
      message: `Next ${horizonDays} days: ${fmt(horizonPlanned)} planned vs ${fmt(horizonAccrual)} earned. ${fmt(shortfall)} unplanned.` });
  }

  // Checkpoint freshness.
  if (anchor.implicit) {
    warn({ id: "no-checkpoint", kind: "no-checkpoint", severity: "warning", date: today,
      message: futureCheckpoints.length
        ? `No balance entered on or before today (it assumes 0 h today). Enter today's balance.`
        : "Enter your current balance to start the forecast (it assumes 0 h today)." });
  } else if (toDays(today) - toDays(anchor.date) > settings.staleCheckpointDays) {
    warn({ id: "stale-checkpoint", kind: "stale-checkpoint", severity: "info", date: anchor.date,
      message: `Balance last entered ${anchor.date}. Update it from your latest statement.` });
  }
  if (futureCheckpoints.length) {
    const next = futureCheckpoints[0];
    warn({ id: "checkpoint-in-future", kind: "checkpoint-in-future", severity: "info", date: next.date,
      checkpointId: next.id, count: futureCheckpoints.length,
      message: `Balance dated ${next.date} is after today and is ignored until then.` });
  }

  warnings.sort((a, b) => SEVERITY[a.severity] - SEVERITY[b.severity] || String(a.date ?? "").localeCompare(String(b.date ?? "")) || a.id.localeCompare(b.id));

  // Summary.
  const todayDay = byDate.get(today);
  const sinceAnchor = series.filter((day) => day.date > anchor.date && day.date <= today);
  const nextAccrual = accrualSchedule(settings, today, clampDate(addDays(today, 40)))[0] ?? null;
  const yearEnds = [];
  for (let year = parts(today).year; makeDate(year, 12, 31) <= through; year += 1) yearEnds.push(makeDate(year, 12, 31));
  const keyDates = [
    { date: today, kind: "today", label: "Today", vacationId: null },
    ...(zeroReached ? [{ date: zeroReached.date, kind: "zero-reached", label: zeroReached.date !== today ? "Reaches 0" : raw.get(today).balance < -EPS ? "Below 0" : "At 0", vacationId: null }] : []),
    ...vacationResults.flatMap((v) => [
      { date: addDays(v.start, -1), kind: "vacation-start", label: `Before ${vacationName(v)}`, vacationId: v.id },
      { date: v.end, kind: "vacation-end", label: `After ${vacationName(v)}`, vacationId: v.id },
    ]),
    ...yearEnds.map((date) => ({ date, kind: "year-end", label: `End of ${date.slice(0, 4)}`, vacationId: null })),
    ...(capReached ? [{ date: capReached.date, kind: "cap-reached", label: capReached.date === today ? "At the cap" : "Reaches the cap", vacationId: null }] : []),
    { date: through, kind: "through", label: "End of forecast", vacationId: null },
    ...holidayKeyDates(settings, holidays, today, through),
  ]
    .filter((item) => item.date >= today && item.date <= through)
    .sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0))
    .map((item) => ({ ...item, balance: balanceAt(item.date) }));
  const extreme = (pick) => future.reduce((best, day) => (!best || pick(day.balance, best.balance) ? day : best), null);
  const min = extreme((a, b) => a < b);
  const max = extreme((a, b) => a > b);
  const plannedFuture = (status) => r2(vacations.filter(({ vacation }) => !status || vacation.status === status)
    .reduce((sum, { detail }) => sum + detail.days.filter((d) => d.date >= today && d.date <= through).reduce((s, d) => s + d.hours, 0), 0));
  const rate = rateOn(settings, today);

  return {
    ok: true,
    today,
    through,
    anchor,
    series,
    events,
    vacations: vacationResults,
    holidays: holidayList(settings, anchor.date, through),
    warnings,
    summary: {
      balanceToday: todayDay.balance,
      capToday: rate.capHours,
      hoursPerYear: rate.hoursPerYear,
      roomUnderCap: rate.capHours === null ? null : r2(rate.capHours - todayDay.balance),
      accruedSinceAnchor: r2(sinceAnchor.reduce((sum, day) => sum + day.accrued, 0)),
      usedSinceAnchor: r2(sinceAnchor.reduce((sum, day) => sum + day.used, 0)),
      forfeitedSinceAnchor: r2(sinceAnchor.reduce((sum, day) => sum + day.forfeited, 0)),
      nextAccrual: nextAccrual && { date: nextAccrual.date, hours: r2(nextAccrual.hours) },
      capReachedDate: capReached?.date ?? null,
      zeroReachedDate: zeroReached?.date ?? null,
      firstForfeitDate,
      forfeitedHours,
      plannedHours: plannedFuture(null),
      bookedHours: plannedFuture("booked"),
      tentativeHours: plannedFuture("tentative"),
      minBalance: min && { date: min.date, hours: min.balance },
      maxBalance: max && { date: max.date, hours: max.balance },
      utilization: { from: today, through: horizonEnd, plannedHours: r2(horizonPlanned), accruedHours: r2(horizonAccrual) },
      keyDates,
    },
  };
}

// Calendar-year totals of a forecast. See CONTRACT.md "Year totals".
export function yearTotals(result) {
  const rows = new Map();
  const row = (year) => {
    if (!rows.has(year)) rows.set(year, { year, taken: 0, planned: 0, tentative: 0,
      from: null, to: null, earned: null, accrued: null, adjusted: null, forfeited: null, endBalance: null });
    return rows.get(year);
  };
  for (const vacation of result.vacations) {
    for (const day of vacation.days) {
      if (day.hours === 0 || day.date > result.through) continue;
      const item = row(Number(day.date.slice(0, 4)));
      if (day.date <= result.today) item.taken += day.hours;
      else {
        item.planned += day.hours;
        if (vacation.status === "tentative") item.tentative += day.hours;
      }
    }
  }
  for (const day of result.series) {
    const item = row(Number(day.date.slice(0, 4)));
    if (item.from === null) Object.assign(item, { from: day.date, earned: 0, accrued: 0, adjusted: 0, forfeited: 0 });
    item.to = day.date;
    item.earned += day.accrued + day.forfeited;
    item.accrued += day.accrued;
    item.adjusted += day.adjusted;
    item.forfeited += day.forfeited;
    item.endBalance = day.balance;
  }
  const years = [...rows.values()].sort((a, b) => a.year - b.year);
  for (const item of years) for (const key of ["taken", "planned", "tentative", "earned", "accrued", "adjusted", "forfeited"]) item[key] = r2(item[key]);
  return years;
}
