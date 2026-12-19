"""Morning shift briefing for the station manager, written by Amazon Bedrock (Nova).

The model gets only aggregated numbers (no images, no driver identities) and is
told to stick to them. If Bedrock is unavailable we fall back to a template, so
the dashboard never shows an empty panel.
"""
from __future__ import annotations

import json
import os
import re

from .fogmap import IST
from .visibility import advisory_speed_kmh

MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "apac.amazon.nova-lite-v1:0")

SYSTEM = (
    "You write a 5-bullet morning safety briefing for an Amazon last-mile delivery station manager in North India "
    "during fog season. Use only the numbers given. Plain English, one short sentence per bullet, no headers. "
    "Start every bullet with '• ' and never label them (no 'Bullet 1:'). In order, cover: conditions now; "
    "when fog is expected to lift; routing advice; a rider safety reminder with the advisory speed; customer communication."
)


def facts(fogmap: dict, plan: dict | None, forecast_lift_hour: int | None) -> dict:
    live = fogmap.get("liveCells", [])
    worst = min((c["visibilityM"] for c in live), default=None)
    dense = sum(1 for c in live if c["visibilityM"] < 200)
    f = {
        "liveCells": len(live), "denseCells": dense, "worstVisibilityM": worst,
        "advisorySpeedKmhAtWorst": advisory_speed_kmh(worst) if worst else None,
        "fogExpectedToLiftAroundHourIST": forecast_lift_hour,
    }
    if plan:
        f.update({
            "denseFogKmSaved": plan["comparison"]["denseFogKmSaved"],
            "extraMinutes": plan["comparison"]["extraMinutes"],
            "customersToNotify": len([u for u in plan["customerUpdates"] if u["deltaMin"] > 0]),
        })
    return f


def lift_hour(fc_hourly: list[dict] | None, threshold_m: int = 500) -> int | None:
    from datetime import datetime

    if not fc_hourly:
        return None
    for h in sorted(fc_hourly, key=lambda x: x["t"]):
        dt = datetime.fromtimestamp(h["t"] / 1000, IST)
        if 6 <= dt.hour <= 14 and h["vis"] >= threshold_m:
            return dt.hour
    return None


def template(f: dict) -> str:
    lines = []
    if f.get("worstVisibilityM") is not None:
        lines.append(f"• Riders are reporting visibility as low as {f['worstVisibilityM']} m; "
                     f"{f['denseCells']} of {f['liveCells']} reporting areas are in dense fog (<200 m).")
    else:
        lines.append("• No rider readings yet this morning; using the forecast only.")
    if f.get("fogExpectedToLiftAroundHourIST") is not None:
        lines.append(f"• Forecast: fog lifts to 500 m+ around {f['fogExpectedToLiftAroundHourIST']}:00 IST.")
    if "denseFogKmSaved" in f:
        lines.append(f"• Fog-aware routing cuts {f['denseFogKmSaved']} km of dense-fog driving "
                     f"for {f['extraMinutes']:+} min on the route. Do town stops first, highway villages later.")
    if f.get("advisorySpeedKmhAtWorst"):
        lines.append(f"• In the worst areas keep under {f['advisorySpeedKmhAtWorst']} km/h, low beam, hazard lights when stopped.")
    if "customersToNotify" in f:
        lines.append(f"• {f['customersToNotify']} customers will get a proactive later-ETA message before they have to ask.")
    return "\n".join(lines)


def generate(f: dict, client=None) -> dict:
    try:
        import boto3

        client = client or boto3.client("bedrock-runtime")
        resp = client.converse(
            modelId=MODEL_ID,
            system=[{"text": SYSTEM}],
            messages=[{"role": "user", "content": [{"text": "Facts (JSON):\n" + json.dumps(f)}]}],
            inferenceConfig={"maxTokens": 400, "temperature": 0.2},
        )
        text = resp["output"]["message"]["content"][0]["text"].strip()
        # models sometimes echo the outline ("Bullet 1:", "- **Conditions:**"); normalise to plain bullets
        text = re.sub(r"(?im)^\s*(?:[-*•]\s*)?(?:\*\*)?bullet\s*\d+\s*:?(?:\*\*)?\s*", "• ", text)
        text = re.sub(r"(?m)^\s*[-*]\s+", "• ", text)
        return {"text": text, "source": f"bedrock:{MODEL_ID}", "facts": f}
    except Exception as exc:  # noqa: BLE001
        return {"text": template(f), "source": "template", "facts": f, "fallbackReason": type(exc).__name__}
