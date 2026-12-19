# Runbook

Alarms go to the `AlarmTopic` SNS topic (set `ALARM_EMAIL` when deploying). Logs are structured JSON in CloudWatch Logs; custom metrics are in the `FogLine` namespace (Embedded Metric Format, no extra API calls); traces are in X-Ray.

| Metric (namespace FogLine) | Meaning |
|---|---|
| `EstimateLatencyMs` | Time to estimate visibility from one frame |
| `ReadingsIngested` | Readings stored (confidence ≥ 0.3) |
| `ReadingsRejectedLowConfidence` | Frames we could not trust: night, wrong angle, no road |
| `PlanLatencyMs` / `DenseFogKmSaved` | Planner speed and benefit per plan |
| `UnhandledErrors` | Any 500 from our code |

## estimator-errors
**Symptom:** `EstimatorErrorsAlarm`. **Check:** Logs Insights on the estimator log group: `filter level = "error" | stats count() by error`.
- `MemoryError` or timeouts: someone is sending full-resolution photos. The API caps at 1.5 MB; check the app's `grab` canvas is 480 px.
- Import errors right after a deploy: the package was built for the wrong CPU. Rebuild with `sam build` (the Makefile pins `manylinux2014_aarch64`).

## slow-estimates
**Symptom:** p95 > 1.5 s. Usually cold starts on the first fog morning. Short term, accept it. If it repeats every morning, add a scheduled warm-up at 06:45 IST or provisioned concurrency 07:00–10:00 only.

## api-5xx
Look for `UnhandledErrors` and the `requestId` returned to the client. Validation problems must come back as 400; a 500 is always our bug: add a test that reproduces it before fixing.

## scheduled-job-failed
A message in `JobsDLQ` means the forecast or briefing job failed after 2 retries.
- Forecast: Open-Meteo unreachable or rate-limited. The planner falls back to live rider readings, then (demo mode) to the illustrative profile. Re-run by invoking `ForecastJobFunction` once it recovers.
- Briefing: usually Bedrock model access not enabled in the region. The API falls back to the template briefing, so the dashboard still works. Enable model access, then `GET /briefing?refresh=1`.
After fixing, purge the DLQ so the alarm resets.

## Readings look wrong (visibility far too high or low)
1. Ask the rider to re-calibrate the horizon (Camera setup → Calibrate horizon). Pitch error is the biggest error source.
2. Compare with neighbouring riders on the fog map: one outlier rider = calibration; the whole area = real.
3. Check `diagnostics.notes` in the `/readings` response (night, too little road, no attenuation).

## Rollback
`sam deploy` is a CloudFormation change set. Roll back by deploying the previous git tag: `git checkout <tag> && ./scripts/deploy.sh`. The DynamoDB table is retained across deploys; TTL items expire on their own.
