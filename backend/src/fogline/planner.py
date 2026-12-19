"""Fog-aware stop sequencing (time-dependent TSP with soft time windows).

Radiation fog is worst in the early morning and lifts by late morning, and open
country is foggier than a town core. So the *order* of stops decides how many
kilometres a rider covers in dense fog. We search for an order that minimises

    total route minutes
  + FOG_PENALTY_MIN_PER_KM * km driven in visibility < 200 m (IMD "dense")
  + LATE_PENALTY_MIN_PER_MIN * minutes past any customer time window

Travel time on each leg is time-dependent: speed = min(road speed, safe speed
for the visibility at the leg's midpoint at departure time), where the safe
speed is the stopping-distance advisory from visibility.advisory_speed_kmh.

Search: nearest-neighbour start, then 2-opt + relocate local search with full
re-evaluation (the cost is time-dependent, so classic delta tricks don't hold).
n <= ~80 stops runs well under a second in Lambda.

The fog-blind baseline is the same search with a distance-only objective,
then *evaluated* under the same fog, so the comparison is like-for-like.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .fogmap import IST, haversine_km
from .visibility import advisory_speed_kmh, band_for

ROAD_FACTOR = 1.3            # straight line -> road distance (until Amazon Location matrix is plugged in)
SERVICE_MIN = 4.0            # minutes at each doorstep
FOG_PENALTY_MIN_PER_KM = 6.0
LATE_PENALTY_MIN_PER_MIN = 3.0
DENSE_FOG_M = 200

VisFn = Callable[[float, float, int], tuple[float, str]]


@dataclass
class Stop:
    id: str
    lat: float
    lon: float
    label: str = ""
    window_end: int | None = None   # epoch ms; deliver before this
    phone_hint: str = ""            # never a real number in demos


@dataclass
class Leg:
    stop_id: str
    depart_ms: int
    arrive_ms: int
    km: float
    visibility_m: float
    vis_source: str
    speed_kmh: float


@dataclass
class Evaluation:
    order: list[str]
    legs: list[Leg] = field(default_factory=list)
    total_min: float = 0.0
    km: float = 0.0
    dense_fog_km: float = 0.0
    dense_fog_min: float = 0.0
    late_min: float = 0.0
    cost: float = 0.0


def road_speed_kmh(km: float) -> float:
    """Short hops are town streets; long hops are state highways."""
    return 20.0 if km < 2.5 else 40.0


class Planner:
    def __init__(self, depot: tuple[float, float], stops: list[Stop], start_ms: int, vis: VisFn,
                 return_to_depot: bool = False):
        self.depot = depot
        self.stops = {s.id: s for s in stops}
        self.start_ms = start_ms
        self.vis = vis
        self.ret = return_to_depot
        self._dist: dict[tuple[str, str], float] = {}
        self._vis_cache: dict[tuple[float, float, int], tuple[float, str]] = {}

    def _pt(self, sid: str) -> tuple[float, float]:
        if sid == "__depot__":
            return self.depot
        s = self.stops[sid]
        return s.lat, s.lon

    def dist(self, a: str, b: str) -> float:
        k = (a, b)
        if k not in self._dist:
            self._dist[k] = haversine_km(*self._pt(a), *self._pt(b)) * ROAD_FACTOR
        return self._dist[k]

    def _vis(self, lat, lon, t_ms) -> tuple[float, str]:
        k = (round(lat, 3), round(lon, 3), t_ms // (15 * 60000))  # 15-minute buckets
        if k not in self._vis_cache:
            self._vis_cache[k] = self.vis(lat, lon, t_ms)
        return self._vis_cache[k]

    def evaluate(self, order: list[str]) -> Evaluation:
        ev = Evaluation(order=list(order))
        t = self.start_ms
        prev = "__depot__"
        seq = list(order) + (["__depot__"] if self.ret else [])
        for sid in seq:
            km = self.dist(prev, sid)
            (la, lo), (lb, lob) = self._pt(prev), self._pt(sid)
            v, src = self._vis((la + lb) / 2, (lo + lob) / 2, t)
            speed = min(road_speed_kmh(km), float(advisory_speed_kmh(v)))
            mins = km / speed * 60
            arrive = t + int(mins * 60000)
            ev.legs.append(Leg(sid, t, arrive, km, v, src, speed))
            ev.km += km
            if v < DENSE_FOG_M:
                ev.dense_fog_km += km
                ev.dense_fog_min += mins
            if sid != "__depot__":
                we = self.stops[sid].window_end
                if we and arrive > we:
                    ev.late_min += (arrive - we) / 60000
                t = arrive + int(SERVICE_MIN * 60000)
            else:
                t = arrive
            prev = sid
        ev.total_min = (t - self.start_ms) / 60000
        ev.cost = ev.total_min + FOG_PENALTY_MIN_PER_KM * ev.dense_fog_km + LATE_PENALTY_MIN_PER_MIN * ev.late_min
        return ev

    def distance_cost(self, order: list[str]) -> float:
        prev, d = "__depot__", 0.0
        for sid in order + (["__depot__"] if self.ret else []):
            d += self.dist(prev, sid)
            prev = sid
        return d

    def _nearest_neighbour(self) -> list[str]:
        left, order, cur = set(self.stops), [], "__depot__"
        while left:
            nxt = min(left, key=lambda s: (self.dist(cur, s), s))
            order.append(nxt)
            left.remove(nxt)
            cur = nxt
        return order

    def _local_search(self, order: list[str], cost: Callable[[list[str]], float], max_rounds: int = 50) -> list[str]:
        best, best_c = order[:], cost(order)
        n = len(order)
        for _ in range(max_rounds):
            improved = False
            for i in range(n - 1):            # 2-opt
                for j in range(i + 1, n):
                    cand = best[:i] + best[i:j + 1][::-1] + best[j + 1:]
                    c = cost(cand)
                    if c < best_c - 1e-9:
                        best, best_c, improved = cand, c, True
            for i in range(n):                # relocate one stop
                for j in range(n):
                    if i == j:
                        continue
                    cand = best[:]
                    s = cand.pop(i)
                    cand.insert(j, s)
                    c = cost(cand)
                    if c < best_c - 1e-9:
                        best, best_c, improved = cand, c, True
            if not improved:
                break
        return best

    def plan_baseline(self) -> Evaluation:
        order = self._local_search(self._nearest_neighbour(), self.distance_cost)
        return self.evaluate(order)

    def plan_fog_aware(self, seed_orders: list[list[str]] | None = None) -> Evaluation:
        starts = [self._nearest_neighbour()] + (seed_orders or [])
        best = None
        for s in starts:
            o = self._local_search(s, lambda x: self.evaluate(x).cost)
            ev = self.evaluate(o)
            if best is None or ev.cost < best.cost:
                best = ev
        return best


def _iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, IST).isoformat(timespec="minutes")


def summarise(ev: Evaluation, planner: Planner) -> dict:
    stops, return_leg = [], None
    for leg in ev.legs:
        if leg.stop_id == "__depot__":
            return_leg = {"departMs": leg.depart_ms, "arriveMs": leg.arrive_ms, "km": round(leg.km, 2),
                          "visibilityM": round(leg.visibility_m), "band": band_for(leg.visibility_m)}
            continue
        s = planner.stops[leg.stop_id]
        stops.append({
            "id": s.id, "label": s.label, "lat": s.lat, "lon": s.lon,
            "eta": _iso(leg.arrive_ms), "etaMs": leg.arrive_ms, "departMs": leg.depart_ms,
            "legKm": round(leg.km, 2), "legVisibilityM": round(leg.visibility_m),
            "legBand": band_for(leg.visibility_m), "legSpeedKmh": round(leg.speed_kmh),
            "visSource": leg.vis_source,
            "late": bool(s.window_end and leg.arrive_ms > s.window_end),
        })
    return {
        "order": [x["id"] for x in stops],
        "stops": stops,
        "returnLeg": return_leg,
        "totalMin": round(ev.total_min, 1),
        "km": round(ev.km, 1),
        "denseFogKm": round(ev.dense_fog_km, 1),
        "denseFogMin": round(ev.dense_fog_min, 1),
        "lateMin": round(ev.late_min, 1),
        "finishAt": _iso(planner.start_ms + int(ev.total_min * 60000)),
    }


def customer_updates(baseline: dict, fog: dict, threshold_min: int = 20) -> list[dict]:
    """Proactive ETA messages where the fog-aware ETA differs from the fog-blind promise."""
    base = {s["id"]: s for s in baseline["stops"]}
    out = []
    for s in fog["stops"]:
        b = base.get(s["id"])
        if not b:
            continue
        delta = (s["etaMs"] - b["etaMs"]) / 60000
        if abs(delta) >= threshold_min:
            t = datetime.fromtimestamp(s["etaMs"] / 1000, IST).strftime("%I:%M %p").lstrip("0")
            msg_en = (f"Dense fog on your route this morning. For your rider's safety, your package will now "
                      f"arrive around {t}.") if delta > 0 else f"Good news: your package should arrive earlier, around {t}."
            msg_hi = (f"आज सुबह रास्ते में घना कोहरा है। राइडर की सुरक्षा के लिए आपका पैकेज लगभग {t} तक पहुंचेगा।"
                      if delta > 0 else f"खुशखबरी: आपका पैकेज जल्दी, लगभग {t} तक पहुंचेगा।")
            out.append({"id": s["id"], "label": s["label"], "deltaMin": round(delta), "newEta": s["eta"],
                        "message": {"en": msg_en, "hi": msg_hi}})
    return out


def plan(depot: tuple[float, float], stops: list[Stop], start_ms: int, vis: VisFn,
         return_to_depot: bool = False) -> dict:
    if not stops:
        raise ValueError("no stops")
    if len(stops) > 80:
        raise ValueError("max 80 stops per route")
    p = Planner(depot, stops, start_ms, vis, return_to_depot)
    base = p.plan_baseline()
    fog = p.plan_fog_aware(seed_orders=[base.order, base.order[::-1]])
    b, f = summarise(base, p), summarise(fog, p)
    return {
        "startAt": _iso(start_ms),
        "baseline": b,
        "fogAware": f,
        "comparison": {
            "denseFogKmSaved": round(b["denseFogKm"] - f["denseFogKm"], 1),
            "denseFogMinSaved": round(b["denseFogMin"] - f["denseFogMin"], 1),
            "extraMinutes": round(f["totalMin"] - b["totalMin"], 1),
            "extraKm": round(f["km"] - b["km"], 1),
            "lateMinSaved": round(b["lateMin"] - f["lateMin"], 1),
        },
        "customerUpdates": customer_updates(b, f),
        "assumptions": {
            "roadFactor": ROAD_FACTOR, "serviceMin": SERVICE_MIN,
            "fogPenaltyMinPerKm": FOG_PENALTY_MIN_PER_KM, "denseFogThresholdM": DENSE_FOG_M,
        },
    }


DELAY_COST_MIN_PER_MIN = 0.5   # a later start is not free: customers wait, the station's day shifts


def best_departure(depot: tuple[float, float], stops: list[Stop], starts_ms: list[int], vis: VisFn,
                   return_to_depot: bool = True) -> dict:
    """Try each candidate start time with the fog-aware planner and recommend one.

    score = route minutes + FOG_PENALTY * dense-fog km + LATE_PENALTY * late minutes
            + DELAY_COST * minutes after the earliest start
    """
    if not starts_ms:
        raise ValueError("no start times")
    first = min(starts_ms)
    options = []
    for s in sorted(starts_ms):
        p = Planner(depot, stops, s, vis, return_to_depot)
        ev = p.plan_fog_aware(seed_orders=[p.plan_baseline().order])
        delay = (s - first) / 60000
        score = (ev.total_min + FOG_PENALTY_MIN_PER_KM * ev.dense_fog_km
                 + LATE_PENALTY_MIN_PER_MIN * ev.late_min + DELAY_COST_MIN_PER_MIN * delay)
        options.append({
            "startAt": _iso(s), "startMs": s, "denseFogKm": round(ev.dense_fog_km, 1),
            "denseFogMin": round(ev.dense_fog_min, 1), "totalMin": round(ev.total_min, 1),
            "finishAt": _iso(s + int(ev.total_min * 60000)), "lateMin": round(ev.late_min, 1),
            "score": round(score, 1),
        })
    best = min(options, key=lambda o: o["score"])
    base = options[0]
    return {
        "options": options,
        "recommended": best["startAt"],
        "vsEarliest": {
            "denseFogKmSaved": round(base["denseFogKm"] - best["denseFogKm"], 1),
            "finishLaterMin": round((best["startMs"] + best["totalMin"] * 60000 - base["startMs"] - base["totalMin"] * 60000) / 60000, 1),
        },
        "assumptions": {"delayCostMinPerMin": DELAY_COST_MIN_PER_MIN, "fogPenaltyMinPerKm": FOG_PENALTY_MIN_PER_KM},
    }


def ms_from_iso(s: str) -> int:
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=IST)
    return int(dt.timestamp() * 1000)


def next_morning_ms(hour: int = 7, minute: int = 30) -> int:
    now = datetime.now(IST)
    t = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if t < now:
        t += timedelta(days=1)
    return int(t.timestamp() * 1000)

