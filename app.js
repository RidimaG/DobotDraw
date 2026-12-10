"use strict";

// ------------------------------------------------------------------ state
const state = {
  tool: "pen",
  penWidth: 4,
  strokes: [],          // committed: {points:[[x,y]], closed, type}
  undo: [],
  redo: [],
};
let planCache = { strokes: [] };

const $ = (id) => document.getElementById(id);
const api = async (path, body) => {
  const res = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  return res.json();
};

// ------------------------------------------------------------------ canvas
const canvas = $("draw");
const ctx = canvas.getContext("2d");
let dpr = 1;

function resizeCanvas() {
  const r = canvas.getBoundingClientRect();
  dpr = window.devicePixelRatio || 1;
  canvas.width = Math.max(1, Math.round(r.width * dpr));
  canvas.height = Math.max(1, Math.round(r.height * dpr));
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  redraw();
}
window.addEventListener("resize", resizeCanvas);

function cssSize() {
  const r = canvas.getBoundingClientRect();
  return { w: r.width, h: r.height };
}
function pointFromEvent(e) {
  const r = canvas.getBoundingClientRect();
  return [e.clientX - r.left, e.clientY - r.top];
}

// ------------------------------------------------------------- shape maths
function shapePolyline(tool, a, b) {
  const [x0, y0] = a, [x1, y1] = b;
  if (tool === "line") return { points: [[x0, y0], [x1, y1]], closed: false, type: "line" };
  if (tool === "rectangle")
    return { points: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], closed: true, type: "rectangle" };
  if (tool === "triangle")
    return { points: [[(x0 + x1) / 2, y0], [x1, y1], [x0, y1]], closed: true, type: "triangle" };
  if (tool === "circle") {
    const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
    const rx = Math.abs(x1 - x0) / 2, ry = Math.abs(y1 - y0) / 2;
    const pts = [];
    for (let i = 0; i < 72; i++) {
      const ang = (2 * Math.PI * i) / 72;
      pts.push([cx + rx * Math.cos(ang), cy + ry * Math.sin(ang)]);
    }
    return { points: pts, closed: true, type: "circle" };
  }
  return null;
}

// ------------------------------------------------------------- draw render
function drawStroke(s) {
  const pts = s.points;
  if (!pts.length) return;
  ctx.beginPath();
  ctx.moveTo(pts[0][0], pts[0][1]);
  for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
  if (s.closed) ctx.closePath();
  ctx.stroke();
}
function redraw(extra) {
  const { w, h } = cssSize();
  ctx.clearRect(0, 0, w, h);
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  ctx.strokeStyle = "#111";
  ctx.lineWidth = state.penWidth;
  for (const s of state.strokes) drawStroke(s);
  if (extra) { ctx.strokeStyle = "#2b6cff"; drawStroke(extra); }
}

// ------------------------------------------------------------- interaction
let active = null; // {id, start, points}
function pushHistory() {
  state.undo.push(JSON.stringify(state.strokes));
  if (state.undo.length > 100) state.undo.shift();
  state.redo.length = 0;
  updateUndoButtons();
}

canvas.addEventListener("pointerdown", (e) => {
  if (active) return;
  e.preventDefault();
  canvas.setPointerCapture(e.pointerId);
  const p = pointFromEvent(e);

  if (state.tool === "eraser") {
    pushHistory();
    eraseAt(p);
    active = { id: e.pointerId, eraser: true };
    return;
  }
  active = { id: e.pointerId, start: p, points: [p] };
});

canvas.addEventListener("pointermove", (e) => {
  if (!active || e.pointerId !== active.id) return;
  e.preventDefault();
  const p = pointFromEvent(e);
  if (active.eraser) { eraseAt(p); return; }

  if (state.tool === "pen") {
    active.points.push(p);
    redraw({ points: active.points, closed: false });
  } else {
    // shape preview
    redraw(shapePolyline(state.tool, active.start, p));
  }
});

