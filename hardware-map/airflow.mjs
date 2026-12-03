import { boardThermistors, demoDisks, temperatureAverage } from "./metric-model.mjs";
import { driveIds } from "./relations.mjs";

// Keep display-only synthetic placements out of the live inventory path.
export function driveFace(read, bindings, demo) {
  const slots = new Map();
  if (demo) {
    demoDisks.filter(disk => disk.kind === "Physical HDD").forEach((disk, i) => slots.set(driveIds[i], disk.id));
  } else {
    for (const disk of bindings) {
      if (disk.kind === "hdd" && disk.mapping === "confirmed") slots.set(`drive-${disk.slot}`, disk.id);
    }
  }
  const values = driveIds.map(slot => slots.has(slot) ? read(`temp-${slots.get(slot)}`) : null);
  return [0, 4, 8].map(start => {
    const bays = values.slice(start, start + 4);
    return { bays, ...temperatureAverage(bays) };
  });
}

export function acrossFace(cages) {
  return temperatureAverage(cages[2].bays.map((right, i) => {
    const left = cages[0].bays[i];
    return Number.isFinite(right) && Number.isFinite(left) ? right - left : null;
  }));
}

export const caseBounds = { x: 36, y: 66, width: 1363, height: 723 };
const palette = ["#55aaff", "#69dece", "#ffc478", "#ff655e"];
export const neutral = "#b5c3cc";
const heat = value => Math.max(0, Math.min(1, (value - 25) / 30));
export function color(value) {
  if (!Number.isFinite(value)) return neutral;
  const t = heat(value) * 3, index = Math.min(2, Math.floor(t));
  return `color-mix(in srgb, ${palette[index]} ${(1 - t + index) * 100}%, ${palette[index + 1]})`;
}
export const degrees = value => Number.isFinite(value) ? `${value.toFixed(1)}°` : "—";
export const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
export function ramp(stops, t) {
  const x = Math.max(0, Math.min(1, t)) * (stops.length - 1), i = Math.min(stops.length - 2, Math.floor(x)), f = x - i;
  return stops[i].map((channel, k) => channel + (stops[i + 1][k] - channel) * f);
}
const heatStops = palette.map(rgb);

// Absolute M/C/S/Q only, resampled to equal arc-length steps without the DOM.
export function samplePath(d, step = 20) {
  const tokens = d.match(/[A-Za-z]|-?\d*\.?\d+/g) ?? [];
  const dense = [];
  let i = 0, command, point = [0, 0], control = null;
  const take = () => [Number(tokens[i++]), Number(tokens[i++])];
  const cubic = (c1, c2, end) => {
    const [x0, y0] = point;
    for (let k = 1; k <= 48; k++) {
      const t = k / 48, s = 1 - t, a = s * s * s, b = 3 * s * s * t, c = 3 * s * t * t, e = t * t * t;
      dense.push([a * x0 + b * c1[0] + c * c2[0] + e * end[0], a * y0 + b * c1[1] + c * c2[1] + e * end[1]]);
    }
    point = end;
  };
  while (i < tokens.length) {
    if (/[A-Z]/.test(tokens[i])) command = tokens[i++];
    if (command === "M") {
      point = take(); control = null;
      dense.push(point);
    } else if (command === "C") {
      const c1 = take(), c2 = take();
      cubic(c1, c2, take()); control = c2;
    } else if (command === "S") {
      const c1 = control ? [2 * point[0] - control[0], 2 * point[1] - control[1]] : point, c2 = take();
      cubic(c1, c2, take()); control = c2;
    } else if (command === "Q") {
      const q = take(), end = take(), start = point;
      cubic([start[0] + 2 / 3 * (q[0] - start[0]), start[1] + 2 / 3 * (q[1] - start[1])],
        [end[0] + 2 / 3 * (q[0] - end[0]), end[1] + 2 / 3 * (q[1] - end[1])], end);
      control = null;
    } else {
      throw new Error(`Unsupported path command ${command}`);
    }
  }
  const points = [dense[0]];
  let carried = 0;
  for (let k = 1; k < dense.length; k++) {
    let [x, y] = dense[k - 1];
    const [bx, by] = dense[k];
    let length = Math.hypot(bx - x, by - y);
    while (carried + length >= step) {
      const t = (step - carried) / length;
      x += (bx - x) * t; y += (by - y) * t;
      points.push([x, y]);
      length = Math.hypot(bx - x, by - y);
      carried = 0;
    }
    carried += length;
  }
  if (carried > step / 4 || points.length === 1) points.push(dense.at(-1));
  else points[points.length - 1] = dense.at(-1);
  return points.map(([x, y]) => ({ x, y }));
}

