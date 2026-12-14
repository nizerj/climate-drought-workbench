const state = {
  stations: [],
  coastlines: null,
  currentStation: null,
  compareData: null,
  zoomStart: null,
  zoomEnd: null,
  sortKey: "slope_c_per_decade",
  sortAsc: false,
  pulsePhase: 0,
  mapView: {
    zoom: 1,
    panX: 0,
    panY: 0,
    hoveredCountry: null,
    isDragging: false,
    dragMoved: false,
    lastX: 0,
    lastY: 0,
  },
  idwCache: {
    key: null,
    canvas: null,
  },
};

function setupCanvas(canvas) {
  const rect = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const w = Math.max(300, Math.floor(rect.width));
  const h = Math.max(180, Math.floor(rect.height));
  if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
    canvas.width = w * dpr;
    canvas.height = h * dpr;
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return { ctx, w, h };
}

function colorForValue(val, mode) {
  if (val === null || val === undefined || !Number.isFinite(val)) return "#64748b";
  if (mode === "slope_c_per_decade") {
    const t = Math.max(-1, Math.min(1, val / 0.5));
    return t >= 0
      ? `rgb(${Math.round(240 + 15 * t)}, ${Math.round(180 - 110 * t)}, ${Math.round(80 - 60 * t)})`
      : `rgb(${Math.round(96 + 80 * (1 + t))}, ${Math.round(165 + 40 * (1 + t))}, 250)`;
  }
  if (mode === "latest_spi" || mode === "latest_spei") {
    if (val <= -1.5) return "#ef4444";
    if (val <= -1.0) return "#f97316";
    if (val >= 1.0) return "#10b981";
    return "#38bdf8";
  }
  // record_years
  const t = Math.max(0, Math.min(1, (val - 50) / 120));
  return `rgb(${Math.round(56 + 180 * t)}, ${Math.round(189 - 40 * t)}, ${Math.round(248 - 180 * t)})`;
}

function clampMapPan(w, h) {
  const mv = state.mapView;
  const minX = w * (1 - mv.zoom);
  const minY = h * (1 - mv.zoom);
  mv.panX = Math.max(minX, Math.min(0, mv.panX));
  mv.panY = Math.max(minY, Math.min(0, mv.panY));
}

function colorRGBForValue(val, mode) {
  if (val === null || val === undefined || !Number.isFinite(val)) return [100, 116, 139];
  if (mode === "slope_c_per_decade") {
    const t = Math.max(-1, Math.min(1, val / 0.5));
    return t >= 0
      ? [Math.round(240 + 15 * t), Math.round(180 - 110 * t), Math.round(80 - 60 * t)]
      : [Math.round(96 + 80 * (1 + t)), Math.round(165 + 40 * (1 + t)), 250];
  }
  if (mode === "latest_spi" || mode === "latest_spei") {
    const t = Math.max(-1, Math.min(1, val / 2.0));
    if (t < 0) {
      const k = -t;
      return [Math.round(56 + 183 * k), Math.round(189 - 121 * k), Math.round(248 - 180 * k)];
    }
    return [Math.round(56 - 40 * t), Math.round(189 - 4 * t), Math.round(248 - 119 * t)];
  }
  const t = Math.max(0, Math.min(1, (val - 50) / 120));
  return [Math.round(56 + 180 * t), Math.round(189 - 40 * t), Math.round(248 - 180 * t)];
}

function getIDWCanvas(mode) {
  const key = `${mode}:${state.stations.length}`;
  if (state.idwCache.key === key && state.idwCache.canvas) {
    return state.idwCache.canvas;
  }
  const gw = 180;
  const gh = 90;
  const off = document.createElement("canvas");
  off.width = gw;
  off.height = gh;
  const octx = off.getContext("2d");
  const img = octx.createImageData(gw, gh);
  const data = img.data;

  const pts = state.stations
    .map((s) => ({ lat: s.lat, lon: s.lon, val: s[mode] }))
    .filter((p) => p.val !== null && p.val !== undefined && Number.isFinite(p.val));

  if (pts.length > 0) {
    for (let py = 0; py < gh; py++) {
      const lat = 90 - ((py + 0.5) / gh) * 180;
      for (let px = 0; px < gw; px++) {
        const lon = ((px + 0.5) / gw) * 360 - 180;
        let wSum = 0;
        let vSum = 0;
        for (let i = 0; i < pts.length; i++) {
          const p = pts[i];
          let dLon = Math.abs(lon - p.lon);
          if (dLon > 180) dLon = 360 - dLon;
          const dLat = lat - p.lat;
          const d2 = dLon * dLon + dLat * dLat + 12.0;
          const w = 1.0 / d2;
          wSum += w;
          vSum += w * p.val;
        }
        const val = vSum / wSum;
        const [r, g, b] = colorRGBForValue(val, mode);
        const idx = (py * gw + px) * 4;
        data[idx] = r;
        data[idx + 1] = g;
        data[idx + 2] = b;
        data[idx + 3] = 210;
      }
    }
    octx.putImageData(img, 0, 0);
  }
  state.idwCache = { key, canvas: off };
  return off;
}