function endStroke(e) {
  if (!active || e.pointerId !== active.id) return;
  const p = pointFromEvent(e);
  if (active.eraser) { active = null; return; }

  let stroke = null;
  if (state.tool === "pen") {
    if (active.points.length >= 1) {
      if (active.points.length === 1) active.points.push(p);
      stroke = { points: active.points, closed: false, type: "freehand" };
    }
  } else {
    const d = Math.hypot(p[0] - active.start[0], p[1] - active.start[1]);
    if (d > 2) stroke = shapePolyline(state.tool, active.start, p);
  }
  if (stroke) {
    pushHistory();
    state.strokes.push(stroke);
  }
  active = null;
  redraw();
}
canvas.addEventListener("pointerup", endStroke);
canvas.addEventListener("pointercancel", (e) => { active = null; redraw(); });

function eraseAt(p) {
  const R = 14;
  const before = state.strokes.length;
  state.strokes = state.strokes.filter(
    (s) => !s.points.some(([x, y]) => Math.hypot(x - p[0], y - p[1]) < R)
  );
  if (state.strokes.length !== before) redraw();
}

// --------------------------------------------------------------- toolbar
document.querySelectorAll(".tool").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tool").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.tool = btn.dataset.tool;
  });
});
$("penWidth").addEventListener("input", (e) => { state.penWidth = +e.target.value; });
$("undo").addEventListener("click", () => {
  if (!state.undo.length) return;
  state.redo.push(JSON.stringify(state.strokes));
  state.strokes = JSON.parse(state.undo.pop());
  redraw(); updateUndoButtons();
});
$("redo").addEventListener("click", () => {
  if (!state.redo.length) return;
  state.undo.push(JSON.stringify(state.strokes));
  state.strokes = JSON.parse(state.redo.pop());
  redraw(); updateUndoButtons();
});
$("clear").addEventListener("click", () => {
  if (!state.strokes.length) return;
  pushHistory();
  state.strokes = [];
  redraw();
});
function updateUndoButtons() {
  $("undo").disabled = !state.undo.length;
  $("redo").disabled = !state.redo.length;
}

// --------------------------------------------------------------- settings
const DIM_IDS = ["width_mm", "height_mm", "offset_left_mm", "offset_bottom_mm",
  "paper_width_mm", "paper_height_mm", "rotation_deg", "speed_percent"];
const DIM_BOOLS = ["maintain_aspect", "fit_to_paper", "mirror_x", "mirror_y"];
const CALIB_IDS = ["origin_x_mm", "origin_y_mm", "theta_deg", "pen_down_z_mm",
  "pen_up_z_mm", "safe_z_mm", "rx_deg", "ry_deg", "rz_deg",
  "tcp_x_mm", "tcp_y_mm", "tcp_z_mm", "tool_index"];
const CALIB_BOOLS = ["flip_x", "flip_y"];

function readDims() {
  const d = {};
  DIM_IDS.forEach((id) => (d[id] = parseFloat($(id).value) || 0));
  DIM_BOOLS.forEach((id) => (d[id] = $(id).checked));
  d.speed_percent = Math.round(d.speed_percent);
  return d;
}
function readCalib() {
  const c = {};
  CALIB_IDS.forEach((id) => (c[id] = parseFloat($(id).value) || 0));
  CALIB_BOOLS.forEach((id) => (c[id] = $(id).checked));
  return c;
}
$("rotation_deg").addEventListener("input", (e) => { $("rotLabel").textContent = e.target.value + "°"; });
$("speed_percent").addEventListener("input", (e) => { $("speedLabel").textContent = e.target.value + "%"; });
document.querySelectorAll(".presets button").forEach((b) => {
  b.addEventListener("click", () => { $("paper_width_mm").value = b.dataset.w; $("paper_height_mm").value = b.dataset.h; });
});

// --------------------------------------------------------------- planning
async function plan() {
  const res = await api("/api/plan", { strokes: state.strokes, dims: readDims() });
  if (res.ok) { planCache = res.path; renderPreview(); updateStats(); }
  return res;
}

