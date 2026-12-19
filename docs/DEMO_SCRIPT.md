# Demo video script (under 3 minutes)

Record at 1080p. Use the deployed URL (or `localhost:8000`). Rehearse once; keep cursor movements slow.

| Time | Screen | Say (roughly) |
|---|---|---|
| 0:00–0:15 | Foggy road footage or the demo fog frame full screen | "Every winter, delivery riders in North India leave the station at 8 AM into fog like this. They can't see, customers get wrong ETAs, and nobody knows where the fog actually is." |
| 0:15–0:25 | Title card: FogLine | "FogLine turns the phone every rider already has into a fog sensor, and plans routes around the fog." |
| 0:25–1:05 | Rider tab on a phone (or narrow browser). Demo fog frame → Check visibility → Hindi voice plays | "The camera measures visibility in metres using the physics of fog: how contrast fades with distance along the road. 80 metres true, 84 measured. It tells the rider, in Hindi, the safe speed: stop within half of what you can see." |
| 1:05–1:20 | Camera setup → Calibrate horizon | "Pitch is the biggest error source, so riders calibrate the horizon once on a clear day. We measured this, which brings me to accuracy..." |
| 1:20–1:35 | `docs/validation.png` | "Within 7% median error from 25 to 800 metres on rendered fog, and here's how wrong it gets if pitch is off. We publish our limitations." |
| 1:35–2:15 | Station tab → "Play the morning": two riders race, fog layer changes hour by hour, counters climb | "Here's tomorrow morning, replayed. The grey rider follows the shortest route and drives straight into the fog on the highway. The orange rider does the town first and reaches the villages as the fog lifts. Same finishing time, half the dense-fog driving: 12.9 km instead of 25.7. Customers whose delivery moves get a message before they ask." |
| 2:15–2:30 | "Best time to leave" bars, then Customer tab | "It also finds the best time to leave: wait until 09:15 and there's no dense-fog driving at all. And here's what the customer sees: a new time, and the honest reason why." |
| 2:30–2:50 | Architecture diagram (README) | "All serverless on AWS: API Gateway, Lambda on Graviton, DynamoDB with 24-hour TTL, Polly, Bedrock, EventBridge, CloudFront. About $5 a month per station. No photos stored, no rider IDs." |
| 2:50–2:58 | Title card | "FogLine. Safer riders, honest ETAs." |
