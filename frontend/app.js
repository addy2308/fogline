// FogLine frontend: overview, rider app, station dashboard. No build step.
import { estimate as estimateOnDevice, toPixels } from "./estimator.js";

const CFG = Object.assign({ apiBase: "/api" }, window.FOGLINE_CONFIG || {});
const $ = (id) => document.getElementById(id);
const TOWN = { lat: 28.4744, lon: 77.504 };
const BAND_LABEL = { very_dense: "Very dense fog", dense: "Dense fog", moderate: "Moderate fog", shallow: "Light fog", clear: "Clear", unknown: "Unknown" };
const BAND_COLOR = {};
const readBandColors = () => {
  const cs = getComputedStyle(document.documentElement);
  for (const b of ["very_dense", "dense", "moderate", "shallow", "clear"]) BAND_COLOR[b] = cs.getPropertyValue("--" + b).trim();
};
readBandColors();
const isLight = () => document.documentElement.dataset.theme === "light";
const DENSE = new Set(["dense", "very_dense"]);
const IST_MS = 5.5 * 3600e3;
const hhmm = (ms) => new Date(ms + IST_MS).toISOString().slice(11, 16);
const tomorrowIST = () => { const d = new Date(Date.now() + IST_MS); d.setUTCDate(d.getUTCDate() + 1); return d.toISOString().slice(0, 10); };
const demoMorningIso = (t = "07:45") => `${tomorrowIST()}T${t}:00+05:30`;

