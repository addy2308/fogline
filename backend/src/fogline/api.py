"""Framework-free request handling shared by the Lambda handlers and the local dev server."""
from __future__ import annotations

import base64
import binascii
import json
import os
import time
import uuid

from . import briefing, demo, forecast, geohash, speech
from .fogmap import IST, VisibilityProvider, fog_map
from .planner import Stop, best_departure, ms_from_iso, next_morning_ms, plan
from .store import get_store, now_ms
from .visibility import CameraModel, advisory_speed_kmh, estimate_visibility

MAX_IMAGE_BYTES = 1_500_000
DEMO_MODE = os.environ.get("DEMO_MODE", "true").lower() == "true"


class BadRequest(Exception):
    pass


def metric(name: str, value: float, unit: str = "Count", **dims) -> None:
    """CloudWatch Embedded Metric Format: a structured log line becomes a metric, no API call."""
    print(json.dumps({
        "_aws": {"Timestamp": now_ms(), "CloudWatchMetrics": [{
            "Namespace": "FogLine", "Dimensions": [list(dims.keys())] if dims else [[]],
            "Metrics": [{"Name": name, "Unit": unit}]}]},
        name: value, **dims,
    }))


def _num(body: dict, key: str, lo: float, hi: float, default=None) -> float:
    v = body.get(key, default)
    if v is None:
        raise BadRequest(f"'{key}' is required")
    try:
        v = float(v)
    except (TypeError, ValueError) as e:
        raise BadRequest(f"'{key}' must be a number") from e
    if not lo <= v <= hi:
        raise BadRequest(f"'{key}' must be between {lo} and {hi}")
    return v


def _iso_ms(v: str, field: str) -> int:
    try:
        return ms_from_iso(str(v))
    except ValueError as e:
        raise BadRequest(f"'{field}' must be an ISO-8601 time, e.g. 2026-12-18T08:00+05:30") from e


# ---------- POST /readings ----------
def post_reading(body: dict) -> dict:
    lat = _num(body, "lat", -90, 90)
    lon = _num(body, "lon", -180, 180)
    cam_in = body.get("camera") or {}
    cam = CameraModel(
        height_m=_num(cam_in, "heightM", 0.5, 3.0, 1.4),
        hfov_deg=_num(cam_in, "hfovDeg", 30, 120, 65),
        pitch_deg=_num(cam_in, "pitchDeg", -5, 30, 5),
    )
    img_b64 = body.get("image")
    if not img_b64 or not isinstance(img_b64, str):
        raise BadRequest("'image' (base64 JPEG) is required")
    if img_b64.startswith("data:"):
        img_b64 = img_b64.split(",", 1)[1]
    try:
        raw = base64.b64decode(img_b64, validate=True)
    except (binascii.Error, ValueError) as e:
        raise BadRequest("'image' is not valid base64") from e
    if len(raw) > MAX_IMAGE_BYTES:
        raise BadRequest("image too large; send a frame under 1.5 MB (320-640 px wide is plenty)")

    t0 = time.perf_counter()
    try:
        est = estimate_visibility(raw, cam)
    except Exception as e:  # noqa: BLE001 - corrupt image etc.
        raise BadRequest(f"could not read image: {type(e).__name__}") from e
    latency = (time.perf_counter() - t0) * 1000
    del raw  # the frame is never stored (see docs/PRIVACY.md)
    metric("EstimateLatencyMs", round(latency, 1), "Milliseconds")

    stored = False
    if est.confidence >= 0.3 and est.visibility_m == est.visibility_m:  # not NaN
        get_store().put_reading({
            "id": uuid.uuid4().hex[:12], "ts": now_ms(), "lat": round(lat, 5), "lon": round(lon, 5),
            "gh5": geohash.encode(lat, lon, 5), "gh6": geohash.encode(lat, lon, 6),
            "visibilityM": est.visibility_m, "confidence": est.confidence, "band": est.band, "source": "driver",
        })
        stored = True
        metric("ReadingsIngested", 1)
    else:
        metric("ReadingsRejectedLowConfidence", 1)

    out = {
        "visibilityM": est.visibility_m if est.visibility_m == est.visibility_m else None,
        "band": est.band, "confidence": est.confidence, "stored": stored,
        "latencyMs": round(latency, 1), "diagnostics": est.to_dict(),
    }
    if out["visibilityM"] is not None:
        out["advisorySpeedKmh"] = advisory_speed_kmh(est.visibility_m)
        lift = None
        if est.visibility_m < speech.PULL_OVER_M:
            # demo frames are "a fog morning" whatever the real clock says; elsewhere use now
            at = _iso_ms(body["at"], "at") if (DEMO_MODE and body.get("at")) else now_ms()
            lift = fog_lift_time(lat, lon, at)
            out["advisorySpeedKmh"] = 0
            out["pullOver"] = True
            out["liftAt"] = lift
        out["alert"] = speech.alert_text(est.visibility_m, lift)
    return out


