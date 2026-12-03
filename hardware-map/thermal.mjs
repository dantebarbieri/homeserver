import { bayStickers, caseBounds, degrees, neutral, paintGrid, ramp, rgb, svgNode } from "./airflow.mjs";
import { boardThermistors } from "./metric-model.mjs";
import { driveIds } from "./relations.mjs";

// NVMe temperatures only count when inventory confirms which M.2 socket holds the device.
export function nvmeFace(read, bindings) {
  return ["M2_1", "M2_2"].map(slot => {
    const disk = bindings.find(item => item.kind === "nvme" && item.mapping === "confirmed" && item.slot === slot);
    const number = disk?.id.match(/^nvme(\d+)n\d+$/)?.[1];
    return { id: `drive-${slot}`, device: number === undefined ? null : disk.id, value: number === undefined ? null : read(`temp-nvme${number}`) };
  });
}

// Auto-stretch to the readings, on 5 °C steps, at least 15 °C wide, with headroom below the coolest part.
export function thermalRange(values) {
  const finite = values.filter(Number.isFinite);
  if (!finite.length) return null;
  const low = Math.floor((Math.min(...finite) - 6) / 5) * 5;
  return { low, high: Math.max(low + 15, Math.ceil(Math.max(...finite) / 5) * 5) };
}

// Each reporting part glows from an inset core with a size-scaled falloff over the scale's low end.
export function thermalField(sources, range, bounds = caseBounds, cell = 6) {
  const columns = Math.ceil(bounds.width / cell), rows = Math.ceil(bounds.height / cell);
  const value = new Float32Array(columns * rows).fill(range.low);
  const cores = sources.filter(source => Number.isFinite(source.value)).map(({ x, y, width, height, value }) => ({
    x: x + width / 4, y: y + height / 4, width: width / 2, height: height / 2, sigma: 10 + .25 * Math.min(width, height), value,
  }));
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < columns; c++) {
      const x = bounds.x + (c + .5) * cell, y = bounds.y + (r + .5) * cell, index = r * columns + c;
      for (const core of cores) {
        const dx = Math.max(core.x - x, 0, x - core.x - core.width), dy = Math.max(core.y - y, 0, y - core.y - core.height);
        const ratio = (dx * dx + dy * dy) / (core.sigma * core.sigma);
        if (ratio > 16) continue;
        const t = range.low + (core.value - range.low) * Math.exp(-ratio);
        if (t > value[index]) value[index] = t;
      }
    }
  }
  return { bounds, cell, columns, rows, value };
}

const ironbow = ["#05010f", "#2a0a6b", "#7a128f", "#c42f62", "#ec6a24", "#fbb30d", "#fff7c9"];
const ironStops = ironbow.map(rgb);
const parts = [
  ["cpu", "CPU", () => "Tctl · die"],
  ["gpu", "GPU", () => "Core · die"],
  ["lan-controller", "X550", () => "Die diode"],
  ["drive-M2_1", "M.2 1", device => device ? `${device} composite` : "Socket unconfirmed"],
  ["drive-M2_2", "M.2 2", device => device ? `${device} composite` : "Socket unconfirmed"],
  ["temp-board", "Board*", () => "AUXTIN1 · estimated spot"],
  ["temp-card", "Card side*", () => "SYSTIN · guessed spot"],
];

