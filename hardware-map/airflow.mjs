import { demoDisks, temperatureAverage } from "./metric-model.mjs";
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

const palette = ["#55aaff", "#69dece", "#ffc478", "#ff655e"];
const neutral = "#b5c3cc";
const heat = value => Math.max(0, Math.min(1, (value - 25) / 30));
function color(value) {
  if (!Number.isFinite(value)) return neutral;
  const t = heat(value) * 3, index = Math.min(2, Math.floor(t));
  return `color-mix(in srgb, ${palette[index]} ${(1 - t + index) * 100}%, ${palette[index + 1]})`;
}

export function proxyField(x, y, sources) {
  let sum = 0, weight = 0;
  for (const source of sources) {
    if (!Number.isFinite(source.value)) continue;
    const distance = ((x - source.x) / source.rx) ** 2 + ((y - source.y) / source.ry) ** 2;
    const influence = Math.max(0, 1 - distance) ** 2;
    sum += influence * source.value;
    weight += influence;
  }
  // Fade back to an uncoloured direction trace outside the proxy regions.
  return { value: weight ? sum / weight : null, strength: Math.min(1, weight) };
}

const paths = [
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
const degrees = value => Number.isFinite(value) ? `${value.toFixed(1)}°` : "—";

export function createAirflowLayer(scene, panel) {
  function svg(tag, attrs, parent) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    parent.append(node);
    return node;
  }
  const layer = svg("g", { class: "airflow-layer", "aria-hidden": "true" }, scene);
  const defs = svg("defs", {}, layer);
  svg("rect", { x: 36, y: 66, width: 1363, height: 723, rx: 9 }, svg("clipPath", { id: "flow-bounds" }, defs));
  const arrow = svg("marker", { id: "flow-arrow", viewBox: "0 0 10 10", refX: 9, refY: 5, orient: "auto",
    markerWidth: 9, markerHeight: 9, markerUnits: "userSpaceOnUse" }, defs);
  svg("path", { d: "M0 0 L10 5 L0 10 Z", fill: "#e5f1f7", stroke: "#354751" }, arrow);
  const field = svg("g", { "clip-path": "url(#flow-bounds)" }, layer);
  const sources = [
    ...[206, 402, 598].map(y => ({ x: 290, y, rx: 670, ry: 185 })),
    { x: 1281, y: 296, rx: 202, ry: 122 },
  ].map((source, i) => {
    const gradient = svg("radialGradient", { id: `flow-heat-${i}` }, defs);
    svg("stop", { offset: 0, "stop-color": "currentColor", "stop-opacity": ".50" }, gradient);
    svg("stop", { offset: 1, "stop-color": "currentColor", "stop-opacity": 0 }, gradient);
    svg("ellipse", { cx: source.x, cy: source.y, rx: source.rx, ry: source.ry, fill: `url(#flow-heat-${i})` }, field);
    return { ...source, gradient };
  });
  const streams = paths.map((d, i) => {
    const path = svg("path", { d, class: "airflow-track", "marker-end": "url(#flow-arrow)" }, field);
    const length = path.getTotalLength();
    const steps = Math.ceil(length / 14);
    const samples = Array.from({ length: steps + 1 }, (_, j) => {
      const { x, y } = path.getPointAtLength(length * j / steps);
      return { x, y };
    });
    for (let j = 0; j < steps; j++) {
      samples[j].angle = Math.atan2(samples[j + 1].y - samples[j].y, samples[j + 1].x - samples[j].x) * 180 / Math.PI;
    }
    const count = Math.max(2, Math.round(length / 95));
    const particles = Array.from({ length: count }, (_, j) => ({
      position: ((j + (i % 3) / 3) / count) * steps,
      node: svg("path", { d: "M-11 0 Q-3 -1.6 0 -3 A3 3 0 1 1 0 3 Z", class: "airflow-particle" }, field),
    }));
    return { samples, particles, stepLength: length / steps };
  });

  const stickers = driveIds.map(id => {
    const { x, y, width, height } = scene.querySelector(`[data-id="${id}"] .drive-label`).getBBox();
    const badge = svg("g", {}, field);
    svg("rect", { x: x - 3, y: y - 3, width: width + 6, height: height + 6, rx: 3, fill: "#14202a" }, badge);
    return svg("text", { x: x + width / 2, y: y + height / 2, class: "airflow-bay-reading" }, badge);
  });
  const table = panel.querySelector("tbody");
  const rows = ["Bay 1", "Bay 2", "Bay 3", "Bay 4", "Mean"].map(label => {
    const row = table.insertRow();
    const head = document.createElement("th");
    head.scope = "row"; head.textContent = label;
    row.append(head);
    return [1, 2, 3].map(() => row.insertCell());
  });
  panel.style.setProperty("--airflow-scale", `linear-gradient(90deg, ${palette.join(",")})`);

  let visible = false, moving = false, frame = 0, previousTime = null, lastReadings = "";
  function draw(seconds) {
    for (const { samples, stepLength, particles } of streams) {
      const end = samples.length - 1;
      for (const p of particles) {
        p.position = (p.position + seconds * samples[Math.floor(p.position)].speed / stepLength) % end;
        const index = Math.floor(p.position), a = samples[index], b = samples[index + 1], t = p.position - index;
        p.node.setAttribute("transform", `translate(${a.x + t * (b.x - a.x)} ${a.y + t * (b.y - a.y)}) rotate(${a.angle})`);
        p.node.setAttribute("fill", a.color);
      }
    }
  }
  function tick(time) {
    if (previousTime === null || time - previousTime >= 32) {
      draw(previousTime === null ? 0 : Math.min(.1, (time - previousTime) / 1000));
      previousTime = time;
    }
    frame = requestAnimationFrame(tick);
  }
  function syncMotion() {
    if (visible && moving && !document.hidden) {
      if (!frame) frame = requestAnimationFrame(tick);
    } else {
      cancelAnimationFrame(frame);
      frame = 0; previousTime = null;
    }
  }
  document.addEventListener("visibilitychange", syncMotion);
  return {
    show(on) {
      visible = on;
      layer.setAttribute("display", on ? "inline" : "none");
      panel.hidden = !on;
      syncMotion();
    },
    motion(on) { moving = on; syncMotion(); },
    destroy() {
      cancelAnimationFrame(frame);
      document.removeEventListener("visibilitychange", syncMotion);
    },
    update(cages, lan, board, provenance) {
      const signature = JSON.stringify([cages, lan, board, provenance]);
      if (lastReadings === signature) return;
      lastReadings = signature;
      sources.forEach((source, i) => {
        source.value = i < 3 ? cages[i].value : lan;
        source.gradient.style.color = Number.isFinite(source.value) ? color(source.value) : "transparent";
      });
      for (const stream of streams) for (const point of stream.samples) {
        const { value, strength } = proxyField(point.x, point.y, sources);
        point.color = strength ? `color-mix(in srgb, ${color(value)} ${strength * 100}%, ${neutral})` : neutral;
        point.speed = 42 + (Number.isFinite(value) ? 92 * heat(value) * strength : 0);
      }
      draw(0);
      cages.forEach((cage, i) => {
        [...cage.bays, cage.value].forEach((value, j) => {
          rows[j][i].textContent = degrees(value);
          rows[j][i].style.color = color(value);
          if (j < cage.bays.length) {
            const sticker = stickers[i * cage.bays.length + j];
            sticker.textContent = Number.isFinite(value) ? `${Math.round(value)}°` : "—";
            sticker.setAttribute("fill", color(value));
          }
        });
      });
      panel.querySelector(".airflow-means").textContent = cages.map((cage, i) => `C${i + 1} ${degrees(cage.value)}`).join("  /  ");
      panel.querySelector(".airflow-source").textContent = provenance;
      panel.querySelector(".airflow-refs").textContent = `X550: ${degrees(lan)} · Board: ${degrees(board)} (site unknown)`;
      panel.querySelector(".airflow-coverage").textContent = `${cages.reduce((n, c) => n + c.count, 0)}/12 located HDDs reporting${provenance === "DEMO" ? " · synthetic placements" : ""}`;
      const delta = acrossFace(cages);
      panel.querySelector(".airflow-delta").textContent = `Across the drive face (C3 − C1): ${delta.value > 0 ? "+" : ""}${degrees(delta.value)} · ${delta.count}/4 bay heights paired`;
    },
  };
}
