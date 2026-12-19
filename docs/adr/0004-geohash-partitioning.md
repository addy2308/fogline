# ADR 0004: Partition readings by geohash-5, display at geohash-6

**Status:** accepted · **Principle:** Think Big · Insist on the Highest Standards

## Context
The fog map query is "all recent readings in this box". DynamoDB needs a partition key that makes that a handful of Query calls, not a Scan.

## Decision
`pk = R#<geohash5>` (~4.9 km cells), `sk = <epoch_ms>#<id>`. A station's map (≈25 km box) is ~25 Queries with a time-range condition. Readings are aggregated in memory to geohash-6 (~1.2 × 0.6 km) for display. Forecasts are stored per geohash-5, roughly the resolution of the forecast model itself.

## Why
- Query cost grows with the map area, not with the number of riders nationwide.
- Hot-partition risk is bounded: one geohash-5 cell sees at most the riders inside ~25 km² at once.
- TTL deletes readings after 24 h, so the table size stays flat.

## Consequences
A box much larger than 1° is rejected by the API. A national view would need a pre-aggregated layer (e.g. a scheduled roll-up per geohash-4).
