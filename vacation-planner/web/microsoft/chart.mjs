import { frame, stepPath } from "../chart.mjs";
import { dateLabel, escape, hours as rawHours } from "../ui.mjs";

const monthName = new Intl.DateTimeFormat(undefined, { month: "short", timeZone: "UTC" });
const hours = v => rawHours(v == null ? v : Math.round(v * 10) / 10);

// Straight segments between daily points; the goal grows a little every day.
function linePath(series, key, { x, y }) {
  return series.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(2)},${y(d[key]).toFixed(2)}`).join("");
}

// One calendar year of running totals from dtoYearSeries. `trips` are the
// summary's trips; `primary` is "legacy" or "goal"; `goal` names the goal.
export function renderDtoChart(svg, out, { series, today, trips, primary, goal }) {
  const n = series.length, first = series[0].date, last = series.at(-1).date;
  const width = Math.max(230, Math.round(svg.getBoundingClientRect().width));
  const high = Math.max(8, ...series.map(d => Math.max(d.taken ?? 0, d.planned ?? 0, d.possible ?? 0, d.legacy, d.goal)));
  const s = frame(n, 0, high, width);
  const { left, right, top, bottom, x, y } = s;
  const line = (x1, y1, x2, y2, cls) => `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" class="${cls}"/>`;
  const text = (px, py, value, anchor = "middle") => `<text x="${px}" y="${py}" text-anchor="${anchor}">${escape(value)}</text>`;
  let grid = "", bands = "", marks = "";
  for (let t = s.min; t <= s.max; t += s.step) grid += line(left, y(t), right, y(t), "grid") + text(left - 8, y(t) + 4, t, "end");
  const every = width < 500 ? 3 : 1;
  series.forEach((d, i) => {
    const month = Number(d.date.slice(5, 7));
    if (d.date.endsWith("-01") && (month - 1) % every === 0) grid += text(x(i), 202, monthName.format(new Date(`${d.date}T12:00:00Z`)), i ? "middle" : "start");
    if (d.holiday !== null) {
      marks += d.holidaySource === "estimate" ? `<circle class="holiday-estimate" cx="${x(i)}" cy="${bottom + 5}" r="2"/>`
        : `<rect class="holiday-tick" x="${x(i) - 1}" y="${bottom + 2}" width="2" height="6"/>`;
    }
  });
  const index = date => series.findIndex(d => d.date === date);
  for (const trip of trips) {
    if (trip.start > last || trip.end < first) continue;
    const a = x(Math.max(0, (trip.start < first ? 0 : index(trip.start)) - 0.5));
    const b = x(Math.min(n - 1, (trip.end > last ? n - 1 : index(trip.end)) + 0.5));
    bands += `<rect class="band${trip.status === "tentative" && trip.when !== "past" ? " tentative" : ""}" x="${a}" y="${top}" width="${Math.max(1, b - a)}" height="${bottom - top}"/>`;
  }
  const ti = index(today);
  if (ti >= 0) marks += line(x(ti), top, x(ti), bottom, "today") + text(x(ti), 13, "Today", ti < n / 10 ? "start" : ti > n * 0.9 ? "end" : "middle");
  const taken = stepPath(series, "taken", s);
  const differs = series.some(d => d.possible !== d.planned);
  svg.setAttribute("viewBox", `0 0 ${width} 211`);
  svg.innerHTML = `${grid}${bands}${taken ? `<path class="wash" d="${taken}V${bottom}H${left}Z"/>` : ""}
    <path class="goal-line${primary === "goal" ? " primary" : ""}" d="${linePath(series, "goal", s)}"/>
    <path class="legacy-line${primary === "legacy" ? " primary" : ""}" d="${stepPath(series, "legacy", s)}"/>
    ${differs ? `<path class="possible-line" d="${stepPath(series, "possible", s)}"/>` : ""}
    <path class="planned-line" d="${stepPath(series, "planned", s)}"/><path class="taken-line" d="${taken}"/>
    ${marks}<g class="cursor" visibility="hidden">${line(0, top, 0, bottom, "guide")}<circle r="4"/></g>`;
  const cursor = svg.querySelector(".cursor");
  const names = new Map(trips.map(t => [t.id, t.label || "Trip"]));
  // Keep the inspected day when the SVG is redrawn on resize or rotation.
  const kept = svg.dataset.date ? index(svg.dataset.date) : -1;
  let active = kept >= 0 ? kept : ti >= 0 ? ti : n - 1;
  function show(i) {
    active = Math.max(0, Math.min(n - 1, i));
    const d = series[active];
    svg.dataset.date = d.date;
    cursor.setAttribute("visibility", "visible");
    cursor.setAttribute("transform", `translate(${x(active)} 0)`);
    cursor.lastElementChild.setAttribute("cy", y(d.taken ?? d.planned));
    const totals = d.taken != null ? [`Taken ${hours(d.taken)}`]
      : [`Planned ${hours(d.planned)}`, d.possible !== d.planned ? `With tentative ${hours(d.possible)}` : ""];
    const holiday = d.holiday !== null && `${d.holiday || "Holiday"}${d.holidaySource === "estimate" ? " (estimated)" : ""}`;
    out.textContent = [dateLabel(d.date), ...totals, `Old policy ${hours(d.legacy)}`, `${goal} ${hours(d.goal)}`, holiday,
      ...d.trips.map(id => names.get(id))].filter(Boolean).join(" · ");
    svg.setAttribute("aria-valuenow", active);
    svg.setAttribute("aria-valuetext", out.textContent);
    document.getElementById("prev-day").disabled = active === 0;
    document.getElementById("next-day").disabled = active === n - 1;
  }
  svg.setAttribute("aria-valuemax", n - 1);
  show(active);
  document.getElementById("prev-day").onclick = () => show(active - 1);
  document.getElementById("next-day").onclick = () => show(active + 1);
  svg.onpointermove = svg.onpointerdown = e => show(Math.round((e.clientX - svg.getBoundingClientRect().left - left) / (right - left) * (n - 1)));
  svg.onkeydown = e => {
    const target = { ArrowRight: active + 1, ArrowUp: active + 1, ArrowLeft: active - 1, ArrowDown: active - 1,
      Home: 0, End: n - 1, PageUp: active + 30, PageDown: active - 30 }[e.key];
    if (target !== undefined) { e.preventDefault(); show(target); }
  };
}