function pointInRing(lon, lat, ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const xi = ring[i][0], yi = ring[i][1];
    const xj = ring[j][0], yj = ring[j][1];
    const intersect = ((yi > lat) !== (yj > lat)) && (lon < ((xj - xi) * (lat - yi)) / (yj - yi + 1e-12) + xi);
    if (intersect) inside = !inside;
  }
  return inside;
}

function findCountryAt(lon, lat) {
  if (!state.coastlines || !state.coastlines.features) return null;
  for (const feat of state.coastlines.features) {
    const g = feat.geometry;
    if (!g) continue;
    if (g.type === "Polygon") {
      if (g.coordinates.length && pointInRing(lon, lat, g.coordinates[0])) return feat;
    } else if (g.type === "MultiPolygon") {
      for (const poly of g.coordinates) {
        if (poly.length && pointInRing(lon, lat, poly[0])) return feat;
      }
    }
  }
  return null;
}

function drawWorldMap() {
  const canvas = document.getElementById("worldMap");
  const { ctx, w, h } = setupCanvas(canvas);
  ctx.clearRect(0, 0, w, h);

  const mv = state.mapView;
  clampMapPan(w, h);
  const projX = (lon) => ((lon + 180) / 360) * w * mv.zoom + mv.panX;
  const projY = (lat) => ((90 - lat) / 180) * h * mv.zoom + mv.panY;

  // Ocean bathymetry gradient
  const oceanGrad = ctx.createLinearGradient(0, 0, 0, h);
  oceanGrad.addColorStop(0, "#061124");
  oceanGrad.addColorStop(0.5, "#0b1f3b");
  oceanGrad.addColorStop(1, "#061124");
  ctx.fillStyle = oceanGrad;
  ctx.fillRect(0, 0, w, h);

  // 30° lat/lon graticule
  ctx.strokeStyle = "rgba(148, 163, 184, 0.13)";
  ctx.lineWidth = 1;
  for (let lon = -150; lon <= 150; lon += 30) {
    const x = projX(lon);
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
  }
  for (let lat = -60; lat <= 60; lat += 30) {
    const y = projY(lat);
    ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
  }

  // Dashed Equator & Tropics
  ctx.save();
  ctx.setLineDash([5, 5]);
  ctx.strokeStyle = "rgba(56, 189, 248, 0.25)";
  ctx.lineWidth = 1;
  [0, 23.5, -23.5].forEach((lat) => {
    const y = projY(lat);
    ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
  });
  ctx.restore();

  const mode = document.getElementById("mapColorBy").value;
  const showHeatmap = document.getElementById("toggleHeatmap")?.checked ?? true;
  const showBorders = document.getElementById("toggleBorders")?.checked ?? true;
  const showLabels = document.getElementById("toggleLabels")?.checked ?? true;

  const drawRing = (ring) => {
    if (!ring.length) return;
    ctx.moveTo(projX(ring[0][0]), projY(ring[0][1]));
    for (let i = 1; i < ring.length; i++) {
      ctx.lineTo(projX(ring[i][0]), projY(ring[i][1]));
    }
    ctx.closePath();
  };

  const traceFeature = (feat) => {
    const g = feat.geometry;
    if (!g) return;
    if (g.type === "Polygon") {
      g.coordinates.forEach(drawRing);
    } else if (g.type === "MultiPolygon") {
      g.coordinates.forEach((poly) => poly.forEach(drawRing));
    }
  };

  // Country polygons
  if (state.coastlines && state.coastlines.features) {
    for (const feat of state.coastlines.features) {
      ctx.beginPath();
      traceFeature(feat);
      const isHovered = mv.hoveredCountry && mv.hoveredCountry === feat;
      ctx.fillStyle = isHovered ? "#23385b" : "#16233a";
      ctx.fill();
      if (showBorders) {
        ctx.strokeStyle = isHovered ? "#60a5fa" : "#334155";
        ctx.lineWidth = isHovered ? 1.2 : 0.7;
        ctx.stroke();
      }
    }

    // Land-clipped IDW spatial heatmap
    if (showHeatmap && state.stations.length > 0) {
      const idw = getIDWCanvas(mode);
      ctx.save();
      ctx.beginPath();
      for (const feat of state.coastlines.features) {
        traceFeature(feat);
      }
      ctx.clip();
      ctx.globalAlpha = 0.65;
      ctx.imageSmoothingEnabled = true;
      ctx.drawImage(idw, mv.panX, mv.panY, w * mv.zoom, h * mv.zoom);
      ctx.restore();

      if (showBorders) {
        ctx.strokeStyle = "rgba(148, 163, 184, 0.28)";
        ctx.lineWidth = 0.6;
        for (const feat of state.coastlines.features) {
          ctx.beginPath();
          traceFeature(feat);
          ctx.stroke();
        }
      }
    }
  }

  const activeId = document.getElementById("stationSelect").value;

  state._mapPoints = [];
  for (const s of state.stations) {
    const x = projX(s.lon);
    const y = projY(s.lat);
    const val = s[mode];
    const col = colorForValue(val, mode);
    const isActive = s.id === activeId;

    if (isActive) {
      const rPulse = 10 + 4.5 * Math.sin(state.pulsePhase);
      ctx.beginPath();
      ctx.arc(x, y, rPulse, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(56, 189, 248, 0.85)";
      ctx.lineWidth = 2;
      ctx.stroke();
    }

    ctx.beginPath();
    ctx.arc(x, y, isActive ? 6.5 : 4.5, 0, Math.PI * 2);
    ctx.fillStyle = col;
    ctx.fill();
    ctx.strokeStyle = isActive ? "#ffffff" : "#0b1220";
    ctx.lineWidth = isActive ? 2 : 1.2;
    ctx.stroke();

    if (showLabels) {
      const label = s.name.split(",")[0].split("/")[0];
      ctx.font = isActive ? "600 11px system-ui, sans-serif" : "10px system-ui, sans-serif";
      ctx.lineWidth = 3;
      ctx.strokeStyle = "rgba(7, 13, 24, 0.85)";
      ctx.strokeText(label, x + 8, y + 3);
      ctx.fillStyle = isActive ? "#f8fafc" : "#cbd5e1";
      ctx.fillText(label, x + 8, y + 3);
    }

    state._mapPoints.push({ x, y, station: s, val });
  }

  // Update legend
  const legend = document.getElementById("mapLegend");
  if (mode === "slope_c_per_decade") {
    legend.innerHTML = `<strong>Warming (°C/dec):</strong> <span style="color:#60a5fa">■ &lt;0</span> <span style="color:#fbbf24">■ +0.2</span> <span style="color:#f97316">■ +0.4+</span>`;
  } else if (mode === "latest_spi" || mode === "latest_spei") {
    legend.innerHTML = `<strong>${mode === "latest_spi" ? "Latest SPI" : "Latest SPEI"}:</strong> <span style="color:#ef4444">■ &le;-1.5</span> <span style="color:#f97316">■ -1.0</span> <span style="color:#38bdf8">■ Normal</span> <span style="color:#10b981">■ &ge;+1.0</span>`;
  } else {
    legend.innerHTML = `<strong>Record Length:</strong> <span style="color:#38bdf8">■ ~50y</span> <span style="color:#eab308">■ 150y+</span>`;
  }
}

function attachMapEvents() {
  const canvas = document.getElementById("worldMap");
  const tip = document.getElementById("mapTooltip");
  const mv = state.mapView;

  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;
    const oldZoom = mv.zoom;
    const factor = e.deltaY < 0 ? 1.2 : 1 / 1.2;
    const newZoom = Math.max(1, Math.min(6, oldZoom * factor));
    if (newZoom !== oldZoom) {
      mv.panX = mx - ((mx - mv.panX) / oldZoom) * newZoom;
      mv.panY = my - ((my - mv.panY) / oldZoom) * newZoom;
      mv.zoom = newZoom;
      drawWorldMap();
    }
  }, { passive: false });

  canvas.addEventListener("mousedown", (e) => {
    mv.isDragging = true;
    mv.dragMoved = false;
    mv.lastX = e.clientX;
    mv.lastY = e.clientY;
    canvas.classList.add("panning");
  });

  window.addEventListener("mouseup", () => {
    mv.isDragging = false;
    canvas.classList.remove("panning");
  });

  canvas.addEventListener("mousemove", (e) => {
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;

    if (mv.isDragging) {
      const dx = e.clientX - mv.lastX;
      const dy = e.clientY - mv.lastY;
      if (Math.abs(dx) > 2 || Math.abs(dy) > 2) mv.dragMoved = true;
      mv.panX += dx;
      mv.panY += dy;
      mv.lastX = e.clientX;
      mv.lastY = e.clientY;
      tip.classList.add("hidden");
      drawWorldMap();
      return;
    }

    if (!state._mapPoints) return;
    let best = null;
    let bestD = 169;
    for (const p of state._mapPoints) {
      const d = (p.x - mx) ** 2 + (p.y - my) ** 2;
      if (d < bestD) { bestD = d; best = p; }
    }
    if (best) {
      const s = best.station;
      tip.classList.remove("hidden");
      tip.style.left = `${Math.min(rect.width - 250, mx + 12)}px`;
      tip.style.top = `${Math.max(8, my - 12)}px`;
      const pVal = s.mk_p_value !== undefined ? s.mk_p_value : "N/A";
      const worst = s.worst_drought_spi ?? s.worst_drought ?? "N/A";
      tip.innerHTML =
        `<strong>${s.name}</strong> (${s.id})<br>` +
        `Coords: ${s.lat.toFixed(2)}°, ${s.lon.toFixed(2)}° | ${s.region}<br>` +
        `Warming: ${s.slope_c_per_decade >= 0 ? "+" : ""}${s.slope_c_per_decade} °C/dec (p=${pVal})<br>` +
        `Latest SPI: ${s.latest_spi ?? "N/A"} | SPEI: ${s.latest_spei ?? "N/A"}<br>` +
        `Worst Drought: ${worst} | Span: ${s.record_years} yrs`;
    } else {
      const lon = ((mx - mv.panX) / mv.zoom / rect.width) * 360 - 180;
      const lat = 90 - ((my - mv.panY) / mv.zoom / rect.height) * 180;
      const c = findCountryAt(lon, lat);
      if (c !== mv.hoveredCountry) {
        mv.hoveredCountry = c;
        drawWorldMap();
      }
      if (c && c.properties && c.properties.NAME) {
        tip.classList.remove("hidden");
        tip.style.left = `${Math.min(rect.width - 180, mx + 12)}px`;
        tip.style.top = `${Math.max(8, my - 12)}px`;
        tip.innerHTML = `<strong>${c.properties.NAME}</strong><br>${c.properties.CONTINENT || ""}`;
      } else {
        tip.classList.add("hidden");
      }
    }
  });

  canvas.addEventListener("mouseleave", () => {
    tip.classList.add("hidden");
    if (mv.hoveredCountry) {
      mv.hoveredCountry = null;
      drawWorldMap();
    }
  });

  canvas.addEventListener("click", (e) => {
    if (mv.dragMoved || !state._mapPoints) return;
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;
    let best = null;
    let bestD = 196;
    for (const p of state._mapPoints) {
      const d = (p.x - mx) ** 2 + (p.y - my) ** 2;
      if (d < bestD) { bestD = d; best = p; }
    }
    if (best) {
      document.getElementById("stationSelect").value = best.station.id;
      loadStation();
    }
  });
}

