"""Check the on-device JS estimator agrees with the Python estimator on the same frames.

    pip install playwright && python -m playwright install chromium
    python scripts/check_js_parity.py
"""
import base64
import json
import os
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend", "src"))
from fogline.synth import apply_fog, clear_scene  # noqa: E402
from fogline.visibility import CameraModel, estimate_visibility  # noqa: E402

TOL = 0.05  # 5% between implementations (resampling differs slightly)


def main():
    from playwright.sync_api import sync_playwright

    cases = []
    for seed in (1, 2):
        J, d = clear_scene(seed=seed)
        for v in (30, 80, 200, 500):
            jpg = apply_fog(J, d, v, seed=seed)
            py = estimate_visibility(jpg, CameraModel()).visibility_m
            cases.append({"true": v, "py": py, "img": "data:image/jpeg;base64," + base64.b64encode(jpg).decode()})

    srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=os.path.join(ROOT, "frontend")))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        exe = os.environ.get("CHROME_PATH")
        b = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
        pg = b.new_page()
        pg.goto(f"http://127.0.0.1:{srv.server_port}/blank.html")
        js = pg.evaluate("""async (cases) => {
          const m = await import('./estimator.js');
          const out = [];
          for (const c of cases) {
            const img = new Image(); img.src = c.img; await img.decode();
            out.push(m.estimate(m.toPixels(img)).visibilityM);
          }
          return out;
        }""", cases)
        b.close()
    srv.shutdown()
    worst = 0.0
    for c, j in zip(cases, js, strict=True):
        diff = abs(j - c["py"]) / c["py"]
        worst = max(worst, diff)
        print(f"true {c['true']:>4} m   python {c['py']:>7.1f}   js {j:>7.1f}   diff {100 * diff:4.1f}%")
    print(json.dumps({"worstDiffPct": round(100 * worst, 2)}))
    if worst > TOL:
        sys.exit(f"JS and Python estimators disagree by {100 * worst:.1f}% (> {100 * TOL:.0f}%)")


if __name__ == "__main__":
    main()