const store = {
  get(k, d) { try { const v = localStorage.getItem("fogline:" + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem("fogline:" + k, JSON.stringify(v)); } catch { /* storage unavailable */ } },
};

// ------------------------------------------------------------------ API
// Static demo mode: responses were recorded from the real backend (scripts/export_static_demo.py).
const recorded = { frames: null };
async function recordedApi(path, { query, body } = {}) {
  const get = async (f) => (await fetch(CFG.apiBase + "/" + f)).json();
  if (path === "/demo/frame") {
    recorded.frames ??= await get("frames/index.json");
    const vis = +query.vis || 80;
    const levels = [...new Set(recorded.frames.map((f) => f.vis))];
    const near = levels.reduce((a, b) => (Math.abs(b - vis) < Math.abs(a - vis) ? b : a));
    const pick = recorded.frames.filter((f) => f.vis === near)[(+query.seed || 0) % 3];
    return get("frames/" + pick.file);
  }
  if (path === "/fogmap") return get(`fogmap-${query.hourIndex || 0}.json`);
  if (path === "/plan/departures") return get("departures.json");
  if (path === "/plan") return get(body?.startAt ? `plan-${body.startAt.slice(11, 16).replace(":", "")}.json` : "plan.json");
  if (path === "/briefing") return get("briefing.json");
  if (path === "/speech") return { fallback: "browser-tts" };
  if (path === "/demo/seed") return {};
  throw Object.assign(new Error("offline"), { offline: true });
}

async function api(path, { method = "GET", body, query } = {}) {
  if (CFG.recorded) return recordedApi(path, { method, body, query });
  const url = new URL(CFG.apiBase.replace(/\/$/, "") + path, location.href);
  if (query) Object.entries(query).forEach(([k, v]) => v != null && url.searchParams.set(k, v));
  let res;
  try {
    res = await fetch(url, { method, headers: body ? { "content-type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined });
  } catch {
    throw Object.assign(new Error("offline"), { offline: true });
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data.error || res.statusText), { status: res.status });
  return data;
}

// ------------------------------------------------------------------ views
const VIEWS = ["overview", "rider", "station", "customer", "field"];
function show(view) {
  if (!VIEWS.includes(view)) view = "overview";
  document.querySelectorAll(".tab").forEach((t) => t.setAttribute("aria-selected", String(t.dataset.view === view)));
  document.querySelectorAll(".view").forEach((v) => (v.dataset.active = String(v.id === "view-" + view)));
  if (view === "station") station.show();
  if (view === "customer") customer.show();
  if (view === "field") field.show();
  if (location.hash !== "#" + view) history.replaceState(null, "", "#" + view);
  window.scrollTo(0, 0);
}
document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => show(t.dataset.view)));
document.querySelectorAll("[data-go]").forEach((b) => b.addEventListener("click", () => {
  show(b.dataset.go);
  if (b.dataset.go === "station") station.autoplay = true;
  if (b.dataset.go === "rider" && !rider.source) rider.loadDemoFrame();
}));
addEventListener("hashchange", () => show(location.hash.slice(1)));

// ------------------------------------------------------------------ theme
const theme = {
  init() {
    this.sync();
    $("themeBtn").onclick = () => this.set(isLight() ? "dark" : "light");
    // the host page may also set data-theme; follow it
    new MutationObserver(() => this.sync()).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  },
  set(t) { document.documentElement.dataset.theme = t; store.set("theme", t); },
  sync() {
    const light = isLight();
    if (this.last === light) return;
    this.last = light;
    $("themeBtn").textContent = light ? "☾" : "☀";
    $("themeBtn").setAttribute("aria-label", light ? "Switch to dark theme" : "Switch to light theme");
    readBandColors();
    station.applyTheme();
    customer.applyTheme?.();
  },
};

// =====================================================================
// RIDER
// =====================================================================
const rider = {
  stream: null, source: null, timer: null, lastBand: null, readings: 0, pending: null,
  pos: null, sensorPitch: null, pitchOffset: store.get("pitchOffset", 0), calibrated: store.get("calibrated", false),

  init() {
    for (const [id, d] of [["camHeight", 1.4], ["camFov", 65], ["camPitch", 5]]) {
      $(id).value = store.get(id, d);
      $(id).addEventListener("change", () => store.set(id, +$(id).value));
    }
    $("voiceLang").value = store.get("voiceLang", "hi-IN");
    $("voiceLang").addEventListener("change", () => store.set("voiceLang", $("voiceLang").value));
    $("btnCamera").onclick = () => this.startCamera();
    $("btnDemoFrame").onclick = $("btnDemoFrame2").onclick = () => this.loadDemoFrame();
    document.querySelectorAll("[data-demo-vis]").forEach((b) => (b.onclick = () => { $("demoVis").value = b.dataset.demoVis; this.loadDemoFrame(); }));
    $("upload").onchange = $("upload2").onchange = (e) => e.target.files[0] && this.loadUpload(e.target.files[0]);
    $("btnCapture").onclick = () => this.capture();
    $("autoMode").onchange = (e) => this.setAuto(e.target.checked);
    $("btnCalibrate").onclick = () => this.toggleCalibration();
    $("demoVis").addEventListener("change", () => this.source === "demo" && this.loadDemoFrame());
    this.updateCalibState();
    this.updateQueue();
    addEventListener("online", () => this.flushQueue());
    if (CFG.recorded) $("btnCamera").hidden = true;
    if ("geolocation" in navigator && !CFG.recorded) {
      navigator.geolocation.watchPosition((p) => (this.pos = { lat: p.coords.latitude, lon: p.coords.longitude }), () => {}, { enableHighAccuracy: true, maximumAge: 10000 });
    }
  },

  setFrame(src, badge, note) {
    $("frame").src = src; $("frame").hidden = false; $("cam").hidden = true; $("vfEmpty").hidden = true;
    $("vfBadge").textContent = badge; $("vfBadge").hidden = !badge;
    $("frameNote").textContent = note || "";
    $("btnCapture").disabled = false;
  },

  async startCamera() {
    try {
      if (typeof DeviceOrientationEvent !== "undefined" && DeviceOrientationEvent.requestPermission) {
        await DeviceOrientationEvent.requestPermission().catch(() => {});
      }
      addEventListener("deviceorientation", (e) => {
        if (e.beta == null) return;
        this.sensorPitch = 90 - e.beta; // portrait mount: upright phone = 0° pitch
        if (this.source === "camera") $("camPitch").value = (this.sensorPitch + this.pitchOffset).toFixed(1);
      });
      this.stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 } }, audio: false });
      $("cam").srcObject = this.stream; $("cam").hidden = false; $("frame").hidden = true; $("vfEmpty").hidden = true;
      $("vfBadge").textContent = "LIVE"; $("vfBadge").hidden = false;
      this.source = "camera"; $("btnCapture").disabled = false;
    } catch (err) {
      $("alertText").textContent = `Camera unavailable (${err.name}). Try a demo fog frame or upload a photo.`;
    }
  },

  async loadDemoFrame() {
    const vis = +$("demoVis").value || 80;
    const r = await api("/demo/frame", { query: { vis, seed: 1 + Math.floor(Math.random() * 50) } });
    $("camHeight").value = r.camera.heightM; $("camFov").value = r.camera.hfovDeg; $("camPitch").value = r.camera.pitchDeg;
    this.source = "demo";
    this.pending = r.reading || null; // recorded server answer for this exact frame
    this.setFrame(r.image, `Rendered fog · true ${r.trueVisibilityM} m`, "Rendered with physically correct fog at a known visibility, so you can check the answer.");
  },

  loadUpload(file) {
    const url = URL.createObjectURL(file);
    this.source = "upload"; this.pending = null;
    this.setFrame(url, "Your photo", "Works best with the camera level, about 1.4 m up, looking down the road. Set height and pitch in Camera setup.");
  },

  grabFrame() {
    const c = $("grab"), ctx = c.getContext("2d");
    const el = this.source === "camera" ? $("cam") : $("frame");
    const sw = el.videoWidth || el.naturalWidth, sh = el.videoHeight || el.naturalHeight;
    const target = 4 / 3; let cw = sw, ch = sh;
    if (sw / sh > target) cw = sh * target; else ch = sw / target;
    ctx.drawImage(el, (sw - cw) / 2, (sh - ch) / 2, cw, ch, 0, 0, c.width, c.height);
    return c;
  },

  camera() { return { heightM: +$("camHeight").value, hfovDeg: +$("camFov").value, pitchDeg: +$("camPitch").value }; },

  async capture() {
    if (!this.source) return;
    $("btnCapture").disabled = true; $("vf").dataset.busy = "true";
    const t0 = performance.now();
    try {
      const canvas = this.grabFrame();
      let r, engine;
      if (this.pending) { r = this.pending; engine = "AWS Lambda (recorded)"; }
      else if (CFG.recorded) { r = estimateOnDevice(toPixels(canvas), this.camera()); engine = "on this device"; }
      else {
        const p = this.pos || { lat: 28.456, lon: 77.526 };
        const body = { image: canvas.toDataURL("image/jpeg", 0.8), lat: p.lat, lon: p.lon, camera: this.camera() };
        if (this.source === "demo") body.at = demoMorningIso(); // demo frames are "a fog morning" whatever the clock says
        try { r = await api("/readings", { method: "POST", body }); engine = "AWS Lambda"; }
        catch (err) {
          if (!err.offline) throw err;
          r = estimateOnDevice(toPixels(canvas), this.camera()); engine = "on this device (offline)";
          this.enqueue(body);
        }
      }
      await new Promise((ok) => setTimeout(ok, Math.max(0, 450 - (performance.now() - t0)))); // let the scan read
      this.render(r, engine);
      field.log({ source: this.source === "camera" ? "camera" : this.source === "demo" ? "demo frame" : "photo", vis: r.visibilityM,
        truth: this.source === "demo" ? +$("demoVis").value : null, refSrc: this.source === "demo" ? "rendered ground truth" : "" });
    } catch (err) {
      $("alertText").textContent = err.message;
    } finally { $("btnCapture").disabled = false; $("vf").dataset.busy = "false"; }
  },

  render(r, engine) {
    this.readings++;
    const v = r.visibilityM, band = v == null ? "unknown" : r.band;
    $("readout").dataset.band = band;
    $("visValue").textContent = v == null ? "—" : v >= 1000 ? "1000+" : Math.round(v);
    $("visBand").dataset.band = band; $("visBand").textContent = BAND_LABEL[band];
    $("speedBadge").dataset.band = band; $("speedValue").textContent = r.pullOver ? "STOP" : r.advisorySpeedKmh ?? "—";
    $("speedBadge").dataset.stop = String(!!r.pullOver);
    $("pullover").hidden = !r.pullOver;
    if (r.pullOver) {
      $("pulloverText").textContent = "Visibility is too low to ride safely. Stop somewhere safe, hazard lights on.";
      $("pulloverLift").hidden = !r.liftAt; $("pulloverLiftT").textContent = r.liftAt || "";
    }
    const pct = v == null ? 0 : Math.min(1, Math.max(0, (Math.log(v) - Math.log(25)) / (Math.log(1000) - Math.log(25))));
    $("meterDot").style.left = (pct * 100).toFixed(1) + "%";
    const d = r.diagnostics || {};
    $("engine").textContent = engine;
    $("confV").textContent = Math.round((r.confidence || 0) * 100) + "%";
    $("r2V").textContent = d.r2 != null ? (+d.r2).toFixed(3) : "—";
    $("rowsV").textContent = d.rows_used ?? d.rowsUsed ?? "—";
    const lang = $("voiceLang").value;
    const text = r.alert ? (lang === "hi-IN" ? r.alert.hi : r.alert.en) : (d.notes || []).join(" ") || "Could not read the road. Check the camera angle.";
    $("alertText").textContent = text;
    const speak = r.alert && $("voiceOn").checked && (band !== this.lastBand || (DENSE.has(band) && this.readings % 4 === 0));
    if (speak) this.speak(text, lang);
    this.lastBand = band;
  },

  async speak(text, lang) {
    try {
      const r = await api("/speech", { method: "POST", body: { text, lang } });
      if (r.audioBase64) { await new Audio(`data:${r.contentType};base64,${r.audioBase64}`).play(); return; }
    } catch { /* fall back to the browser voice */ }
    try {
      if ("speechSynthesis" in window) { const u = new SpeechSynthesisUtterance(text); u.lang = lang; speechSynthesis.cancel(); speechSynthesis.speak(u); }
    } catch { /* no voice available */ }
  },

  setAuto(on) { clearInterval(this.timer); if (on) { this.capture(); this.timer = setInterval(() => this.capture(), 15000); } },

  toggleCalibration() {
    const line = $("horizon"), vf = $("vf");
    if (!line.hidden) { line.hidden = true; $("btnCalibrate").textContent = "Calibrate horizon"; return; }
    const H = vf.clientHeight, W = vf.clientWidth;
    const f = W / 2 / Math.tan((+$("camFov").value * Math.PI) / 360);
    line.style.top = Math.max(8, Math.min(H - 8, H / 2 - f * Math.tan((+$("camPitch").value * Math.PI) / 180))) + "px";
    line.hidden = false; $("btnCalibrate").textContent = "Save calibration";
    const move = (ev) => {
      const rect = vf.getBoundingClientRect();
      const yy = Math.max(4, Math.min(rect.height - 4, ev.clientY - rect.top));
      line.style.top = yy + "px";
      $("camPitch").value = ((Math.atan((rect.height / 2 - yy) / f) * 180) / Math.PI).toFixed(1);
    };
    const stop = () => {
      removeEventListener("pointermove", move);
      store.set("camPitch", +$("camPitch").value);
      if (this.sensorPitch != null) { this.pitchOffset = +$("camPitch").value - this.sensorPitch; store.set("pitchOffset", this.pitchOffset); }
      this.calibrated = true; store.set("calibrated", true); this.updateCalibState();
    };
    line.onpointerdown = (e) => { e.preventDefault(); addEventListener("pointermove", move); addEventListener("pointerup", stop, { once: true }); };
  },
  updateCalibState() { $("calibState").textContent = this.calibrated ? "· calibrated" : "· not calibrated yet"; },

  enqueue(body) { const q = store.get("queue", []); q.push(body); store.set("queue", q.slice(-10)); this.updateQueue(); },
  async flushQueue() {
    const left = [];
    for (const b of store.get("queue", [])) { try { await api("/readings", { method: "POST", body: b }); } catch { left.push(b); } }
    store.set("queue", left); this.updateQueue();
  },
  updateQueue() { const n = store.get("queue", []).length; $("queueState").textContent = n ? `${n} reading(s) waiting to upload.` : ""; },
};

