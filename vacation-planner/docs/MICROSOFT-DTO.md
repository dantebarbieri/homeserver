# Microsoft US time-off rules used by the DTO tracker

Retrieved 2026-12-02. US salaried (exempt) employee assumed: a Software
Engineer II, about level 61, hired August 2022. Confidence:

- **confirmed**: stated by Microsoft, or a Microsoft statement quoted by a
  reputable outlet.
- **likely**: several consistent secondary reports (press paraphrases,
  employees), no primary source.
- **unverified**: one report, inference, or nothing found.

Anything below "confirmed" is an editable setting. Pre-2023 versions of
Microsoft's benefits site aren't archived, and Glassdoor, Blind and Fishbowl
couldn't be read (search snippets only).

## Sources

| Key | Source | Type |
|---|---|---|
| CAR | [Microsoft careers: US benefits, archived 2023-01-12](https://web.archive.org/web/20230112032645id_/https://careers.microsoft.com/us/en/usbenefits) (same line in 2018-2022 captures, including [Oct 2019](https://web.archive.org/web/20191015223100/https://careers.microsoft.com/us/en/usbenefits) and [Jul 2022](https://web.archive.org/web/20220730171357/https://careers.microsoft.com/us/en/usbenefits)) | Primary |
| BLOG | [Official Microsoft Blog, 2015-08-05](https://blogs.microsoft.com/blog/2015/08/05/the-employee-experience-at-microsoft-aligning-benefits-to-our-culture/): Kathleen Hogan on the 2016 holiday changes | Primary |
| WBD | [Bizwomen, 2021-02](https://www.bizjournals.com/triangle/bizwomen/news/latest-news/2021/02/microsoft-giving-employees-extra-time-off.html): 2021 "Wellbeing Days" | Press, quoting Microsoft's email |
| DTO | [Microsoft US benefits: Vacation / DTO](https://usbenefits.microsoft.com/us/en/vacation-dto.html) | Primary |
| HHTO | [Microsoft US benefits: Sick / HHTO](https://usbenefits.microsoft.com/us/en/sick-hhto.html) | Primary |
| HOL | holidays.microsoft.com, US 2026 and 2027 lists (internal; from the user's screenshots) | Primary |
| HOL22 | Microsoft US holiday lists for 2022-2025 (internal SharePoint copies, found by the user's work Copilot) | Primary (copies) |
| CBS | [CBS News, 2023-01-12](https://www.cbsnews.com/news/microsoft-giving-workers-unlimited-time-off/): Microsoft spokesperson statement | Press, quoting Microsoft |
| VRG | [The Verge, 2023-01-11](https://www.theverge.com/2023/1/11/23550470/microsoft-employees-unlimited-time-off-2023): Kathleen Hogan's memo | Press, quoting Microsoft |
| FOR | [Fortune, 2023-01-11](https://fortune.com/2023/01/11/microsoft-is-giving-us-employees-unlimited-paid-time-off/) | Press |
| IND | [The Independent via Yahoo, 2023-01-12](https://tech.yahoo.com/general/articles/microsoft-offering-workers-unlimited-time-155004668.html) | Press |
| CMP | [Comparably: "How's the vacation policy at Microsoft?" (archived 2020)](https://web.archive.org/web/20201112035459/https://www.comparably.com/companies/microsoft/questions/3711707/how-s-the-vacation-policy-at-microsoft) | Employees |
| R12 | [r/technology comment j3yiuis](https://reddit.com/r/technology/comments/109czhk/microsoft_employees_are_getting_unlimited_time_off/j3yiuis/): 12-year employee on 200 h, carryover limit | Employee |
| RSEA | [r/Seattle comment j3zg1y2](https://reddit.com/r/Seattle/comments/109dym7/microsoft_is_giving_us_salaried_employees/j3zg1y2/) | Employee |
| RMS | [r/microsoft thread 1bs8nv6](https://reddit.com/r/microsoft/comments/1bs8nv6/) (comments kxe07j2, kxefe0w): DTO approval in practice | Employees |
| SMET | [Seattle Met, June 2021 (archived)](https://web.archive.org/web/2023/https://www.seattlemet.com/news-and-city-life/2021/06/are-seattle-companies-amazon-microsoft-boeing-giving-employees-juneteenth-holiday-off): Microsoft on Juneteenth | Press, quoting Microsoft |

## Rules

| Rule | Value | Source | Confidence | App model |
|---|---|---|---|---|
| DTO start | "Beginning January 16, 2023, Microsoft is modernizing our vacation policy… transitioning to Discretionary Time Off (DTO)." Announced Jan 11 | CBS, VRG | confirmed | Constant `DTO_START` = 2023-01-16. Years are labeled legacy (2022), mixed (2023) or DTO |
| Who has DTO | US benefits-eligible salaried/exempt employees. Not hourly staff, not outside the US | DTO, VRG | confirmed | Assumed |
| Under DTO | No accrual, no balance, no carryover; vacation isn't formally recorded | DTO, FOR | confirmed | The tracker is the record: trips you enter |
| Recommended days under DTO | None published | DTO | confirmed (absence) | The old-policy yardstick instead, below |
| Old-balance payout | "Employees with unused vacation days through Jan. 15 will receive a one-time payout in their Apr. 14th check" | FOR | confirmed | Not modeled. The old-policy balance is a counterfactual that keeps accruing |
| Starting vacation, old policy | "15 paid vacation days, 10 paid sick-leave days, 10 paid U.S. holidays, plus two personal days every year" | CAR | confirmed (headline only, no tenure table) | Tier 0 = **120 h** |
| Tenure steps, old policy | One more week "every sixth year, for a total of up to six weeks". Employees: 3 weeks for the first six years, 4 at six; 200 h from the 12th anniversary | FOR, CMP, R12 | likely | Setting `legacyTiers`: 0 → 120, 6 → 160, 12 → 200 h by completed years |
| 18-year tier | Inferred from "up to six weeks" | FOR | unverified | Tier 18 → 240 h |
| Step timing | Most sources say the sixth anniversary; some say five, one says seven. The Independent says 4 weeks at start; most sources say 3 | CMP, IND, FOR | likely (6 years, 3 weeks) | Edit `legacyTiers` to compare |
| Level-based differences | None found; everything found is tenure-based | none | unverified | Level is ignored |
| Accrual schedule, old policy | Not published. An "Apr. 14" paycheck suggests semimonthly pay | FOR | unverified | Credited on the 15th and last day of each month, `hoursPerYear / 24` (5 h at 120 h) |
| First-year proration | "New hire = 1.25 day for each month of service" (one answer; 1.25 × 12 = 15) | CMP | unverified | The hire date's pay period is prorated by days employed |
| Carryover, old policy | "you could bank up to your yearly accrual of vacation, and if you had more you lost it"; "You can roll over as much as you can accrue in a year" | R12, CMP | likely | Setting `legacyCarryoverHours`, default **null** = one year's accrual at that day's tier; the excess is forfeited on Dec 31. A negative balance isn't carried: DTO covered that time |
| Cap during the year | Not found. A balance near 2 years' accrual by December was possible | RSEA | unverified | No cap during the year |
| Personal days, old policy | "two personal days every year"; an employee calls them 16 h of floating vacation. They are the two floating holidays, not an addition: "12 paid holidays (which includes two floating holidays)" = 10 holidays + 2 personal days. Expiry not found | CAR, BLOG, R12 | confirmed (2 days, same as the floating holidays), likely (16 h) | Setting `legacyPersonalHours`, default **16**, prorated in the hire year, used before vacation, lapsing on Dec 31 |
| Later additions, old policy | None permanent from 2016 to DTO: the CAR line reads the same in Oct 2019 and Jul 2022. The one-off was 5 "Wellbeing Days" in 2021 ("not permanent", use by Dec 31) | CAR, WBD | confirmed | Not modeled: before the hire date. A colleague's memory of "2 extra days plus MLK and one other around 2019/2020" matches the 2016 holiday change below |
| Personal days under DTO | The DTO page mentions floating holidays only for hourly staff | DTO | unverified | Counted only in the old-policy yardstick |
| Corporate holidays | "10 corporate holidays", kept under DTO | VRG, FOR | confirmed | Holidays cost no DTO |
| Holiday list | New Year's, MLK, Presidents', Memorial, Independence, Labor, Thanksgiving and the day after, Christmas Eve, Christmas. MLK and Presidents' Day were added in 2016. No Juneteenth ("Our approach is not to offer a vacation day") | HOL, HOL22, BLOG, SMET | confirmed (2022-2027 lists) | `dtoHolidayTemplate` |
| Weekend observance | Saturday → Friday, Sunday → Monday: Jul 3, 2026; Jan 2, 2023; Jul 5, 2027; New Year's 2022 and 2028 observed Dec 31 of the year before. Christmas pair: 2022 (Sunday) Fri Dec 23 + Mon Dec 26; 2023 (Monday) Mon Dec 25 + Tue Dec 26 "Day after Christmas"; 2027 (Saturday) Fri Dec 24 + Mon Dec 27 | HOL, HOL22 | confirmed (each case seen at least once) | `dtoHolidayTemplate`; a calendar year has 9-11 holidays. 2022-2025 and 2027 are stored as `source: "user"` |
| Sick and mental health | 80 h of HHTO per calendar year (was 10 sick days) | HHTO, CAR | confirmed | Not modeled (separate) |
| Leaves, jury duty, bereavement | Kept alongside DTO | VRG | confirmed | Not modeled (separate) |
| Manager approval | No formal rule found; varies by team ("send out a DTO invite, no approval process"; long absences went to a VP) | RMS | unverified | Not modeled |
| Hours per day | 8 | convention | likely | Setting `hoursPerDay` |

## The counterfactual for this plan

With the defaults (hired 2022-08-01; edit `hireDate` to the real start date):

| Year | Old-policy vacation | Personal | Old policy total |
|---|---|---|---|
| 2022 | 50 h (5 months) | 6.71 h (prorated) | 56.71 h |
| 2023-2027 | 120 h | 16 h | 136 h (17 days) |
| 2028 | 136.67 h (160 h from Aug 1) | 16 h | 152.67 h |
| 2029-2033 | 160 h | 16 h | 176 h (22 days) |
| 2034 | 176.67 h (200 h from Aug 1) | 16 h | 192.67 h |
| 2035-2039 | 200 h (240 h from Aug 2040) | 16 h | 216 h (27 days) |

## What to verify

1. The exact hire date (it sets the 2022 proration and every tier date).
2. This year's and next year's holidays on holidays.microsoft.com, especially
   weekend observance; store them over the template dates.
3. If an old pay stub or the April 2023 payout statement is available: the
   accrual per pay period, the balance paid out, and whether 2022's carryover
   matches the one-year limit.