// Assumed direction everywhere in the case, blended from the drawn streams. Reach fades with distance from them.
export function flowField(streams, bounds = caseBounds, cell = 16) {
  const segments = [];
  for (const points of streams) {
    for (let k = 1; k < points.length; k++) {
      const a = points[k - 1], b = points[k], length = Math.hypot(b.x - a.x, b.y - a.y);
      if (length) segments.push([(a.x + b.x) / 2, (a.y + b.y) / 2, (b.x - a.x) / length, (b.y - a.y) / length]);
    }
  }
  const columns = Math.ceil(bounds.width / cell) + 1, rows = Math.ceil(bounds.height / cell) + 1;
  const u = new Float32Array(columns * rows), v = new Float32Array(columns * rows), reach = new Float32Array(columns * rows);
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < columns; c++) {
      const x = bounds.x + c * cell, y = bounds.y + r * cell;
      let su = 0, sv = 0, nearest = Infinity;
      for (const [sx, sy, du, dv] of segments) {
        const d2 = (x - sx) ** 2 + (y - sy) ** 2, w = 1 / (d2 + 400) ** 2;
        su += w * du; sv += w * dv;
        if (d2 < nearest) nearest = d2;
      }
      const index = r * columns + c, norm = Math.hypot(su, sv) || 1;
      u[index] = su / norm; v[index] = sv / norm;
      reach[index] = Math.exp(-nearest / (2 * 90 ** 2));
    }
  }
  return {
    bounds, cell, columns, rows, u, v, reach,
    sample(x, y) {
      const fx = Math.max(0, Math.min(columns - 1.001, (x - bounds.x) / cell));
      const fy = Math.max(0, Math.min(rows - 1.001, (y - bounds.y) / cell));
      const c = Math.floor(fx), r = Math.floor(fy), tx = fx - c, ty = fy - r, i = r * columns + c;
      const mix = a => (a[i] * (1 - tx) + a[i + 1] * tx) * (1 - ty) + (a[i + columns] * (1 - tx) + a[i + columns + 1] * tx) * ty;
      return { u: mix(u), v: mix(v), reach: mix(reach) };
    },
  };
}

// For each cell, walk upstream and keep the strongest pass by each probe; plumes widen and fade with travel.
// A probe's optional weight (default 1) scales its whole plume, so a less certain probe counts for less.
export function plumeWeights(field, probes, { cell = 12, step = 10, reach = 1000, decay = 500, minimumX = 60 } = {}) {
  const bounds = field.bounds, columns = Math.ceil(bounds.width / cell), rows = Math.ceil(bounds.height / cell);
  const right = bounds.x + bounds.width, bottom = bounds.y + bounds.height;
  const weights = probes.map(() => new Float32Array(columns * rows));
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < columns; c++) {
      const index = r * columns + c;
      let x = bounds.x + (c + .5) * cell, y = bounds.y + (r + .5) * cell;
      for (let s = 0; s <= reach; s += step) {
        for (let k = 0; k < probes.length; k++) {
          const p = probes[k], dx = Math.max(p.x - x, 0, x - p.x - p.width), dy = Math.max(p.y - y, 0, y - p.y - p.height);
          const radius = (p.spread ?? 10) + .1 * s, ratio = (dx * dx + dy * dy) / (radius * radius);
          if (ratio > 20) continue;
          const w = (p.weight ?? 1) * Math.exp(-ratio - s / decay);
          if (w > weights[k][index]) weights[k][index] = w;
        }
        const { u, v } = field.sample(x, y), norm = Math.hypot(u, v) || 1;
        x -= u / norm * step; y -= v / norm * step;
        if (x < minimumX || x > right || y < bounds.y || y > bottom) break;
      }
    }
  }
  return { bounds, cell, columns, rows, weights };
}