// =====================================================================
// STATION
// =====================================================================
const station = {
  map: null, loaded: false, data: {}, plan: null, markers: [], vehicles: {}, fogCache: {}, lastHourIdx: -1,
  t0: 0, t1: 0, now: 0, playing: false, raf: 0, autoplay: false,
  bbox: { south: 28.33, west: 77.4, north: 28.58, east: 77.68 },

  show() {
    if (this.map) { this.map.resize(); if (this.autoplay && this.plan) this.play(); return; }
    $("btnPlan").onclick = () => this.loadPlan();
    $("btnSeed").onclick = () => this.seed();
    $("btnBrief").onclick = () => this.briefing(true);
    $("btnPlay").onclick = () => (this.playing ? this.pause() : this.play());
    $("scrub").oninput = (e) => { this.pause(); this.setTime(this.t0 + (e.target.value / 1000) * (this.t1 - this.t0)); };
    if (CFG.recorded) $("btnSeed").hidden = true;
    this.initMap();
  },

  style() {
    const light = isLight();
    this.styleLight = light;
    const bg = light ? "#e9edf2" : "#0b111b";
    if (CFG.recorded) return { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": bg } }] };
    if (CFG.locationApiKey && CFG.region) {
      return `https://maps.geo.${CFG.region}.amazonaws.com/v2/styles/Monochrome/descriptor?key=${CFG.locationApiKey}&color-scheme=${light ? "Light" : "Dark"}`;
    }
    return {
      version: 8,
      sources: { osm: { type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], tileSize: 256, attribution: "© OpenStreetMap contributors" } },
      layers: [{ id: "bg", type: "background", paint: { "background-color": bg } },
        { id: "osm", type: "raster", source: "osm", paint: light
          ? { "raster-saturation": -0.7, "raster-opacity": 0.85 }
          : { "raster-saturation": -1, "raster-brightness-max": 0.34, "raster-contrast": 0.15 } }],
    };
  },

  // switch the base map and re-add our layers (setStyle drops them), keeping their data
  applyTheme() {
    if (!this.map || !this.loaded) return;
    this.loaded = false;
    this.map.setStyle(this.style(), { diff: false });
    this.map.once("style.load", () => { this.addLayers(); this.loaded = true; });
  },

  setData(id, data) {
    this.data[id] = data;
    if (this.loaded || this.adding) this.map.getSource(id)?.setData(data);
  },

  initMap() {
    if (!window.maplibregl) { $("map").textContent = "Map library failed to load."; return; }
    this.map = new maplibregl.Map({ container: "map", style: this.style(), center: [77.545, 28.44], zoom: 11.4, attributionControl: { compact: true } });
    this.map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    new ResizeObserver(() => this.map.resize()).observe($("map"));
    this.map.on("load", async () => {
      this.addLayers();
      this.loaded = true;
      if (this.styleLight !== isLight()) this.applyTheme(); // theme changed while the map was loading
      this.drawContext();
      await Promise.all([this.loadFog(0), this.briefing(false), this.loadPlan(), this.loadDepartures()]);
      if (this.autoplay) this.play();
    });
  },

  addLayers() {
    this.adding = true;
    const empty = { type: "FeatureCollection", features: [] };
    const colour = ["match", ["get", "band"], "very_dense", BAND_COLOR.very_dense, "dense", BAND_COLOR.dense, "moderate", BAND_COLOR.moderate, "shallow", BAND_COLOR.shallow, BAND_COLOR.clear];
    const light = isLight();
    for (const id of ["context", "forecast", "live", "routeBase", "routeFog"]) this.map.addSource(id, { type: "geojson", data: this.data[id] || empty });
    this.map.addLayer({ id: "context", type: "line", source: "context", paint: { "line-color": light ? "#8a97aa" : "#5d6b80", "line-width": 1.2, "line-dasharray": [3, 3] } });
    this.map.addLayer({ id: "forecast", type: "fill", source: "forecast", paint: { "fill-color": colour, "fill-opacity": light ? 0.18 : 0.15 } });
    this.map.addLayer({ id: "forecast-edge", type: "line", source: "forecast", paint: { "line-color": colour, "line-opacity": 0.25, "line-width": 0.6 } });
    this.map.addLayer({ id: "live", type: "fill", source: "live", paint: { "fill-color": colour, "fill-opacity": light ? 0.5 : 0.6 } });
    this.map.addLayer({ id: "routeBase", type: "line", source: "routeBase", paint: { "line-color": light ? "#5a6b80" : "#8a97aa", "line-width": 2.2, "line-dasharray": [2, 2], "line-opacity": 0.85 } });
    this.map.addLayer({ id: "routeFog-glow", type: "line", source: "routeFog", paint: { "line-color": "#ff9900", "line-width": 12, "line-opacity": light ? 0.25 : 0.18, "line-blur": 6 } });
    this.map.addLayer({ id: "routeFog", type: "line", source: "routeFog", paint: { "line-color": light ? "#ff9900" : "#ffad33", "line-width": 3.5 }, layout: { "line-cap": "round", "line-join": "round" } });
    if (!this.popupBound) {
      this.popupBound = true;
      const pop = new maplibregl.Popup({ closeButton: false, closeOnClick: false });
      this.map.on("mousemove", "live", (e) => {
        const p = e.features[0].properties;
        pop.setLngLat(e.lngLat).setText(`${p.visibilityM} m · ${BAND_LABEL[p.band]} · ${p.readings} rider readings`).addTo(this.map);
      });
      this.map.on("mouseleave", "live", () => pop.remove());
    }
    this.adding = false;
  },

  drawContext() {
    // the town core (where fog is thinner) as a dashed ring, with place labels as HTML markers (no font downloads needed)
    const ring = [];
    for (let i = 0; i <= 64; i++) {
      const a = (i / 64) * 2 * Math.PI;
      ring.push([TOWN.lon + (3 / (111.32 * Math.cos((TOWN.lat * Math.PI) / 180))) * Math.cos(a), TOWN.lat + (3 / 110.574) * Math.sin(a)]);
    }
    this.setData("context", { type: "Feature", geometry: { type: "LineString", coordinates: ring }, properties: {} });
    const label = (text, lngLat) => { const el = document.createElement("div"); el.className = "place"; el.textContent = text; new maplibregl.Marker({ element: el }).setLngLat(lngLat).addTo(this.map); };
    label("Town core · thinner fog", [TOWN.lon, TOWN.lat + 0.032]);
    label("Highway villages · fog lingers →", [77.575, 28.395]);
  },

  cellsToGeo(cells) {
    return { type: "FeatureCollection", features: cells.map((c) => {
      const [s, w, n, e] = c.bounds;
      return { type: "Feature", properties: c, geometry: { type: "Polygon", coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] } };
    }) };
  },

  // hourIndex 0 = now (live riders + forecast), 1..6 = tomorrow 07:00..12:00
  async loadFog(hourIndex) {
    if (!this.loaded) return;
    if (!this.fogCache[hourIndex]) {
      let at = null;
      if (hourIndex) {
        const d = new Date(Date.now() + IST_MS); d.setUTCDate(d.getUTCDate() + 1);
        at = `${d.toISOString().slice(0, 10)}T${String(6 + hourIndex).padStart(2, "0")}:00:00+05:30`;
      }
      this.fogCache[hourIndex] = api("/fogmap", { query: { ...this.bbox, at, hourIndex } }).catch(() => ({ liveCells: [], forecastCells: [] }));
    }
    const fm = await this.fogCache[hourIndex];
    this.setData("forecast", this.cellsToGeo(fm.forecastCells));
    this.setData("live", this.cellsToGeo(hourIndex ? [] : fm.liveCells));
  },

  line(depot, stops) {
    return { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: [[depot.lon, depot.lat], ...stops.map((s) => [s.lon, s.lat]), [depot.lon, depot.lat]] } };
  },

  async loadDepartures() {
    try {
      const d = await api("/plan/departures", { method: "POST", body: { demo: true, from: "07:30", to: "10:00", stepMin: 15 } });
      this.deps = d;
      const max = Math.max(1, ...d.options.map((o) => o.denseFogKm));
      const box = $("deps"); box.replaceChildren();
      for (const o of d.options) {
        const t = o.startAt.slice(11, 16);
        const b = document.createElement("button"); b.className = "dep" + (o.startAt === d.recommended ? " rec" : ""); b.type = "button";
        b.dataset.start = o.startAt; b.setAttribute("aria-pressed", String(t === this.startHHMM));
        b.title = `Leave ${t}: ${o.denseFogKm} km in dense fog, back ${o.finishAt.slice(11, 16)}`;
        const tt = document.createElement("span"); tt.className = "t"; tt.textContent = t;
        const bar = document.createElement("span"); bar.className = "b"; const fill = document.createElement("i"); fill.style.width = (100 * o.denseFogKm) / max + "%"; bar.append(fill);
        const v = document.createElement("span"); v.className = "v"; v.textContent = `${o.denseFogKm} km`;
        b.append(tt, bar, v);
        b.onclick = () => { this.pause(); this.loadPlan(o.startAt); };
        box.append(b);
      }
      const rec = d.options.find((o) => o.startAt === d.recommended), at8 = d.options.find((o) => o.startAt.slice(11, 16) === "08:00") || d.options[0];
      const later = Math.round((rec.startMs + rec.totalMin * 60000 - at8.startMs - at8.totalMin * 60000) / 60000);
      $("depHint").textContent = rec === at8 ? "08:00 is already the best start." :
        `★ Leaving at ${rec.startAt.slice(11, 16)} instead of 08:00 cuts dense-fog driving from ${at8.denseFogKm} to ${rec.denseFogKm} km; the route finishes ${later} min later. Bars = km in dense fog.`;
    } catch (err) { $("depHint").textContent = "Could not compare start times: " + err.message; }
  },

  async loadPlan(startAt) {
    $("btnPlan").disabled = true;
    try {
      const r = await api("/plan", { method: "POST", body: startAt ? { demo: true, startAt } : { demo: true } });
      this.plan = r;
      this.startHHMM = r.startAt.slice(11, 16);
      $("departsAt").textContent = this.startHHMM;
      document.querySelectorAll(".dep").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.start?.slice(11, 16) === this.startHHMM)));
      const c = r.comparison;
      $("kpiFogKm").textContent = c.denseFogKmSaved.toFixed(1);
      $("kpiExtra").textContent = `${c.extraMinutes > 0 ? "+" : ""}${c.extraMinutes.toFixed(0)} min`;
      const later = r.customerUpdates.filter((u) => u.deltaMin > 0);
      $("kpiNotify").textContent = later.length;
      const max = Math.max(r.baseline.denseFogKm, r.fogAware.denseFogKm, 1);
      $("barBase").style.width = (100 * r.baseline.denseFogKm) / max + "%"; $("barBaseV").textContent = r.baseline.denseFogKm.toFixed(1) + " km";
      $("barFog").style.width = (100 * r.fogAware.denseFogKm) / max + "%"; $("barFogV").textContent = r.fogAware.denseFogKm.toFixed(1) + " km";
      $("finishAt").textContent = `back at station ${r.fogAware.finishAt.slice(11, 16)}`;
      if (this.loaded) {
        this.setData("routeBase", this.line(r.depot, r.baseline.stops));
        this.setData("routeFog", this.line(r.depot, r.fogAware.stops));
        this.markers.forEach((m) => m.remove());
        this.markers = [this.marker(r.depot, "DS", "depot"), ...r.fogAware.stops.map((s, i) => this.marker(s, i + 1))];
        if (!this.fitted) {
          this.fitted = true;
          const bb = new maplibregl.LngLatBounds([r.depot.lon, r.depot.lat], [r.depot.lon, r.depot.lat]);
          r.fogAware.stops.forEach((s) => bb.extend([s.lon, s.lat]));
          const wide = $("map").clientWidth > 700;
          this.map.fitBounds(bb, { padding: wide ? { top: 110, bottom: 60, left: 230, right: 60 } : 30, duration: 0 });
        }
        for (const k of ["base", "fog"]) {
          this.vehicles[k]?.remove();
          const el = document.createElement("div"); el.className = "vehicle " + k;
          this.vehicles[k] = new maplibregl.Marker({ element: el }).setLngLat([r.depot.lon, r.depot.lat]).addTo(this.map);
        }
      }
      this.renderStops(r);
      this.renderMessages(later);
      this.t0 = Math.min(r.fogAware.stops[0].departMs, r.baseline.stops[0].departMs);
      const end = (p) => (p.returnLeg ? p.returnLeg.arriveMs : p.stops.at(-1).etaMs);
      this.t1 = Math.max(end(r.fogAware), end(r.baseline));
      this.setTime(this.t0);
      customer.onPlan();
    } catch (err) {
      $("stops").textContent = "Planning failed: " + err.message;
    } finally { $("btnPlan").disabled = false; }
  },

  renderStops(r) {
    const ol = $("stops"); ol.replaceChildren();
    r.fogAware.stops.forEach((s, i) => {
      const li = document.createElement("li"); li.id = "stop-" + i;
      const mid = document.createElement("div");
      const name = document.createElement("div"); name.textContent = s.label || s.id;
      const leg = document.createElement("div"); leg.className = "leg"; leg.textContent = `${s.legKm} km at ≤${s.legSpeedKmh} km/h`;
      const chip = document.createElement("span"); chip.className = "chip"; chip.style.setProperty("--c", BAND_COLOR[s.legBand] || "#93a1b5"); chip.textContent = `${s.legVisibilityM} m`;
      leg.append(chip); mid.append(name, leg);
      const eta = document.createElement("div"); eta.className = "eta"; eta.textContent = s.eta.slice(11, 16);
      li.append(mid, eta); ol.append(li);
    });
  },

  renderMessages(later) {
    const ul = $("msgs"); ul.replaceChildren();
    if (!later.length) { const li = document.createElement("li"); li.textContent = "No customer needs a later-ETA message."; ul.append(li); return; }
    for (const u of later.slice(0, 6)) {
      const li = document.createElement("li");
      const who = document.createElement("div"); who.className = "who";
      const nm = document.createElement("div"); nm.textContent = u.label;
      const dl = document.createElement("span"); dl.textContent = `+${u.deltaMin} min`;
      who.append(nm, dl);
      const en = document.createElement("div"); en.textContent = u.message.en;
      const hi = document.createElement("div"); hi.className = "hi"; hi.textContent = u.message.hi;
      li.append(who, en, hi); ul.append(li);
    }
  },

  marker(p, label, cls = "") {
    const el = document.createElement("div"); el.className = "marker " + cls; el.textContent = label;
    return new maplibregl.Marker({ element: el }).setLngLat([p.lon, p.lat]).addTo(this.map);
  },

  // ---- the morning, replayed: where each rider is and how much dense fog they've driven through
  stateAt(route, depot, t) {
    let prev = depot, km = 0, pos = [depot.lon, depot.lat], current = -1;
    const legs = route.stops.map((s, i) => ({ from: i ? route.stops[i - 1] : depot, to: s, dep: s.departMs, arr: s.etaMs, km: s.legKm, band: s.legBand, i }));
    if (route.returnLeg) legs.push({ from: route.stops.at(-1), to: depot, dep: route.returnLeg.departMs, arr: route.returnLeg.arriveMs, km: route.returnLeg.km, band: route.returnLeg.band, i: route.stops.length });
    for (const L of legs) {
      if (t < L.dep) { pos = [prev.lon, prev.lat]; break; }
      const f = Math.min(1, (t - L.dep) / Math.max(1, L.arr - L.dep));
      pos = [L.from.lon + (L.to.lon - L.from.lon) * f, L.from.lat + (L.to.lat - L.from.lat) * f];
      if (DENSE.has(L.band)) km += L.km * f;
      current = f < 1 ? L.i : L.i + 1;
      prev = L.to;
      if (f < 1) break;
    }
    return { pos, km, current };
  },

  setTime(t) {
    if (!this.plan) return;
    this.now = Math.min(this.t1, Math.max(this.t0, t));
    const r = this.plan;
    const f = this.stateAt(r.fogAware, r.depot, this.now), b = this.stateAt(r.baseline, r.depot, this.now);
    this.vehicles.fog?.setLngLat(f.pos); this.vehicles.base?.setLngLat(b.pos);
    $("fogKmLive").textContent = f.km.toFixed(1); $("baseKmLive").textContent = b.km.toFixed(1);
    $("clock").textContent = hhmm(this.now);
    $("scrub").value = Math.round((1000 * (this.now - this.t0)) / Math.max(1, this.t1 - this.t0));
    document.querySelectorAll(".stops li").forEach((li, i) => { li.classList.toggle("now", i === f.current); li.classList.toggle("done", i < f.current); });
    const hour = new Date(this.now + IST_MS).getUTCHours();
    const idx = Math.min(6, Math.max(1, hour - 6));
    if (idx !== this.lastHourIdx) { this.lastHourIdx = idx; this.loadFog(idx); }
    customer.update();
  },

  play() {
    if (!this.plan) return;
    this.autoplay = false;
    if (this.now >= this.t1) this.setTime(this.t0);
    this.playing = true; $("btnPlay").textContent = "❚❚ Pause"; $("custPlay").textContent = "❚❚ Pause";
    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce) { this.setTime(this.t1); this.pause(); return; }
    let last = performance.now();
    const speed = (this.t1 - this.t0) / 16000; // whole morning in ~16 s
    const tick = (ts) => {
      if (!this.playing) return;
      this.setTime(this.now + (ts - last) * speed); last = ts;
      if (this.now >= this.t1) { this.pause(); return; }
      this.raf = requestAnimationFrame(tick);
    };
    this.raf = requestAnimationFrame(tick);
  },
  pause() {
    this.playing = false; cancelAnimationFrame(this.raf);
    $("btnPlay").textContent = this.now >= this.t1 ? "↺ Replay" : "▶ Play the morning";
    $("custPlay").textContent = this.now >= this.t1 ? "↺ Replay" : "▶ Watch the morning";
  },

  // the plan without the map (the customer view can open first)
  async ensurePlan() {
    if (!this.map) this.show();
    for (let i = 0; !this.plan && i < 100; i++) await new Promise((ok) => setTimeout(ok, 100));
  },

  async seed() {
    $("btnSeed").disabled = true;
    try { await api("/demo/seed", { method: "POST", body: {} }); this.fogCache = {}; await this.loadFog(0); await this.loadPlan(); await this.briefing(true); }
    catch (err) { $("briefing").textContent = err.message; }
    finally { $("btnSeed").disabled = false; }
  },

  async briefing(refresh) {
    try {
      const b = await api("/briefing", { query: refresh ? { refresh: 1 } : {} });
      $("briefing").textContent = b.text;
      $("briefSrc").textContent = b.source.startsWith("bedrock") ? "Amazon Bedrock · Nova" : "template";
    } catch (err) { $("briefing").textContent = err.message; }
  },
};

