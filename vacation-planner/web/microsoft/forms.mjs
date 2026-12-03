import { dtoHolidayTemplate, dtoTripDays, dtoValidate } from "../engine/dto.mjs";
import { VACATION_STATUSES, newId } from "../engine/index.mjs";
import { writeHoliday } from "../calendar.mjs";
import { fieldKit } from "../editor.mjs";

export const dtoForms = {
  unit: "DTO",
  names: { vacations: "trip", settings: "settings", holidays: "holiday", legacyTiers: "old-policy tier" },
  collection: (state, type) => ["holidays", "legacyTiers"].includes(type) ? state.settings[type] : state[type],
  validate: dtoValidate,
  preview: (v, state) => dtoTripDays(v, state.settings),
  writeHoliday: (settings, previousDate, replacement) => writeHoliday(settings, previousDate, replacement, dtoHolidayTemplate),
  initial(type) {
    if (type === "holidays") return { date: "", name: "", source: "user" };
    if (type === "legacyTiers") return { id: newId("tier"), afterYears: null, hoursPerYear: null };
    return { id: newId("vacations"), label: "", start: "", end: "", note: "", status: "booked", kind: "vacation", dayHours: {}, hoursPerDay: null, totalHours: null, linkId: null };
  },
  fields(type, value) {
    const { num, text, date, pick, workweek } = fieldKit(value);
    if (type === "vacations") return text("label", "Trip name")
      + pick("status", "Status", VACATION_STATUSES, {}, "Days up to today count as taken either way. Tentative trips count toward what’s left, but you can see the total without them.")
      + date("start", "First day off") + date("end", "Last day off")
      + num("totalHours", "Total override (h)", 'min="0" max="10000" placeholder="Automatic"', "Optional. Replaces the calculated hours for the whole trip.")
      + num("hoursPerDay", "Hours per workday", 'min="0" max="24" placeholder="Settings default"', "Use fewer hours for partial days. A total override takes precedence.")
      + text("note", "Note");
    if (type === "holidays") return date("date", "Date") + text("name", "Holiday name");
    if (type === "legacyTiers") return num("afterYears", "After completed years", 'min="0" max="60" required', "Starts on that work anniversary. Every plan needs a tier at 0 years.")
      + num("hoursPerYear", "Vacation (h / year)");
    return date("hireDate", "Hire date", "Your start date. The old policy’s tiers start on your work anniversaries.")
      + num("legacyPersonalHours", "Personal days (h / year)", undefined, "The old policy added two personal days a year. They were used first and didn’t carry over.")
      + num("legacyCarryoverHours", "Carryover limit (h)", 'min="0" max="10000" placeholder="One year’s accrual"', "Old-policy vacation above this was lost on Dec 31. Leave blank for one year’s accrual at your tier.")
      + num("hoursPerDay", "Hours per workday", 'min="0" max="24" required')
      + workweek();
  },
};
