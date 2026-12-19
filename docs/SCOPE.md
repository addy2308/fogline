# Scope decisions (72 hours, one person)

*Bias for Action: ship the thing that proves the idea, and write down what was cut and why.*

## Shipped
- Physics-based visibility estimator + validation harness with CI accuracy gate
- Rider PWA: camera, demo fog frames, photo upload, horizon calibration, voice alerts (Polly → browser fallback), offline queue, on-device estimator
- Station "play the morning" replay, Amazon Location dark base map, GitHub Pages preview
- Live fog map (rider readings + forecast layer with time slider)
- Fog-aware route planner with fog-blind baseline, ETA updates and customer messages (EN + HI)
- Bedrock (Nova Lite) station briefing with template fallback
- Serverless infra as code (SAM), alarms, DLQ, CI, runbook, privacy, cost model

## Cut, on purpose
| Cut | Why | What it would take |
|---|---|---|
| Amazon Location route matrix (the base map *is* Amazon Location) | Haversine × 1.3 is enough to show the fog effect; a matrix call per plan adds cost and latency | Swap `Planner.dist` for `CalculateRouteMatrix`; the interface already isolates it |
| Cognito sign-in | Demo has no personal data; auth adds friction for judges | Cognito user pool + JWT authorizer on the HTTP API |
| SMS to customers | Messages are generated and shown; sending needs DLT registration in India | Amazon SNS / Pinpoint with approved templates |
| Night-time estimation | Headlights violate the uniform-airlight assumption | Separate model; meanwhile frames are flagged low-confidence |
| Real-world accuracy study | No fog-day footage with ground truth during the event | Dashcam frames + nearest airport METAR on a fog morning |
| Learned correction model | No labelled data yet | Train on METAR-labelled frames; keep physics as the prior |
