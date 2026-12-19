"""Demo scenario: a delivery station on the edge of Greater Noida on a fog morning.

All addresses, customers and readings here are invented for demonstration.
"""
from __future__ import annotations

import math
import random
import uuid

from . import geohash
from .fogmap import demo_profile
from .planner import Stop, next_morning_ms
from .store import get_store, now_ms

TOWN = (28.4744, 77.5040)
DEPOT = (28.4560, 77.5260)   # station on the south-east edge of town


def _offset(lat, lon, km_n, km_e):
    return lat + km_n / 110.574, lon + km_e / (111.320 * math.cos(math.radians(lat)))


def demo_stops() -> list[Stop]:
    rng = random.Random(7)
    stops = []
    # 12 doorsteps in the town core
    for i in range(12):
        ang = rng.uniform(0, 2 * math.pi)
        r = rng.uniform(0.3, 2.2)
        lat, lon = _offset(*TOWN, r * math.sin(ang), r * math.cos(ang))
        sector = f"{rng.choice(['Alpha', 'Beta', 'Gamma', 'Delta'])}-{rng.randint(1, 3)}"
        stops.append(Stop(f"T{i + 1:02d}", lat, lon, f"Sector {sector}, house {rng.randint(10, 400)}"))
    # 8 doorsteps in villages along the state highway to the south-east
    villages = ["Rampur", "Salarpur", "Kherli", "Bhatta", "Sirsa", "Dhoom", "Chhapraula", "Badalpur"]
    for i, name in enumerate(villages):
        d = 3.0 + i * 0.9
        lat, lon = _offset(*DEPOT, -d * 0.55 + rng.uniform(-0.3, 0.3), d * 0.85 + rng.uniform(-0.3, 0.3))
        stops.append(Stop(f"V{i + 1:02d}", lat, lon, f"{name} village (demo)"))
    return stops


def seed_readings(n_drivers: int = 6, minutes: int = 30) -> int:
    """Pretend riders have been driving for the last half hour on a fog morning.

    Readings are timestamped "now" (so the live map shows them whatever time you
    demo at) but their values come from the demo profile at 07:45 IST.
    """
    store = get_store()
    rng = random.Random(42)
    t_now = now_ms()
    morning = next_morning_ms(7, 45)
    count = 0
    for _ in range(n_drivers):
        lat, lon = _offset(*DEPOT, rng.uniform(-6, 4), rng.uniform(-4, 8))
        for k in range(minutes // 2):
            ts = t_now - (minutes - 2 * k) * 60000
            lat, lon = _offset(lat, lon, rng.uniform(-0.4, 0.4), rng.uniform(-0.4, 0.4))
            true_v = demo_profile(lat, lon, morning)
            est = true_v * math.exp(rng.gauss(0, 0.15))
            store.put_reading({
                "id": uuid.uuid4().hex[:12], "ts": ts, "lat": round(lat, 5), "lon": round(lon, 5),
                "gh5": geohash.encode(lat, lon, 5), "gh6": geohash.encode(lat, lon, 6),
                "visibilityM": round(est, 1), "confidence": round(rng.uniform(0.6, 0.98), 2),
                "band": "", "source": "demo",
            })
            count += 1
    return count


def seed_forecast(start_ms: int | None = None) -> int:
    store = get_store()
    t0 = (start_ms or now_ms()) // 3600000 * 3600000 - 6 * 3600000
    cells = geohash.cells_in_bbox(DEPOT[0] - 0.12, DEPOT[1] - 0.12, DEPOT[0] + 0.12, DEPOT[1] + 0.15, 5)
    for c in cells:
        lat, lon = geohash.center(c)
        hourly = [{"t": t0 + h * 3600000, "vis": round(demo_profile(lat, lon, t0 + h * 3600000))} for h in range(48)]
        store.put_forecast(c, hourly, now_ms(), "demo-profile")
    return len(cells)
