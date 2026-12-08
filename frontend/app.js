"use strict";

/* Sheepcounter web interface.
 * Plain JavaScript, no build step. All text that comes from the server is
 * inserted with textContent / append(string) (never innerHTML), so data from
 * an imported file can never run as code in the page.
 */

const STAGE_LEVEL = { deep: 0, light: 1, rem: 2, wake: 3 };
const MAX_ALARM_WINDOW_MIN = 90;  // same limit as MAX_WINDOW_MIN in backend/app/services/alarm.py
const STAGE_LABEL = ["Deep", "Light", "REM", "Awake"];

let nights = [];      // night summaries, oldest first
let current = null;   // the full night being shown
let contextByDate = {};  // diary entries by date (YYYY-MM-DD)
const charts = {};    // Chart.js instances by canvas id

const $ = (id) => document.getElementById(id);

/** Read a design token (a CSS variable on :root), e.g. token("--primary"). */
const token = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

// ---------- small helpers ----------------------------------------------------

/** Create an element: h("p", {class: "muted"}, "text", childNode) */
function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else node.setAttribute(key, value);
  }
  node.append(...children);
  return node;
}

function clear(node) {
  node.replaceChildren();
  return node;
}

function setStatus(message, isError = false) {
  const el = $("status");
  el.textContent = message;
  el.className = isError ? "error" : "";
}

async function request(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") message = body.detail;
      else if (body.detail) message = body.detail.map((d) => `${d.loc.slice(1).join(".")}: ${d.msg}`).join("; ");
    } catch (_) { /* response had no JSON body */ }
    throw new Error(message);
  }
  return response.status === 204 ? null : response.json();
}

/**
 * Run an async action, showing progress and errors in the status line.
 * `errorId` names a box next to the form that started the action: the error is shown there
 * too, because the status line is out of sight when the form is further down the page.
 */
async function run(button, message, action, errorId = null) {
  const errorBox = errorId ? $(errorId) : null;
  if (errorBox) errorBox.hidden = true;
  if (button) button.disabled = true;
  setStatus(message);
  try {
    await action();
  } catch (error) {
    setStatus(error.message, true);
    if (errorBox) { errorBox.textContent = error.message; errorBox.hidden = false; }
  } finally {
    if (button) button.disabled = false;
  }
}

function timeOf(iso) { return iso.slice(11, 16); }

