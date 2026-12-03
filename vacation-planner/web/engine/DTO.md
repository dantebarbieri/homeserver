# Microsoft DTO engine contract

`dto.mjs` tracks Discretionary Time Off (DTO): no balance, just the hours
taken and planned each year, measured against two yardsticks. It follows the
conventions in [`CONTRACT.md`](CONTRACT.md): dates are `YYYY-MM-DD` strings,
output hours are rounded to 2 decimals, and the engine never reads the clock.
Rule sources: [`../../docs/MICROSOFT-DTO.md`](../../docs/MICROSOFT-DTO.md).

Import it directly, not through `index.mjs`, so its names stay separate from
the PwC forecast:

```js
import { dtoDefaultState, dtoMigrate, dtoValidate, dtoSummary, dtoYearSeries, dtoTripDays, dtoHolidaysFor } from "./engine/dto.mjs";
```

## Functions

| Function | Returns |
|---|---|
| `dtoDefaultState(today)` | A new valid state: defaults below, template holidays from 2022 through two years after `today` |
| `dtoMigrate(raw, today)` | Current-schema state from any stored document or `null`. Fills missing settings, tier ids and vacation fields. Throws like `migrate` |
| `dtoValidate(state)` | `{ ok, errors: [{ path, message }] }`. Never throws |
| `dtoSummary(state, { today })` | See below. `{ ok: false, errors }` if `dtoValidate` fails |
| `dtoYearSeries(state, year, { today })` | One point per day of `year`, for the chart. Validate first |
| `dtoTripDays(vacation, settings, holidays?)` | `{ hours, workdays, days }`, as `vacationDays` in `CONTRACT.md`, with the Microsoft calendar |
| `dtoHolidayTemplate(year)` | `[{ date, name, source: "template" }]`: the Microsoft holidays below |
| `dtoHolidaysFor(settings, year)` | Holidays applied in that year: stored ones, or estimates (same rule as `holidaysFor` in `CONTRACT.md`) |
| `dtoHolidayMap(settings)` | The `Map`-like calendar `dtoTripDays` takes, for many calls |
| `completedYears(hireDate, date)` | Anniversaries completed on `date` |
| `tierOn(settings, date)` | The legacy tier in force on `date` |
| `legacyCredits(settings, through)` | `[{ date, hours }]`: old-policy vacation credits from the hire date |
| `defaultTiers()` | The default `legacyTiers`, with new ids |

Constants: `DTO_SCHEMA_VERSION` (1), `DTO_START` (`"2023-01-16"`),
`DTO_TARGETS` (`["legacy", "goal"]`), `DEFAULT_HIRE_DATE` (`"2022-08-01"`).

## State (schemaVersion 1)

```js
{
  schemaVersion: 1,
  settings: {
    hireDate: "2022-08-01",     // years are counted from here; trip days before it count for nothing
    legacyTiers: [{ id, afterYears, hoursPerYear }], // old-policy vacation by completed years; must include afterYears 0
      // default 0 -> 120, 6 -> 160, 12 -> 200, 18 -> 240. afterYears: distinct whole years 0-60
    legacyPersonalHours: 16,    // old-policy personal days a year (prorated in the hire year)
    legacyCarryoverHours: null, // old-policy vacation kept at Dec 31; null = the tier's hoursPerYear that day
    goalHours: 200,             // the fixed yearly goal (25 days)
    primaryTarget: "legacy",    // "legacy" | "goal": which yardstick drives target/left/over
    hoursPerDay: 8,
    workdays: [1, 2, 3, 4, 5],
    holidays: [{ date, name, source: "template" | "user" }],
    estimateHolidays: true,
    noHolidayYears: [],
  },
  vacations: [Vacation],        // the PwC vacation shape in CONTRACT.md, including linkId
}
```

`hoursPerDay`, `workdays`, the holiday fields and the vacation fields follow
the PwC rules and limits in `CONTRACT.md`. Weekends and holidays inside a trip
cost nothing unless a `dayHours` override or `totalHours` says otherwise.

## Holidays

`dtoHolidayTemplate(year)` gives the ten US holidays on Microsoft's calendar:
New Year's Day, Martin Luther King Jr. Day, Presidents' Day, Memorial Day,
Independence Day, Labor Day, Thanksgiving and the day after, Christmas Eve and
Christmas Day. There is no Juneteenth and no December shutdown.

- A Saturday holiday moves to Friday and a Sunday holiday to Monday. When next
  January 1 is a Saturday, New Year's is observed on Dec 31 of `year`.
- Christmas Eve and Christmas move as a pair so both stay workdays:

  | Dec 25 is | Christmas Eve | Christmas |
  |---|---|---|
  | Saturday | Thu Dec 23 | Fri Dec 24 |
  | Sunday | Fri Dec 23 | Mon Dec 26 |
  | Monday | Fri Dec 22 | Mon Dec 25 |
  | otherwise | Dec 24 | Dec 25 |

