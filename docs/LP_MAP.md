# Amazon Leadership Principles: where the evidence is

| # | Principle | What FogLine does | Evidence |
|---|---|---|---|
| 1 | Customer Obsession | Started from two customers, the rider (safety) and the recipient (honest ETA, with a tracking page that explains the delay). Hindi + English voice and messages | [PRFAQ.md](PRFAQ.md) |
| 2 | Ownership | Built to be operated: alarms, DLQ, structured logs, metrics, runbook, rollback | [RUNBOOK.md](RUNBOOK.md), alarms in `template.yaml` |
| 3 | Invent and Simplify | Physics instead of a data-hungry model; the rider's own phone as the sensor (it can even estimate offline, on-device); frames never stored, so no blurring pipeline needed | [ADR 0002](adr/0002-physics-not-deep-learning.md) |
| 4 | Are Right, A Lot | Measured accuracy against ground truth, published where it fails (pitch sensitivity, night, rain), and built a field-test tool to check against an independent reference on real fog | [VALIDATION.md](VALIDATION.md) |
| 5 | Learn and Be Curious | Learned atmospheric optics (Koschmieder, dark channel) and time-dependent routing in four days | [WRITEUP.md](WRITEUP.md) and the Builder Center post |
| 6 | Hire and Develop the Best | Solo build, so the aim is developing others: open source, a contributor guide and starter issues, and a write-up that teaches the method | [CONTRIBUTING.md](../CONTRIBUTING.md) |
| 7 | Insist on the Highest Standards | 38 tests, CI with lint, template validation, an accuracy gate and a JS-vs-Python parity check; a test caught a Lambda signature bug before deploy | `.github/workflows/ci.yml`, `scripts/check_validation.py` |
| 8 | Think Big | Every delivery vehicle becomes a moving road-weather sensor; same pipeline extends to smog, waterlogging, potholes | [WRITEUP.md#vision](WRITEUP.md#vision) |
| 9 | Bias for Action | Working end-to-end product in 72 hours, with cuts written down | [SCOPE.md](SCOPE.md) |
| 10 | Frugality | ~$5.40 per station per month; Graviton Lambdas, scale to zero, no GPU, no new hardware | [COST.md](COST.md) |
| 11 | Earn Trust | No frames, no rider ID, 24 h TTL, confidence shown with every number, limitations published | [PRIVACY.md](PRIVACY.md) |
| 12 | Dive Deep | Derivation of why the slope-with-intercept fit is robust to road colour; geometric lane mask fixed a +15% bias found in testing | `visibility.py` docstring, [VALIDATION.md](VALIDATION.md) |
| 13 | Have Backbone; Disagree and Commit | Refused to build rider speed scoring | [ADR 0001](adr/0001-no-rider-scoring.md) |
| 14 | Deliver Results | Demo scenario: 12.8 km less dense-fog driving for +0.2 min; 7 ms median estimate | Station dashboard, [VALIDATION.md](VALIDATION.md) |
| 15 | Strive to be Earth's Best Employer | Built for riders, not to watch them: calm spoken alerts, no scoring, safer schedule by design | [ADR 0001](adr/0001-no-rider-scoring.md) |
| 16 | Success and Scale Bring Broad Responsibility | The fog map benefits every road user; minimal data; minimal compute | [WRITEUP.md#responsibility](WRITEUP.md#responsibility) |
