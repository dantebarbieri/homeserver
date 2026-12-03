import { dtoHolidaysFor, dtoMigrate, dtoSummary, dtoValidate, dtoYearSeries } from "../engine/dto.mjs";
import { addYears, migrate, validate } from "../engine/index.mjs";
import { editor } from "../editor.mjs";
import { installHelpers, toast } from "../helpers.mjs";
import { linkHooks, partnerPlan } from "../link.mjs";
import { saveQueue } from "../save.mjs";
import { dateLabel, dateSpan, escape as e, help, hours as rawHours, localDate, title, tripWarnings } from "../ui.mjs";
import { renderDtoChart } from "./chart.mjs";
import { dtoForms } from "./forms.mjs";

const API = "/api/microsoft/state";
const PARTNER = "Anjali’s PwC plan";
const $ = id => document.getElementById(id);
let state, result, queue, day = localDate();
let holidayYear = day.slice(0, 4), chartYear = +day.slice(0, 4);
function change(next) {
  const asOf = localDate();
  const candidate = dtoSummary(next, { today:asOf });
  if (!candidate.ok) throw new RangeError(candidate.errors[0].message);
  state = next; day = asOf; result = candidate; queue.edit(next); route();
}
const link = linkHooks({
  partner: partnerPlan({ api:"/api/state", migrate, validate, today:localDate }),
  owner: PARTNER,
  setLinkId(id, linkId) {
    const next = structuredClone(state), trip = next.vacations.find(v => v.id === id);
    if (!trip || trip.linkId === linkId) return;
    trip.linkId = linkId; change(next);
  },
  notify: (message, error) => error ? announce(message) : toast(message),
});
const modal = editor({ getState: () => state, getForecast: () => result, today: localDate, change, forms: dtoForms, link });
function announce(message, retry = false) {
  $("notice").hidden = false;
  $("notice").textContent = message;
  if (retry) {
    const b = document.createElement("button");
    b.textContent = "Reload"; b.onclick = () => location.reload(); $("notice").append(" ", b);
  }
}
const statusNames = { pending:"Unsaved", saving:"Saving…", saved:"Saved", error:"Retrying save", "too-large":"Plan too large to save", conflict:"Plan reloaded", ready:"Up to date" };
function status(value, detail) {
  for (const id of ["save","edit-save"]) {
    const el = $(id);
    el.textContent = statusNames[value] ?? value;
    el.dataset.status = value;
    el.title = value === "too-large" ? "Remove unused entries or shorten notes. Your edits are still here."
      : detail ? `${detail} Your changes are still here. Retrying automatically.` : "";
  }
}
function decode(data) {
  if (!data || !Number.isSafeInteger(data.revision) || data.revision < 0 || !Object.hasOwn(data, "state")) throw new Error("Unrecognized server response.");
  const next = dtoMigrate(data.state, localDate());
  const check = dtoValidate(next);
  if (!check.ok) throw new Error(`Invalid stored plan: ${check.errors[0].path} — ${check.errors[0].message}`);
  return next;
}
async function load() {
  try {
    const response = await fetch(API, { cache:"no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    state = decode(data);
    queue = saveQueue({ revision:data.revision, status, conflict(remote) {
      state = decode(remote); modal.close(); refresh();
      announce("Someone else saved first. Their plan has been loaded; your conflicting edits weren’t saved. Re-enter any changes you still want.");
    }, async put(baseRevision, snapshot, keepalive) {
      const body = JSON.stringify({ baseRevision, state:snapshot });
      const r = await fetch(API, { method:"PUT", headers:{"Content-Type":"application/json"}, body,
        keepalive:keepalive && new Blob([body]).size < 64000 });
      return { code:r.status, data:[200,409].includes(r.status) ? await r.json() : null };
    } });
    status(data.revision ? "saved" : "ready"); refresh();
  } catch (error) {
    status("Load failed");
    announce(`Couldn’t open your plan. ${error.message} Reload the page to try again.`, true);
  }
}

const number = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 });
// Old-policy totals are prorated, so show tenths rather than ui.mjs's hundredths.
const hours = v => rawHours(v == null ? v : Math.round(v * 10) / 10);
function days(h) {
  const perDay = state.settings.hoursPerDay;
  if (!perDay) return "";
  const n = h / perDay;
  return `${number.format(n)} ${n === 1 ? "day" : "days"}`;
}
const editButton = (type, i, name) => `<button data-edit="${type}" data-index="${i}" aria-label="Edit ${e(name)}">Edit</button>`;
const empty = text => `<p class="empty">${e(text)}</p>`;
const warning = w => `<div class="notice ${e(w.severity)}">${e(w.message)}</div>`;
const row = (a,b,btn = "") => `<div class="row"><div>${a}</div><div class="push">${b}</div>${btn}</div>`;
const metric = (label, value, sub) => `<div class="metric"><div class="label">${label}</div><strong>${e(value)}</strong><small>${e(sub)}</small></div>`;