function updateStats() {
  const p = planCache;
  const el = $("statText");
  if (!p.strokes || !p.strokes.length) { el.textContent = "Nothing drawn yet."; return; }
  const b = p.bbox;
  const size = b ? `${(b[2] - b[0]).toFixed(0)}×${(b[3] - b[1]).toFixed(0)} mm` : "—";
  const oob = p.out_of_bounds ? "  ⚠ OUT OF BOUNDS" : "  ✓ within paper";
  el.textContent = `${p.strokes.length} strokes · ${size} · pen-down ${p.pen_down_mm.toFixed(0)} mm · travel ${p.pen_up_mm.toFixed(0)} mm${oob}`;
  el.style.color = p.out_of_bounds ? "#ff9f0a" : "#9aa4b2";
}

// --------------------------------------------------------------- preview
const pcanvas = $("preview");
const pctx = pcanvas.getContext("2d");
function sizePreview() {
  const r = pcanvas.getBoundingClientRect();
  const d = window.devicePixelRatio || 1;
  pcanvas.width = Math.max(1, Math.round(r.width * d));
  pcanvas.height = Math.max(1, Math.round(r.height * d));
  pctx.setTransform(d, 0, 0, d, 0, 0);
}
function renderPreview() {
  sizePreview();
  const r = pcanvas.getBoundingClientRect();
  const W = r.width, H = r.height;
  pctx.clearRect(0, 0, W, H);
  const p = planCache;
  const pw = p.paper_width_mm || 210, ph = p.paper_height_mm || 297;
  const margin = 16;
  const scale = Math.min((W - 2 * margin) / pw, (H - 2 * margin) / ph);
  const dw = pw * scale, dh = ph * scale;
  const ox = (W - dw) / 2, oy = (H - dh) / 2;
  const proj = ([x, y]) => [ox + x * scale, oy + dh - y * scale];

  // paper
  pctx.fillStyle = "#fff"; pctx.fillRect(ox, oy, dw, dh);
  pctx.strokeStyle = "#444"; pctx.lineWidth = 1; pctx.strokeRect(ox, oy, dw, dh);
  // grid 10mm
  pctx.strokeStyle = "#e4e4e4"; pctx.lineWidth = 0.5; pctx.beginPath();
  for (let x = 0; x <= pw; x += 10) { const a = proj([x, 0]), b = proj([x, ph]); pctx.moveTo(a[0], a[1]); pctx.lineTo(b[0], b[1]); }
  for (let y = 0; y <= ph; y += 10) { const a = proj([0, y]), b = proj([pw, y]); pctx.moveTo(a[0], a[1]); pctx.lineTo(b[0], b[1]); }
  pctx.stroke();

  if (!p.strokes || !p.strokes.length) return;

  // travel (dashed)
  pctx.strokeStyle = "rgba(43,108,255,.6)"; pctx.setLineDash([4, 4]); pctx.lineWidth = 1;
  let prevEnd = null; pctx.beginPath();
  for (const poly of p.strokes) {
    if (!poly.length) continue;
    const first = proj(poly[0]);
    if (prevEnd) { pctx.moveTo(prevEnd[0], prevEnd[1]); pctx.lineTo(first[0], first[1]); }
    prevEnd = proj(poly[poly.length - 1]);
  }
  pctx.stroke(); pctx.setLineDash([]);

  // pen-down
  pctx.strokeStyle = "#111"; pctx.lineWidth = 1.6; pctx.lineJoin = "round"; pctx.lineCap = "round";
  pctx.beginPath();
  for (const poly of p.strokes) {
    const a = proj(poly[0]); pctx.moveTo(a[0], a[1]);
    for (let i = 1; i < poly.length; i++) { const q = proj(poly[i]); pctx.lineTo(q[0], q[1]); }
  }
  pctx.stroke();

  // arrows
  pctx.strokeStyle = "#ff453a"; pctx.lineWidth = 1.4;
  for (const poly of p.strokes) {
    if (poly.length < 2) continue;
    const m = Math.floor(poly.length / 2);
    drawArrow(proj(poly[m - 1]), proj(poly[m]));
  }
  // start dot
  if (p.start) {
    const c = proj(p.start);
    pctx.fillStyle = "#35c759"; pctx.beginPath(); pctx.arc(c[0], c[1], 5, 0, 2 * Math.PI); pctx.fill();
    pctx.strokeStyle = "#fff"; pctx.lineWidth = 1.5; pctx.stroke();
  }
}
function drawArrow(a, b) {
  const ang = Math.atan2(b[1] - a[1], b[0] - a[0]);
  const len = 7, spread = Math.PI / 7;
  pctx.beginPath();
  pctx.moveTo(b[0], b[1]);
  pctx.lineTo(b[0] - len * Math.cos(ang - spread), b[1] - len * Math.sin(ang - spread));
  pctx.moveTo(b[0], b[1]);
  pctx.lineTo(b[0] - len * Math.cos(ang + spread), b[1] - len * Math.sin(ang + spread));
  pctx.stroke();
}

