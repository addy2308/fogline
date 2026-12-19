"""Spoken safety alerts with Amazon Polly (neural voice Kajal speaks en-IN and hi-IN)."""
from __future__ import annotations

import base64
import functools
import os

from .visibility import advisory_speed_kmh, band_for

BAND_HI = {"very_dense": "बहुत घना कोहरा", "dense": "घना कोहरा", "moderate": "मध्यम कोहरा",
           "shallow": "हल्का कोहरा", "clear": "साफ़ मौसम"}
BAND_EN = {"very_dense": "Very dense fog", "dense": "Dense fog", "moderate": "Moderate fog",
           "shallow": "Light fog", "clear": "Clear"}


PULL_OVER_M = 30  # below this you cannot stop within half of what you see at any useful speed


def alert_text(visibility_m: float, lift_hhmm: str | None = None) -> dict:
    b = band_for(visibility_m)
    if visibility_m < PULL_OVER_M:
        en = "Visibility is too low to ride safely. Pull over somewhere safe and switch on hazard lights."
        hi = "दृश्यता बहुत कम है, चलाना सुरक्षित नहीं। सुरक्षित जगह रुकें और हैज़र्ड लाइट चालू करें।"
        if lift_hhmm:
            en += f" Fog should lift around {lift_hhmm}."
            hi += f" कोहरा लगभग {lift_hhmm} तक छंटने की उम्मीद है।"
        return {"en": en, "hi": hi, "speedKmh": 0, "pullOver": True}
    v = int(round(visibility_m / 10) * 10) if visibility_m < 1000 else 1000
    s = advisory_speed_kmh(visibility_m)
    if b == "clear":
        return {"en": "Visibility is good. Drive safe.", "hi": "दृश्यता अच्छी है। सुरक्षित चलाएं।", "speedKmh": s}
    return {
        "en": f"{BAND_EN[b]}. Visibility about {v} metres. Keep under {s} kilometres per hour, use low beam.",
        "hi": f"{BAND_HI[b]}। दृश्यता लगभग {v} मीटर। {s} किलोमीटर प्रति घंटे से कम चलाएं, लो बीम रखें।",
        "speedKmh": s,
    }


@functools.lru_cache(maxsize=256)
def synthesize(text: str, lang: str = "hi-IN") -> dict:
    """Returns {"audioBase64", "contentType"}; cached because alerts repeat a lot."""
    import boto3

    polly = boto3.client("polly", region_name=os.environ.get("POLLY_REGION") or None)
    try:
        r = polly.synthesize_speech(Text=text, OutputFormat="mp3", VoiceId="Kajal", Engine="neural", LanguageCode=lang)
    except Exception:  # noqa: BLE001 - neural not in region -> standard voice
        r = polly.synthesize_speech(Text=text, OutputFormat="mp3", VoiceId="Aditi", LanguageCode=lang)
    return {"audioBase64": base64.b64encode(r["AudioStream"].read()).decode(), "contentType": "audio/mpeg"}