export function heatGrid(plume, values) {
  const size = plume.columns * plume.rows, value = new Float32Array(size).fill(NaN), strength = new Float32Array(size);
  for (let i = 0; i < size; i++) {
    let sum = 0, weight = 0;
    values.forEach((t, k) => {
      if (!Number.isFinite(t)) return;
      const w = plume.weights[k][i];
      sum += w * t; weight += w;
    });
    if (weight > 0) { value[i] = sum / weight; strength[i] = Math.min(1, weight); }
  }
  return { ...plume, value, strength };
}

export const flowPaths = [
  "M55 186 C330 176 575 178 754 176 S1080 141 1212 245 S1310 410 1386 437",
  "M55 226 C336 224 530 219 723 240 S1030 323 1200 313 S1290 435 1386 449",
  "M55 384 C334 377 525 385 718 372 S1050 354 1212 386 S1325 450 1386 460",
  "M55 422 C330 415 545 420 710 432 S952 386 1115 391 S1300 490 1386 541",
  "M55 574 C305 565 532 578 738 568 S990 590 1145 576 S1304 545 1386 553",
  "M55 621 C325 617 555 623 772 611 S1050 644 1210 610 S1324 563 1386 568",
  // Local intakes only: no inferred GPU exhaust or chip heat sources.
  "M1100 569 Q1092 499 1100 408",
  "M1160 157 Q1164 179 1160 209",
];

export function svgNode(tag, attrs, parent) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  parent.append(node);
  return node;
}

// One pixel per grid cell; the SVG image scales it up smoothly.
export function paintGrid(image, grid, pixel) {
  const canvas = document.createElement("canvas");
  canvas.width = grid.columns; canvas.height = grid.rows;
  const context = canvas.getContext("2d"), data = context.createImageData(grid.columns, grid.rows);
  for (let i = 0; i < grid.columns * grid.rows; i++) {
    const [r, g, b, a] = pixel(i);
    data.data.set([r, g, b, Math.round(a * 255)], i * 4);
  }
  context.putImageData(data, 0, 0);
  for (const [key, value] of Object.entries({ x: grid.bounds.x, y: grid.bounds.y, width: grid.columns * grid.cell,
    height: grid.rows * grid.cell, href: canvas.toDataURL() })) image.setAttribute(key, value);
}

export function bayStickers(scene, parent, tint = color) {
  const boxes = driveIds.map(id => {
    const { x, y, width, height } = scene.querySelector(`[data-id="${id}"] .drive-label`).getBBox();
    return { x: x - 3, y: y - 3, width: width + 6, height: height + 6 };
  });
  const labels = boxes.map(box => sticker(parent, box));
  return {
    boxes,
    set(values) {
      values.forEach((value, i) => {
        labels[i].textContent = Number.isFinite(value) ? `${Math.round(value)}°` : "—";
        labels[i].setAttribute("fill", tint(value));
      });
    },
  };
}

function sticker(parent, box) {
  const badge = svgNode("g", {}, parent);
  svgNode("rect", { ...box, rx: 3, fill: "#14202a" }, badge);
  return svgNode("text", { x: box.x + box.width / 2, y: box.y + box.height / 2, class: "airflow-bay-reading" }, badge);
}