function drawAnomChart(data) {
  const canvas = document.getElementById("anomChart");
  const { ctx, w, h } = setupCanvas(canvas);
  ctx.clearRect(0, 0, w, h);

  const years = data.annual_years;
  const vals = data.annual_anom;
  const roll = data.annual_rolling_5y || [];
  const z0 = state.zoomStart ?? years[0];
  const z1 = state.zoomEnd ?? years[years.length - 1];

  const idxs = [];
  for (let i = 0; i < years.length; i++) {
    if (years[i] >= z0 && years[i] <= z1) idxs.push(i);
  }
  if (!idxs.length) return;

  const pad = { l: 46, r: 16, t: 18, b: 28 };
  const pw = w - pad.l - pad.r;
  const ph = h - pad.t - pad.b;

  const finite = idxs.map((i) => vals[i]).filter((v) => v !== null);
  const minV = Math.min(-1.5, ...(finite.length ? finite : [-1]));
  const maxV = Math.max(1.5, ...(finite.length ? finite : [1]));
  const toX = (k) => pad.l + (k / Math.max(1, idxs.length - 1)) * pw;
  const toY = (v) => pad.t + ((maxV - v) / (maxV - minV || 1)) * ph;

  // Zero line
  const y0 = toY(0);
  ctx.strokeStyle = "#334155";
  ctx.lineWidth = 1;
  ctx.beginPath(); ctx.moveTo(pad.l, y0); ctx.lineTo(w - pad.r, y0); ctx.stroke();

  // Bars
  const bw = Math.max(2, pw / idxs.length - 1);
  idxs.forEach((i, k) => {
    const v = vals[i];
    if (v === null) return;
    const x = toX(k) - bw / 2;
    const y = toY(v);
    ctx.fillStyle = v >= 0 ? "rgba(249, 115, 22, 0.78)" : "rgba(96, 165, 250, 0.78)";
    ctx.fillRect(x, Math.min(y, y0), bw, Math.abs(y - y0));
  });

  // 5-year rolling mean
  ctx.strokeStyle = "#facc15";
  ctx.lineWidth = 2;
  ctx.beginPath();
  let started = false;
  idxs.forEach((i, k) => {
    const v = roll[i];
    if (v === null || v === undefined) { started = false; return; }
    const x = toX(k), y = toY(v);
    if (!started) { ctx.moveTo(x, y); started = true; } else { ctx.lineTo(x, y); }
  });
  ctx.stroke();

  // Theil-Sen trend line
  if (data.trend_line) {
    const { slope, intercept } = data.trend_line;
    const yStart = slope * years[idxs[0]] + intercept;
    const yEnd = slope * years[idxs[idxs.length - 1]] + intercept;
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2;
    ctx.setLineDash([6, 4]);
    ctx.beginPath();
    ctx.moveTo(toX(0), toY(yStart));
    ctx.lineTo(toX(idxs.length - 1), toY(yEnd));
    ctx.stroke();
    ctx.setLineDash([]);
  }

  // Labels
  ctx.fillStyle = "#94a3b8";
  ctx.font = "11px sans-serif";
  ctx.fillText(`${maxV.toFixed(1)}°C`, 4, pad.t + 10);
  ctx.fillText(`${minV.toFixed(1)}°C`, 4, h - pad.b);
  ctx.fillText(String(years[idxs[0]]), pad.l, h - 8);
  ctx.fillText(String(years[idxs[idxs.length - 1]]), w - pad.r - 34, h - 8);

  canvas._hoverInfo = { idxs, years, vals, roll, toX, pad, w, h };
}