// =====================================================================
// CUSTOMER: what the person waiting for the parcel sees
// =====================================================================
const customer = {
  map: null, loaded: false, lang: "en", id: null, inited: false, marks: {},

  async show() {
    if (!this.inited) {
      this.inited = true;
      $("custPick").onchange = (e) => { this.id = e.target.value; this.frame(); this.update(); };
      document.querySelectorAll(".seg-b").forEach((b) => (b.onclick = () => {
        this.lang = b.dataset.lang;
        document.querySelectorAll(".seg-b").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
        this.update();
      }));
      $("custPlay").onclick = () => (station.playing ? station.pause() : station.play());
    }
    await station.ensurePlan();
    if (!this.map) this.initMap(); else this.map.resize();
    this.onPlan();
  },

  onPlan() {
    const p = station.plan;
    if (!p || !this.inited) return;
    const ups = new Map(p.customerUpdates.map((u) => [u.id, u]));
    const pick = $("custPick"); pick.replaceChildren();
    for (const s of p.fogAware.stops) {
      const o = document.createElement("option"); o.value = s.id;
      const u = ups.get(s.id);
      o.textContent = `${s.label}${u ? ` (${u.deltaMin > 0 ? "+" : ""}${u.deltaMin} min)` : ""}`;
      pick.append(o);
    }
    const later = p.customerUpdates.filter((u) => u.deltaMin > 0).sort((a, b) => b.deltaMin - a.deltaMin);
    if (!this.id || !p.fogAware.stops.some((s) => s.id === this.id)) this.id = later[0]?.id || p.fogAware.stops.at(-1).id;
    pick.value = this.id;
    this.drawRoute(); this.frame(); this.update();
  },

  stop() {
    const p = station.plan; if (!p) return null;
    const i = p.fogAware.stops.findIndex((s) => s.id === this.id);
    return { i, s: p.fogAware.stops[i], b: p.baseline.stops.find((x) => x.id === this.id), u: p.customerUpdates.find((x) => x.id === this.id) };
  },

  update() {
    const p = station.plan, k = this.stop();
    if (!p || !k || !this.inited) return;
    const { i, s, b, u } = k, hi = this.lang === "hi", now = station.now || station.t0;
    const delta = Math.round((s.etaMs - b.etaMs) / 60000);
    $("custEta").textContent = hhmm(s.etaMs);
    $("custOrder").textContent = String(4100 + i * 37).padStart(4, "0");
    const chip = $("custDelta");
    chip.className = "delay-chip" + (delta < 0 ? " early" : "");
    chip.textContent = delta >= 5 ? (hi ? `+${delta} मिनट · कोहरा` : `+${delta} min · fog`) : delta <= -5 ? (hi ? `${-delta} मिनट जल्दी` : `${-delta} min earlier`) : hi ? "समय पर" : "On time";
    const st = station.stateAt(p.fogAware, p.depot, now);
    const ahead = st.current < 0 ? i : i - st.current;
    $("custAhead").textContent = now >= s.etaMs ? (hi ? "पहुंच गया" : "Delivered") : ahead <= 0 ? (hi ? "राइडर आपकी ओर आ रहा है" : "Your rider is on the way to you")
      : hi ? `आपसे पहले ${ahead} डिलीवरी` : `${ahead} deliveries before yours`;
    $("custWhy").textContent = delta >= 5
      ? (hi ? `आज सुबह आपके इलाके में घना कोहरा है। ${hhmm(b.etaMs)} पर आने से राइडर को लगभग ${b.legVisibilityM} मीटर दृश्यता में चलना पड़ता। उनकी सुरक्षा के लिए राइडर पहले शहर में डिलीवरी करेगा और कोहरा छंटने पर आप तक पहुंचेगा।`
        : `Dense fog is sitting over your area this morning. Arriving at ${hhmm(b.etaMs)} as first planned would mean riding in about ${b.legVisibilityM} m of visibility. To keep your rider safe, they're delivering in town first and will reach you as the fog lifts.`)
      : delta <= -5 ? (hi ? "खुशखबरी: कोहरे से बचने वाले रास्ते की वजह से आपका पैकेज जल्दी पहुंचेगा।" : "Good news: the fog-aware route brings your parcel earlier than first planned.")
      : hi ? "आपकी डिलीवरी समय पर है।" : "Your delivery is on schedule.";
    const steps = [
      [p.fogAware.stops[0].departMs, hi ? "डिलीवरी के लिए निकला" : "Out for delivery", ""],
      [s.departMs, hi ? "आपकी सड़क पर कोहरे की जांच" : "Fog check on your road", hi ? `${s.legVisibilityM} मी दृश्यता · ≤${s.legSpeedKmh} किमी/घं` : `${s.legVisibilityM} m visibility · rider keeps under ${s.legSpeedKmh} km/h`],
      [s.departMs + 1, hi ? "राइडर आपकी ओर" : "On the way to you", ""],
      [s.etaMs, hi ? "डिलीवर" : "Delivered", ""],
    ];
    const ol = $("custTimeline"); ol.replaceChildren();
    for (const [t, label, note] of steps) {
      const li = document.createElement("li"); if (now >= t) li.className = "done";
      const m = document.createElement("div"); m.textContent = label;
      if (note) { const sm = document.createElement("small"); sm.textContent = note; m.append(sm); }
      const tm = document.createElement("span"); tm.className = "tm"; tm.textContent = hhmm(t);
      li.append(m, tm); ol.append(li);
    }
    $("custSms").textContent = u ? u.message[hi ? "hi" : "en"]
      : hi ? `आपका पैकेज लगभग ${hhmm(s.etaMs)} तक पहुंचेगा।` : `Your package will arrive around ${hhmm(s.etaMs)}.`;
    $("custClock").textContent = hhmm(now);
    if (this.loaded) this.marks.rider?.setLngLat(st.pos);
  },

  initMap() {
    if (!window.maplibregl) return;
    this.map = new maplibregl.Map({ container: "custMap", style: station.style(), center: [77.53, 28.44], zoom: 11, attributionControl: { compact: true } });
    this.styleLight = isLight();
    this.map.on("load", () => {
      this.addLayers(); this.loaded = true; this.drawRoute(); this.frame(); this.update();
      if (this.styleLight !== isLight()) this.applyTheme();
    });
    new ResizeObserver(() => this.map.resize()).observe($("custMap"));
  },
  addLayers() {
    const empty = { type: "FeatureCollection", features: [] };
    this.map.addSource("route", { type: "geojson", data: this.routeData || empty });
    this.map.addLayer({ id: "route-glow", type: "line", source: "route", paint: { "line-color": "#ff9900", "line-width": 10, "line-opacity": 0.18, "line-blur": 5 } });
    this.map.addLayer({ id: "route", type: "line", source: "route", paint: { "line-color": "#ff9900", "line-width": 3 }, layout: { "line-cap": "round" } });
  },
  applyTheme() {
    if (!this.map || !this.loaded) return;
    this.loaded = false;
    this.styleLight = isLight();
    this.map.setStyle(station.style(), { diff: false });
    this.map.once("style.load", () => { this.addLayers(); this.loaded = true; });
  },
  drawRoute() {
    const p = station.plan; if (!p || !this.map) return;
    this.routeData = station.line(p.depot, p.fogAware.stops);
    if (this.loaded) this.map.getSource("route").setData(this.routeData);
    if (!this.marks.rider && this.loaded) {
      const v = document.createElement("div"); v.className = "vehicle fog";
      this.marks.rider = new maplibregl.Marker({ element: v }).setLngLat([p.depot.lon, p.depot.lat]).addTo(this.map);
      const h = document.createElement("div"); h.className = "home"; h.textContent = "⌂";
      this.marks.home = new maplibregl.Marker({ element: h }).setLngLat([p.depot.lon, p.depot.lat]).addTo(this.map);
    }
  },
  frame() {
    const k = this.stop(), p = station.plan; if (!k || !this.loaded) return;
    this.marks.home?.setLngLat([k.s.lon, k.s.lat]);
    const b = new maplibregl.LngLatBounds([p.depot.lon, p.depot.lat], [p.depot.lon, p.depot.lat]);
    p.fogAware.stops.forEach((s) => b.extend([s.lon, s.lat]));
    this.map.fitBounds(b, { padding: 50, duration: 0 });
  },
};

