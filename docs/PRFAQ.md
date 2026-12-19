# PR/FAQ: FogLine

*Working backwards: the press release and FAQ define what to build from the customer's point of view. Update it whenever the product changes.*

## Press release

**FogLine turns every delivery rider's phone into a fog sensor, so deliveries in North India stay on time and riders stay safe through the winter**

*Greater Noida, December 2026 (hypothetical launch).* Every winter, dense fog settles over the Indo-Gangetic plain in the early morning. Delivery riders set out at 8 AM on roads where they can see a few dozen metres, customers watch an ETA that no longer means anything, and station managers decide routes using a city-level weather app that says nothing about the highway stretch outside one village.

FogLine fixes this with the phone the rider already has. Mounted on the dashboard, the phone's camera measures how far the rider can actually see, in metres, using the physics of how fog scatters light. If visibility drops, FogLine tells the rider in Hindi or English: *"Dense fog. Visibility about 60 metres. Keep under 25 km/h, use low beam."* Every reading becomes a point on a live street-level fog map for the station.

The station uses that map, plus the hourly forecast, to plan routes around the fog. Fog usually lifts by late morning and is thicker in open country than in town, so FogLine plans town stops first and highway villages later. In our demo scenario this cuts dense-fog driving from 25.7 km to 12.9 km for the same total route time. Customers whose delivery will be later get a message before they need to ask.

"I used to just tell the boys to go slow," said a (hypothetical) station manager. "Now I can see where the fog is, and the route already avoids the worst of it."

FogLine stores no photos and no rider identity. It runs serverless on AWS for about $5 a month per station.

## FAQ: customers

**Who is the customer?** Two of them. The **rider**, who needs to get home safe, and the **package recipient**, who needs an ETA they can trust. The station manager is the operator.

**What does the rider have to do?** Mount the phone upright, calibrate the horizon once on a clear day (drag a line), and drive. Voice alerts are hands-free.

**Is this tracking me?** No. Frames are analysed and discarded. A reading stores location, visibility and confidence for 24 hours, with no rider ID. FogLine deliberately does not score rider speed (see [ADR 0001](adr/0001-no-rider-scoring.md)).

**Why not just use a weather app?** City forecasts are kilometres wide and hourly. Fog is patchy and changes in minutes. FogLine gets street-level, minute-level readings from the people already on the road, and uses the forecast only where no rider has been recently.

## FAQ: internal

**How accurate is it?** On physically rendered fog with known ground truth, median error is within ±7% from 25 m to 800 m ([VALIDATION.md](VALIDATION.md)). The dominant real-world risk is camera pitch: 1° of error moves the estimate by tens of percent. This is why we built horizon calibration and take the median across riders. Real-world validation against airport METAR visibility is the next step.

**How do we know it works for the business?** Pilot at one station with an A/B split of routes on fog days. Measure on-time % on fog days vs clear days, failed delivery attempts per route, "where is my order" contacts per 1,000 packages, and safety incidents. We have not run this pilot; these are the metrics we would commit to.

**What does it cost?** About $5.40 per station per month at 40 riders and 20 fog days ([COST.md](COST.md)). No new hardware.

**What would it take to scale nationally?** The architecture is per-request serverless and partitioned by geohash, so stations are independent. The main work is the rider app rollout, calibration UX, and plugging the planner into the existing routing system instead of replacing it.

**What are we not doing?** Not replacing the routing engine. Not scoring riders. Not storing images. Not night-time estimation (headlights break the model; we flag those frames).

**What is the biggest risk?** Calibration drift when a phone mount moves. Mitigations: sensor pitch from the phone's accelerometer plus a stored offset, confidence scores, and cross-rider medians. If this proves insufficient, a fixed dashcam mount is the fallback.
