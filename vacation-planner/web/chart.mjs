import { addDays, addMonths, diffDays } from "./engine/index.mjs";
import { dateLabel, escape, hours } from "./ui.mjs";

// Plot area and round-numbered axes for `count` daily points spanning low..high.
export function frame(count, low, high, width) {
  const left = 42, right = width - 12, top = 21, bottom = 179;
  const raw = Math.max(1, (high - low) / 4), power = 10 ** Math.floor(Math.log10(raw));
  const step = ([1, 2, 2.5, 5, 10].find(v => v * power >= raw) ?? 10) * power;
  const min = Math.floor(low / step) * step, max = Math.max(min + step, Math.ceil(high / step) * step);
  return { left, right, top, bottom, min, max, step,
    x: i => left + i / Math.max(1, count - 1) * (right - left),
    y: v => bottom - (v - min) / (max - min) * (bottom - top),
  };
}

export function scale(series, reserve, width) {
  let low = 0, high = reserve;
  for (const d of series) { low = Math.min(low, d.balance); high = Math.max(high, d.balance, d.cap ?? 0); }
  return frame(series.length, low, high, width);
}

export function stepPath(series, key, { x, y }) {
  let path = "", last = null;
  const point = i => x(i).toFixed(2);
  series.forEach((day, i) => {
    const v = day[key];
    if (v == null) { last = null; return; }
    if (last == null) path += `M${point(i)},${y(v).toFixed(2)}`;
    else if (last !== v) path += `H${point(i)}V${y(v).toFixed(2)}`;
    if (i === series.length - 1 || series[i + 1][key] == null) path += `H${point(i)}`;
    last = v;
  });
  return path;
}