// Sized for the widest reading so the box never changes; * marks an estimated spot.
function boardStickers(parent) {
  const boxes = [], labels = boardThermistors.map(({ short, x, y }) => {
    const label = sticker(parent, { x, y, width: 0, height: 0 });
    label.textContent = `${short}* 00°`;
    const { x: left, y: top, width, height } = label.getBBox();
    const box = { x: left - 3, y: top - 3, width: width + 6, height: height + 6 };
    for (const [key, value] of Object.entries(box)) label.previousSibling.setAttribute(key, value);
    boxes.push(box);
    return label;
  });
  return {
    boxes,
    show(flags) {
      flags.forEach((on, i) => labels[i].parentNode.setAttribute("display", on ? "inline" : "none"));
    },
    set(values) {
      values.forEach((value, i) => {
        labels[i].textContent = `${boardThermistors[i].short}* ${Number.isFinite(value) ? `${Math.round(value)}°` : "—"}`;
        labels[i].setAttribute("fill", color(value));
      });
    },
  };
}

const hubReference = 1700, fixedRate = .65, trailSpeed = 240, frontBands = [159, 355, 551];

// Same convention as the fan glyphs: 0 RPM is stopped, a missing or invalid reading is unavailable (null).
export function trailRate(hubRpm) {
  if (!Number.isFinite(hubRpm) || hubRpm < 0) return null;
  return hubRpm === 0 ? 0 : Math.max(.3, Math.min(1.6, hubRpm / hubReference));
}

