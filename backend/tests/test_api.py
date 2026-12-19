import base64
import json

from fogline import api, forecast, geohash
from fogline.synth import apply_fog, clear_scene


def frame(v=80):
    J, d = clear_scene(seed=2)
    return base64.b64encode(apply_fog(J, d, v, seed=2)).decode()


def call(method, path, body=None, q=None):
    return api.dispatch(method, path, q or {}, json.dumps(body) if body is not None else None)


def test_reading_roundtrip_reaches_fog_map(fresh_store):
    s, r = call("POST", "/readings", {"lat": 28.456, "lon": 77.526, "image": frame(80)})
    assert s == 200 and r["stored"] and r["band"] == "dense"
    assert "alert" in r and r["advisorySpeedKmh"] <= 40
    s, m = call("GET", "/fogmap", q={"south": "28.40", "west": "77.45", "north": "28.50", "east": "77.60"})
    assert s == 200 and len(m["liveCells"]) == 1
    assert m["liveCells"][0]["gh"] == geohash.encode(28.456, 77.526, 6)


def test_no_image_or_driver_id_is_persisted(fresh_store):
    call("POST", "/readings", {"lat": 28.456, "lon": 77.526, "image": frame(80), "driverId": "D-42"})
    blob = json.dumps(list(fresh_store.items.values()))
    assert "D-42" not in blob and "image" not in blob
    assert all("expiresAt" in v for v in fresh_store.items.values())


def test_validation_errors_are_400():
    assert call("POST", "/readings", {"lat": 999, "lon": 0, "image": frame()})[0] == 400
    assert call("POST", "/readings", {"lat": 1, "lon": 1, "image": "%%%"})[0] == 400
    assert call("POST", "/readings", {"lat": 1, "lon": 1, "image": base64.b64encode(b"not a jpeg").decode()})[0] == 400
    assert call("GET", "/fogmap", q={"south": "1", "west": "1", "north": "0", "east": "2"})[0] == 400
    assert call("POST", "/plan", {"depot": {"lat": 1, "lon": 1}, "stops": []})[0] == 400
    assert call("POST", "/plan", {"demo": True, "startAt": "tomorrow-ish"})[0] == 400
    assert api.dispatch("POST", "/readings", {}, "{oops")[0] == 400
    assert call("GET", "/nope")[0] == 404


def test_plan_demo_and_briefing_fallback():
    s, r = call("POST", "/plan", {"demo": True})
    assert s == 200 and r["comparison"]["denseFogKmSaved"] >= 0
    s, b = call("GET", "/briefing", q={"refresh": "1"})
    assert s == 200 and b["text"]


def test_speech_degrades_to_browser_tts_without_aws():
    s, r = call("POST", "/speech", {"text": "test", "lang": "en-IN"})
    assert s == 200 and ("audioBase64" in r or r.get("fallback") == "browser-tts")


def test_forecast_refresh_parses_open_meteo(fresh_store, monkeypatch):
    monkeypatch.setenv("STATION_POINTS", "28.456,77.526")

    class Resp:
        def __init__(self, n):
            self.n = n

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            loc = {"hourly": {"time": [1797490800, 1797494400], "visibility": [120.0, 900.0]}}
            return json.dumps([loc] * self.n).encode()

    def opener(url, timeout):
        return Resp(url.split("latitude=")[1].split("&")[0].count(",") + 1)

    out = forecast.refresh(opener)
    assert out["updated"] == out["cells"] > 0 and out["failed"] == 0
    fc = fresh_store.get_forecast(geohash.encode(28.456, 77.526, 5))
    assert fc["hourly"][0] == {"t": 1797490800000, "vis": 120.0}


def test_lambda_handler_shape():
    from fogline import handlers

    ev = {"rawPath": "/health", "requestContext": {"http": {"method": "GET"}}}
    r = handlers.fogmap(ev, None)
    assert r["statusCode"] == 200 and json.loads(r["body"])["ok"]


def test_departure_optimizer_recommends_lowest_score_and_less_fog():
    s, r = call("POST", "/plan/departures", {"demo": True, "from": "07:30", "to": "10:00", "stepMin": 30})
    assert s == 200 and len(r["options"]) == 6
    best = min(r["options"], key=lambda o: o["score"])
    assert r["recommended"] == best["startAt"]
    assert r["options"][0]["denseFogKm"] > best["denseFogKm"]  # waiting for the fog to lift pays off
    assert call("POST", "/plan/departures", {"demo": True, "from": "10:00", "to": "08:00"})[0] == 400
    assert call("POST", "/plan/departures", {"demo": True, "from": "8am"})[0] == 400


def test_pull_over_below_30_m_with_lift_time():
    s, r = call("POST", "/readings", {"lat": 28.40, "lon": 77.58, "image": frame(18), "at": "2026-12-20T07:45:00+05:30"})
    assert s == 200 and r["visibilityM"] < 30
    assert r["pullOver"] and r["advisorySpeedKmh"] == 0
    assert r["alert"]["pullOver"] and "Pull over" in r["alert"]["en"]
    assert r["liftAt"] is None or len(r["liftAt"]) == 5
    s, r = call("POST", "/readings", {"lat": 28.40, "lon": 77.58, "image": frame(120)})
    assert "pullOver" not in r and r["advisorySpeedKmh"] > 0
