# ADR 0001: FogLine will not score rider speed or behaviour

**Status:** accepted · **Principle:** Have Backbone; Disagree and Commit · Strive to be Earth's Best Employer

## Context
Once a phone streams GPS and camera frames, the obvious next feature is a "safe driving score": flag riders who exceed the advisory speed in fog. It would make an impressive dashboard, and it would be easy.

## Decision
We do not build it. Readings carry no rider ID. The advisory speed is advice to the rider, not a rule enforced on them.

## Why
- A tool that watches riders will be switched off by riders. The fog map only works if riders *want* to run the app.
- Fog safety is a routing and scheduling problem before it is a behaviour problem. Sending riders into dense fog at 8 AM and then scoring them for it puts the blame in the wrong place.
- Less data is less to protect ([PRIVACY.md](../PRIVACY.md)).

## Consequences
We lose per-rider analytics. If the business later needs safety analytics, they should be aggregated (per station, per hour), opt-in, and designed with riders.