def fog_lift_time(lat: float, lon: float, at_ms: int, threshold_m: int = 200) -> str | None:
    """First forecast hour after `at_ms` with visibility >= threshold, as HH:MM IST."""
    from datetime import datetime

    vp = VisibilityProvider(use_demo_fallback=DEMO_MODE)
    for minutes in range(0, 8 * 60 + 1, 15):
        t = at_ms + minutes * 60000
        v, _ = vp(lat, lon, t) if minutes else (0.0, "")
        if v >= threshold_m:
            return datetime.fromtimestamp(t / 1000, IST).strftime("%H:%M")
    return None


# ---------- GET /fogmap ----------
def get_fogmap(q: dict) -> dict:
    s, w = _num(q, "south", -90, 90), _num(q, "west", -180, 180)
    n, e = _num(q, "north", -90, 90), _num(q, "east", -180, 180)
    if n <= s or e <= w:
        raise BadRequest("north must be > south and east > west")
    if (n - s) > 1.0 or (e - w) > 1.0:
        raise BadRequest("box too large; max 1 degree per side")
    at = _iso_ms(q["at"], "at") if q.get("at") else None
    return fog_map(s, w, n, e, at)


# ---------- POST /plan ----------
def post_plan(body: dict) -> dict:
    if body.get("demo"):
        depot, stops = demo.DEPOT, demo.demo_stops()
    else:
        d = body.get("depot") or {}
        depot = (_num(d, "lat", -90, 90), _num(d, "lon", -180, 180))
        raw = body.get("stops") or []
        if not isinstance(raw, list) or not raw:
            raise BadRequest("'stops' must be a non-empty list")
        stops = []
        for i, s in enumerate(raw):
            we = s.get("windowEnd")
            stops.append(Stop(str(s.get("id") or i), _num(s, "lat", -90, 90), _num(s, "lon", -180, 180),
                              str(s.get("label", ""))[:80], _iso_ms(we, "windowEnd") if we else None))
    start = _iso_ms(body["startAt"], "startAt") if body.get("startAt") else next_morning_ms(8, 0)
    t0 = time.perf_counter()
    try:
        result = plan(depot, stops, start, VisibilityProvider(use_demo_fallback=DEMO_MODE),
                      return_to_depot=bool(body.get("returnToDepot", True)))
    except ValueError as e:
        raise BadRequest(str(e)) from e
    result["depot"] = {"lat": depot[0], "lon": depot[1]}
    metric("PlanLatencyMs", round((time.perf_counter() - t0) * 1000, 1), "Milliseconds")
    metric("DenseFogKmSaved", result["comparison"]["denseFogKmSaved"], "None")
    return result


# ---------- POST /plan/departures ----------
def post_departures(body: dict) -> dict:
    """Which departure time keeps riders out of the fog at the smallest cost?"""
    if not body.get("demo"):
        raise BadRequest("only the demo station is supported here; send {\"demo\": true}")
    frm, to = str(body.get("from", "07:30")), str(body.get("to", "10:00"))
    step = int(_num(body, "stepMin", 5, 60, 15))
    try:
        h0, m0 = map(int, frm.split(":"))
        h1, m1 = map(int, to.split(":"))
    except ValueError as e:
        raise BadRequest("'from' and 'to' must be HH:MM") from e
    first, last = next_morning_ms(h0, m0), next_morning_ms(h1, m1)
    if last < first or (last - first) > 6 * 3600000:
        raise BadRequest("window must be forward and at most 6 hours")
    starts = list(range(first, last + 1, step * 60000))
    t0 = time.perf_counter()
    out = best_departure(demo.DEPOT, demo.demo_stops(), starts, VisibilityProvider(use_demo_fallback=DEMO_MODE))
    metric("DeparturesLatencyMs", round((time.perf_counter() - t0) * 1000, 1), "Milliseconds")
    return out


