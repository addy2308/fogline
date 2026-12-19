# FogLine ❄️🌫️

**Fog-aware last-mile delivery.** A rider's phone camera measures visibility in metres, speaks a safe speed in Hindi or English, feeds a live street-level fog map, and the station plans routes that keep riders out of the densest fog, telling customers about ETA changes before they ask.

Built solo for **Winter Hacks 2026** (WeMakeDevs × AWS Builder Center).

![Replaying a fog morning: FogLine (orange) vs the fog-blind route (grey)](docs/screenshots/replay.gif)

| Overview | Rider | Customer |
|---|---|---|
| ![overview](docs/screenshots/overview.png) | ![rider](docs/screenshots/rider.png) | ![customer](docs/screenshots/customer.png) |

**Try it without AWS:** the `pages` workflow publishes a preview to GitHub Pages on every push to `main` (enable Pages → Source: GitHub Actions once). It is the real frontend with responses recorded from the real backend, and uploaded photos are measured on the device.

**Demo scenario result:** 12.8 km less dense-fog driving (25.7 → 12.9 km) for +0.2 min of route time · **Estimator:** median error within ±7% from 25 m to 800 m on rendered fog, ~7 ms per frame · **Cost:** ~$5.40 per station per month.

## Architecture

![FogLine architecture on AWS](docs/architecture.png)

All Lambdas run on Graviton (arm64), with X-Ray tracing and Embedded Metric Format metrics. Frames are never stored.

## Run it locally (2 minutes, no AWS account needed)

```bash
pip install numpy pillow
cd backend/src
python -m fogline.local_server --seed      # open http://localhost:8000
```
- **Overview:** the story, results and architecture in one screen. The ☀ / ☾ button switches dark and light themes (remembered per browser; follows the system setting by default).
- **Rider:** "Demo fog frame" (rendered fog at a known visibility) or "Upload photo" → "Check visibility now". On a phone, "Start camera" uses the real camera (needs HTTPS or localhost). If the network drops, the phone estimates on-device with `frontend/estimator.js` (a port of the Python estimator, checked to agree within 5%; in practice <0.3%).
- **Station:** "Best time to leave" tries every start time from 07:30 to 10:00 and recommends one (tap a bar to plan it). "Play the morning" races the FogLine route against the fog-blind one on the map, with the forecast layer changing hour by hour and live dense-fog kilometre counters.
- Without AWS credentials, voice falls back to the browser's speech and the briefing uses a template.

- **Customer:** what the person waiting for the parcel sees: fog-adjusted arrival time, why it moved, a live rider dot and the message they received, in English or Hindi.
- **Field test:** measure a dashcam video on-device (visibility over time), then compare every check against an independent reference (airport visibility report, known landmark) with a live error chart and CSV export.
- **Pull-over alert:** below 30 m the rider is told to stop, with the forecast time the fog should lift.

## Deploy to AWS

Prerequisites: AWS CLI v2, [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html), Python 3.12, `make`. In the Bedrock console, enable access to **Amazon Nova Lite** in your region (default region `ap-south-1`, model `apac.amazon.nova-lite-v1:0`).

```bash
ALARM_EMAIL=you@example.com ./scripts/deploy.sh
```
This builds Linux/arm64 wheels without Docker, deploys the stack, creates an Amazon Location Service API key restricted to map tiles from your CloudFront domain, uploads the frontend with the API URL and map key, and seeds demo data.

## Test

```bash
pip install pytest ruff cfn-lint matplotlib
cd backend && pytest -q                     # 38 tests
python scripts/check_js_parity.py           # on-device JS estimator vs Python (needs playwright)
cd .. && python scripts/validate_estimator.py && python scripts/check_validation.py
ruff check backend scripts && cfn-lint template.yaml
```
CI runs all of these on every push, including an accuracy gate that fails if the estimator's median error goes above 10%.

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/readings` | `{image (base64 JPEG), lat, lon, camera:{heightM,hfovDeg,pitchDeg}}` → visibility, band, confidence, safe speed, alert text |
| GET | `/fogmap?south&west&north&east[&at]` | Live rider cells (geohash-6) + forecast cells (geohash-5) |
| POST | `/plan` | `{depot, stops[], startAt}` or `{demo:true}` → fog-aware vs fog-blind plan, ETAs, customer messages |
| POST | `/plan/departures` | `{demo:true, from:"07:30", to:"10:00", stepMin:15}` → each start time's dense-fog km and finish time, plus a recommendation |
| POST | `/speech` | `{text, lang}` → Polly MP3 (base64) |
| GET | `/briefing[?refresh=1]` | Station briefing (Bedrock, template fallback) |
| GET | `/demo/frame?vis=80` · POST `/demo/seed` | Demo helpers (only when `DemoMode=true`) |

## Documents
- [PR/FAQ](docs/PRFAQ.md): working backwards from the customer
- [Validation](docs/VALIDATION.md): measured accuracy and known limitations
- [Cost model](docs/COST.md) · [Privacy](docs/PRIVACY.md) · [Runbook](docs/RUNBOOK.md) · [Scope decisions](docs/SCOPE.md)
- Decision records: [no rider scoring](docs/adr/0001-no-rider-scoring.md) · [physics, not deep learning](docs/adr/0002-physics-not-deep-learning.md) · [Lambda, not SageMaker](docs/adr/0003-lambda-not-sagemaker.md) · [geohash partitioning](docs/adr/0004-geohash-partitioning.md)
- [Leadership Principles map](docs/LP_MAP.md) · [Write-up](docs/WRITEUP.md) · [Blog post](docs/BLOG.md) · [Demo script](docs/DEMO_SCRIPT.md)

## Licence
MIT. MapLibre GL JS is vendored under its own BSD-3-Clause licence (`frontend/vendor/LICENSE.txt`). Demo addresses and readings are invented.
