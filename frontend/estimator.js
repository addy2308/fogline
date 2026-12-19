// On-device port of backend/src/fogline/visibility.py (same physics, same constants).
// Used when the phone is offline, in the static demo, and for uploaded photos in the preview.
// Parity with the Python estimator is checked by scripts/check_js_parity.py.

export const KOSCHMIEDER = 3.912;
const MAX_VIS = 2000;
const WORK_W = 320;
const BANDS = [[50, "very_dense"], [200, "dense"], [500, "moderate"], [1000, "shallow"], [Infinity, "clear"]];

export const bandFor = (v) => BANDS.find(([lim]) => v < lim)[1];

export function advisorySpeedKmh(vis, cap = 50) {
  const tr = 2.5, a = 1 / (2 * 0.5 * 9.81), c = -vis / 2;
  const v = (-tr + Math.sqrt(tr * tr - 4 * a * c)) / (2 * a);
  return Math.max(5, Math.floor(Math.min(v * 3.6, cap) / 5) * 5);
}

const BAND_EN = { very_dense: "Very dense fog", dense: "Dense fog", moderate: "Moderate fog", shallow: "Light fog" };
const BAND_HI = { very_dense: "बहुत घना कोहरा", dense: "घना कोहरा", moderate: "मध्यम कोहरा", shallow: "हल्का कोहरा" };

export const PULL_OVER_M = 30;

export function alertText(vis) {
  if (vis < PULL_OVER_M) {
    return { en: "Visibility is too low to ride safely. Pull over somewhere safe and switch on hazard lights.",
      hi: "दृश्यता बहुत कम है, चलाना सुरक्षित नहीं। सुरक्षित जगह रुकें और हैज़र्ड लाइट चालू करें।", speedKmh: 0, pullOver: true };
  }
  const b = bandFor(vis), s = advisorySpeedKmh(vis);
  const v = vis < 1000 ? Math.round(vis / 10) * 10 : 1000;
  if (b === "clear") return { en: "Visibility is good. Drive safe.", hi: "दृश्यता अच्छी है। सुरक्षित चलाएं।", speedKmh: s };
  return {
    en: `${BAND_EN[b]}. Visibility about ${v} metres. Keep under ${s} kilometres per hour, use low beam.`,
    hi: `${BAND_HI[b]}। दृश्यता लगभग ${v} मीटर। ${s} किलोमीटर प्रति घंटे से कम चलाएं, लो बीम रखें।`,
    speedKmh: s,
  };
}

/** Draw any image/video/canvas source to a 320 px wide RGB float buffer. */
export function toPixels(source) {
  const sw = source.videoWidth || source.naturalWidth || source.width;
  const sh = source.videoHeight || source.naturalHeight || source.height;
  const h = Math.round((sh * WORK_W) / sw);
  const c = document.createElement("canvas"); c.width = WORK_W; c.height = h;
  const ctx = c.getContext("2d", { willReadFrequently: true });
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(source, 0, 0, WORK_W, h);
  return { data: ctx.getImageData(0, 0, WORK_W, h).data, width: WORK_W, height: h };
}

function minFilter(src, w, h, k) {
  const r = k >> 1, tmp = new Float32Array(w * h), out = new Float32Array(w * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    let m = Infinity;
    for (let dy = -r; dy <= r; dy++) { const yy = Math.min(h - 1, Math.max(0, y + dy)); const v = src[yy * w + x]; if (v < m) m = v; }
    tmp[y * w + x] = m;
  }
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    let m = Infinity;
    for (let dx = -r; dx <= r; dx++) { const xx = Math.min(w - 1, Math.max(0, x + dx)); const v = tmp[y * w + xx]; if (v < m) m = v; }
    out[y * w + x] = m;
  }
  return out;
}

function wfit(x, y, w) {
  let W = 0, xm = 0, ym = 0;
  for (let i = 0; i < x.length; i++) { W += w[i]; xm += w[i] * x[i]; ym += w[i] * y[i]; }
  xm /= W; ym /= W;
  let sxx = 0, sxy = 0;
  for (let i = 0; i < x.length; i++) { sxx += w[i] * (x[i] - xm) ** 2; sxy += w[i] * (x[i] - xm) * (y[i] - ym); }
  if (sxx <= 0) return [0, ym, 0];
  const slope = sxy / sxx, icpt = ym - slope * xm;
  let res = 0, tot = 0;
  for (let i = 0; i < x.length; i++) { res += w[i] * (y[i] - (slope * x[i] + icpt)) ** 2; tot += w[i] * (y[i] - ym) ** 2; }
  return [slope, icpt, tot > 0 ? 1 - res / tot : 0];
}

