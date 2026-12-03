import { holidayTemplate, holidaysFor } from "./engine/index.mjs";

// Mutates only the editor's draft. Advancing the last stored year also makes
// every intervening year authoritative, so preserve its dates first. `template`
// is the plan's holiday calendar (PwC by default).
export function writeHoliday(settings, previousDate, replacement, template = holidayTemplate) {
  const year = date => Number(date.slice(0,4));
  const dates = settings.holidays;
  const latest = dates.reduce((max,h) => Math.max(max,year(h.date)),0);
  const through = Math.max(previousDate ? year(previousDate) : 0,replacement ? year(replacement.date) : 0);
  if (latest) {
    for (let y = latest+1; y <= through; y++) {
      dates.push(...holidaysFor(settings,y,template).map(h => ({...h,source:"template"})));
    }
  }
  const index = previousDate ? dates.findIndex(h => h.date === previousDate) : -1;
  if (previousDate && index < 0) throw new RangeError("Holiday no longer exists.");
  if (replacement && dates.some((h,i) => i !== index && h.date === replacement.date)) throw new RangeError("That date already has a holiday. Edit the existing entry.");
  if (index >= 0) dates.splice(index,1);
  if (replacement) dates.push({...replacement,source:"user"});
  if (previousDate && !dates.some(h => year(h.date) === year(previousDate)) && !settings.noHolidayYears.includes(year(previousDate))) {
    settings.noHolidayYears.push(year(previousDate));
  }
}