export function createAirflowLayer(scene, panel) {
  const root = scene.ownerSVGElement, scroll = root.closest(".map-scroll"), stage = scroll.parentElement;
  const layer = svgNode("g", { class: "airflow-layer", "aria-hidden": "true" }, scene);
  const defs = svgNode("defs", {}, layer);
  svgNode("rect", { ...caseBounds, rx: 9 }, svgNode("clipPath", { id: "flow-bounds" }, defs));
  const clipped = svgNode("g", { "clip-path": "url(#flow-bounds)" }, layer);
  const heatImage = svgNode("image", { class: "airflow-heat", preserveAspectRatio: "none" }, clipped);
  const stickers = bayStickers(scene, clipped), boardLabels = boardStickers(clipped);

  const field = flowField(flowPaths.map(d => samplePath(d)));
  const probe = (id, spread) => {
    const { x, y, width, height } = scene.querySelector(`.hardware-part[data-id="${id}"]`).getBBox();
    return { x, y, width, height, spread };
  };
  // Chip die temperatures (CPU, GPU, NVMe, X550) are not air, so only drives and board thermistors seed the field.
  const plume = plumeWeights(field, [...driveIds.map(id => probe(id)),
    ...boardThermistors.map(({ x, y, weight }) => ({ x: x - 12, y: y - 12, width: 24, height: 24, spread: 12, weight }))]);

  const canvas = document.createElement("canvas");
  canvas.className = "airflow-trails";
  canvas.setAttribute("aria-hidden", "true");
  stage.insertBefore(canvas, stage.querySelector(".map-controls"));
  const context = canvas.getContext("2d");
  const mask = new Path2D();
  if (mask.roundRect) mask.roundRect(caseBounds.x, caseBounds.y, caseBounds.width, caseBounds.height, 9);
  else mask.rect(caseBounds.x, caseBounds.y, caseBounds.width, caseBounds.height);
  for (const { x, y, width, height } of [...stickers.boxes, ...boardLabels.boxes]) mask.rect(x, y, width, height);

  const count = 360, length = 14, buckets = 6;
  const xs = new Float32Array(count * length), ys = new Float32Array(count * length);
  const age = new Float32Array(count), life = new Float32Array(count), filled = new Uint8Array(count);
  const right = 1386, bottom = caseBounds.y + caseBounds.height;
  function spawn(p) {
    let x, y;
    if (Math.random() < .55) {
      x = 62 + Math.random() * 30;
      y = frontBands[Math.floor(Math.random() * 3)] + Math.random() * 94;
    } else {
      for (let tries = 0; tries < 20; tries++) {
        x = caseBounds.x + Math.random() * (right - caseBounds.x);
        y = caseBounds.y + Math.random() * caseBounds.height;
        if (Math.random() < field.sample(x, y).reach) break;
      }
    }
    xs[p * length] = x; ys[p * length] = y;
    filled[p] = 1; age[p] = 0; life[p] = 2.5 + Math.random() * 4;
  }
  let rate = null;
  function advance(dt) {
    const speed = trailSpeed * (rate ?? fixedRate);
    if (!speed) return;
    for (let p = 0; p < count; p++) {
      const at = p * length;
      age[p] += dt;
      const s = field.sample(xs[at], ys[at]), norm = Math.hypot(s.u, s.v) || 1, pace = speed * (.35 + .65 * s.reach) * dt;
      const x = xs[at] + s.u / norm * pace, y = ys[at] + s.v / norm * pace;
      if (age[p] >= life[p] || s.reach < .03 || x < caseBounds.x || x > right || y < caseBounds.y || y > bottom) {
        spawn(p);
        continue;
      }
      xs.copyWithin(at + 1, at, at + length - 1); ys.copyWithin(at + 1, at, at + length - 1);
      xs[at] = x; ys[at] = y;
      filled[p] = Math.min(length, filled[p] + 1);
    }
  }
  for (let p = 0; p < count; p++) { spawn(p); age[p] = Math.random() * life[p]; }
  for (let i = 0; i < 150; i++) advance(1 / 30);

  let visible = false;
  function render() {
    const rect = canvas.getBoundingClientRect(), dpr = devicePixelRatio || 1;
    const width = Math.max(1, Math.round(rect.width * dpr)), height = Math.max(1, Math.round(rect.height * dpr));
    if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
    context.setTransform(1, 0, 0, 1, 0, 0);
    context.clearRect(0, 0, width, height);
    const m = visible && scene.getScreenCTM();
    if (!m) return;
    const view = scroll.getBoundingClientRect();
    context.save();
    context.beginPath();
    context.rect((view.left - rect.left + scroll.clientLeft) * dpr, (view.top - rect.top + scroll.clientTop) * dpr,
      scroll.clientWidth * dpr, scroll.clientHeight * dpr);
    context.clip();
    context.setTransform(dpr * m.a, dpr * m.b, dpr * m.c, dpr * m.d, dpr * (m.e - rect.left), dpr * (m.f - rect.top));
    context.clip(mask, "evenodd");
    const paths = Array.from({ length: buckets }, () => new Path2D());
    for (let p = 0; p < count; p++) {
      const fade = Math.min(1, age[p] / .5, (life[p] - age[p]) / .8), at = p * length;
      if (fade <= 0) continue;
      for (let k = 0; k < filled[p] - 1; k++) {
        const bucket = Math.min(buckets - 1, Math.floor(fade * (1 - k / (length - 1)) * buckets));
        paths[bucket].moveTo(xs[at + k], ys[at + k]);
        paths[bucket].lineTo(xs[at + k + 1], ys[at + k + 1]);
      }
    }
    context.lineWidth = 1.4 / Math.hypot(m.a, m.b);
    context.lineCap = "round";
    context.strokeStyle = "#f4f8fb";
    paths.forEach((path, bucket) => {
      context.globalAlpha = .9 * (bucket + .5) / buckets;
      context.stroke(path);
    });
    context.restore();
  }

  let moving = false, frame = 0, pending = 0, previousTime = null, lastReadings = "";
  const redraw = () => {
    if (visible && !pending) pending = requestAnimationFrame(() => { pending = 0; render(); });
  };
  function tick(time) {
    if (previousTime === null || time - previousTime >= 32) {
      advance(previousTime === null ? 0 : Math.min(.1, (time - previousTime) / 1000));
      render();
      previousTime = time;
    }
    frame = requestAnimationFrame(tick);
  }
  function syncMotion() {
    if (visible && moving && rate !== 0 && !document.hidden) {
      if (!frame) frame = requestAnimationFrame(tick);
    } else {
      cancelAnimationFrame(frame);
      frame = 0; previousTime = null;
    }
  }
  document.addEventListener("visibilitychange", syncMotion);
  scroll.addEventListener("scroll", redraw, { passive: true });
  const resized = new ResizeObserver(redraw);
  resized.observe(stage); resized.observe(root);
  const turned = new MutationObserver(redraw);
  turned.observe(scene, { attributes: true, attributeFilter: ["transform"] });
  turned.observe(root, { attributes: true, attributeFilter: ["viewBox"] });

  const table = panel.querySelector("tbody");
  const rows = ["Bay 1", "Bay 2", "Bay 3", "Bay 4", "Mean"].map(label => {
    const row = table.insertRow();
    const head = document.createElement("th");
    head.scope = "row"; head.textContent = label;
    row.append(head);
    return [1, 2, 3].map(() => row.insertCell());
  });
  panel.style.setProperty("--airflow-scale", `linear-gradient(90deg, ${palette.join(",")})`);

  return {
    show(on) {
      visible = on;
      layer.setAttribute("display", on ? "inline" : "none");
      canvas.hidden = !on;
      panel.hidden = !on;
      syncMotion();
      render();
    },
    motion(on) { moving = on; syncMotion(); },
    // Where a board badge already shows the reading at its spot, the in-field sticker would only duplicate it.
    boardLabels(flags) { boardLabels.show(flags); },
    destroy() {
      cancelAnimationFrame(frame); cancelAnimationFrame(pending);
      document.removeEventListener("visibilitychange", syncMotion);
      scroll.removeEventListener("scroll", redraw);
      resized.disconnect(); turned.disconnect();
      canvas.remove(); layer.remove();
    },
    update(cages, board, card, provenance, hubRpm) {
      rate = trailRate(hubRpm);
      syncMotion();
      panel.querySelector(".airflow-rate").textContent = rate === null
        ? "Trail speed: fixed, because the case-fan hub speed is unavailable."
        : rate === 0 ? "Trails stopped: the shared FAN3 case-fan hub reports 0 RPM."
          : `Trail speed follows the shared FAN3 case-fan hub: ${Math.round(hubRpm).toLocaleString()} RPM.`;
      const signature = JSON.stringify([cages, board, card, provenance]);
      if (lastReadings === signature) return;
      lastReadings = signature;
      const grid = heatGrid(plume, [...cages.flatMap(cage => cage.bays), board, card]);
      paintGrid(heatImage, grid, i => {
        if (!grid.strength[i]) return [0, 0, 0, 0];
        return [...ramp(heatStops, heat(grid.value[i])), .5 * grid.strength[i]];
      });
      stickers.set(cages.flatMap(cage => cage.bays));
      boardLabels.set([board, card]);
      cages.forEach((cage, i) => {
        [...cage.bays, cage.value].forEach((value, j) => {
          rows[j][i].textContent = degrees(value);
          rows[j][i].style.color = color(value);
        });
      });
      panel.querySelector(".airflow-means").textContent = cages.map((cage, i) => `C${i + 1} ${degrees(cage.value)}`).join("  /  ");
      panel.querySelector(".airflow-source").textContent = provenance;
      panel.querySelector(".airflow-refs").textContent = `Board AUXTIN1* ${degrees(board)} · Card side SYSTIN* ${degrees(card)} (* spots estimated from a heat test)`;
      panel.querySelector(".airflow-coverage").textContent = `${cages.reduce((n, c) => n + c.count, 0)}/12 located HDDs reporting${provenance === "DEMO" ? " · synthetic placements" : ""}`;
      const delta = acrossFace(cages);
      panel.querySelector(".airflow-delta").textContent = `Across the drive face (C3 − C1): ${delta.value > 0 ? "+" : ""}${degrees(delta.value)} · ${delta.count}/4 bay heights paired`;
    },
  };
}
