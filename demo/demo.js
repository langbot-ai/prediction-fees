const $ = (id) => document.getElementById(id);
const money = (cents) => "$" + (cents / 100).toFixed(2);
const plot = $("plot");

function chart(single, split) {
  const width = plot.clientWidth;
  const height = plot.clientHeight;
  const left = 49, top = 13, right = width - 10, bottom = height - 26;
  const last = single.length - 1;
  const high = split[last];
  const x = (i) => left + (right - left) * i / last;
  const y = (v) => bottom - (bottom - top) * v / high;
  const element = (name, attrs, label) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", name);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    if (label !== undefined) node.textContent = label;
    plot.append(node);
  };
  plot.replaceChildren();
  const ticks = Math.min(last, width < 460 ? 3 : 5);
  const divisions = Math.min(4, high);
  const font = { fill: "#526170", "font-size": 13 };
  for (let i = 0; i <= divisions; i++) {
    const value = Math.round(i * high / divisions);
    element("line", { x1: left, y1: y(value), x2: right, y2: y(value), stroke: "#d9dfe5" });
    element("text", { ...font, x: left - 8, y: y(value) + 4, "text-anchor": "end" }, money(value));
  }
  for (let i = 0; i <= ticks; i++) {
    const n = Math.round(i * last / ticks);
    element("text", { ...font, x: x(n), y: height - 5, "text-anchor": "middle" }, n);
  }
  for (const [values, color, dashed] of [[split, "#a43c19", true], [single, "#134da8", false]]) {
    let d = "M" + x(0) + " " + y(0);
    for (let i = 1; i <= last; i++) {
      d += dashed ? "L" + x(i) + " " + y(values[i]) : "H" + x(i) + "V" + y(values[i]);
    }
    element("path", {
      d, stroke: color, fill: "none", "stroke-width": 2.4,
      "stroke-linejoin": "round", "stroke-dasharray": dashed ? "7 4" : "none"
    });
    element("circle", { cx: right, cy: y(values[last]), r: dashed ? 5 : 4, fill: color });
  }
}

function start({ kalshiFee }) {
  function render() {
    const c = $("price").valueAsNumber;
    const n = $("size").valueAsNumber;
    const p = c / 100;
    const fee = (size) => Math.round(100 * kalshiFee(p.toFixed(2), size, { asOf: "2026-11-02" }));
    const one = fee(n);
    const unit = fee(1);
    const split = unit * n;
    const js = 0.07 * n * p * (1 - p) * 100;
    // p is c/100 dollars. Express the unrounded total in cents using an integer numerator.
    const raw = (7 * n * c * (100 - c)) / 10000;
    const naive = Math.ceil(js);
    $("price").setAttribute("aria-valuetext", c + " cents");
    $("cents").value = c + "¢";
    $("quantity").value = n;
    $("one").textContent = money(one);
    $("many").textContent = money(split);
    $("separate").textContent = n + " × 1 contract";
    $("extra").textContent = money(split - one);
    $("raw").textContent = js + "¢";
    $("float").textContent = naive + "¢";
    $("exact").textContent = one + "¢";
    $("details").textContent = "At " + c + "¢, the unrounded fee for a single order of " + n +
      " contracts is exactly " + raw + "¢. " + (one === naive
        ? "Both methods round to the same cent here. Reset to see a case where they disagree."
        : "Binary floating point puts the result just over the boundary. Rounding up adds an extra cent.");
    chart(Array.from({ length: n + 1 }, (_, i) => i ? fee(i) : 0),
          Array.from({ length: n + 1 }, (_, i) => unit * i));
    $("plot").setAttribute("aria-label", "Fees through " + n + " contracts at " + c +
      " cents. One order, solid line, ends at " + money(one) +
      ". Separate orders, dashed line, end at " + money(split) + ".");
  }
  $("inputs").addEventListener("input", render);
  $("inputs").addEventListener("reset", () => requestAnimationFrame(render));
  new ResizeObserver(render).observe(plot);
  render();
}

import("../typescript/dist/index.js").then(start).catch((error) => {
  $("error").hidden = false;
  console.error(error);
});
