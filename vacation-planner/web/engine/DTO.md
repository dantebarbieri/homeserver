# Microsoft DTO engine contract

`dto.mjs` tracks Discretionary Time Off (DTO): no balance, just the hours
taken and planned each year, measured against what the pre-DTO policy would
have granted. It follows the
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
`DEFAULT_HIRE_DATE` (`"2022-08-01"`).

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
`dtoMigrate` drops the retired `goalHours` and `primaryTarget` settings.

## Holidays

`dtoHolidayTemplate(year)` gives the ten US holidays on Microsoft's calendar:
New Year's Day, Martin Luther King Jr. Day, Presidents' Day, Memorial Day,
Independence Day, Labor Day, Thanksgiving and the day after, Christmas Eve and
Christmas Day. There is no Juneteenth and no December shutdown.

- A Saturday holiday moves to Friday and a Sunday holiday to Monday. When next
  January 1 is a Saturday, New Year's is observed on Dec 31 of `year`, so a
  calendar year has 9, 10 or 11 holidays (2027 has 11, 2028 has 9).
- The Christmas pair, as Microsoft observed it in 2022 (Sunday), 2023 (Monday)
  and 2027 (Saturday):

  | Dec 25 is | Second day | Christmas |
  |---|---|---|
  | Saturday | Christmas Eve, Fri Dec 24 | Mon Dec 27 |
  | Sunday | Christmas Eve, Fri Dec 23 | Mon Dec 26 |
  | Monday | Day after Christmas, Tue Dec 26 | Mon Dec 25 |
  | otherwise | Christmas Eve, Dec 24 | Dec 25 |

Stored and estimated years work as in `CONTRACT.md`.

## Policy periods and the old-policy yardstick

Each year row has a `policy` label: `"legacy"` (ended before `DTO_START`),
`"mixed"` (contains it) or `"dto"`. It's informational: every year is measured
the same way. The yardstick (`legacyHours`) is what the pre-DTO policy would have granted
that year: vacation credited on the 15th and the last day of each month at
`tierOn(date).hoursPerYear / 24`, plus `legacyPersonalHours`. The tier comes
from anniversaries completed on the credit date. The pay period that contains
the hire date and the hire year's personal hours are prorated by days employed.

## dtoSummary output

```js
{
  ok: true, today, hireDate, hoursPerDay,
  years: [YearRow],             // hire year through max(next year, last trip's year)
  current: YearRow | null,      // the row for today's year
  pace: { legacyHours, takenHours } | null, // Jan 1 (or hire) through today, current year
  trailing: { from, to, takenHours, legacyHours }, // the 12 months ending today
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
| `leftHours`, `leftWithoutTentativeHours`, `overHours` | legacy − total (≥ 0), legacy − planned (≥ 0), total − legacy (≥ 0) |
| `openWorkdays`, `openHours` | Workdays after today, on or after the hire date, not holidays and not in any trip; × `hoursPerDay` |
| `forfeitedHours`, `balanceEnd`, `lowestBalance` | Old-policy balance results, below |
| `carriedInHours`, `deficitHours` | Old-policy vacation carried into the year (the previous `balanceEnd`); hours charged beyond the balance by Dec 31, which aren't carried |

**Old-policy balance.** A counterfactual: what the old balance would be if
accrual had continued and every trip had been charged to it. It ignores the
real April 2023 payout. Each day adds that day's credits, then trip hours
(taken, booked and tentative) are charged to personal hours first, then to
vacation. On Dec 31, unused personal hours lapse and vacation above the
carryover limit is forfeited (`forfeitedHours`). A negative balance is
recorded as `deficitHours` and dropped: DTO covered that time, so it isn't
charged to the next year. `balanceEnd` is what carries into the next year,
between 0 and the limit. `lowestBalance` is `{ date, hours }`, the lowest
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
  legacy,     // carriedInHours + cumulative old-policy credits (vacation + personal) this year
  holiday, holidaySource, // name and "template" | "user" | "estimate", or null
  trips,      // ids of trips covering the date
}]
```

Today has all three usage values, so the lines join there.
