# FogLine: see the fog before your riders drive into it

*Winter Hacks 2026 · built on AWS · solo*

![Replaying a fog morning: the FogLine route (orange) against the fog-blind route (grey)](screenshots/replay.gif)

## The problem
Every December and January, dense radiation fog covers the plains of North India in the early morning, exactly when last-mile delivery riders leave the station. Riders can't see the road, customers watch ETAs that no longer mean anything, and station managers plan with a city-wide forecast that says nothing about the highway stretch outside one village. Fog is patchy and changes by the minute. The people who know where it is right now are the riders already on the road.

## What FogLine does
1. **Measures visibility with the rider's phone.** Mounted on the dashboard, the camera estimates how far the rider can see, in metres, from a single frame. It works on AWS Lambda, or on the phone itself when there's no signal.
2. **Tells the rider what to do,** by voice, in Hindi or English: the fog level and the highest speed at which they can stop within half of what they can see. Below 30 m it says **pull over**, with the time the forecast says the fog will lift.
3. **Builds a live street-level fog map** from every rider's readings, layered over the hourly visibility forecast.
4. **Plans routes around the fog.** Fog lifts by late morning and lingers over open fields, so town stops go first and highway villages later.
5. **Finds the best time to leave.** It tries every start from 07:30 to 10:00 and shows the trade-off between dense-fog kilometres and finishing time.
6. **Tells customers before they ask,** with a tracking view that shows the new time, the honest reason, and the rider on the map.
7. **Briefs the station manager** each morning with a summary written by Amazon Bedrock (Nova Lite) from aggregated numbers only.
8. **Checks itself against reality.** A field-test tool measures a dashcam video on-device and compares every reading with an independent reference, such as the nearest airport's visibility report.

## How the visibility estimate works
Fog follows Koschmieder's law. A surface at distance *d* is seen through transmission *t = e^(−βd)*, and meteorological visibility is *V = 3.912/β*.

- **Transmission** comes from the dark channel of the frame, relative to the airlight (the colour of the fog itself).
- **Distance** comes from geometry. The road is a plane: a phone at height *h*, tilted down by *pitch*, sees image row *y* at slant distance *d = h / sin(pitch + atan((y − c_y)/f))*. Pitch comes from the phone's motion sensor plus a one-time horizon calibration.
- **Fit:** over the lane directly ahead, fit −ln *t* against *d*. The slope is β.

Two things I learned by testing, not assuming:
- **Road colour doesn't matter if you fit a slope with a free intercept.** Grey asphalt breaks the dark-channel assumption, but it only shifts the intercept: −ln t̃ = βd − ln(1 − j).
- **A fixed region of interest biased results by +15%.** Far rows are only a few pixels wide and roadside fields leaked in. A geometric lane mask (±2 m at each row's depth) removed the bias.

![Validation](validation.png)

**Accuracy:** median error within ±7% from 25 m to 800 m on physically rendered fog with known ground truth. About 7 ms per frame on Lambda, about 20 ms in a browser. The JavaScript port agrees with the Python one within 0.3%.

**Biggest risk, measured:** camera pitch. 1° of error shifts estimates by tens of percent. That's why calibration exists, why the map takes medians across riders, and why the field-test tool exists. Full results and limitations are in [VALIDATION.md](VALIDATION.md).

## Results (demo scenario)
A station on the edge of Greater Noida, 20 stops (12 in town, 8 in highway villages), on a fog morning:

| | Fog-blind route | FogLine route |
|---|---|---|
| Dense-fog driving (< 200 m), leaving 08:00 | 25.7 km | **12.9 km** |
| Total route time | 161.9 min | 162.1 min |
| Leaving at the recommended 09:15 instead | | **0 km**, finishing 69 min later |

The fog profile in the demo is illustrative, not measured. When deployed, the planner uses live rider readings and real forecasts.

## Architecture
![Architecture](architecture.png)

The web app is served from S3 + CloudFront, with an Amazon Location Service base map. It calls an API Gateway HTTP API backed by five Lambda functions on Graviton: estimator, fog map, planner, speech and briefing. Data lives in a DynamoDB single table partitioned by geohash, where every reading expires after 24 hours.

EventBridge Scheduler refreshes Open-Meteo visibility forecasts every 30 minutes and generates the 05:30 IST briefing with Bedrock. Amazon Polly (neural voice Kajal) speaks the alerts. Operations use CloudWatch alarms to SNS, an SQS dead-letter queue, X-Ray tracing and embedded-metric logs. Everything is in one SAM template, with 38 tests, CI with an accuracy gate, and a JS-vs-Python parity check.

## Why Amazon should care
- **Delivery promise accuracy:** ETAs that account for fog, and customers told before they ask.
- **Rider safety:** half the dense-fog driving in the demo with the same route time, a safe speed spoken at the moment it matters, and a clear instruction to stop when riding isn't safe.
- **Cost:** about $5.40 per station per month at 40 riders ([COST.md](COST.md)). No new hardware.
- **How I'd prove it:** an A/B pilot at one station on fog days, measuring on-time %, failed attempts per route, "where is my order" contacts per 1,000 packages, and safety incidents.

## Responsibility
FogLine stores no images and no rider identity, and deletes everything after 24 hours. It deliberately doesn't score riders ([ADR 0001](adr/0001-no-rider-scoring.md)). The fog map benefits every road user, not only Amazon's. Compute is minimal: no GPUs, and it scales to zero outside fog hours.

## What's next
- Real-world validation against airport visibility reports on fog mornings, using the built-in field-test tool.
- Real road distances from Amazon Location route matrices.
- Fog-aware delivery promises at checkout.
- Night-time estimation.
- The same pipeline for other road hazards: smog, monsoon waterlogging, potholes.
