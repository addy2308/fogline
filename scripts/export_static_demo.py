"""Record real backend responses into static JSON so the frontend can run with no server.

    python scripts/export_static_demo.py      # writes site/ (frontend + recorded API)

Every response in site/api/ was produced by the real backend code in this repo at
export time (estimator, planner, fog map, briefing). Useful for GitHub Pages or a
preview link judges can open without an AWS account.
"""
import json
import os
import shutil
import sys
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend", "src"))
os.environ.pop("TABLE_NAME", None)
os.environ["DEMO_MODE"] = "true"

from fogline import api, demo  # noqa: E402
from fogline.fogmap import IST  # noqa: E402

OUT = os.path.join(ROOT, "site")


def call(method, path, body=None, q=None):
    status, payload = api.dispatch(method, path, q or {}, json.dumps(body) if body is not None else None)
    assert status == 200, (path, payload)
    return payload


def write(name, obj):
    p = os.path.join(OUT, "api", name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as fh:
        json.dump(obj, fh, separators=(",", ":"))


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(os.path.join(ROOT, "frontend"), OUT)
    demo.seed_readings()
    demo.seed_forecast()

    frames = []
    tomorrow = (datetime.now(IST) + timedelta(days=1)).date().isoformat()
    for vis in (20, 30, 50, 80, 120, 200, 300, 400, 800):
        for seed in (1, 2, 3):
            f = call("GET", "/demo/frame", q={"vis": str(vis), "seed": str(seed)})
            raw = f["image"].split(",", 1)[1]
            r = call("POST", "/readings", {"lat": demo.DEPOT[0], "lon": demo.DEPOT[1], "image": raw, "camera": f["camera"],
                                           "at": f"{tomorrow}T07:45:00+05:30"})
            name = f"frame-{vis}-{seed}.json"
            write("frames/" + name, {**f, "reading": r})
            frames.append({"vis": vis, "seed": seed, "file": name})
    write("frames/index.json", frames)

    box = {"south": "28.33", "west": "77.40", "north": "28.58", "east": "77.68"}
    write("fogmap-0.json", call("GET", "/fogmap", q=box))
    for h in range(1, 7):
        write(f"fogmap-{h}.json", call("GET", "/fogmap", q={**box, "at": f"{tomorrow}T{6 + h:02d}:00:00+05:30"}))
    write("plan.json", call("POST", "/plan", {"demo": True}))
    deps = call("POST", "/plan/departures", {"demo": True, "from": "07:30", "to": "10:00", "stepMin": 15})
    write("departures.json", deps)
    for o in deps["options"]:
        write(f"plan-{o['startAt'][11:16].replace(':', '')}.json", call("POST", "/plan", {"demo": True, "startAt": o["startAt"]}))
    write("briefing.json", call("GET", "/briefing", q={"refresh": "1"}))
    write("health.json", {"ok": True, "recorded": True, "recordedAt": datetime.now(IST).isoformat(timespec="minutes")})

    with open(os.path.join(OUT, "config.js"), "w") as fh:
        fh.write("// Static demo: responses recorded from the real backend by scripts/export_static_demo.py\n"
                 "window.FOGLINE_CONFIG = { apiBase: 'api', recorded: true };\n")
    for f in ("sw.js", "blank.html", "manifest.webmanifest"):
        os.remove(os.path.join(OUT, f))
    idx = os.path.join(OUT, "index.html")
    html = open(idx).read().replace('  <link rel="manifest" href="manifest.webmanifest" />\n', "")
    open(idx, "w").write(html)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