function drawDroughtChart(data) {
  const canvas = document.getElementById("droughtChart");
  const { ctx, w, h } = setupCanvas(canvas);
  ctx.clearRect(0, 0, w, h);

  const labels = data.monthly_labels;
  const z0 = state.zoomStart ?? 1800;
  const z1 = state.zoomEnd ?? 2100;
  const idxs = [];
  for (let i = 0; i < labels.length; i++) {
    const yr = parseInt(labels[i].slice(0, 4), 10);
    if (yr >= z0 && yr <= z1) idxs.push(i);
  }
  if (!idxs.length) return;

  const pad = { l: 42, r: 16, t: 18, b: 28 };
  const pw = w - pad.l - pad.r;
  const ph = h - pad.t - pad.b;
  const minV = -3.2, maxV = 3.2;
  const toX = (k) => pad.l + (k / Math.max(1, idxs.length - 1)) * pw;
  const toY = (v) => pad.t + ((maxV - Math.max(minV, Math.min(maxV, v))) / (maxV - minV)) * ph;

  // WMO Drought Severity Bands
  const bands = [
    { lo: -1.5, hi: -1.0, col: "rgba(250, 204, 21, 0.10)" },
    { lo: -2.0, hi: -1.5, col: "rgba(249, 115, 22, 0.14)" },
    { lo: -3.2, hi: -2.0, col: "rgba(239, 68, 68, 0.18)" },
  ];
  for (const b of bands) {
    const yTop = toY(b.hi), yBot = toY(b.lo);
    ctx.fillStyle = b.col;
    ctx.fillRect(pad.l, yTop, pw, yBot - yTop);
  }

  [-1.0, -1.5, -2.0].forEach((th) => {
    const y = toY(th);
    ctx.strokeStyle = "rgba(239, 68, 68, 0.45)";
    ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke();
    ctx.setLineDash([]);
  });

  const drawSeries = (arr, color) => {
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    let started = false;
    idxs.forEach((i, k) => {
      const v = arr[i];
      if (v === null) { started = false; return; }
      const x = toX(k), y = toY(v);
      if (!started) { ctx.moveTo(x, y); started = true; } else { ctx.lineTo(x, y); }
    });
    ctx.stroke();
  };

  drawSeries(data.spi, "#38bdf8");
  drawSeries(data.spei, "#f97316");

  ctx.fillStyle = "#94a3b8";
  ctx.font = "11px sans-serif";
  ctx.fillText("SPI (blue) / SPEI (orange)", pad.l + 6, pad.t + 12);
  ctx.fillText(labels[idxs[0]], pad.l, h - 8);
  ctx.fillText(labels[idxs[idxs.length - 1]], w - pad.r - 52, h - 8);

  canvas._hoverInfo = { idxs, labels, spi: data.spi, spei: data.spei, toX, pad, w, h };
}