/** Date -> "YYYY-MM-DDTHH:MM" in local time, the format <input type="datetime-local"> expects. */
function toLocalInput(date) {
  const p = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${p(date.getMonth() + 1)}-${p(date.getDate())}T${p(date.getHours())}:${p(date.getMinutes())}`;
}
function minutesToText(min) { return `${Math.floor(min / 60)} h ${String(Math.round(min % 60)).padStart(2, "0")} min`; }
function show(value, unit = "") { return value === null || value === undefined ? "n/a" : `${value}${unit}`; }

function drawChart(id, config) {
  if (charts[id]) charts[id].destroy();
  charts[id] = new Chart($(id), config);
  return charts[id];
}

// ---------- loading ----------------------------------------------------------------

async function loadAll(selectId = null) {
  [nights, contextByDate] = await Promise.all([request("/api/nights"), loadContext()]);
  const hasData = nights.length > 0;
  $("empty").hidden = hasData;
  $("dashboard").hidden = !hasData;
  if (!hasData) { setStatus(""); return; }

  await document.fonts.ready;
  Chart.defaults.color = token("--muted");
  Chart.defaults.borderColor = token("--line");
  Chart.defaults.font.family = token("--font-body");

  renderTrend();
  const select = clear($("night-select"));
  [...nights].reverse().forEach((n) => select.append(h("option", { value: n.id }, `${n.night_date}  -  score ${n.summary.score}`)));
  const id = selectId || nights[nights.length - 1].id;
  select.value = id;
  await Promise.all([showNight(id), loadForecast(), loadInsights(), loadReport()]);
  setStatus(`${nights.length} night${nights.length === 1 ? "" : "s"} loaded.`);
}

async function showNight(id) {
  current = await request(`/api/nights/${id}`);
  renderSummary(current);
  renderHypnogram(current);
  renderVitals(current);
  // Default alarm window: the 30 minutes before the final awakening.
  const endText = current.summary.final_wake_time || current.end;
  $("alarm-end").value = endText;
  $("alarm-start").value = toLocalInput(new Date(new Date(`${endText}:00`).getTime() - 30 * 60000));
  $("alarm-end").min = $("alarm-start").value;
  $("alarm-error").hidden = true;
  clear($("alarm-result"));
  $("ctx-date").value = current.night_date;
  showRating(current.rested);
  showDiary();
}

// ---------- rendering: overview ------------------------------------------------------

function renderTrend() {
  drawChart("chart-trend", {
    data: {
      labels: nights.map((n) => n.night_date.slice(5)),
      datasets: [
        { type: "bar", label: "Sleep score", data: nights.map((n) => n.summary.score), backgroundColor: token("--primary"), borderRadius: 4, yAxisID: "y" },
        { type: "line", label: "Sleep (h)", data: nights.map((n) => +(n.summary.total_sleep_min / 60).toFixed(1)), borderColor: token("--secondary"), pointRadius: 2, yAxisID: "y1" },
      ],
    },
    options: {
      maintainAspectRatio: false,
      scales: {
        y: { min: 0, max: 100, title: { display: true, text: "Score" } },
        y1: { position: "right", min: 0, max: 12, grid: { drawOnChartArea: false }, title: { display: true, text: "Hours" } },
      },
    },
  });
}

async function loadForecast() {
  const data = await request("/api/forecast");
  const box = clear($("forecast"));
  if (data.energy_score === null) { box.append(h("p", { class: "muted" }, data.note)); return; }
  box.append(h("p", { class: "lead" }, data.summary_text));
  box.append(
    h("div", {}, h("span", { class: "big-number" }, String(data.energy_score)), h("span", { class: "pill" }, `${data.label} energy`)),
    h("p", { class: "muted small" }, `For ${data.for_date}, based on night ${data.based_on_night} and ${data.nights_used} recent night(s). Confidence: ${data.confidence}.`),
  );
  const parts = h("div", { class: "detail-only" });
  data.components.forEach((c) => parts.append(barRow(c.name, c.value, c.detail)));
  box.append(parts, h("p", { class: "muted small" }, data.note));
}

function barRow(label, value, detail) {
  const row = h("div", { class: "bar-row", title: detail || "" },
    h("span", {}, label),
    h("div", { class: "bar" }, h("span", { style: `width:${Math.max(0, Math.min(100, value))}%` })),
    h("span", {}, String(value)),
  );
  return row;
}

// ---------- rendering: one night -------------------------------------------------------

function renderSummary(night) {
  const s = night.summary;
  const explanation = night.explanation;
  // [label, value, extra class, metric]: `metric` links a tile to its traffic light in night.explanation.
  const tiles = [
    ["Sleep score", show(s.score), "score"],
    ["Time asleep", minutesToText(s.total_sleep_min), "", "duration"],
    ["Efficiency", `${Math.round(s.efficiency * 100)}%`, "", "efficiency"],
    ["Fell asleep after", `${s.sleep_latency_min} min`, "", "latency"],
    ["Awake during night", `${s.waso_min} min (${s.awakenings}x)`, "", "waso"],
    ["Deep sleep", `${s.deep_min} min (${s.deep_pct}%)`, "", "deep"],
    ["REM sleep", `${s.rem_min} min (${s.rem_pct}%)`, "", "rem"],
    ["Light sleep", `${s.light_min} min (${s.light_pct}%)`],
    ["Average heart rate", show(s.avg_hr, " bpm"), "detail-only"],
    ["Lowest 5-min heart rate", show(s.min_hr_5min, " bpm"), "detail-only"],
    ["Average HRV (RMSSD)", show(s.avg_hrv, " ms"), "detail-only"],
    ["Lowest SpO2", show(s.spo2_min, "%"), s.spo2_attention ? "attention" : "", "oxygen"],
    ["Desaturations per hour", show(s.odi), `detail-only ${s.spo2_attention ? "attention" : ""}`],
  ];
  const lights = Object.fromEntries(explanation.items.map((item) => [item.metric, item]));
  const box = clear($("tiles"));
  tiles.forEach(([label, value, kind, metric]) => {
    const item = lights[metric];
    const tile = h("div", { class: `tile ${kind || ""} ${item ? `light-${item.light}` : ""}` },
      h("div", { class: "value" }, value), h("div", { class: "label" }, label));
    if (item) tile.append(h("div", { class: "verdict" }, item.word));
    box.append(tile);
  });

  $("headline").textContent = explanation.headline;
  const list = clear($("explain-list"));
  explanation.items.forEach((item) => list.append(h("li", { class: `light-${item.light}` },
    h("strong", {}, `${item.label}: ${item.word}. `), item.text)));

  const method = {
    "ml-real": "Sleep stages estimated by the model trained on real Apple Watch nights scored in a sleep lab.",
    ml: "Sleep stages estimated by the machine-learning model trained on simulated data.",
    heuristic: "Sleep stages estimated by simple rules (the file has too few signals for a model).",
  }[night.stage_method] || "";
  const source = night.source === "synthetic" ? " This night is synthetic demo data." : "";
  const warning = s.spo2_attention ? " Repeated oxygen dips were detected; this is not a diagnosis (see Recommendations)." : "";
  $("method-note").textContent = method + source + warning;

  const breakdown = clear($("breakdown"));
  Object.entries(s.score_breakdown).forEach(([name, value]) => breakdown.append(barRow(name, value)));
}

function renderHypnogram(night) {
  const labels = night.epochs.map((e) => timeOf(e.t));
  const stageColors = [token("--stage-deep"), token("--stage-light"), token("--stage-rem"), token("--stage-wake")];
  drawChart("chart-hypno", {
    type: "line",
    data: {
      labels,
      datasets: [{ label: "Stage", data: night.epochs.map((e) => STAGE_LEVEL[e.stage]), stepped: true, borderColor: token("--accent"), borderWidth: 3, pointRadius: 0, fill: false,
        segment: { borderColor: (ctx) => stageColors[ctx.p0.parsed.y] } }],
    },
    options: {
      maintainAspectRatio: false,
      animation: false,
      plugins: { legend: { display: false } },
      scales: {
        y: {
          min: -0.2,
          max: 3.2,
          // One tick per stage: without this Chart.js puts ticks at -0.2, 0.8, ... and the labels disappear.
          afterBuildTicks: (axis) => { axis.ticks = [0, 1, 2, 3].map((value) => ({ value })); },
          ticks: { callback: (v) => STAGE_LABEL[v] || "" },
        },
        x: { ticks: { maxTicksLimit: 10 } },
      },
    },
  });
}

function renderVitals(night) {
  const labels = night.epochs.map((e) => timeOf(e.t));
  const datasets = [{ label: "Heart rate (bpm)", data: night.epochs.map((e) => e.hr), borderColor: token("--hr"), pointRadius: 0, borderWidth: 1.5, yAxisID: "y" }];
  const scales = { y: { title: { display: true, text: "bpm" } }, x: { ticks: { maxTicksLimit: 10 } } };
  if (night.epochs.some((e) => e.spo2 !== undefined && e.spo2 !== null)) {
    datasets.push({ label: "SpO2 (%)", data: night.epochs.map((e) => e.spo2 ?? null), borderColor: token("--spo2"), pointRadius: 0, borderWidth: 1.5, yAxisID: "y1" });
    scales.y1 = { position: "right", min: 82, max: 100, grid: { drawOnChartArea: false }, title: { display: true, text: "%" } };
  }
  drawChart("chart-vitals", { type: "line", data: { labels, datasets }, options: { maintainAspectRatio: false, animation: false, scales } });
}

// ---------- smart alarm -----------------------------------------------------------------

function markAlarmOnChart(result) {
  const chart = charts["chart-hypno"];
  const labels = current.epochs.map((e) => e.t);
  const point = (time, color, label) => {
    const index = labels.indexOf(time);
    return {
      type: "line", label, showLine: false, pointRadius: 9, pointStyle: "rectRot", backgroundColor: color, borderColor: color,
      data: labels.map((_, i) => (i === index ? STAGE_LEVEL[current.epochs[i].stage] : null)),
    };
  };
  chart.data.datasets = chart.data.datasets.slice(0, 1);
  chart.data.datasets.push(point(result.smart_alarm.time, token("--tertiary"), "Smart alarm"), point(result.fixed_alarm.time, token("--warn"), "Fixed alarm"));
  chart.options.plugins.legend.display = true;
  chart.update();
}

function alarmBox(title, alarm) {
  const where = alarm.stage === "wake" ? "while awake" : `in ${alarm.stage} sleep`;
  return h("div", { class: "tile" }, h("div", { class: "label" }, title), h("div", { class: "value" }, timeOf(alarm.time)), h("div", {}, where));
}

/** Check the window in the browser first; the server checks it again (the API can be called without this page). */
function checkAlarmWindow(startText, endText) {
  if (!startText || !endText) throw new Error("Choose both the start and the end of the wake-up window.");
  const minutes = (new Date(endText) - new Date(startText)) / 60000;
  if (minutes <= 0) throw new Error("The window must end after it starts.");
  if (minutes > MAX_ALARM_WINDOW_MIN) throw new Error(`The window can be at most ${MAX_ALARM_WINDOW_MIN} minutes long.`);
}

async function simulateAlarm(event) {
  event.preventDefault();
  checkAlarmWindow($("alarm-start").value, $("alarm-end").value);
  const body = { window_start: $("alarm-start").value, window_end: $("alarm-end").value };
  const result = await request(`/api/nights/${current.id}/smart-alarm`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const box = clear($("alarm-result"));
  box.append(
    h("div", { class: "compare" }, alarmBox("Smart alarm rings at", result.smart_alarm), alarmBox("A fixed alarm would ring at", result.fixed_alarm)),
    h("p", {}, `${result.reason} ${result.minutes_earlier > 0 ? `That is ${result.minutes_earlier} minute(s) before the end of the window.` : ""}`),
    h("p", { class: "muted small" }, result.note),
  );
  markAlarmOnChart(result);
  setStatus("");
}

// ---------- insights --------------------------------------------------------------------

async function loadInsights() {
  const data = await request("/api/insights");
  $("rating-check").textContent = data.rating_check ? data.rating_check.text : "";
  const corr = clear($("correlations"));
  if (data.correlations.length === 0) {
    corr.append(h("p", { class: "muted" }, "No personal patterns yet."));
  } else {
    corr.append(h("ul", { class: "sentences" }, ...data.correlations.map((c) => h("li", {}, c.sentence))));
    const body = h("tbody");
    data.correlations.forEach((c) => body.append(h("tr", {},
      h("td", {}, c.label), h("td", {}, c.r.toFixed(2)), h("td", {}, String(c.n)), h("td", {}, c.p.toFixed(3)),
      h("td", {}, `${c.strength}, ${c.direction}`))));
    corr.append(h("details", { class: "stats" }, h("summary", {}, "Show the statistics"),
      h("div", { class: "table-wrap" }, h("table", {},
        h("thead", {}, h("tr", {}, ...["Factor", "r", "Nights", "p", "Relation to sleep score"].map((t) => h("th", {}, t)))), body)),
      h("p", { class: "muted small" }, "r runs from -1 to +1: the further from 0, the more closely the two moved together. "
        + "p is the chance of seeing a link this strong by luck alone; below 0.05 is usually taken as real.")));
  }
  if (data.pattern_notes.length > 0) {
    corr.append(h("ul", { class: "notes" }, ...data.pattern_notes.map((note) => h("li", {}, note))));
  }
  $("disclaimer").textContent = data.disclaimer;

  const recs = clear($("recommendations"));
  REC_GROUPS.forEach(([group, heading]) => {
    const items = data.recommendations.filter((r) => r.group === group);
    if (items.length === 0) return;
    recs.append(h("h3", { class: "rec-group" }, heading));
    items.forEach((r) => recs.append(h("div", { class: "rec" },
      h("h3", {}, r.title, h("span", { class: `pill ${r.level}` }, r.level)),
      h("p", {}, r.text), h("p", { class: "evidence" }, r.evidence))));
  });
}

// Order and headings of the recommendation blocks (the `group` field comes from insights.py).
const REC_GROUPS = [
  ["sleep", "From your sleep measurements"],
  ["habits", "From general guidelines"],
  ["patterns", "Patterns in your own data"],
];

// ---------- morning rating (F11) ----------------------------------------------------------

function showRating(rested) {
  document.querySelectorAll("#rating-buttons button").forEach((b) => b.setAttribute("aria-pressed", String(Number(b.dataset.rested) === rested)));
}

document.querySelectorAll("#rating-buttons button").forEach((b) => b.addEventListener("click", () => run(null, "Saving rating...", async () => {
  const rested = Number(b.dataset.rested);
  await request(`/api/nights/${current.id}/rating`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ rested }) });
  current.rested = rested;
  showRating(rested);
  await loadInsights();
  setStatus(`Saved: ${b.textContent.trim()} for the night of ${current.night_date}.`);
})));

// ---------- diary helpers (F12) ----------------------------------------------------------

const DIARY_FIELDS = [["ctx-steps", "steps"], ["ctx-caffeine", "caffeine_cups"], ["ctx-alcohol", "alcohol_units"], ["ctx-stress", "stress"]];
const STRIP_DAYS = 14;

async function loadContext() {
  const entries = await request("/api/context");
  return Object.fromEntries(entries.map((c) => [c.date, c]));
}

/** "2026-12-07" plus `days` (may be negative), in UTC so no time zone can shift the date. */
function addDays(day, days) {
  const d = new Date(`${day}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

function fillDiaryForm(entry) {
  DIARY_FIELDS.forEach(([id, key]) => { $(id).value = entry && entry[key] !== undefined && entry[key] !== null ? entry[key] : ""; });
  $("ctx-workout").checked = Boolean(entry && entry.late_workout);
}

/** Fill the form with the saved entry for the chosen day, and draw the 14-day strip ending on that day. */
function showDiary() {
  const day = $("ctx-date").value;
  if (!day) return;
  fillDiaryForm(contextByDate[day]);
  $("context-hint").hidden = true;
  const nightDates = new Set(nights.map((n) => n.night_date));
  const strip = clear($("diary-strip"));
  let count = 0;
  for (let i = STRIP_DAYS - 1; i >= 0; i -= 1) {
    const d = addDays(day, -i);
    const hasEntry = Boolean(contextByDate[d]);
    if (hasEntry) count += 1;
    const cell = h("button", {
      type: "button",
      class: `day ${hasEntry ? "entry" : ""} ${nightDates.has(d) ? "night" : ""} ${d === day ? "current" : ""}`,
      title: `${d}${hasEntry ? ": diary entry" : ""}${nightDates.has(d) ? ", recorded night" : ""}`,
      "aria-label": d,
    }, d.slice(8));
    cell.addEventListener("click", () => { $("ctx-date").value = d; showDiary(); });
    strip.append(cell);
  }
  $("diary-count").textContent = `${count} of the last ${STRIP_DAYS} days have a diary entry. Personal patterns need 14 nights with entries.`;
}

$("ctx-date").addEventListener("change", showDiary);

$("btn-same").addEventListener("click", () => run(null, "", async () => {
  const before = addDays($("ctx-date").value, -1);
  if (!contextByDate[before]) throw new Error(`There is no diary entry for ${before} to copy.`);
  fillDiaryForm(contextByDate[before]);
  setStatus(`Copied the entry of ${before}. Check it and press Save.`);
}, "context-error"));

// ---------- weekly report (F13) ----------------------------------------------------------

async function loadReport() {
  const data = await request("/api/report/weekly");
  $("report-summary").textContent = data.summary;
  const table = clear($("report-table"));
  const extra = clear($("report-extra"));
  if (!data.items) return;
  $("report-title").textContent = `${data.from} to ${data.to}`;
  const compare = data.items[0].change !== undefined;
  const head = ["", "This week", ...(compare ? ["Week before", "Change since then"] : [])];
  const rows = data.items.map((i) => h("tr", {}, h("th", {}, i.label), h("td", {}, i.value),
    ...(compare ? [h("td", {}, i.previous), h("td", {}, i.change)] : [])));
  table.append(h("table", { class: "report" }, h("thead", {}, h("tr", {}, ...head.map((t) => h("th", {}, t)))), h("tbody", {}, ...rows)));
  const lines = [
    `Best night: ${data.best_night.date} (score ${data.best_night.score}). Hardest night: ${data.worst_night.date} (score ${data.worst_night.score}).`,
  ];
  if (data.bedtime_variation_min !== null) lines.push(`Bedtime varied by about ${data.bedtime_variation_min} minutes from night to night.`);
  if (data.diary.length) lines.push(`Diary averages: ${data.diary.map((d) => `${d.label} ${d.value} (${d.days} days)`).join("; ")}.`);
  lines.push(data.note);
  lines.forEach((line) => extra.append(h("p", { class: "muted small" }, line)));
}

$("btn-print").addEventListener("click", () => {
  document.body.classList.add("print-report");
  window.print();
});
window.addEventListener("afterprint", () => document.body.classList.remove("print-report"));

// ---------- user actions --------------------------------------------------------------------

/** Show on the button that something is happening, and put the label back afterwards. */
async function busy(button, label, action) {
  const original = button.textContent;
  button.textContent = label;
  try { await action(); } finally { button.textContent = original; }
}

$("btn-demo").addEventListener("click", (e) => {
  const button = e.currentTarget;
  run(button, "Generating 28 demo nights (a few seconds on the free server)...", () => busy(button, "Generating...", async () => {
    await request("/api/demo/seed", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ nights: 28 }) });
    await loadAll();
  }));
});

