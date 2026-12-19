"""Hourly visibility forecast per geohash-5 cell from Open-Meteo (free, no key).

Runs on an EventBridge schedule. Cells polled = cells drivers were active in
during the last 24 h + the delivery stations configured in STATION_POINTS.
"""
from __future__ import annotations

import json
import os
import urllib.request

from . import geohash
from .store import get_store, now_ms

API = "https://api.open-meteo.com/v1/forecast"
BATCH = 50


def station_cells() -> list[str]:
    """STATION_POINTS='28.47,77.50;26.85,80.95' -> geohash-5 cells around each (3x3)."""
    raw = os.environ.get("STATION_POINTS", "")
    cells = set()
    for part in filter(None, raw.split(";")):
        lat, lon = map(float, part.split(","))
        cells.update(geohash.cells_in_bbox(lat - 0.05, lon - 0.05, lat + 0.05, lon + 0.05, 5))
    return sorted(cells)


def fetch(points: list[tuple[float, float]], opener=urllib.request.urlopen) -> list[list[dict]]:
    lats = ",".join(f"{p[0]:.4f}" for p in points)
    lons = ",".join(f"{p[1]:.4f}" for p in points)
    url = (f"{API}?latitude={lats}&longitude={lons}&hourly=visibility"
           f"&forecast_days=2&timeformat=unixtime&timezone=UTC")
    with opener(url, timeout=10) as resp:
        data = json.loads(resp.read())
    if isinstance(data, dict):
        data = [data]
    out = []
    for loc in data:
        hourly = loc.get("hourly", {})
        out.append([{"t": int(t) * 1000, "vis": float(v)}
                    for t, v in zip(hourly.get("time", []), hourly.get("visibility", []), strict=False) if v is not None])
    return out


def refresh(opener=urllib.request.urlopen) -> dict:
    store = get_store()
    cells = sorted(set(store.active_cells()) | set(station_cells()))
    done, failed = 0, 0
    for i in range(0, len(cells), BATCH):
        chunk = cells[i:i + BATCH]
        try:
            series = fetch([geohash.center(c) for c in chunk], opener)
        except Exception as exc:  # noqa: BLE001 - one failed batch must not stop the rest
            print(json.dumps({"level": "error", "msg": "forecast batch failed", "error": str(exc)}))
            failed += len(chunk)
            continue
        for c, hourly in zip(chunk, series, strict=False):
            store.put_forecast(c, hourly, now_ms(), "open-meteo")
            done += 1
    return {"cells": len(cells), "updated": done, "failed": failed}