function drawCompareChart(comp) {
  const sec = document.getElementById("compareSection");
  if (!comp) { sec.classList.add("hidden"); return; }
  sec.classList.remove("hidden");

  document.getElementById("compareTitle").textContent =
    `${comp.station_a.name} vs ${comp.station_b.name}`;
  document.getElementById("compareKpis").innerHTML = `
    <span>Pearson r: <strong>${comp.pearson_r ?? "N/A"}</strong></span>
    <span>Diff Warming: <strong>${comp.diff_warming_slope >= 0 ? "+" : ""}${comp.diff_warming_slope} °C/dec</strong></span>
    <span>Drought Overlap: <strong>${comp.drought_overlap_pct}%</strong></span>
  `;

  const canvas = document.getElementById("compareChart");
  const { ctx, w, h } = setupCanvas(canvas);
  ctx.clearRect(0, 0, w, h);

  const years = comp.annual_years;
  const a = comp.annual_anom_a;
  const b = comp.annual_anom_b;
  const pad = { l: 46, r: 16, t: 18, b: 28 };
  const pw = w - pad.l - pad.r;
  const ph = h - pad.t - pad.b;
  const fin = [...a, ...b].filter((v) => v !== null);
  const minV = Math.min(-1.5, ...(fin.length ? fin : [-1]));
  const maxV = Math.max(1.5, ...(fin.length ? fin : [1]));
  const toX = (i) => pad.l + (i / Math.max(1, years.length - 1)) * pw;
  const toY = (v) => pad.t + ((maxV - v) / (maxV - minV || 1)) * ph;

  ctx.strokeStyle = "#334155";
  ctx.beginPath(); ctx.moveTo(pad.l, toY(0)); ctx.lineTo(w - pad.r, toY(0)); ctx.stroke();

  const drawLine = (arr, col) => {
    ctx.strokeStyle = col;
    ctx.lineWidth = 1.8;
    ctx.beginPath();
    let st = false;
    arr.forEach((v, i) => {
      if (v === null) { st = false; return; }
      if (!st) { ctx.moveTo(toX(i), toY(v)); st = true; } else { ctx.lineTo(toX(i), toY(v)); }
    });
    ctx.stroke();
  };
  drawLine(a, "#38bdf8");
  drawLine(b, "#f97316");

  ctx.fillStyle = "#94a3b8";
  ctx.font = "11px sans-serif";
  ctx.fillText(`${comp.station_a.id} (blue) vs ${comp.station_b.id} (orange)`, pad.l + 6, pad.t + 12);
}