const median = (a) => { const s = Float64Array.from(a).sort(); const n = s.length; return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2; };

export function estimate({ data, width: w, height: h }, cam = { heightM: 1.4, hfovDeg: 65, pitchDeg: 5 }) {
  const n = w * h, notes = [];
  const I = new Float32Array(n * 3), mn = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const r = data[i * 4] / 255, g = data[i * 4 + 1] / 255, b = data[i * 4 + 2] / 255;
    I[i * 3] = r; I[i * 3 + 1] = g; I[i * 3 + 2] = b; mn[i] = Math.min(r, g, b);
  }
  // 1. airlight from the brightest 0.1% of the dark channel
  const dark = minFilter(mn, w, h, 7);
  const k = Math.max(1, Math.floor(n * 0.001));
  const idx = Array.from(dark.keys()).sort((a, b) => dark[b] - dark[a]).slice(0, k);
  const A = [0, 1, 2].map((c) => Math.max(0.05, idx.reduce((s, i) => s + I[i * 3 + c], 0) / k));
  const night = (A[0] + A[1] + A[2]) / 3 < 0.25;
  if (night) notes.push("Low airlight: likely night or headlight glare; estimate unreliable.");

  // 2. per-pixel transmission
  const t = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const m = Math.min(I[i * 3] / A[0], I[i * 3 + 1] / A[1], I[i * 3 + 2] / A[2]);
    t[i] = Math.min(1, Math.max(1e-3, 1 - m));
  }
  // 3. ground-plane depth per row + lane mask
  const f = w / 2 / Math.tan((cam.hfovDeg * Math.PI) / 360), cy = (h - 1) / 2, cx = (w - 1) / 2;
  const ds = [], ts = [];
  for (let y = 0; y < h; y++) {
    const th = (cam.pitchDeg * Math.PI) / 180 + Math.atan((y - cy) / f);
    if (th <= (0.15 * Math.PI) / 180) continue;
    const d = cam.heightM / Math.sin(th);
    if (d > 600) continue;
    const half = Math.max(2, (f * 2.0) / d);
    const x0 = Math.max(0, Math.round(cx - half)), x1 = Math.min(w, Math.round(cx + half) + 1);
    if (x1 - x0 < 4) continue;
    const tv = median(t.subarray(y * w + x0, y * w + x1));
    if (tv > 0.03 && tv < 0.985) { ds.push(d); ts.push(tv); }
  }
  const span = ds.length ? Math.max(...ds) - Math.min(...ds) : 0;
  if (ds.length < 8 || span < 4) {
    notes.push("Too little usable road in frame; check camera pitch.");
    return { visibilityM: null, band: "unknown", confidence: 0, diagnostics: { notes, rowsUsed: ds.length, night }, onDevice: true };
  }
  // 4. robust weighted fit of -ln t against depth
  const yv = ts.map((v) => -Math.log(v)), wv = ts.map((v) => v * v);
  let [slope, icpt, r2] = wfit(ds, yv, wv), used = ds.length;
  for (let it = 0; it < 2; it++) {
    const res = yv.map((v, i) => v - (slope * ds[i] + icpt));
    const med = median(res), mad = median(res.map((r) => Math.abs(r - med))) * 1.4826 + 1e-6;
    const keep = res.map((r) => Math.abs(r) < 3 * mad);
    const kc = keep.filter(Boolean).length;
    if (kc < 8) break;
    [slope, icpt, r2] = wfit(ds.filter((_, i) => keep[i]), yv.filter((_, i) => keep[i]), wv.filter((_, i) => keep[i]));
    used = kc;
  }
  const beta = Math.max(slope, 1e-6);
  const vis = Math.min(KOSCHMIEDER / beta, MAX_VIS);
  let conf = Math.max(0, r2) * Math.min(1, used / 40) * Math.min(1, span / 20);
  if (night) conf *= 0.3;
  if (vis > 1000) { conf *= 0.6; notes.push("Light haze: treat as '>1 km'."); }
  if (slope <= 0) { conf *= 0.2; notes.push("No attenuation with distance detected."); }
  const visibilityM = Math.round(vis * 10) / 10;
  return {
    visibilityM, band: bandFor(vis), confidence: Math.round(conf * 1000) / 1000,
    advisorySpeedKmh: vis < PULL_OVER_M ? 0 : advisorySpeedKmh(vis), pullOver: vis < PULL_OVER_M || undefined,
    alert: alertText(vis), onDevice: true,
    diagnostics: { betaPerM: beta, r2, rowsUsed: used, airlight: A, night, notes },
  };
}