function chart() {
  if (!result || $("plan").hidden) return;
  const series = dtoYearSeries(state, chartYear, { today:day });
  const carriedIn = result.years.find(y => y.year === chartYear)?.carriedInHours ?? 0;
  renderDtoChart($("chart"), $("readout"), { series, today:day, trips:result.trips, carriedIn });
}
function metrics() {
  const { current:cur, pace, trailing } = result, year = day.slice(0, 4);
  if (!cur) { $("metrics").innerHTML = metric("Left to take", "—", `Your plan starts ${dateLabel(state.settings.hireDate)}.`); return; }
  const ahead = pace.takenHours - pace.legacyHours;
  $("metrics").innerHTML = metric(`Left to take in ${year}` + help("left to take", `What Microsoft’s pre-2023 policy would have given you in ${year} (${hours(cur.legacyHours)}), minus time off taken, booked and tentative. Weekends and holidays don’t count. Hours carried over from last year aren’t included.`),
      hours(cur.leftHours), cur.leftHours ? `${days(cur.leftHours)} · of ${hours(cur.legacyHours)}` : cur.overHours ? `${hours(cur.overHours)} more than the old policy` : "You’ve matched the old policy")
    + metric("Taken so far" + help("pace", "Pace is what the old policy would have credited by today: vacation on the 15th and last day of each month, and personal days on Jan 1 or your start date."),
      hours(pace.takenHours), Math.abs(ahead) < 0.01 ? "Right on pace" : ahead > 0 ? `${hours(ahead)} ahead of pace` : `${hours(-ahead)} behind pace`)
    + metric(`Old policy in ${year}`, hours(cur.legacyHours), `${days(cur.legacyHours)} · ${hours(cur.legacyVacationHours)} vacation + ${hours(cur.legacyPersonalHours)} personal${cur.carriedInHours ? `, plus ${hours(cur.carriedInHours)} carried over from ${+year - 1}` : ""}`)
    + metric("Last 12 months" + help("last 12 months", `Time off taken from ${dateLabel(trailing.from)} through today, against what the old policy would have credited over the same stretch.`),
      hours(trailing.takenHours), `Old policy ${hours(trailing.legacyHours)}`);
  let advice;
  if (cur.leftHours > 0) {
    advice = `To take what the old policy would have given you this year, plan ${hours(cur.leftHours)} (${days(cur.leftHours)}) more before Dec 31.`;
    if (cur.tentativeHours > 0) advice += ` That counts your tentative trips. Without them, you’d need ${hours(cur.leftWithoutTentativeHours)}.`;
    advice += ` You have ${cur.openWorkdays} open ${cur.openWorkdays === 1 ? "workday" : "workdays"} left.`;
  } else if (cur.leftWithoutTentativeHours > 0) {
    advice = `You’ll match the old policy if your tentative trips happen. Without them, you’d need ${hours(cur.leftWithoutTentativeHours)} more.`;
  } else advice = "You’ve planned at least what the old policy would have given you this year.";
  $("year-end").innerHTML = `<p class="plan-note">${e(advice)}</p>` + result.warnings.filter(w => !w.vacationId && !w.vacationIds).map(warning).join("");
}
function trips() {
  const byId = new Map(state.vacations.map((v, i) => [v.id, i]));
  const groups = new Map();
  for (const t of [...result.trips].sort((a,b) => b.start.localeCompare(a.start) || b.end.localeCompare(a.end))) {
    const y = t.start.slice(0, 4);
    if (!groups.has(y)) groups.set(y, []);
    groups.get(y).push(t);
  }
  // Past years start collapsed; keep any the user opened across re-renders.
  const opened = new Set([...$("vacations").querySelectorAll("details.year[open]")].map(d => d.dataset.year));
  const thisYear = day.slice(0, 4);
  $("vacations").innerHTML = [...groups].map(([y, list]) => {
    const total = result.years.find(r => String(r.year) === y)?.totalHours;
    const sum = total == null ? "" : `${hours(total)} in ${e(y)}`;
    let warned = false;
    const rows = list.map(t => {
      const name = t.label || "Trip";
      const tag = t.when === "past" ? "Taken" : t.when === "now" ? "Underway" : title(t.status);
      const split = Object.keys(t.years).length > 1 ? Object.entries(t.years).map(([yy, h]) => `${hours(h)} in ${yy}`).join(" · ")
        : `${t.workdays} ${t.workdays === 1 ? "workday" : "workdays"}`;
      const notes = tripWarnings(result.warnings, t.id);
      if (notes.length) warned = true;
      return row(`<strong>${e(name)}</strong><span class="secondary">${dateSpan(t.start, t.end)}</span><span class="tag">${tag}</span>${t.linkId ? ` <span class="tag" title="Also on ${PARTNER}">Linked</span>` : ""}`,
        `<strong>${hours(t.hours)}</strong><span class="secondary">${e(split)}</span>`, editButton("vacations", byId.get(t.id), name))
        + notes.map(warning).join("");
    }).join("");
    if (y >= thisYear) return `<h3 class="group">${e(y)}<span>${sum}</span></h3>` + rows;
    const open = opened.has(y) || warned || list.some(t => t.when !== "past");
    const count = `${list.length} ${list.length === 1 ? "trip" : "trips"}`;
    return `<details class="year" data-year="${e(y)}"${open ? " open" : ""}><summary><h3>${e(y)}</h3><span>${sum ? `${sum} · ` : ""}${count}</span></summary>${rows}</details>`;
  }).join("") || empty(`No trips yet. Add past trips back to ${dateLabel(state.settings.hireDate)} to see your history.`);
}
const policyNames = { legacy:"Accrued PTO", mixed:"DTO from Jan 16", dto:"DTO" };
function years() {
  const thisYear = +day.slice(0, 4);
  const body = result.years.map(y => {
    const planned = y.bookedHours + y.tentativeHours;
    const [gap, tone] = y.overHours ? [`${hours(y.overHours)} over`, "met"] : y.leftHours ? [`${hours(y.leftHours)} ${y.year < thisYear ? "short" : "left"}`, y.year < thisYear ? "short" : ""] : ["Met", "met"];
    return `<tr${y.year === thisYear ? ' class="current"' : ""}><th scope="row">${y.year}<small>${policyNames[y.policy]}</small></th><td data-label="Taken">${hours(y.takenHours)}</td>`
      + `<td data-label="Planned">${planned ? hours(planned) : "—"}${y.tentativeHours ? `<small>${hours(y.tentativeHours)} tentative</small>` : ""}</td>`
      + `<td data-label="Old policy">${hours(y.legacyHours)}<small>${days(y.legacyHours)}${y.carriedInHours ? ` · +${hours(y.carriedInHours)} from ${y.year - 1}` : ""}</small></td><td class="key gap ${tone}" data-label="vs old policy">${gap}</td></tr>`;
  }).join("");
  $("years").innerHTML = `<div class="table-wrap"><table class="years"><thead><tr><th scope="col">Year</th><th scope="col">Taken</th><th scope="col">Planned</th>`
    + `<th scope="col">Old policy</th><th scope="col">vs old policy</th></tr></thead><tbody>${body}</tbody></table></div>`;
}
function legacy() {
  const L = result.legacy, cur = result.current;
  const entries = [
    ["Your tier today", `${hours(L.tierToday.hoursPerYear)} / year${L.tierToday.afterYears ? ` · after ${L.tierToday.afterYears} years` : ""}`],
    ["Next tier", L.nextTier ? `${hours(L.nextTier.hoursPerYear)} / year from ${dateLabel(L.nextTier.date)}` : "None"],
    ["Balance today" + help("old-policy balance", "What your balance would be after the time off you’ve taken. Below zero means you’ve taken more than the old policy allowed."), hours(L.balanceToday)],
    ["Lowest this year", cur?.lowestBalance ? `${hours(cur.lowestBalance.hours)} on ${dateLabel(cur.lowestBalance.date, "short")}` : "—"],
    ["Carryover limit", hours(L.carryoverHours)],
  ];
  $("legacy").innerHTML = `<p class="secondary lead">Your balance under the pre-2023 policy, given the time off you’ve taken and planned. Personal days are used first and don’t carry over. Unused vacation carries over up to the limit. Time off beyond the balance isn’t charged to the next year, since DTO covered it.</p>`
    + `<dl class="rule-grid">${entries.map(([k, v]) => `<div><dt>${k}</dt><dd>${e(v)}</dd></div>`).join("")}</dl>`
    + result.years.map(y => row(`<strong>${y.year}</strong>`, [`${hours(y.balanceEnd)} carried over`, y.forfeitedHours && `${hours(y.forfeitedHours)} lost`,
      y.deficitHours && `${hours(y.deficitHours)} beyond the balance`].filter(Boolean).join(" · "))).join("");
}
function overview() {
  $("today").textContent = dateLabel(day);
  const choices = result.years.map(y => y.year);
  if (!choices.includes(chartYear)) chartYear = choices.includes(+day.slice(0, 4)) ? +day.slice(0, 4) : choices.at(-1);
  $("chart-year").innerHTML = choices.map(y => `<option ${y === chartYear ? "selected" : ""}>${y}</option>`).join("");
  metrics(); trips(); years(); legacy(); chart();
}
function policy() {
  const s = state.settings;
  const entries = [
    ["Hire date", dateLabel(s.hireDate)],
    ["Personal days (old policy)", `${hours(s.legacyPersonalHours)} / year`],
    ["Carryover limit (old policy)", s.legacyCarryoverHours == null ? "One year’s accrual" : hours(s.legacyCarryoverHours)],
    ["Workweek", `${s.workdays.map(n => ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"][n-1]).join(", ")} · ${hours(s.hoursPerDay)} / day`],
  ];
  $("rules").innerHTML = `<dl class="rule-grid">${entries.map(([k, v]) => `<div><dt>${k}</dt><dd>${e(v)}</dd></div>`).join("")}</dl>`;
  const mine = result.legacy.tierToday.afterYears;
  $("tiers").innerHTML = s.legacyTiers.map((t, i) => ({ t, i })).sort((a,b) => a.t.afterYears - b.t.afterYears).map(({ t, i }) => row(
    `<strong>${t.afterYears ? `After ${t.afterYears} ${t.afterYears === 1 ? "year" : "years"}` : "From your hire date"}</strong><span class="secondary">${dateLabel(addYears(s.hireDate, t.afterYears))}</span>${t.afterYears === mine ? ' <span class="tag">Your tier</span>' : ""}`,
    `${hours(t.hoursPerYear)} / year<span class="secondary">${days(t.hoursPerYear)}</span>`, editButton("legacyTiers", i, `tier after ${t.afterYears} years`))).join("") || empty("No tiers.");
  const thisYear = +day.slice(0, 4), set = new Set([holidayYear]);
  for (let y = Math.min(+s.hireDate.slice(0, 4), thisYear); y <= thisYear + 2; y++) set.add(String(y));
  for (const h of s.holidays) set.add(h.date.slice(0, 4));
  for (const y of s.noHolidayYears) set.add(String(y));
  $("year").innerHTML = [...set].sort().map(y => `<option ${y === holidayYear ? "selected" : ""}>${e(y)}</option>`).join("");
  const hints = { template:"From the built-in calendar, based on holidays.microsoft.com. Edit it if yours differs.", estimate:"Estimated from Microsoft’s usual pattern. Check holidays.microsoft.com and edit it to match." };
  $("holidays").innerHTML = dtoHolidaysFor(s, +holidayYear).slice().sort((a,b) => a.date.localeCompare(b.date)).map(v => row(
    `<strong>${e(v.name || "Holiday")}</strong><span class="secondary">${dateLabel(v.date)}</span>`,
    v.source !== "user" ? `${v.source === "estimate" ? "Estimate" : "Template"}${help("holiday date", hints[v.source])}` : "",
    `<button data-holiday="${e(v.date)}" aria-label="Edit ${e(v.name || "holiday")}">Edit</button>`)).join("") || empty("No holidays in this year.");
}
function route() {
  if (!state) return;
  const isPolicy = location.hash === "#policy";
  $("plan").hidden = isPolicy; $("policy").hidden = !isPolicy;
  for (const k of ["plan","policy"]) {
    if (k === (isPolicy ? "policy" : "plan")) $(`${k}-link`).setAttribute("aria-current","page");
    else $(`${k}-link`).removeAttribute("aria-current");
  }
  if (isPolicy) policy(); else overview();
}
function refresh() {
  day = localDate();
  result = dtoSummary(state, { today:day });
  route();
}
installHelpers();
document.addEventListener("click", event => {
  const b = event.target.closest("button");
  if (!b) return;
  if (b.dataset.holiday) modal.open("holidays", -1, dtoHolidaysFor(state.settings, +holidayYear).find(h => h.date === b.dataset.holiday));
  if (b.dataset.add) modal.open(b.dataset.add);
  if (b.dataset.edit) modal.open(b.dataset.edit, b.hasAttribute("data-index") ? +b.dataset.index : -1);
});
$("year").onchange = ev => { holidayYear = ev.target.value; policy(); };
$("chart-year").onchange = ev => { chartYear = +ev.target.value; chart(); };
window.addEventListener("hashchange", route);
let chartWidth = 0;
new ResizeObserver(([entry]) => {
  if (entry.contentRect.width && chartWidth !== entry.contentRect.width) { chartWidth = entry.contentRect.width; chart(); }
}).observe($("chart"));
window.addEventListener("beforeunload", ev => { if (queue?.dirty || modal.incomplete) { ev.preventDefault(); ev.returnValue = ""; } });
window.addEventListener("pagehide", () => queue?.flush(true));
window.addEventListener("online", () => queue?.flush());
document.addEventListener("visibilitychange", () => {
  if (document.hidden) queue?.flush(true); else if (state && day !== localDate()) refresh();
});
setInterval(() => { if (state && day !== localDate()) refresh(); }, 60000);
load();