export function renderChart(svg, out, result, reserve, months) {
  const { today, vacations, warnings } = result;
  const data = months ? result.series.filter(d => d.date >= addDays(today, -14) && d.date <= addMonths(today, months)) : result.series;
  if (!data.length) { svg.replaceChildren(); out.textContent = "No forecast in this range."; return; }
  const width = Math.max(230, Math.round(svg.getBoundingClientRect().width));
  const s = scale(data, reserve, width);
  const { left, right, top, bottom, x, y } = s;
  const first = data[0].date, n = data.length, last = data.at(-1).date;
  const index = d => diffDays(first, d);
  const line = (x1, y1, x2, y2, cls) => `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" class="${cls}"/>`;
  const text = (px, py, value, anchor = "middle") => `<text x="${px}" y="${py}" text-anchor="${anchor}">${escape(value)}</text>`;
  let grid = "", bands = "", marks = "";
  const holidayByDate = new Map(result.holidays.filter(h => h.date >= first && h.date <= last).map(h => [h.date,h]));
  for (const h of holidayByDate.values()) {
    const estimated = h.source !== "user";
    const px = x(index(h.date));
    marks += estimated ? `<circle class="holiday-estimate" cx="${px}" cy="${bottom+5}" r="2"/>`
      : `<rect class="holiday-tick" x="${px-1}" y="${bottom+2}" width="2" height="6"/>`;
  }
  for (let t = s.min; t <= s.max; t += s.step) grid += line(left, y(t), right, y(t), "grid") + text(left - 8, y(t) + 4, t, "end");
  const ticks = Math.min(n, width < 500 ? 3 : 6);
  for (let j = 0; j < ticks; j++) {
    const i = Math.round(j / Math.max(1, ticks - 1) * (n - 1));
    grid += text(x(i), 202, dateLabel(data[i].date, n > 65 ? "month" : "short"), j === 0 ? "start" : j === ticks - 1 ? "end" : "middle");
  }
  for (const v of vacations) {
    if (v.start > last || v.end < first) continue;
    const a = x(Math.max(0, index(v.start) - 0.5)), b = x(Math.min(n - 1, index(v.end) + 0.5));
    bands += `<rect class="band" x="${a}" y="${top}" width="${Math.max(1, b - a)}" height="${bottom - top}"/>`;
  }
  const ti = index(today);
  if (ti >= 0 && ti < n) marks += line(x(ti), top, x(ti), bottom, "today") + text(x(ti), 13, "Today", ti < n / 10 ? "start" : "middle");
  const path = stepPath(data, "balance", s);
  const capDate = result.summary.capReachedDate;
  const zeroDate = result.summary.zeroReachedDate;
  const zeroLabel = result.summary.keyDates.find(d => d.kind === "zero-reached")?.label;
  if (capDate && capDate !== zeroDate && capDate >= first && capDate <= last) {
    const i = index(capDate);
    marks += `<rect class="cap-point" x="${x(i)-3}" y="${y(data[i].balance)-3}" width="6" height="6"><title>Accrual cap reached · ${dateLabel(capDate)}</title></rect>`;
  }
  if (zeroDate && zeroDate >= first && zeroDate <= last) {
    const i = index(zeroDate);
    marks += `<path class="zero-point" d="M0 -6L6 0L0 6L-6 0Z" transform="translate(${x(i)} ${y(data[i].balance)})"><title>${escape(zeroLabel)} · ${dateLabel(zeroDate)}</title></path>`;
  }
  const datedWarnings = warnings.filter(w => w.date >= first && w.date <= last && ["cap-forfeit", "negative-balance", "below-reserve", "near-cap"].includes(w.kind));
  for (const w of datedWarnings) {
    if (w.date === zeroDate) continue;
    const i = index(w.date);
    marks += `<circle class="marker" cx="${x(i)}" cy="${y(data[i].balance)}" r="4"><title>${escape(w.kind)} · ${dateLabel(w.date)}</title></circle>`;
  }
  svg.setAttribute("viewBox", `0 0 ${width} 211`);
  svg.innerHTML = `${grid}<path class="wash" d="${path}V${bottom}H${left}Z"/>${bands}
    <path class="cap" d="${stepPath(data, "cap", s)}"/>${reserve ? line(left, y(reserve), right, y(reserve), "reserve") : ""}
    <path class="balance-line" d="${path}"/>${marks}<g class="cursor" visibility="hidden">${line(0, top, 0, bottom, "guide")}<circle r="4"/></g>`;
  const cursor = svg.querySelector(".cursor");
  // Keep the inspected day when the SVG is redrawn on resize or rotation.
  const selected = svg.dataset.date;
  let active = selected && selected >= first && selected <= last ? index(selected) : Math.max(0, Math.min(n - 1, ti));
  function show(i) {
    active = Math.max(0, Math.min(n - 1, i));
    const d = data[active];
    svg.dataset.date = d.date;
    cursor.setAttribute("visibility", "visible");
    cursor.setAttribute("transform", `translate(${x(active)} 0)`);
    cursor.lastElementChild.setAttribute("cy", y(d.balance));
    const h = holidayByDate.get(d.date);
    const notes = [h && `${h.name || "Holiday"}${h.source === "estimate" ? " (estimated)" : h.source === "template" ? " (template)" : ""}`, d.date === capDate && "Accrual cap reached", d.date === zeroDate && zeroLabel, d.accrued && `+${hours(d.accrued)} accrued`, d.used && `${hours(d.used)} used`,
      d.adjusted && `${hours(d.adjusted)} adjustment`, d.forfeited && `${hours(d.forfeited)} lost`,
      ...vacations.filter(v => v.start <= d.date && v.end >= d.date).map(v => v.label || "Vacation"),
      ...datedWarnings.filter(w => w.date === d.date && !(d.date === zeroDate && w.kind === "negative-balance")).map(w => ({
        "cap-forfeit":"Accrual lost at cap", "negative-balance":"Negative balance", "below-reserve":"Below reserve", "near-cap":"Near cap",
      })[w.kind])].filter(Boolean);
    out.textContent = [dateLabel(d.date), hours(d.balance), ...notes].join(" · ");
    svg.setAttribute("aria-valuenow", active);
    svg.setAttribute("aria-valuetext", out.textContent);
    document.getElementById("prev-day").disabled = active === 0;
    document.getElementById("next-day").disabled = active === n-1;
  }
  svg.setAttribute("aria-valuemax", n - 1);
  show(active);
  document.getElementById("prev-day").onclick = () => show(active-1);
  document.getElementById("next-day").onclick = () => show(active+1);
  svg.onpointermove = svg.onpointerdown = e => show(Math.round((e.clientX - svg.getBoundingClientRect().left - left) / (right - left) * (n - 1)));
  svg.onkeydown = e => {
    const target = { ArrowRight: active + 1, ArrowUp: active + 1, ArrowLeft: active - 1, ArrowDown: active - 1,
      Home: 0, End: n - 1, PageUp: active + 30, PageDown: active - 30 }[e.key];
    if (target !== undefined) { e.preventDefault(); show(target); }
  };
}