// =====================================================================
// FIELD TEST: compare against an independent reference on real fog
// =====================================================================
const NS = "http://www.w3.org/2000/svg";
const svgEl = (tag, attrs, text) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (text != null) e.textContent = text; return e; };

function grab(el, w = 480, h = 360) {
  const c = document.createElement("canvas"); c.width = w; c.height = h;
  const sw = el.videoWidth || el.naturalWidth, sh = el.videoHeight || el.naturalHeight;
  let cw = sw, ch = sh; if (sw / sh > 4 / 3) cw = (sh * 4) / 3; else ch = (sw * 3) / 4;
  c.getContext("2d").drawImage(el, (sw - cw) / 2, (sh - ch) / 2, cw, ch, 0, 0, w, h);
  return c;
}

const field = {
  inited: false, rows: store.get("fieldLog", []), series: [],

  show() {
    if (!this.inited) {
      this.inited = true;
      $("videoIn").onchange = (e) => e.target.files[0] && this.measureVideo(e.target.files[0]);
      $("logAdd").onclick = () => { this.rows.push({ t: Date.now(), source: "manual", vis: "", ref: "", refSrc: "" }); this.save(); this.render(); };
      $("logClear").onclick = () => { this.rows = []; this.save(); this.render(); };
      $("logCopy").onclick = async () => {
        const csv = ["time,source,fogline_m,reference_m,reference_source", ...this.rows.map((r) =>
          [new Date(r.t).toISOString(), r.source, r.vis, r.ref, `"${String(r.refSrc).replace(/"/g, '""')}"`].join(","))].join("\n");
        try { await navigator.clipboard.writeText(csv); $("logStats").textContent = "Copied."; } catch { $("logStats").textContent = "Copy was blocked by the browser."; }
      };
      new ResizeObserver(() => { this.drawVideo(); this.drawLog(); }).observe($("logChart"));
    }
    this.render();
  },

  log({ source, vis, truth = null, refSrc = "" }) {
    if (vis == null) return;
    this.rows.push({ t: Date.now(), source, vis: Math.round(vis), ref: truth ?? "", refSrc });
    this.rows = this.rows.slice(-200); this.save();
    if ($("view-field").dataset.active === "true") this.render();
  },
  save() { store.set("fieldLog", this.rows); },

  render() {
    const tb = $("logBody"); tb.replaceChildren();
    this.rows.forEach((r, i) => {
      const tr = document.createElement("tr");
      const td = (child, cls) => { const c = document.createElement("td"); if (cls) c.className = cls; c.append(child); tr.append(c); return c; };
      const input = (val, key, type = "number") => {
        const e = document.createElement("input"); e.type = type; e.value = val ?? ""; e.id = `log-${key}-${i}`;
        e.setAttribute("aria-label", key);
        e.onchange = () => { r[key] = type === "number" ? (e.value === "" ? "" : +e.value) : e.value; this.save(); this.render(); };
        return e;
      };
      td(document.createTextNode(new Date(r.t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })));
      td(document.createTextNode(r.source));
      td(r.source === "manual" ? input(r.vis, "vis") : document.createTextNode(r.vis), "num");
      td(input(r.ref, "ref"));
      td(input(r.refSrc, "refSrc", "text"));
      const err = r.ref ? (100 * (r.vis - r.ref)) / r.ref : null;
      td(document.createTextNode(err == null || !isFinite(err) ? "—" : `${err > 0 ? "+" : ""}${err.toFixed(0)}%`), "num");
      const x = document.createElement("button"); x.className = "x"; x.textContent = "×"; x.setAttribute("aria-label", "Delete row");
      x.onclick = () => { this.rows.splice(i, 1); this.save(); this.render(); };
      td(x);
      tb.append(tr);
    });
    const pairs = this.pairs();
    if (pairs.length) {
      const errs = pairs.map(([v, r]) => Math.abs(v - r) / r).sort((a, b) => a - b);
      $("logStats").textContent = `${pairs.length} compared · median error ${(100 * errs[Math.floor(errs.length / 2)]).toFixed(0)}%`;
    } else $("logStats").textContent = this.rows.length ? "Type a reference value to compare." : "No checks yet.";
    this.drawLog();
  },
  pairs() { return this.rows.filter((r) => +r.vis > 0 && +r.ref > 0).map((r) => [+r.vis, +r.ref, r.source]); },

  // log-log scatter, FogLine vs reference, with the 1:1 line and a ±25% band
  drawLog() {
    const svg = $("logChart"); if (!svg.clientWidth) return;
    const W = svg.clientWidth, H = svg.clientHeight, m = 40, lo = Math.log(10), hi = Math.log(2000);
    const sx = (v) => m + ((Math.log(v) - lo) / (hi - lo)) * (W - m - 12), sy = (v) => H - m - ((Math.log(v) - lo) / (hi - lo)) * (H - m - 12);
    svg.replaceChildren();
    const band = [10, 2000].flatMap((v) => [[v, v * 1.25]]).concat([2000, 10].map((v) => [v, v * 0.75]));
    svg.append(svgEl("polygon", { points: band.map(([r, v]) => `${sx(r)},${sy(Math.min(2000, Math.max(10, v)))}`).join(" "), fill: "rgba(255,153,0,.10)" }));
    svg.append(svgEl("line", { x1: sx(10), y1: sy(10), x2: sx(2000), y2: sy(2000), stroke: "rgba(255,153,0,.7)", "stroke-dasharray": "4 4" }));
    for (const v of [10, 50, 200, 1000]) {
      svg.append(svgEl("text", { x: sx(v), y: H - m + 16, "text-anchor": "middle" }, v));
      svg.append(svgEl("text", { x: m - 6, y: sy(v) + 4, "text-anchor": "end" }, v));
    }
    svg.append(svgEl("text", { x: (W + m) / 2, y: H - 6, "text-anchor": "middle" }, "reference visibility (m)"));
    svg.append(svgEl("text", { x: 12, y: 14 }, "FogLine (m)"));
    for (const [v, r, src] of this.pairs()) {
      const c = svgEl("circle", { cx: sx(Math.min(2000, Math.max(10, r))), cy: sy(Math.min(2000, Math.max(10, v))), r: 5, fill: src === "demo frame" ? "#7dd3fc" : "#ff9900", stroke: "#fff", "stroke-width": 1 });
      c.append(svgEl("title", {}, `${src}: FogLine ${v} m vs reference ${r} m`)); svg.append(c);
    }
  },

  async measureVideo(file) {
    const v = $("fieldVideo"); v.src = URL.createObjectURL(file);
    await new Promise((ok, bad) => { v.onloadedmetadata = ok; v.onerror = () => bad(new Error("This browser can't read that video.")); }).catch((e) => { $("videoState").textContent = e.message; throw e; });
    const step = Math.max(1, +$("videoStep").value || 2), n = Math.min(120, Math.floor(v.duration / step) + 1);
    const cam = rider.camera(); this.series = [];
    for (let k = 0; k < n; k++) {
      v.currentTime = Math.min(v.duration - 0.05, k * step);
      await new Promise((ok) => (v.onseeked = ok));
      const r = estimateOnDevice(toPixels(grab(v)), cam);
      this.series.push({ t: k * step, vis: r.visibilityM, conf: r.confidence });
      $("videoState").textContent = `Measuring… ${k + 1} / ${n} frames`;
      if (k % 5 === 0) this.drawVideo();
    }
    this.drawVideo();
    const good = this.series.filter((p) => p.vis && p.conf >= 0.3).map((p) => p.vis).sort((a, b) => a - b);
    if (good.length) {
      const med = good[Math.floor(good.length / 2)];
      $("videoState").textContent = `${good.length} of ${n} frames usable · median ${Math.round(med)} m (added to the log below)`;
      this.log({ source: `video, ${good.length} frames`, vis: med });
      this.render();
    } else $("videoState").textContent = "No usable frames: check the camera setup (height, pitch) and that the road ahead is visible.";
  },

  drawVideo() {
    const svg = $("videoChart"); if (!svg.clientWidth) return;
    const W = svg.clientWidth, H = svg.clientHeight, m = 36, pts = this.series.filter((p) => p.vis);
    svg.replaceChildren();
    if (!pts.length) { svg.append(svgEl("text", { x: W / 2, y: H / 2, "text-anchor": "middle" }, "Choose a video to see visibility over time")); return; }
    const tmax = Math.max(1, ...this.series.map((p) => p.t)), lo = Math.log(10), hi = Math.log(2000);
    const sx = (t) => m + (t / tmax) * (W - m - 12), sy = (v) => H - 24 - ((Math.log(Math.min(2000, Math.max(10, v))) - lo) / (hi - lo)) * (H - 36);
    for (const v of [50, 200, 1000]) {
      svg.append(svgEl("line", { x1: m, x2: W - 12, y1: sy(v), y2: sy(v), stroke: "rgba(147,161,181,.25)" }));
      svg.append(svgEl("text", { x: m - 4, y: sy(v) + 4, "text-anchor": "end" }, v));
    }
    svg.append(svgEl("polyline", { points: pts.map((p) => `${sx(p.t)},${sy(p.vis)}`).join(" "), fill: "none", stroke: "#ff9900", "stroke-width": 2.5 }));
    for (const p of pts) svg.append(svgEl("circle", { cx: sx(p.t), cy: sy(p.vis), r: 3, fill: BAND_COLOR[bandOf(p.vis)] || "#93a1b5" }));
    svg.append(svgEl("text", { x: W - 12, y: H - 6, "text-anchor": "end" }, `${tmax}s`));
  },
};
const bandOf = (v) => (v < 50 ? "very_dense" : v < 200 ? "dense" : v < 500 ? "moderate" : v < 1000 ? "shallow" : "clear");

rider.init();
theme.init();
if (CFG.recorded) $("modeTag").textContent = "live preview · real backend outputs";
show(location.hash.slice(1) || "overview");
if ("serviceWorker" in navigator && location.protocol === "https:" && !CFG.recorded) navigator.serviceWorker.register("sw.js").catch(() => {});
