# PwC US PTO rules used by the planner

Retrieved 2026-11-30. US PwC client-service staff assumed. Confidence:

- **confirmed**: stated in a PwC primary source.
- **likely**: several consistent secondary reports (employees), no primary source.
- **unverified**: one report, inference, or nothing found.

Anything below "confirmed" is an editable setting, not a fixed rule.

## Sources

| Key | Source | Type |
|---|---|---|
| BAG | [PwC FY27 Benefits at a Glance](https://www.pwc.com/us/en/careers/FY-27-Benefits-At-a-Glance-5-pager.pdf) (via `pwc.to/benefits-at-a-glance`; undated PDF) | Primary |
| JULY | [PwC press release: July firmwide shutdown](https://www.pwc.com/us/en/about-us/newsroom/press-releases/july-firmwide-shutdown.html), 2024-06-14 | Primary |
| MILE | [PwC press release: My Milestone Rewards](https://www.pwc.com/us/en/about-us/newsroom/press-releases/my-milestone-rewards-celebrating-pwc-careers.html), 2024-08-15 | Primary |
| FISH | [Fishbowl: PwC PTO policy for SA and M1](https://www.fishbowlapp.com/post/what-is-pwc-pto-policy-for-sa-and-m1-and-is-it-the-same-for-strategy) (search snippets only; page blocks fetches) | Secondary |
| IND | [Indeed: PwC vacation policy FAQ](https://www.indeed.com/cmp/Pwc/faq/what-is-the-vacation-policy-like-at-pwc-how-many-vacation-days-do-you-get-per-year) (snippets) | Secondary |
| GD | [Glassdoor: PwC vacation and PTO (US)](https://www.glassdoor.com/Benefits/PwC-Vacation-and-Paid-Time-Off-US-BNFT29_E8450_N1.htm) (snippets) | Secondary |

## Rules

| Rule | Value | Source | Confidence | App model |
|---|---|---|---|---|
| Annual vacation | 15 to 22 workdays a year ("between three weeks (15 workdays) and one month (22 workdays)") | BAG | confirmed (range) | Setting `hoursPerYear`, default **176** (22 × 8) |
| Rate by level/tenure | 15 days for staff below Manager with under 2 years' tenure; 22 days for Manager+ or longer tenure | FISH, IND | likely | Same setting; `rateChanges` handles a future step-up (e.g. 120 → 176 on a tenure date) |
| Vacation is its own bank | Holidays, vacation, sick and bereavement are listed separately | BAG | confirmed | Only vacation is modeled |
| Accrual schedule | Not published. 14.7 h/month is reported once (as "days", clearly hours) | IND | unverified | Setting `accrualFrequency`, default **semimonthly** (15th and last day, `hoursPerYear / 24` each). `monthly` and `biweekly` available |
| Balance cap | 176 h; "You stop accruing once you hit that mark until you use some" | FISH, GD | likely | Setting `capHours`, default **176**. Accrual that would exceed the cap is lost (`forfeited`) |
| Cap for the 15-day rate | Unknown (could be 120 h or 176 h) | none | unverified | `capHours` / `rateChanges[].capHours` |
| Carry-over | Balance carries over with no expiry ("carries over in perpetuity", "doesn't expire") | FISH, GD | likely | No year-end forfeiture |
| Payout at termination | Not found | none | unverified | Not modeled |
| Negative balance | Not found | none | unverified | Setting `allowNegative`, default **false**: a negative balance is a critical warning (a warning if allowed) |
| Minimum increment | Not found | none | unverified | Any hours per day; per-day overrides for partial days |
| Holidays | "Paid designated national, extended and floating holidays, plus two annual firmwide shutdowns"; no list or count | BAG | confirmed (existence) | Setting `holidays` (dates that cost no PTO) |
| Shutdown weeks | Week-long shutdowns in December (since 2003) and July (since 2022); July 2024 was July 1-5 | JULY, MILE | confirmed (existence) | Template, see below |
| Shutdowns don't use vacation | Listed under Holidays, separate from Vacation | BAG | likely (inference) | Shutdown days are holidays |
| Exact 2026-2028 holiday dates | Not published | none | unverified | Template: New Year's, Memorial Day, Independence Day, Labor Day, Thanksgiving and the day after, Christmas (weekend dates observed Fri/Mon), the Mon-Fri week of observed July 4, and weekdays Dec 24-31. Marked `source: "template"`; replace with PwC's calendar. Floating holidays are not in the template |
| Time-off rewards | My Milestone Rewards at 3, 6, 10, 15 years (then every 5): options include "time away" or cash; hours not published | MILE, BAG | confirmed (program); hours unverified | One-off `adjustments` (e.g. a reward of +40 h on its credit date) |
| Do rewards count toward the cap? | Not found | none | unverified | Adjustments are added in full even above the cap; only accrual stops |
| Wedding / honeymoon leave | None listed among leave types; nothing found elsewhere | BAG (absence) | unverified (no evidence found) | Wedding and honeymoon draw vacation; `kind` is a label only |
| Sick time | "an unprescribed number of personal and family sick days" | BAG | confirmed | Not modeled (separate) |
| Bereavement | Up to 10 paid days, immediate family | BAG | confirmed | Not modeled (separate) |
| Parental and caregiver leave | 12 weeks paid parental + 4 weeks phased return; 6 weeks adoption/surrogacy; up to 4 weeks family caregiver per rolling 12 months | BAG | confirmed | Not modeled (separate) |
| Volunteer time | "Employees are allocated 40 hours each year to volunteer" | BAG | confirmed | Not modeled (separate) |
| Part-time, new hires, states | Benefits "may differ" for some groups and territories; no pro-rating or state rules found | BAG | unverified | Edit `hoursPerYear` / `capHours` |
| Hours per day | 8 | convention | likely | Setting `hoursPerDay`, per-vacation `hoursPerDay` |

## The spreadsheet's assumptions

- **176 h cap**: matches the reported cap (likely). The sheet never applies it, so it overstates balances above 176 h. The app applies it.
- **14.7 h/month**: consistent with 176 h/year (14.67 h/month). The default semimonthly schedule gives 7.33 h twice a month, the same annual total.
- **+40 h reward**: not confirmed. PwC's milestone "time away" amount isn't published. The 40 h volunteer allocation is a different benefit and does not add to vacation. Enter the reward as an adjustment only if it appears on Anjali's balance.
- **8 h days, weekends**: the sheet counts days per month. The app counts actual workdays between dates and skips holidays and shutdowns.

## Open questions for Dante and Anjali

Check Anjali's time-off statement or PwC's internal HR portal for these:

1. Level and tenure: is she on 15 days (120 h) or 22 days (176 h) a year, and when does it change?
2. The cap at her rate, and whether reaching it stops accrual (assumed) or forfeits hours some other way.
3. When accrual is credited: each semimonthly pay date (assumed), monthly, or another schedule.
4. The firm holiday and shutdown dates for 2026-2028, including floating holidays.
5. The +40 h reward: what it is, when it was credited, whether it's already in her balance, whether it expires, and whether it counts toward the cap.
6. Whether a negative balance (borrowing) is allowed.
7. Whether any separate leave applies to the wedding (none found publicly).