// --------------------------------------------------------------- tabs
document.querySelectorAll(".navbtn").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});
function switchTab(name) {
  document.querySelectorAll(".navbtn").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.id === "tab-" + name));
  if (name === "draw") resizeCanvas();
  if (name === "preview" || name === "run") plan();
  if (name === "run") refreshStatus();
}

// --------------------------------------------------------------- connect
$("connectBtn").addEventListener("click", async () => {
  setConn("orange", "Connecting...");
  const res = await api("/api/connect", {
    ip: $("ip").value,
    simulate: $("simulate").checked,
    dashboard_port: +$("dashboard_port").value,
    move_port: +$("move_port").value,
    calib: readCalib(),
  });
  if (res.ok) {
    setConn("green", "Connected – " + res.mode_text);
    $("connectBtn").hidden = true; $("disconnectBtn").hidden = false;
  } else {
    setConn("red", "Error: " + res.error);
  }
});
$("disconnectBtn").addEventListener("click", async () => {
  await api("/api/disconnect");
  setConn("gray", "Disconnected");
  $("connectBtn").hidden = false; $("disconnectBtn").hidden = true;
});
function setConn(color, text) {
  $("connStatus").innerHTML = `<i class="dot ${color}"></i><span>${text}</span>`;
}

// --------------------------------------------------------------- run
$("start").addEventListener("click", async () => {
  if (!$("confirm").checked) { alert("Please confirm the pre-flight checkbox first."); return; }
  const res = await api("/api/execute", { dims: readDims(), calib: readCalib() });
  if (!res.ok) alert(res.error || "Could not start.");
  $("confirm").checked = false;
});
$("pause").addEventListener("click", () => api("/api/pause"));
$("resume").addEventListener("click", () => api("/api/resume"));
$("stop").addEventListener("click", () => api("/api/stop"));
$("estop").addEventListener("click", () => api("/api/estop"));

async function refreshStatus() {
  let s;
  try { s = await api("/api/status"); } catch { return; }
  if (!s || !s.ok) return;

  // checklist
  const checks = [
    ["Robot connected", s.connected],
    ["Path within paper", planCache.strokes && planCache.strokes.length && !planCache.out_of_bounds],
    ["Z heights valid", !s.preflight || !s.preflight.includes("Z heights")],
  ];
  $("checklist").innerHTML = checks.map(([label, ok]) =>
    `<li class="${ok ? "ok" : "no"}">${ok ? "✓" : "○"} ${label}</li>`).join("");

  const ex = s.execution;
  $("runState").textContent = ex.state[0].toUpperCase() + ex.state.slice(1)
    + (ex.total ? `  (${ex.completed}/${ex.total})` : "");
  $("runMsg").textContent = ex.message || "";
  $("progressBar").style.width = Math.round(ex.progress * 100) + "%";

  const active = ex.active;
  $("start").disabled = active || !s.connected;
  $("pause").hidden = ex.state === "paused";
  $("resume").hidden = ex.state !== "paused";
  $("pause").disabled = ex.state !== "running";
  $("stop").disabled = !active;

  // reflect connection on connect tab
  if (s.connected) {
    $("connectBtn").hidden = true; $("disconnectBtn").hidden = false;
    if (!$("connStatus").textContent.includes("Connected"))
      setConn("green", "Connected – " + s.robot_mode_text);
  }
}
setInterval(() => {
  const runActive = document.getElementById("tab-run").classList.contains("active");
  if (runActive) refreshStatus();
}, 700);

// --------------------------------------------------------------- init
updateUndoButtons();
resizeCanvas();
