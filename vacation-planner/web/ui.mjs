import { diffDays, isDate, makeDate } from "./engine/index.mjs";

const number = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });
const formats = new Map();
export const hours = value => value == null ? "—" : `${number.format(value)} h`;
export const localDate = (d = new Date()) => makeDate(d.getFullYear(), d.getMonth() + 1, d.getDate());
export function dateLabel(date, mode = "full") {
  if (!date) return "—";
  if (!formats.has(mode)) formats.set(mode, new Intl.DateTimeFormat(undefined, {
    month: "short", day: mode === "month" ? undefined : "numeric",
    year: mode === "short" ? undefined : "numeric", timeZone: "UTC",
  }));
  return formats.get(mode).format(new Date(`${date}T12:00:00Z`));
}
const spanFormat = new Intl.DateTimeFormat(undefined,{month:"short",day:"numeric",year:"numeric",timeZone:"UTC"});
export function dateSpan(start, end) {
  return spanFormat.formatRange(new Date(`${start}T12:00:00Z`),new Date(`${end}T12:00:00Z`));
}
export function holidayHint(d) {
  const sourceNote = d.estimated || d.sources.includes("template") ? " Check estimated dates against the firm calendar." : "";
  return `${d.names.join(", ")}. ${dateSpan(d.offStart,d.offEnd)}: ${d.daysOff} ${d.daysOff === 1 ? "day" : "days"} off without PTO.${sourceNote}`;
}
export function rangeError(start, end) {
  if (!isDate(start) || !isDate(end)) return "Choose a start and end date.";
  if (end < start) return "End date must be on or after the start.";
  return diffDays(start, end) > 366 ? "Choose a range of at most 367 days." : "";
}
export const escape = value => String(value ?? "").replace(/[&<>"']/g, c => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[c]);
export const title = s => s[0].toUpperCase() + s.slice(1);
export const tripWarnings = (warnings, id) => warnings.filter(w =>
  w.vacationId === id || w.otherVacationId === id || w.vacationIds?.includes(id));
let tipId = 0;
export function help(label, text) {
  const id = `tip-${++tipId}`;
  return `<span class="helper"><button type="button" class="help-toggle" aria-label="About ${escape(label)}" aria-describedby="${id}" aria-expanded="false">?</button><span id="${id}" class="tip" role="tooltip" popover="manual">${escape(text)}</span></span>`;
}
