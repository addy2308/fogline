# ADR 0003: Lambda (arm64) for inference instead of a SageMaker endpoint

**Status:** accepted · **Principle:** Frugality · Bias for Action

## Context
Inference is a numpy computation of ~10 ms. Traffic is extremely bursty: heavy 07:00–10:00 on fog days, near zero otherwise.

## Decision
Run the estimator in a Lambda function on Graviton (arm64), packaged with numpy + Pillow (~70 MB). All functions share one code package and are split by concern so each has its own memory, timeout, IAM policy and alarms.

## Why
- Scales to zero: no cost outside fog hours. An always-on real-time endpoint would cost more per month than our whole stack.
- Deploys in minutes with SAM; no model registry needed for a model with no weights.

## When to revisit
If we add a learned refinement model large enough that cold starts exceed the 1.5 s p95 target, move that model to SageMaker Serverless Inference or a container Lambda with provisioned concurrency during fog hours.
