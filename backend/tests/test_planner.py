from fogline.demo import DEPOT, demo_stops
from fogline.fogmap import demo_profile
from fogline.planner import Planner, Stop, next_morning_ms, plan


def vis_demo(lat, lon, t):
    return demo_profile(lat, lon, t), "demo"


def test_fog_aware_route_cuts_dense_fog_exposure_at_small_time_cost():
    r = plan(DEPOT, demo_stops(), next_morning_ms(8, 0), vis_demo, return_to_depot=True)
    assert r["comparison"]["denseFogKmSaved"] > 5
    assert r["comparison"]["extraMinutes"] < 10
    assert sorted(r["fogAware"]["order"]) == sorted(s.id for s in demo_stops())


def test_on_clear_day_fog_aware_is_never_slower():
    # With no fog the objective is pure time, so it must match or beat the distance-optimal route on time.
    clear = lambda lat, lon, t: (2000.0, "test")  # noqa: E731
    r = plan(DEPOT, demo_stops(), next_morning_ms(8, 0), clear, return_to_depot=True)
    assert r["comparison"]["denseFogKmSaved"] == 0
    assert r["comparison"]["extraMinutes"] <= 0


def test_time_windows_are_respected_when_possible():
    start = next_morning_ms(8, 0)
    stops = demo_stops()
    far = max(stops, key=lambda s: s.id)  # last village
    stops = [Stop(s.id, s.lat, s.lon, s.label, start + 30 * 60000 if s.id == far.id else None) for s in stops]
    r = plan(DEPOT, stops, start, vis_demo, return_to_depot=True)
    assert r["fogAware"]["lateMin"] <= r["baseline"]["lateMin"]


def test_evaluate_is_deterministic_and_counts_service_time():
    p = Planner(DEPOT, demo_stops()[:3], next_morning_ms(12, 0), lambda a, b, t: (2000.0, "t"))
    ev1, ev2 = p.evaluate([s.id for s in demo_stops()[:3]]), p.evaluate([s.id for s in demo_stops()[:3]])
    assert ev1.total_min == ev2.total_min
    assert ev1.total_min >= 3 * 4.0


def test_return_leg_closes_the_route_and_totals_match():
    start = next_morning_ms(8, 0)
    r = plan(DEPOT, demo_stops(), start, vis_demo, return_to_depot=True)
    for k in ("baseline", "fogAware"):
        p = r[k]
        assert p["returnLeg"]["arriveMs"] == start + round(p["totalMin"] * 60000) or abs(
            p["returnLeg"]["arriveMs"] - (start + p["totalMin"] * 60000)) < 60000
        legs_dense = sum(s["legKm"] for s in p["stops"] if s["legBand"] in ("dense", "very_dense"))
        if p["returnLeg"]["band"] in ("dense", "very_dense"):
            legs_dense += p["returnLeg"]["km"]
        assert abs(legs_dense - p["denseFogKm"]) < 0.3  # what the map animation adds up equals the KPI
