# Engine and API contract

The engine is pure ES modules with no dependencies. Import everything from
`./engine/index.mjs`. It never reads the clock: always pass `today` (the
browser's local date, `YYYY-MM-DD`). Rule sources: `../../docs/PTO-RULES.md`.
The Microsoft DTO tracker has its own module and contract: [`DTO.md`](DTO.md).

```js
import { defaultState, migrate, validate, forecast, vacationDays, holidaysFor, holidayTemplate, newId } from "./engine/index.mjs";
```

## Conventions

- Dates are `YYYY-MM-DD` strings (years 1900-2200: `MIN_DATE`, `MAX_DATE`).
  Compare them as strings. Every date the engine returns is inside that range;
  default and clamped horizons end at `MAX_DATE` at the latest.
  Helpers: `addDays`, `diffDays`, `weekday` (1 = Mon ... 7 = Sun), `isDate`,
  `clampDate`, `addMonths`, `endOfYear`, `nthWeekday(year, month, weekday, n)`
  (n = -1 for the last) and `observed(date)` (Saturday → Friday, Sunday →
  Monday) from `dates.mjs`.
- Hours are numbers. Output hours are rounded to 2 decimals.
- A balance is the **end-of-day** balance. Within a day the engine applies
  adjustments, then vacation usage, then accrual, so time taken on or before a
  pay date makes room under the cap.

## Functions

| Function | Returns |
|---|---|
| `defaultState(today)` | A new valid state with PwC defaults and template holidays for this year and the next two |
| `migrate(raw, today)` | Current-schema state from any stored document or `null`. Fills missing fields and ids. Throws `RangeError` if `raw.schemaVersion` is newer than the app (show "reload the page"), `TypeError` if it isn't an object |
| `validate(state)` | `{ ok, errors: [{ path, message }] }`, e.g. `path: "vacations[2].end"`. Never throws |
| `forecast(state, { today, through?, includeTentative? })` | See below. Returns `{ ok: false, errors }` if `validate` fails |
| `yearTotals(result)` | Calendar-year rows of an `ok` forecast (see Year totals) |
| `vacationDays(vacation, settings)` | `{ hours, workdays, days }` (same `days` as in the forecast), for live previews while editing |
| `holidayTemplate(year)` | `[{ date, name, source: "template" }]` to add another year of template holidays |
| `holidaysFor(settings, year, template?)` | The holidays the engine applies in that calendar year: stored ones, or estimates from `template` (default `holidayTemplate`; see Holidays) |
| `holidayMap(settings, forYear?)` | A lazy calendar (`get`, `has`, `estimated`, `source` by date) for `vacationDays`; `forYear(year)` defaults to `holidaysFor` |
| `newId(prefix)` | A random id for new list items |

`through` defaults to Dec 31 of the year after next (2026-11-30 gives 2028-12-31: always at least two years ahead), extended to 31 days after the last vacation's end. It is clamped to at least `today` and the anchor date, to at most 2200-12-31, and to 4000 days after `today` (the anchor is never after today, so an old checkpoint still forecasts today; the series then starts at that checkpoint). `includeTentative` defaults to `true`.

**Holidays.** Stored `settings.holidays` are authoritative for every year up to the latest year that has any stored holiday: removed or edited dates stay that way. Each later year gets `holidayTemplate` dates with `source: "estimate"` (an observed New Year's on Dec 31 falls inside the estimated December shutdown), so plans keep working past the stored years without a reset. Estimates are never written to state; to keep or edit one, store it (`source: "user"` or `"template"`), which also makes that year authoritative. To mean "no holidays": in a stored year, delete its dates; in a later year, add it to `settings.noHolidayYears`; everywhere, set `settings.estimateHolidays: false` or store an empty list. Vacation previews (`vacationDays`) use the same rule.

**Holiday key dates.** `summary.keyDates` has one `kind: "holiday"` entry per holiday block, from the same calendar the PTO math uses (`holidaysFor`, estimates included). A block is consecutive holidays joined across non-workdays (Thanksgiving + day after; the December shutdown + Christmas + an observed New Year's, across the year boundary). Blocks are listed if they have a holiday on or after `today`; a block in progress keeps its earlier holidays in `names`/`sources`/`offStart`. They sort with the other key dates by `date` (ties keep the existing order, holidays last). Extra fields:

```js
{ date,         // first holiday of the block on/after today (<= through)
  kind: "holiday", vacationId: null, balance,
  label,        // the name covering the most dates of the block, ties -> earliest
  names,        // distinct holiday names in date order
  end,          // last holiday date (may be after through)
  estimated,    // true if any date is source "estimate" (not stored; never verified)
  sources,      // distinct sources in date order: "user" | "template" | "estimate"; stored "template" dates are unverified too
  offStart, offEnd, daysOff } // contiguous calendar run of non-workdays (weekends + holidays) containing the block
```

## State (schemaVersion 1)

```js
{
  schemaVersion: 1,
  settings: {
    hoursPerYear: 176,          // annual accrual
    capHours: 176,              // null = no cap. Accrual stops at the cap; the excess is forfeited
    accrualFrequency: "semimonthly", // "semimonthly" (15th + last day) | "monthly" (last day) | "first-friday" (first Friday of each month; unverified planning scenario) | "biweekly"
    accrualDay: 31,             // monthly only: day of month, clamped to month end (31 = last day)
    accrualAnchor: null,        // biweekly only (required then): any pay date
    rateChanges: [{ id, date, hoursPerYear, capHours }], // from `date` on, replaces hoursPerYear and capHours
    hoursPerDay: 8,
    workdays: [1, 2, 3, 4, 5],  // ISO weekdays
    holidays: [{ date, name, source: "template" | "user" }], // unique dates; cost no PTO
    estimateHolidays: true,     // years after the latest stored holiday year use the template (see Holidays)
    noHolidayYears: [],         // distinct integer years 1900..2200 that get no estimated holidays
    reserveHours: 16,           // warn when a vacation leaves less than this (0 = off)
    nearCapHours: 16,           // warn when within this of the cap
    approvalReminderWeekdays: 15, // integer 0..260; long-absence reminder at this many weekdays away (0 = off)
    allowNegative: false,       // false: negative balance is critical; true: warning
    utilizationHorizonDays: 365, // 30-1100
    staleCheckpointDays: 45,    // 1-1100
  },
  checkpoints: [{ id, date, hours, note }],   // balance as of end of `date`, e.g. from a statement
  adjustments: [{ id, date, hours, label }],  // one-off +/- hours (awards, corrections), applied after the anchor
  vacations: [{
    id, label, note,
    start, end,                 // inclusive; end >= start; at most 367 days
    status: "booked" | "tentative",
    kind: "vacation" | "wedding" | "honeymoon" | "travel" | "family" | "other", // label only: no rule depends on it, all kinds draw PTO
    hoursPerDay: null,          // null = settings.hoursPerDay; applies to workdays only
    totalHours: null,           // non-null: overrides everything, spread evenly over workdays
    dayHours: { "YYYY-MM-DD": 4 }, // per-day overrides inside start..end (any day, incl. weekends; 0 skips)
    linkId: null,               // non-null: the same trip on the other plan has this id (string ≤ 100 chars, unique per plan)
  }],
}
```

Limits: text fields ≤ 200 chars, lists ≤ 2000 items, hours magnitude ≤ 10000.
Checkpoint and adjustment hours may be negative; others are ≥ 0.

**Anchoring.** The checkpoint with the latest `date` on or before `today`
(last in the list on a tie) anchors the forecast. Everything on or before its
date is assumed to be in that balance already: earlier checkpoints,
adjustments and vacation days are ignored. Entering a new checkpoint
re-anchors. Checkpoints dated after `today` are ignored (warning
`checkpoint-in-future`). With no checkpoint on or before `today` the forecast
starts at 0 h today and warns `no-checkpoint`.

## forecast output

```js
{
  ok: true, today, through,
  anchor: { id, date, hours, implicit },  // implicit: no checkpoint on or before today; date <= today always
  series: [{ date, balance, accrued, used, adjusted, forfeited, cap }], // one per day, anchor.date..through
  holidays: [{ date, name, source: "template" | "user" | "estimate" }], // whole calendar years from min(today, anchor) to through
  events: [
    { type: "accrual", date, hours, credited, forfeited },
    { type: "forfeit", date, hours },
    { type: "adjustment", date, hours, adjustmentId, label },
  ],
  vacations: [{                            // same order as state.vacations (minus tentative if excluded)
    id, label, status, kind, start, end,
    hours,          // total PTO the vacation draws
    countedHours,   // part after the anchor and within `through`
    workdays,
    balanceBefore,  // end of the day before start (null if outside anchor..through)
    balanceAfter,   // end of `end` (null if outside anchor..through)
    minBalance,     // lowest end-of-day balance during it (null if not counted)
    days: [{ date, workday, holiday /* name|null */, holidayEstimated /* true if from an estimate */, override, hours }],
  }],
  warnings: [Warning],                     // sorted: critical, warning, info; then date
  summary: {
    balanceToday,            // realtime: anchor + accruals/usage/adjustments through today
    capToday, hoursPerYear, roomUnderCap,
    accruedSinceAnchor, usedSinceAnchor, forfeitedSinceAnchor, // anchor < date <= today
    nextAccrual: { date, hours } | null,   // first credit after today
    capReachedDate,          // first date >= today at or above the cap, or null
    zeroReachedDate,         // first date >= today with balance <= 0 (unrounded; exactly 0 counts), or null; null when anchor.implicit (today's 0 h is only assumed)
    firstForfeitDate, forfeitedHours,      // today..through
    plannedHours, bookedHours, tentativeHours, // vacation hours today..through
    minBalance: { date, hours }, maxBalance: { date, hours }, // today..through
    utilization: { from, through, plannedHours, accruedHours }, // today + horizon
    keyDates: [{ date, kind, label, vacationId, balance }],
      // kind: "today" | "vacation-start" (day before) | "vacation-end" | "year-end" | "through" | "cap-reached" (first day on/after today with balance at the cap; label "At the cap" when that is today, else "Reaches the cap") | "zero-reached" (same date as zeroReachedDate; label "Reaches 0", or "At 0" / "Below 0" when that is today; on a shared date it sorts right after "today", before vacation rows; first occurrence only) | "holiday" (see Holiday key dates)
      // e.g. { date: "2027-03-10", kind: "zero-reached", label: "Reaches 0", vacationId: null, balance: -4 }
  },
}
```

Example (`today` 2027-01-04, 150 h checkpoint that day, a 2-day trip, defaults
with no holidays; arrays shortened):

```json
{
  "anchor": { "id": "c1", "date": "2027-01-04", "hours": 150, "implicit": false },
  "series": [
    { "date": "2027-01-04", "balance": 150, "accrued": 0, "used": 0, "adjusted": 0, "forfeited": 0, "cap": 176 },
    { "date": "2027-01-15", "balance": 157.33, "accrued": 7.33, "used": 0, "adjusted": 0, "forfeited": 0, "cap": 176 }
  ],
  "vacations": [{ "id": "v1", "label": "Trip", "start": "2027-01-18", "end": "2027-01-19", "hours": 16,
    "countedHours": 16, "workdays": 2, "balanceBefore": 157.33, "balanceAfter": 141.33, "minBalance": 141.33 }],
  "warnings": [{ "id": "under-utilization", "kind": "under-utilization", "severity": "info", "date": "2028-01-03",
    "vacationId": null, "hours": 160, "plannedHours": 16, "accruedHours": 176,
    "message": "Next 365 days: 16 h planned vs 176 h earned. 160 h unplanned." }],
  "summary": { "balanceToday": 150, "capToday": 176, "roomUnderCap": 26,
    "nextAccrual": { "date": "2027-01-15", "hours": 7.33 }, "forfeitedHours": 0,
    "minBalance": { "date": "2027-01-19", "hours": 141.33 } }
}
```

### Year totals

`yearTotals(result)` turns an `ok` forecast into one row per calendar year, oldest first, for the year-by-year table:

```js
{ year,
  taken,      // vacation hours on or before today, including days before the anchor (real history)
  planned,    // vacation hours after today, up to `through`
  tentative,  // the tentative part of planned
  from, to,   // first and last forecast day in the year; null for years before the anchor
  accrued, adjusted, forfeited, // series totals for from..to; null before the anchor
  earned,     // accrued + forfeited: every credit before the cap, so earned − forfeited is what reached the balance
  endBalance } // balance on `to` (Dec 31 unless the forecast starts or ends mid-year); null before the anchor
```

A year has a row if it has any forecast day or any vacation hour up to `through`. Balances before the anchor are unknown, so only `taken` covers earlier years.

## Warnings

Every warning has `id` (stable across runs for the same cause; use it as a
key or to dismiss), `kind`, `severity` (`critical` | `warning` | `info`),
`date` (or `null`), `vacationId` (or `null`) and a short `message`. Some add
fields listed below.

| kind | severity | id | When | Extra fields |
|---|---|---|---|---|
| `negative-balance` | critical (warning if `allowNegative`) | `negative-balance:<vacationId>` or `:<date>` | Balance < 0. `date` = lowest point | `hours` (lowest balance) |
| `below-reserve` | warning | `below-reserve:<vacationId>` | A vacation's lowest balance is ≥ 0 but below `reserveHours` | `hours` |
| `cap-forfeit` | warning | `cap-forfeit` | Accrual lost at the cap from today through `through`. `date` = first losing credit | `hours` (total lost through `through`), `firstLossHours`/`firstLossEnd` (loss and last credit of the first run of consecutive capped credits; context only), `nextLossHours` (lost on the `date` credit), `aboveCapHours` (balance over the cap just before that credit, e.g. from an adjustment), `roomNeededHours` (= `aboveCapHours` + full credit − anything that still fits: hours to take so that credit is kept in full; computed from unrounded balances and rounded *up* to the hundredth, so taking exactly this many hours keeps the whole credit), `useBy` (day before `date`, or today), `suggestedHours` (= min(`roomNeededHours`, balance on `useBy` rounded down); advice for the next credit only, later credits need their own time off) |
| `near-cap` | info | `near-cap` | No loss, but balance gets within `nearCapHours` of the cap | `hours` |
| `under-utilization` | info (warning if hours are also forfeited) | `under-utilization` | Planned use over the next `utilizationHorizonDays` is at least one day short of accrual. `date` = horizon end | `hours` (shortfall), `plannedHours`, `accruedHours` |
| `long-absence` | info | `long-absence:<first vacationId>` | Vacations joined across weekends/holidays span at least `approvalReminderWeekdays` weekdays (holidays on weekdays count). Same for every `kind`. Reminder from the household's experience that ~3-week absences needed partner approval, not published policy. `date` = block start, `vacationId` = first vacation | `start`, `end`, `weekdays`, `vacationIds` |
| `vacation-overlap` | warning | `vacation-overlap:<idA>+<idB>` (ids sorted) | Two vacations share dates (counted twice) | `otherVacationId` |
| `vacation-no-hours` | info | `vacation-no-hours:<vacationId>` | Only weekends/holidays | |
| `vacation-partly-counted` | info | `vacation-partly-counted:<vacationId>` | Starts on/before the anchor, ends after it | |
| `no-checkpoint` | warning | `no-checkpoint` | No balance dated on or before today | |
| `stale-checkpoint` | info | `stale-checkpoint` | Latest checkpoint older than `staleCheckpointDays` | |
| `checkpoint-in-future` | info | `checkpoint-in-future` | A checkpoint is dated after today; it is ignored. `date` = earliest such date | `checkpointId` (earliest), `count` |

## HTTP API

Same origin, behind Authelia; no CORS. JSON bodies are UTF-8.

The server keeps one independent document per plan: `/api/state` is the PwC
plan (this schema) and `/api/microsoft/state` is the Microsoft DTO plan
(`DTO.md`, its own `schemaVersion` 1). Both behave as below, with separate
revisions, history and backups. Linked trips are written by the browser, one
plan at a time; the server never edits one plan because of the other.

| Request | Response |
|---|---|
| `GET /api/state` (or `/api/microsoft/state`) | `200 { revision, savedAt, savedBy, state }`. Before the first save: `revision: 0`, `savedAt`, `savedBy` and `state` are `null` |
| `PUT /api/state` with `Content-Type: application/json` and `{ baseRevision, state }` | `200 { revision, savedAt, savedBy }`, where `revision = baseRevision + 1` |
| | `409 { error, revision, savedAt, savedBy, state }` if `baseRevision` isn't the current revision (someone else saved first: show their state, then reapply or discard local edits), or if the stored state has a newer `schemaVersion` than the one sent (reload the page) |
| | `400` invalid JSON or shape (body must be exactly `{ baseRevision, state }`; `state` an object with an integer `schemaVersion` ≥ 1), `403` cross-site `Origin` / `Sec-Fetch-Site`, `411` no `Content-Length`, `413` body over 1 MiB, `415` wrong content type, `422` `schemaVersion` newer than the server supports |
| any | `503 { error }` when stored state is unreadable and no backup could be restored, or the state directory isn't writable; `404` unknown path; `405` other methods |
| `GET /healthz` | `200 { ok: true }` when every plan's state directory is writable and readable, else `503` |

Error bodies are always `{ error: string, ... }`.

`savedAt` is an ISO 8601 UTC timestamp; `savedBy` is the Authelia user
(`Remote-User`) or `null`. The server does not validate state against the
schema; run `validate` before saving and `migrate` after loading.

Autosave guidance: debounce edits (about 1 s), keep one PUT in flight, and
send the last known `revision` as `baseRevision`. Save on `pagehide` /
`visibilitychange` with `fetch(..., { keepalive: true })`. On network errors,
retry with backoff and show the unsaved state.