The weekend rules are inferred from the 2026 calendar (Sat Jul 4 → Fri Jul 3)
and unverified for other years. Stored and estimated years work as in
`CONTRACT.md`.

## Policy periods and yardsticks

Each year row has a `policy` label: `"legacy"` (ended before `DTO_START`),
`"mixed"` (contains it) or `"dto"`. It's informational: every year is measured
the same way, against both yardsticks:

- **Old policy (`legacyHours`).** What the pre-DTO policy would have granted
  that year: vacation credited on the 15th and the last day of each month at
  `tierOn(date).hoursPerYear / 24`, plus `legacyPersonalHours`. The tier
  comes from anniversaries completed on the credit date. The pay period that
  contains the hire date and the hire year's personal hours are prorated by
  days employed.
- **Goal (`goalHours`).** `settings.goalHours`, prorated by days employed in
  the hire year.

`primaryTarget` picks which one is `targetHours`; the other is still reported.

## dtoSummary output

```js
{
  ok: true, today, hireDate, primaryTarget, hoursPerDay,
  years: [YearRow],             // hire year through max(next year, last trip's year)
  current: YearRow | null,      // the row for today's year
  pace: { legacyHours, goalHours, takenHours } | null, // Jan 1 (or hire) through today, current year
  trailing: { from, to, takenHours, goalHours, legacyHours }, // the 12 months ending today
  legacy: {
    tierToday: { afterYears, hoursPerYear },
    nextTier: { date, afterYears, hoursPerYear } | null, // next anniversary that changes the tier
    balanceToday,               // simulated old-policy balance, see below
    carryoverHours,             // the Dec 31 limit at today's tier
  },
  trips: [{
    id, label, start, end, status, kind, linkId,
    hours,                      // hours counted (on or after the hire date)
    workdays, years: { "2026": 24 }, // hours per calendar year
    beforeHireHours,            // hours before the hire date, not counted
    estimatedHolidays,          // days on estimated (unverified) holidays
    when: "past" | "now" | "future", // past: ends on or before today
  }],
  warnings: [{ severity, kind, message, vacationId?, vacationIds? }],
}
```

Each `YearRow`:

| Field | Meaning |
|---|---|
| `year`, `policy`, `employedDays` | Calendar year, label above, days on or after the hire date |
| `takenHours` | Trip hours on days up to today, whatever the status (a tentative trip that has started counts as taken) |
| `bookedHours`, `tentativeHours` | Trip hours after today, by status |
| `plannedHours`, `totalHours` | taken + booked; plus tentative |
| `legacyVacationHours`, `legacyPersonalHours`, `legacyHours` | Old-policy credits that year, and their sum |
| `goalHours`, `targetHours` | Prorated goal; the yardstick `primaryTarget` picks |
| `leftHours`, `leftWithoutTentativeHours`, `overHours` | target − total (≥ 0), target − planned (≥ 0), total − target (≥ 0) |
| `goalLeftHours`, `legacyLeftHours` | The same gap against each yardstick |
| `openWorkdays`, `openHours` | Workdays after today, on or after the hire date, not holidays and not in any trip; × `hoursPerDay` |
| `forfeitedHours`, `balanceEnd`, `lowestBalance` | Old-policy balance results, below |

**Old-policy balance.** A counterfactual: what the old balance would be if
accrual had continued and every trip had been charged to it. It ignores the
real April 2023 payout. Each day adds that day's credits, then trip hours
(taken, booked and tentative) are charged to personal hours first, then to
vacation. On Dec 31, unused personal hours lapse and vacation above the
carryover limit is forfeited (`forfeitedHours`); `balanceEnd` is what carries
into the next year. `lowestBalance` is `{ date, hours }`, the lowest
end-of-day balance (vacation + personal) from the hire date; it can be
negative, meaning the old policy wouldn't have covered the trips.

**Warnings** have no `id` or `date`:

| kind | severity | When |
|---|---|---|
| `past-tentative` | warning | A tentative trip has started; its past days count as taken (`vacationId`) |
| `before-hire` | warning | Part of a trip is before the hire date and isn't counted (`vacationId`) |
| `overlap` | warning | Two trips share dates, so those days count twice (`vacationIds`) |
| `not-enough-days` | critical | This year's `leftHours` is more than its `openHours` |

## dtoYearSeries output

```js
[{
  date,
  taken,      // cumulative hours taken this year through date; null after today
  planned,    // cumulative taken + booked; null before today
  possible,   // planned + tentative; null before today
  legacy,     // cumulative old-policy credits (vacation + personal) this year
  goal,       // cumulative prorated goal
  holiday, holidaySource, // name and "template" | "user" | "estimate", or null
  trips,      // ids of trips covering the date
}]
```

Today has all three usage values, so the lines join there.