// Removing is shown at once (optimistic): the dashboard disappears before the server answers.
// The request still has to happen, because the nights are stored in the database; if it fails,
// loadAll() brings the real state back and the error is shown.
$("btn-clear").addEventListener("click", (e) => {
  const button = e.currentTarget;
  const onlyDemo = nights.length > 0 && nights.every((n) => n.source === "synthetic");
  if (onlyDemo) { $("dashboard").hidden = true; $("empty").hidden = false; }
  run(button, "Removing demo data...", () => busy(button, "Removing...", async () => {
    try {
      const result = await request("/api/demo", { method: "DELETE" });
      await loadAll();
      setStatus(`Removed ${result.nights_deleted} synthetic night(s).`);
    } catch (error) {
      await loadAll().catch(() => {});
      throw error;
    }
  }));
});

$("file-import").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  e.target.value = "";  // allows choosing the same file again
  if (!file) return;
  await run(null, `Importing ${file.name}...`, async () => {
    const form = new FormData();
    form.append("file", file);
    const result = await request("/api/nights/import", { method: "POST", body: form });
    await loadAll(result.id);
    const notes = [result.replaced_existing ? "Replaced the existing night with the same date." : "", ...result.warnings].filter(Boolean);
    setStatus(`Imported night ${result.night_date}. ${notes.join(" ")}`);
  }, "import-error");
});