function drawHeatmap(data) {
  const canvas = document.getElementById("heatmapCanvas");
  const { ctx, w, h } = setupCanvas(canvas);
  ctx.clearRect(0, 0, w, h);

  const mode = document.getElementById("heatmapMode").value;
  const years = data.annual_years;
  const mat =
    mode === "anom" ? data.monthly_anom_matrix :
    mode === "spi" ? data.monthly_spi_matrix :
    mode === "spei" ? data.monthly_spei_matrix :
    data.monthly_completeness_matrix;

  if (!mat || !years.length) return;
  const pad = { l: 38, r: 10, t: 12, b: 22 };
  const pw = w - pad.l - pad.r;
  const ph = h - pad.t - pad.b;
  const cw = pw / years.length;
  const ch = ph / 12;

  for (let r = 0; r < years.length; r++) {
    for (let c = 0; c < 12; c++) {
      const v = mat[r][c];
      let col = "#0f172a";
      if (v !== null && v !== undefined) {
        if (mode === "anom") {
          const t = Math.max(-1, Math.min(1, v / 3.0));
          col = t >= 0
            ? `rgb(${Math.round(180 + 75 * t)}, ${Math.round(120 - 80 * t)}, 40)`
            : `rgb(40, ${Math.round(120 + 60 * (1 + t))}, ${Math.round(180 + 75 * (-t))})`;
        } else if (mode === "spi" || mode === "spei") {
          if (v <= -1.5) col = "#ef4444";
          else if (v <= -1.0) col = "#f97316";
          else if (v >= 1.0) col = "#10b981";
          else col = "#334155";
        } else {
          const t = Math.max(0, Math.min(1, v / 100));
          col = `rgb(${Math.round(239 * (1 - t) + 16 * t)}, ${Math.round(68 * (1 - t) + 185 * t)}, ${Math.round(68 * (1 - t) + 129 * t)})`;
        }
      }
      ctx.fillStyle = col;
      ctx.fillRect(pad.l + r * cw, pad.t + c * ch, Math.max(1, cw - 0.3), Math.max(1, ch - 0.5));
    }
  }

  ctx.fillStyle = "#94a3b8";
  ctx.font = "10px sans-serif";
  ["Jan", "Apr", "Jul", "Oct"].forEach((m, idx) => {
    ctx.fillText(m, 6, pad.t + (idx * 3 + 0.8) * ch);
  });
  ctx.fillText(String(years[0]), pad.l, h - 6);
  ctx.fillText(String(years[years.length - 1]), w - 40, h - 6);

  canvas._heatInfo = { years, mat, mode, pad, cw, ch, pw, ph };
}

function drawHeatwaveChart(data) {
  const canvas = document.getElementById("heatwaveChart");
  const { ctx, w, h } = setupCanvas(canvas);
  ctx.clearRect(0, 0, w, h);

  const years = data.annual_years;
  const days = data.annual_heatwave_days || [];
  if (!years.length) return;

  const pad = { l: 42, r: 16, t: 18, b: 28 };
  const pw = w - pad.l - pad.r;
  const ph = h - pad.t - pad.b;
  const maxD = Math.max(10, ...days);
  const bw = Math.max(2, pw / years.length - 1);

  days.forEach((d, i) => {
    const x = pad.l + (i / Math.max(1, years.length - 1)) * pw - bw / 2;
    const bh = (d / maxD) * ph;
    ctx.fillStyle = d > 15 ? "#ef4444" : "#f97316";
    ctx.fillRect(x, pad.t + ph - bh, bw, bh);
  });

  ctx.fillStyle = "#94a3b8";
  ctx.font = "11px sans-serif";
  ctx.fillText(`${maxD}d`, 6, pad.t + 10);
  ctx.fillText(String(years[0]), pad.l, h - 8);
  ctx.fillText(String(years[years.length - 1]), w - 40, h - 8);
}

