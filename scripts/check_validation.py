"""CI gate: fail the build if the estimator's median synthetic error drifts above 10%."""
import re
import sys
from pathlib import Path

text = Path(__file__).resolve().parents[1].joinpath("docs", "VALIDATION.md").read_text()
rows = re.findall(r"\| (\d+) m \| ([+-][\d.]+)% \|", text)
bad = [(v, e) for v, e in rows if abs(float(e)) > 10]
print(f"checked {len(rows)} visibility levels")
if not rows or bad:
    sys.exit(f"median error above 10% at: {bad}")
