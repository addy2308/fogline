# ADR 0002: Physics-based estimator instead of a trained deep model

**Status:** accepted · **Principle:** Invent and Simplify · Are Right, A Lot · Frugality

## Context
The default move is to fine-tune a CNN that regresses visibility from images. That needs a labelled dataset of foggy road images with measured visibility, which we do not have and cannot collect in a 4-day hackathon. Models trained on public data also tend to learn the dataset's cameras and cities.

## Decision
Use the atmospheric scattering model directly: dark-channel transmission, road depth from ground-plane geometry (camera height + pitch from the phone's sensor), and a robust line fit of −ln t against depth. Visibility = 3.912 / β.

## Why
- Needs no training data, and works the same in Lucknow as in Ludhiana.
- Every number is explainable: we can show the fit, its R², and why a frame was rejected.
- Runs in ~10 ms in numpy on a 320 px frame. No GPU, no model hosting.
- Fitting a slope with a free intercept makes it robust to road colour (asphalt is not "dark"), a weakness of the plain dark-channel prior.

## Consequences
Accuracy depends on camera calibration (pitch especially; see VALIDATION.md). A learned model could later *refine* the physics estimate (e.g. learn a correction from METAR-labelled data), and the API would not change.