export function createThermalLayer(scene, panel) {
  const layer = svgNode("g", { class: "thermal-layer", "aria-hidden": "true" }, scene);
  svgNode("rect", { ...caseBounds, rx: 9 }, svgNode("clipPath", { id: "thermal-bounds" }, svgNode("defs", {}, layer)));
  const clipped = svgNode("g", { "clip-path": "url(#thermal-bounds)" }, layer);
  const image = svgNode("image", { class: "thermal-image", preserveAspectRatio: "none" }, clipped);
  const stickers = bayStickers(scene, clipped, value => Number.isFinite(value) ? "#f4f8fb" : neutral);
  const box = id => {
    const spot = boardThermistors.find(item => item.id === id);
    if (spot) return { id, x: spot.x - 12, y: spot.y - 12, width: 24, height: 24 };
    const { x, y, width, height } = scene.querySelector(`.hardware-part[data-id="${id}"]`).getBBox();
    return { id, x, y, width, height };
  };
  const shapes = [...parts.map(([id]) => box(id)), ...driveIds.map(box)];
  const marker = svgNode("g", { class: "thermal-max", display: "none" }, layer);
  const cross = "M-15 0 H-6 M6 0 H15 M0 -15 V-6 M0 6 V15 M5 0 A5 5 0 1 1 -5 0 A5 5 0 1 1 5 0";
  svgNode("path", { d: cross, class: "thermal-max-halo" }, marker);
  svgNode("path", { d: cross, class: "thermal-max-cross" }, marker);
  const tag = svgNode("g", {}, marker);
  const tagBox = svgNode("rect", { rx: 3, fill: "#14202a", "fill-opacity": ".88" }, tag);
  const tagText = svgNode("text", { class: "thermal-max-text" }, tag);

  const table = panel.querySelector("tbody");
  const cells = [...parts.map(([, label]) => label), "Cage 1", "Cage 2", "Cage 3"].map(label => {
    const row = table.insertRow();
    const head = document.createElement("th");
    head.scope = "row"; head.textContent = label;
    row.append(head);
    return [row.insertCell(), row.insertCell()];
  });
  panel.style.setProperty("--airflow-scale", `linear-gradient(90deg, ${ironbow.join(",")})`);
  let lastReadings = "";

  return {
    show(on) {
      layer.setAttribute("display", on ? "inline" : "none");
      panel.hidden = !on;
    },
    destroy() { layer.remove(); },
    update({ cpu, gpu, lan, nvme, board, card, cages }, provenance) {
      const signature = JSON.stringify([cpu, gpu, lan, nvme, board, card, cages, provenance]);
      if (lastReadings === signature) return;
      lastReadings = signature;
      const bays = cages.flatMap(cage => cage.bays);
      const partReadings = [cpu, gpu, lan, ...nvme.map(item => item.value), board, card];
      const readings = [...partReadings, ...bays];
      const sources = shapes.map((shape, i) => ({ ...shape, value: readings[i] }));
      const range = thermalRange(readings);
      if (range) {
        const field = thermalField(sources, range), span = range.high - range.low;
        paintGrid(image, field, i => {
          const t = (field.value[i] - range.low) / span;
          return [...ramp(ironStops, t), .25 + .5 * t];
        });
      }
      image.setAttribute("display", range ? "inline" : "none");
      stickers.set(bays);

      const hottest = sources.filter(source => Number.isFinite(source.value)).sort((a, b) => b.value - a.value)[0];
      marker.setAttribute("display", hottest ? "inline" : "none");
      if (hottest) {
        const x = hottest.x + hottest.width / 2, y = hottest.y + hottest.height / 2, left = x > 1220;
        marker.setAttribute("transform", `translate(${x} ${y})`);
        tagText.textContent = `MAX ${hottest.value.toFixed(1)} °C`;
        tagText.setAttribute("x", left ? -22 : 22);
        tagText.setAttribute("text-anchor", left ? "end" : "start");
        const { x: bx, y: by, width, height } = tagText.getBBox();
        for (const [key, value] of Object.entries({ x: bx - 4, y: by - 2, width: width + 8, height: height + 4 })) tagBox.setAttribute(key, value);
      }

      const nvmeDevices = nvme.map(item => item.device);
      partReadings.forEach((value, i) => {
        cells[i][0].textContent = parts[i][2](nvmeDevices[i - 3]);
        cells[i][1].textContent = degrees(value);
      });
      cages.forEach((cage, i) => {
        cells[parts.length + i][0].textContent = `SMART mean · ${cage.count}/4 bays`;
        cells[parts.length + i][1].textContent = degrees(cage.value);
      });
      const name = hottest && (parts.find(([id]) => id === hottest.id)?.[1] ?? `Cage ${hottest.id.match(/cage-(\d)/)[1]} bay ${hottest.id.match(/bay-(\d)/)[1]}`);
      panel.querySelector(".thermal-source").textContent = provenance;
      panel.querySelector(".thermal-low").textContent = range ? `${range.low} °C` : "—";
      panel.querySelector(".thermal-high").textContent = range ? `${range.high} °C` : "—";
      panel.querySelector(".thermal-hottest").textContent = hottest ? `${name} ${degrees(hottest.value)}` : "no readings";
      const confirmed = nvmeDevices.filter(Boolean).length;
      panel.querySelector(".thermal-coverage").textContent = `${readings.filter(Number.isFinite).length}/${readings.length} sources reporting · `
        + `${bays.filter(Number.isFinite).length}/12 located HDDs · ${confirmed}/2 NVMe sockets confirmed${provenance === "DEMO" ? " · synthetic placements" : ""}`;
    },
  };
}