function attachChartHover() {
  const anomCanvas = document.getElementById("anomChart");
  const anomTip = document.getElementById("anomTooltip");
  anomCanvas.addEventListener("mousemove", (e) => {
    const info = anomCanvas._hoverInfo;
    if (!info) return;
    const rect = anomCanvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const k = Math.max(0, Math.min(info.idxs.length - 1, Math.round(((mx - info.pad.l) / (info.w - info.pad.l - info.pad.r)) * (info.idxs.length - 1))));
    const idx = info.idxs[k];
    anomTip.classList.remove("hidden");
    anomTip.style.left = `${Math.min(rect.width - 170, mx + 10)}px`;
    anomTip.style.top = `12px`;
    anomTip.innerHTML = `<strong>${info.years[idx]}</strong><br>Anom: ${info.vals[idx] ?? "N/A"} °C<br>5-Yr Mean: ${info.roll[idx] ?? "N/A"} °C`;
  });
  anomCanvas.addEventListener("mouseleave", () => anomTip.classList.add("hidden"));

  const heatCanvas = document.getElementById("heatmapCanvas");
  const heatTip = document.getElementById("heatmapTooltip");
  heatCanvas.addEventListener("mousemove", (e) => {
    const info = heatCanvas._heatInfo;
    if (!info) return;
    const rect = heatCanvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;
    const r = Math.floor((mx - info.pad.l) / info.cw);
    const c = Math.floor((my - info.pad.t) / info.ch);
    if (r >= 0 && r < info.years.length && c >= 0 && c < 12) {
      const v = info.mat[r][c];
      heatTip.classList.remove("hidden");
      heatTip.style.left = `${Math.min(rect.width - 150, mx + 10)}px`;
      heatTip.style.top = `${Math.max(6, my - 10)}px`;
      heatTip.innerHTML = `<strong>${info.years[r]}-${String(c + 1).padStart(2, "0")}</strong>: ${v ?? "N/A"}`;
    } else {
      heatTip.classList.add("hidden");
    }
  });
  heatCanvas.addEventListener("mouseleave", () => heatTip.classList.add("hidden"));
}

function renderLeaderboard() {
  const tbody = document.querySelector("#leaderboardTable tbody");
  const activeId = document.getElementById("stationSelect").value;
  const sorted = [...state.stations].sort((a, b) => {
    const va = a[state.sortKey] ?? -9999;
    const vb = b[state.sortKey] ?? -9999;
    if (typeof va === "string") return state.sortAsc ? va.localeCompare(vb) : vb.localeCompare(va);
    return state.sortAsc ? va - vb : vb - va;
  });

  tbody.innerHTML = sorted
    .map(
      (s) => `<tr data-id="${s.id}" class="${s.id === activeId ? "active-row" : ""}">
        <td><strong>${s.name}</strong> (${s.id})</td>
        <td>${s.region}</td>
        <td>${s.slope_c_per_decade >= 0 ? "+" : ""}${s.slope_c_per_decade}</td>
        <td>${s.peak_drought_severity ?? "N/A"}</td>
        <td>${s.record_years}</td>
        <td>${s.missing_tmax_days}</td>
      </tr>`
    )
    .join("");

  tbody.querySelectorAll("tr").forEach((tr) => {
    tr.addEventListener("click", () => {
      document.getElementById("stationSelect").value = tr.dataset.id;
      loadStation();
    });
  });
}

function renderKpis(data) {
  const m = data.metadata;
  const t = data.trend;
  const qa = data.qa;
  document.getElementById("kpiRow").innerHTML = [
    ["Station", `${m.name} (${m.id})`],
    ["Record Span", `${m.start_date} → ${m.end_date}`],
    ["Warming Trend", `${t.slope_c_per_decade >= 0 ? "+" : ""}${t.slope_c_per_decade} °C/dec`],
    ["Mann-Kendall p", `${t.mk_p_value}`],
    ["Missing Tmax Days", `${qa.missing_tmax_days}`],
    ["QA Flagged Days", `${qa.impossible_tmin_gt_tmax + qa.impossible_prcp_lt_0}`],
  ]
    .map(([k, v]) => `<div class="kpi"><div class="label">${k}</div><div class="val">${v}</div></div>`)
    .join("");
}

function renderTables(data) {
  document.querySelector("#droughtTable tbody").innerHTML = data.droughts
    .slice(0, 10)
    .map((d) => `<tr><td>${d.start_date}</td><td>${d.end_date}</td><td>${d.duration_months}</td><td>${d.min_index}</td><td>${d.severity}</td></tr>`)
    .join("");
  document.querySelector("#heatwaveTable tbody").innerHTML = data.heatwaves
    .slice(0, 10)
    .map((h) => `<tr><td>${h.start_date}</td><td>${h.end_date}</td><td>${h.duration_days}</td><td>${h.peak_tmax_c}</td></tr>`)
    .join("");
}