$("night-select").addEventListener("change", (e) => run(null, "Loading night...", async () => { await showNight(e.target.value); setStatus(""); }));
$("alarm-form").addEventListener("submit", (e) => run(null, "Simulating...", () => simulateAlarm(e), "alarm-error"));
// The end picker cannot go before the start, so the most common mistake is hard to make.
$("alarm-start").addEventListener("change", () => { $("alarm-end").min = $("alarm-start").value; });

$("context-form").addEventListener("submit", (e) => {
  e.preventDefault();
  run(null, "Saving...", async () => {
    const body = {};
    const number = (id, key) => { const v = $(id).value; if (v !== "") body[key] = Number(v); };
    number("ctx-steps", "steps"); number("ctx-caffeine", "caffeine_cups"); number("ctx-alcohol", "alcohol_units"); number("ctx-stress", "stress");
    body.late_workout = $("ctx-workout").checked;
    const day = $("ctx-date").value;
    const saved = await request(`/api/context/${day}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    contextByDate[day] = saved;
    showDiary();
    if (!saved.has_night) {
      $("context-hint").textContent = `Saved. There is no recorded night for ${day} yet, so this entry is not used in the insights `
        + "until you import that night (the diary belongs to the day before a night).";
      $("context-hint").hidden = false;
    }
    await Promise.all([loadInsights(), loadReport()]);
    setStatus(`Saved context for ${day}.`);
  }, "context-error");
});

/** Rows of the "Technical details" table: [label, value] from /api/model-info. */
function modelRows(info) {
  const pct = (x) => `${Math.round(x * 100)}%`;
  const rows = [
    ["Trained on", info.trained_on],
    ["Training / test", info.subjects ? `${info.subjects} people, tested per person` : `${info.train_nights} / ${info.test_nights} nights`],
    ["Accuracy", info.accuracy !== undefined ? pct(info.accuracy) : "n/a"],
    ["Cohen's kappa", info.cohen_kappa ?? "n/a"],
    ...Object.entries(info.recall_by_stage || {}).map(([stage, recall]) => [`Recall: ${stage}`, pct(recall)]),
    ["Features", (info.features || []).join(", ")],
  ];
  Object.entries(info.baselines || {}).forEach(([name, b]) => rows.push([`Baseline: ${name.replaceAll("_", " ")}`,
    `accuracy ${pct(b.accuracy)}, kappa ${b.cohen_kappa}`]));
  if (info.demo_model) rows.push(["Demo nights", `model trained on ${info.demo_model.trained_on} data (accuracy ${pct(info.demo_model.accuracy)} on simulated nights)`]);
  if (info.warning) rows.push(["Note", info.warning]);
  return rows;
}

$("model-details").addEventListener("toggle", async (e) => {
  if (!e.target.open || $("model-info").textContent) return;
  try {
    const info = await request("/api/model-info");
    $("model-info").textContent = info.summary_text;
    const body = h("tbody", {}, ...modelRows(info).map(([k, v]) => h("tr", {}, h("th", {}, k), h("td", {}, String(v)))));
    clear($("model-numbers")).append(h("table", {}, body));
  } catch (error) { $("model-info").textContent = error.message; }
});

// ---------- simple / detailed view ------------------------------------------------------

/** "simple" hides the technical blocks (class detail-only). The choice is remembered in this browser. */
function setMode(mode) {
  document.body.classList.toggle("simple", mode === "simple");
  document.querySelectorAll(".segmented button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === mode)));
  try { localStorage.setItem("sheepcounter-mode", mode); } catch (_) { /* storage may be blocked (private mode) */ }
}

function savedMode() {
  try { return localStorage.getItem("sheepcounter-mode") || "simple"; } catch (_) { return "simple"; }
}

document.querySelectorAll(".segmented button").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
setMode(savedMode());

// ---------- navigation: highlight the section on screen ----------------------------

const navLinks = [...document.querySelectorAll(".nav a")];
let pauseUntil = 0;  // while a menu click scrolls the page, scroll events are ignored

function setActive(current) {
  navLinks.forEach((link) => link.classList.toggle("active", link === current));
}

function highlightNav() {
  if (Date.now() < pauseUntil) return;
  let current = navLinks[0];
  navLinks.forEach((link) => {
    if (document.querySelector(link.hash).getBoundingClientRect().top < 120) current = link;
  });
  const atBottom = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2;
  if (atBottom) current = navLinks[navLinks.length - 1];
  setActive(current);
}

navLinks.forEach((link) => link.addEventListener("click", () => {
  pauseUntil = Date.now() + 1000;
  setActive(link);
}));
window.addEventListener("scroll", highlightNav, { passive: true });

run(null, "Loading...", loadAll);
