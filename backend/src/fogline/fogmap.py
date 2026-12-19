"""Turn individual readings + forecasts into a fog map, and answer
"what is the visibility here at time T?" for the route planner."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from . import geohash
from .store import get_store, now_ms
from .visibility import advisory_speed_kmh, band_for

IST = timezone(timedelta(hours=5, minutes=30))
LIVE_WINDOW_MIN = 45        # driver readings older than this are ignored for "now"
HALF_LIFE_MIN = 15          # older readings count less


def weighted_median(values: list[float], weights: list[float]) -> float:
    pairs = sorted(zip(values, weights, strict=True))
    total = sum(w for _, w in pairs)
    acc = 0.0
    for v, w in pairs:
        acc += w
        if acc >= total / 2:
            return v
    return pairs[-1][0]


def _forecast_at(fc: dict | None, when_ms: int) -> float | None:
    if not fc or not fc.get("hourly"):
        return None
    best = min(fc["hourly"], key=lambda h: abs(h["t"] - when_ms))
    if abs(best["t"] - when_ms) > 3 * 3600 * 1000:
        return None
    return float(best["vis"])


def fog_map(south: float, west: float, north: float, east: float, at_ms: int | None = None) -> dict:
    """Live geohash-6 cells from driver readings (always "now"), plus geohash-5
    forecast cells for `at_ms` (defaults to now; the UI slider picks future hours)."""
    store = get_store()
    live_ms = now_ms()
    at_ms = at_ms or live_ms
    since = live_ms - LIVE_WINDOW_MIN * 60 * 1000
    cells5 = geohash.cells_in_bbox(south, west, north, east, 5)
    live: dict[str, list[dict]] = {}
    forecast_cells = []
    for c5 in cells5:
        for r in store.query_readings(c5, since):
            live.setdefault(r["gh6"], []).append(r)
        v = _forecast_at(store.get_forecast(c5), at_ms)
        if v is not None:
            s, w, n, e = geohash.bounds(c5)
            forecast_cells.append({
                "gh": c5, "bounds": [s, w, n, e], "visibilityM": round(v),
                "band": band_for(v), "source": "forecast",
            })

    live_cells = []
    for gh6, rs in live.items():
        vals, wts = [], []
        for r in rs:
            age_min = (live_ms - r["ts"]) / 60000
            wts.append(max(1e-3, r["confidence"]) * 0.5 ** (age_min / HALF_LIFE_MIN))
            vals.append(r["visibilityM"])
        v = weighted_median(vals, wts)
        s, w, n, e = geohash.bounds(gh6)
        live_cells.append({
            "gh": gh6, "bounds": [s, w, n, e], "visibilityM": round(v), "band": band_for(v),
            "source": "drivers", "readings": len(rs),
            "confidence": round(min(1.0, sum(wts) / 2), 2),
            "updatedAt": max(r["ts"] for r in rs),
            "advisorySpeedKmh": advisory_speed_kmh(v),
        })
    return {"at": at_ms, "liveCells": live_cells, "forecastCells": forecast_cells}


# ---------- visibility provider for the planner ----------

def demo_profile(lat: float, lon: float, when_ms: int, town_center=(28.4744, 77.5040), town_radius_km=3.0) -> float:
    """Typical winter radiation-fog day on the Indo-Gangetic plain (illustrative, not data):
    worst 06-09 IST, lifting late morning. Open country is foggier than the town core."""
    h = datetime.fromtimestamp(when_ms / 1000, IST)
    hour = h.hour + h.minute / 60
    knots = [(0, 300), (4, 150), (6, 60), (9, 70), (10, 180), (11, 450), (12, 1200), (16, 1500),
             (18, 700), (21, 400), (24, 300)]
    for (h0, v0), (h1, v1) in zip(knots, knots[1:], strict=False):
        if h0 <= hour <= h1:
            v = v0 + (v1 - v0) * (hour - h0) / (h1 - h0)
            break
    dist = haversine_km(lat, lon, *town_center)
    if dist < town_radius_km:
        v *= 2.5  # urban heat island + lights + traffic churn
    return min(v, 2000.0)


class VisibilityProvider:
    """Live driver readings for the next hour, forecast after that, demo profile as last resort."""

    def __init__(self, use_demo_fallback: bool = True):
        self.store = get_store()
        self.cache: dict[str, dict | None] = {}
        self.live_cache: dict[str, float | None] = {}
        self.use_demo = use_demo_fallback
        self.now = now_ms()

    def __call__(self, lat: float, lon: float, when_ms: int) -> tuple[float, str]:
        gh5 = geohash.encode(lat, lon, 5)
        if when_ms - self.now < 60 * 60 * 1000:
            if gh5 not in self.live_cache:
                rs = self.store.query_readings(gh5, self.now - LIVE_WINDOW_MIN * 60000)
                self.live_cache[gh5] = (weighted_median([r["visibilityM"] for r in rs],
                                                        [max(1e-3, r["confidence"]) for r in rs]) if rs else None)
            if self.live_cache[gh5] is not None:
                return self.live_cache[gh5], "drivers"
        if gh5 not in self.cache:
            self.cache[gh5] = self.store.get_forecast(gh5)
        v = _forecast_at(self.cache[gh5], when_ms)
        if v is not None:
            return v, "forecast"
        if self.use_demo:
            return demo_profile(lat, lon, when_ms), "demo-profile"
        return 2000.0, "assumed-clear"


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))