async function loadStation() {
  const sid = document.getElementById("stationSelect").value;
  const scale = document.getElementById("scaleSelect").value;
  const pet = document.getElementById("petSelect").value;
  const baseline = document.getElementById("baselineSelect").value;
  const cmpId = document.getElementById("compareSelect").value;

  document.getElementById("exportCsvBtn").href = `/api/export/${encodeURIComponent(sid)}.csv`;

  const res = await fetch(`/api/station/${encodeURIComponent(sid)}?scale=${scale}&pet=${pet}&baseline=${baseline}`);
  const data = await res.json();
  state.currentStation = data;

  const minY = data.annual_years[0];
  const maxY = data.annual_years[data.annual_years.length - 1];
  const zs = document.getElementById("zoomStart");
  const ze = document.getElementById("zoomEnd");
  zs.min = minY; zs.max = maxY;
  ze.min = minY; ze.max = maxY;
  if (state.zoomStart === null || state.zoomStart < minY) state.zoomStart = minY;
  if (state.zoomEnd === null || state.zoomEnd > maxY) state.zoomEnd = maxY;
  zs.value = state.zoomStart;
  ze.value = state.zoomEnd;
  document.getElementById("zoomRangeLabel").textContent = `${state.zoomStart} – ${state.zoomEnd}`;

  renderKpis(data);
  drawAnomChart(data);
  drawDroughtChart(data);
  drawHeatmap(data);
  drawHeatwaveChart(data);
  renderTables(data);
  renderLeaderboard();
  drawWorldMap();

  if (cmpId && cmpId !== sid) {
    const cres = await fetch(`/api/compare?a=${encodeURIComponent(sid)}&b=${encodeURIComponent(cmpId)}&scale=${scale}&pet=${pet}`);
    state.compareData = await cres.json();
    drawCompareChart(state.compareData);
  } else {
    state.compareData = null;
    drawCompareChart(null);
  }
}

async function init() {
  const [stRes, mapRes] = await Promise.all([
    fetch("/api/stations"),
    fetch("/api/world_map"),
  ]);
  const stJson = await stRes.json();
  state.stations = stJson.stations;
  state.coastlines = await mapRes.json();

  const sel = document.getElementById("stationSelect");
  const cmpSel = document.getElementById("compareSelect");
  sel.innerHTML = state.stations
    .map((s) => `<option value="${s.id}">${s.name} (${s.region})</option>`)
    .join("");
  cmpSel.innerHTML = `<option value="">None (Single Station)</option>` + sel.innerHTML;

  ["stationSelect", "compareSelect", "scaleSelect", "petSelect", "baselineSelect"].forEach((id) => {
    document.getElementById(id).addEventListener("change", () => {
      if (id === "stationSelect") { state.zoomStart = null; state.zoomEnd = null; }
      loadStation();
    });
  });

  document.getElementById("mapColorBy").addEventListener("change", drawWorldMap);
  ["toggleHeatmap", "toggleBorders", "toggleLabels"].forEach((id) => {
    document.getElementById(id).addEventListener("change", drawWorldMap);
  });
  document.getElementById("resetMapBtn").addEventListener("click", () => {
    state.mapView.zoom = 1;
    state.mapView.panX = 0;
    state.mapView.panY = 0;
    drawWorldMap();
  });
  document.getElementById("heatmapMode").addEventListener("change", () => {
    if (state.currentStation) drawHeatmap(state.currentStation);
  });

  const updateZoom = () => {
    let a = parseInt(document.getElementById("zoomStart").value, 10);
    let b = parseInt(document.getElementById("zoomEnd").value, 10);
    if (a > b) [a, b] = [b, a];
    state.zoomStart = a;
    state.zoomEnd = b;
    document.getElementById("zoomRangeLabel").textContent = `${a} – ${b}`;
    if (state.currentStation) {
      drawAnomChart(state.currentStation);
      drawDroughtChart(state.currentStation);
    }
  };
  document.getElementById("zoomStart").addEventListener("input", updateZoom);
  document.getElementById("zoomEnd").addEventListener("input", updateZoom);
  document.getElementById("zoomResetBtn").addEventListener("click", () => {
    if (!state.currentStation) return;
    state.zoomStart = state.currentStation.annual_years[0];
    state.zoomEnd = state.currentStation.annual_years[state.currentStation.annual_years.length - 1];
    document.getElementById("zoomStart").value = state.zoomStart;
    document.getElementById("zoomEnd").value = state.zoomEnd;
    updateZoom();
  });

  document.querySelectorAll("#leaderboardTable th[data-sort]").forEach((th) => {
    th.addEventListener("click", () => {
      const k = th.dataset.sort;
      if (state.sortKey === k) state.sortAsc = !state.sortAsc;
      else { state.sortKey = k; state.sortAsc = false; }
      renderLeaderboard();
    });
  });

  document.getElementById("benchBtn").addEventListener("click", async () => {
    const btn = document.getElementById("benchBtn");
    btn.textContent = "Running...";
    const r = await fetch("/api/benchmark");
    const b = await r.json();
    btn.textContent = `${b.daily_rows.toLocaleString()} rows in ${b.elapsed_sec}s (${b.rows_per_sec.toLocaleString()}/s)`;
  });

  attachMapEvents();
  attachChartHover();
  await loadStation();
  setInterval(() => {
    state.pulsePhase += 0.25;
    drawWorldMap();
  }, 120);
}

init();
