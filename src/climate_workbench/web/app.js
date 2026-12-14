const stationSelect = document.getElementById("stationSelect");
const scaleSelect = document.getElementById("scaleSelect");
const benchBtn = document.getElementById("benchBtn");

let stations = [];

async function init() {
  const res = await fetch("/api/stations");
  const data = await res.json();
  stations = data.stations || [];
  stationSelect.innerHTML = stations
    .map(s => `<option value="${s.id}">${s.id} — ${s.name} (${s.region})</option>`)
    .join("");
  drawMap();
  if (stations.length > 0) {
    await loadStation(stations[0].id);
  }
}

function drawMap() {
  const svg = document.getElementById("mapSvg");
  const W = 900, H = 320;
  let html = `<rect width="${W}" height="${H}" fill="#0b1120"/>`;
  for (let lon = -150; lon <= 150; lon += 30) {
    const x = ((lon + 180) / 360) * W;
    html += `<line x1="${x}" y1="0" x2="${x}" y2="${H}" stroke="#1e293b" stroke-width="1"/>`;
  }
  for (let lat = -60; lat <= 60; lat += 30) {
    const y = ((90 - lat) / 180) * H;
    html += `<line x1="0" y1="${y}" x2="${W}" y2="${y}" stroke="#1e293b" stroke-width="1"/>`;
  }
  for (const s of stations) {
    const x = ((s.lon + 180) / 360) * W;
    const y = ((90 - s.lat) / 180) * H;
    const color = s.slope_c_per_decade > 0 ? "#f97316" : "#38bdf8";
    html += `<circle cx="${x}" cy="${y}" r="6" fill="${color}" stroke="#fff" stroke-width="1.2" style="cursor:pointer" data-id="${s.id}">
      <title>${s.name} (${s.slope_c_per_decade > 0 ? "+" : ""}${s.slope_c_per_decade}°C/dec)</title>
    </circle>`;
  }
  svg.innerHTML = html;
  svg.querySelectorAll("circle").forEach(c => {
    c.addEventListener("click", () => {
      stationSelect.value = c.dataset.id;
      loadStation(c.dataset.id);
    });
  });
}

async function loadStation(id) {
  const scale = scaleSelect.value;
  const res = await fetch(`/api/station/${encodeURIComponent(id)}?scale=${scale}`);
  const d = await res.json();
  renderQA(d);
  renderStripesAndAnom(d.annual_years, d.annual_anom);
  renderIndexBars("spiSvg", d.spi, "SPI");
  renderIndexBars("speiSvg", d.spei, "SPEI");
  renderDroughts(d.droughts);
  renderHeatwaves(d.heatwaves);
}

function renderQA(d) {
  const el = document.getElementById("qaSummary");
  const items = [
    ["Station", d.metadata.id],
    ["Span", `${d.metadata.start_date} .. ${d.metadata.end_date}`],
    ["Trend (°C/dec)", `${d.trend.slope_c_per_decade > 0 ? "+" : ""}${d.trend.slope_c_per_decade} (p=${d.trend.mk_p_value})`],
    ["Missing TMAX", `${d.qa.missing_tmax_days} d`],
    ["Longest Gap", `${d.qa.longest_gap_tmax} d`],
    ["QA Flags", `T:${d.qa.impossible_tmin_gt_tmax} P:${d.qa.impossible_prcp_lt_0}`],
  ];
  el.innerHTML = items.map(([k, v]) => `<div class="stat"><div class="k">${k}</div><div class="v">${v}</div></div>`).join("");
}

function renderStripesAndAnom(years, anom) {
  const canvas = document.getElementById("stripesCanvas");
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  const n = years.length;
  const w = canvas.width / Math.max(n, 1);
  for (let i = 0; i < n; i++) {
    const v = anom[i];
    if (v === null) {
      ctx.fillStyle = "#334155";
    } else {
      const t = Math.max(-1, Math.min(1, v / 1.5));
      ctx.fillStyle = t >= 0
        ? `rgb(${Math.round(220 + 35 * t)}, ${Math.round(220 * (1 - t))}, ${Math.round(200 * (1 - t))})`
        : `rgb(${Math.round(200 * (1 + t))}, ${Math.round(220 * (1 + t))}, ${Math.round(220 - 35 * t)})`;
    }
    ctx.fillRect(i * w, 0, Math.ceil(w), canvas.height);
  }

  const svg = document.getElementById("anomSvg");
  const W = 900, H = 200, mid = H / 2;
  let html = `<line x1="0" y1="${mid}" x2="${W}" y2="${mid}" stroke="#334155" stroke-dasharray="4"/>`;
  const bw = W / Math.max(n, 1);
  for (let i = 0; i < n; i++) {
    const v = anom[i];
    if (v === null) continue;
    const h = Math.min(mid - 10, Math.abs(v) * 35);
    const y = v >= 0 ? mid - h : mid;
    const color = v >= 0 ? "#ef4444" : "#3b82f6";
    html += `<rect x="${i * bw}" y="${y}" width="${Math.max(1, bw - 1)}" height="${h}" fill="${color}"/>`;
  }
  svg.innerHTML = html;
}

function renderIndexBars(svgId, series, label) {
  const svg = document.getElementById(svgId);
  const W = 900, H = 160, mid = H / 2;
  const tail = series.slice(-360);
  const n = tail.length;
  const bw = W / Math.max(n, 1);
  let html = `<line x1="0" y1="${mid}" x2="${W}" y2="${mid}" stroke="#334155"/>`;
  for (let i = 0; i < n; i++) {
    const v = tail[i];
    if (v === null) continue;
    const h = Math.min(mid - 8, Math.abs(v) * 22);
    const y = v >= 0 ? mid - h : mid;
    const color = v >= 0 ? "#0ea5e9" : "#f59e0b";
    html += `<rect x="${i * bw}" y="${y}" width="${Math.max(1, bw)}" height="${h}" fill="${color}"/>`;
  }
  html += `<text x="10" y="18" fill="#94a3b8" font-size="12">${label} (last 30 years)</text>`;
  svg.innerHTML = html;
}

function renderDroughts(rows) {
  const tb = document.querySelector("#droughtTable tbody");
  tb.innerHTML = rows.slice(0, 10).map(r =>
    `<tr><td>${r.start}</td><td>${r.end}</td><td>${r.duration_months}</td><td>${r.severity.toFixed(1)}</td><td>${r.peak_intensity.toFixed(2)}</td></tr>`
  ).join("");
}

function renderHeatwaves(rows) {
  const tb = document.querySelector("#heatwaveTable tbody");
  tb.innerHTML = rows.slice(0, 10).map(r =>
    `<tr><td>${r.start_date}</td><td>${r.end_date}</td><td>${r.duration_days}</td><td>${r.peak_tmax_c.toFixed(1)}</td><td>+${r.mean_exceedance_c.toFixed(1)}</td></tr>`
  ).join("");
}

stationSelect.addEventListener("change", () => loadStation(stationSelect.value));
scaleSelect.addEventListener("change", () => loadStation(stationSelect.value));
benchBtn.addEventListener("click", async () => {
  const box = document.getElementById("benchResult");
  box.textContent = "Running 100-station × 30-year vectorized pipeline...";
  const res = await fetch("/api/benchmark");
  const b = await res.json();
  box.textContent = `Processed ${b.daily_rows.toLocaleString()} daily rows (${b.stations} stations × ${b.years} yrs) in ${b.elapsed_sec}s (${b.rows_per_sec.toLocaleString()} rows/sec)`;
});

init();
