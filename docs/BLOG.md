# I turned a delivery rider's phone into a fog sensor (and taught the route to wait for the fog to lift)

*A Winter Hacks 2026 build log: FogLine, serverless on AWS*

> **Images to upload with this post:** `docs/screenshots/replay.gif` (top), `docs/validation.png` (accuracy section), `docs/architecture.png` (architecture section), `docs/screenshots/customer.png` (customer section).

Every winter morning in North India, dense fog rolls over the plains at exactly the hour delivery riders leave the station. Visibility can drop to a few dozen metres. Riders are told to "go slow", customers watch an ETA that no longer means anything, and the station plans the day with a weather app that covers the whole city with one number.

I wanted to answer three questions with software:
1. How far can this rider see, right now, on this road?
2. What should they do about it?
3. Can we plan the morning so they drive through less fog in the first place?

The result is **FogLine**.

## Measuring fog with physics, not a giant model

The obvious approach is to train a neural network on foggy road photos labelled with visibility. I didn't have that dataset, and in four days I couldn't collect one. So I went back to the physics.

Fog scatters light, so the further away something is, the more it fades into the grey of the fog itself. Koschmieder's law says a surface at distance *d* reaches the camera with transmission *t = e^(−βd)*, and the visibility a weather station would report is *3.912 / β*. If I can measure *t* and *d* for many points, β is just a slope.

- **t:** the "dark channel prior", a classic trick from image dehazing, gives transmission per pixel once you know the colour of the fog.
- **d:** this is where a delivery app has an unfair advantage. The phone is on a dashboard at a known height, looking down a flat road. Every row of the image is a known distance away, from basic trigonometry. The phone's motion sensor gives the tilt.
- **Fit:** take the lane directly ahead, compute the median transmission per row, and fit −ln *t* against distance with a robust line fit. The slope is β; the visibility follows.

My favourite detail: the dark-channel prior assumes surfaces are "dark", and grey asphalt isn't. But the error it causes is constant, so it only shifts the intercept of the line, not the slope. Fitting a slope *with* a free intercept makes road colour irrelevant.

### Testing it honestly

I couldn't wait for fog, so I wrote a renderer that draws a road with physically correct fog at a **known** visibility, then measured the estimator against it.

The first version was 15% too optimistic everywhere. The cause: far rows of the image are only a few pixels wide, and roadside fields were leaking into my fixed region of interest. Switching to a lane mask computed from geometry fixed it. The median error is now within ±7% from 25 m to 800 m, at about 7 ms per frame.

The more important finding was the weakness: if the phone's tilt is off by just 1°, the estimate moves by tens of percent. So I published that chart rather than hiding it, added a one-time "drag the line to the horizon" calibration, and built a field-test tool that compares readings against an independent reference on real fog.

*(validation.png here)*

## From a number to a decision

A visibility number only matters if it changes what someone does.

**For the rider:** FogLine speaks, in Hindi or English, the fog level and the highest speed at which they could stop within half of what they can see. Below 30 m it says plainly: pull over, hazard lights on, fog should lift around 10:15.

**For the station:** every reading lands on a live fog map, layered with the hourly forecast from Open-Meteo. Then the planner does something a normal route optimiser doesn't. Fog lifts by late morning and lingers over open fields, so it searches for a stop order that minimises kilometres driven in dense fog, not just distance. In my demo scenario (20 stops, 12 in town and 8 in highway villages) that halves dense-fog driving, from 25.7 km to 12.9 km, for the same total route time.

It also asks a question I hadn't thought of at the start: **when should we leave?** Trying every start from 07:30 to 10:00 shows the trade-off on one chart. Leaving at 09:15 instead of 08:00 removes dense-fog driving entirely, at the cost of finishing 69 minutes later. That's a decision for a human, so FogLine shows the numbers instead of making it.

*(replay.gif here)*

**For the customer:** a tracking view shows the new arrival time and the honest reason ("dense fog over your area; your rider is delivering in town first and will reach you as it lifts"), with the rider moving on a map. The message goes out before they need to ask.

*(customer.png here)*

## Built on AWS, serverless end to end

*(architecture.png here)*

- **API Gateway + Lambda (Graviton):** five small functions. The estimator is plain numpy on a 320-pixel frame, so it needs no GPU and no SageMaker endpoint, and it costs nothing outside fog hours.
- **DynamoDB:** one table, partitioned by geohash so a station's map is a handful of queries. Every reading expires after 24 hours.
- **Amazon Polly** speaks the alerts; **Amazon Bedrock** (Nova Lite) writes the morning briefing from aggregated numbers only.
- **EventBridge Scheduler** refreshes forecasts every 30 minutes; failures land in an **SQS** dead-letter queue with a **CloudWatch** alarm.
- **Amazon Location Service** draws the base map; **CloudFront + S3** serve the app.
- Everything is in **one SAM template**, about $5.40 per station per month at 40 riders.

The estimator also runs in the browser (a JavaScript port that agrees with the Python one within 0.3%), so riders still get readings in a dead zone.

## Decisions I'm glad I wrote down

- **No rider scoring.** Once you have GPS and a camera, a "safe driving score" is one afternoon away. I didn't build it. A tool that watches riders gets switched off by riders, and fog safety starts with *when and where* we send them.
- **No photos stored.** Frames are analysed in memory and discarded. Less data, less to protect, and no face-blurring pipeline to build.
- **Physics before deep learning.** No dataset needed, every number is explainable, and a learned model can refine it later without changing the API.

## What I learned

- **Measure before you believe.** Both of my biggest improvements came from tests that disagreed with my assumptions.
- **Publish your weaknesses.** The pitch-sensitivity chart made the project more credible, not less.
- **The interesting optimisation is often "when", not "where".** The best-departure chart was the feature I didn't plan and like most.

## What's next
Field validation on real fog mornings against airport visibility reports, real road distances from Amazon Location, fog-aware delivery promises at checkout, and the same "phone as road sensor" pipeline for smog, waterlogging and potholes.

*Code: github.com/addy2308/fogline*