# ---------- POST /speech ----------
def post_speech(body: dict) -> dict:
    text = str(body.get("text", ""))[:300]
    lang = body.get("lang", "hi-IN")
    if lang not in ("hi-IN", "en-IN"):
        raise BadRequest("lang must be hi-IN or en-IN")
    if not text:
        raise BadRequest("'text' is required")
    try:
        return speech.synthesize(text, lang)
    except Exception as e:  # noqa: BLE001 - no credentials locally, region without Polly, etc.
        return {"fallback": "browser-tts", "reason": type(e).__name__}


# ---------- GET /briefing ----------
def get_briefing(q: dict) -> dict:
    b = get_store().get_briefing()
    if b and not q.get("refresh"):
        return b
    return make_briefing()


def make_briefing() -> dict:
    s, w, n, e = demo.DEPOT[0] - 0.12, demo.DEPOT[1] - 0.12, demo.DEPOT[0] + 0.12, demo.DEPOT[1] + 0.15
    fm = fog_map(s, w, n, e)
    p = None
    try:
        p = post_plan({"demo": True}) if DEMO_MODE else None
    except BadRequest:
        pass
    fc = get_store().get_forecast(geohash.encode(*demo.DEPOT, 5))
    f = briefing.facts(fm, p, briefing.lift_hour(fc["hourly"] if fc else None))
    b = briefing.generate(f)
    b["generatedAt"] = now_ms()
    get_store().put_briefing(b)
    return b


# ---------- demo helpers ----------
def post_demo_seed(_body: dict) -> dict:
    if not DEMO_MODE:
        raise BadRequest("demo mode is off")
    return {"readings": demo.seed_readings(), "forecastCells": demo.seed_forecast()}


def get_demo_frame(q: dict) -> dict:
    """A synthetic foggy road frame, so the rider screen can be demoed on a clear day."""
    if not DEMO_MODE:
        raise BadRequest("demo mode is off")
    from .synth import apply_fog, clear_scene

    vis = _num(q, "vis", 10, 2000, 80)
    seed = int(_num(q, "seed", 0, 1000, 1))
    J, d = clear_scene(240, 320, seed=seed)
    jpeg = apply_fog(J, d, vis, seed=seed)
    return {"image": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode(), "trueVisibilityM": vis,
            "camera": {"heightM": 1.4, "hfovDeg": 65, "pitchDeg": 5}}


def run_forecast_refresh() -> dict:
    return forecast.refresh()


ROUTES = {
    ("POST", "/readings"): lambda q, b: post_reading(b),
    ("GET", "/fogmap"): lambda q, b: get_fogmap(q),
    ("POST", "/plan"): lambda q, b: post_plan(b),
    ("POST", "/plan/departures"): lambda q, b: post_departures(b),
    ("POST", "/speech"): lambda q, b: post_speech(b),
    ("GET", "/briefing"): lambda q, b: get_briefing(q),
    ("POST", "/demo/seed"): lambda q, b: post_demo_seed(b),
    ("GET", "/demo/frame"): lambda q, b: get_demo_frame(q),
    ("GET", "/health"): lambda q, b: {"ok": True, "demoMode": DEMO_MODE},
}


def dispatch(method: str, path: str, query: dict, body_text: str | None) -> tuple[int, dict]:
    path = "/" + path.strip("/").removeprefix("api/").strip("/") if path else "/"
    fn = ROUTES.get((method.upper(), path))
    if not fn:
        return 404, {"error": f"no route {method} {path}"}
    try:
        body = json.loads(body_text) if body_text else {}
        if not isinstance(body, dict):
            raise BadRequest("body must be a JSON object")
        return 200, fn(query or {}, body)
    except json.JSONDecodeError:
        return 400, {"error": "body is not valid JSON"}
    except BadRequest as e:
        return 400, {"error": str(e)}
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"level": "error", "path": path, "error": repr(e)}))
        metric("UnhandledErrors", 1)
        return 500, {"error": "internal error", "requestId": uuid.uuid4().hex[:8]}
