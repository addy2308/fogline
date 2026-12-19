# Contributing to FogLine

Thanks for helping! FogLine is small on purpose; you can read all of it in an afternoon.

## Set up (5 minutes)
```bash
pip install -r backend/src/requirements.txt pytest ruff matplotlib
cd backend/src && python -m fogline.local_server --seed   # http://localhost:8000
cd backend && pytest -q                                   # 35 tests, ~3 s
```

## How the code is organised
| File | What it does |
|---|---|
| `visibility.py` | The estimator. Start with its docstring: it explains the physics |
| `synth.py` | Renders foggy roads with known visibility, for tests and validation |
| `planner.py` | Fog-aware stop ordering and the fog-blind baseline |
| `fogmap.py` | Aggregates readings and forecasts into the map |
| `api.py` | All request handling (shared by Lambda and the local server) |

## Rules
- Every bug fix starts with a failing test.
- Changes to `visibility.py` must keep `python scripts/validate_estimator.py && python scripts/check_validation.py` passing.
- Never add code that stores images or rider identifiers (see `docs/PRIVACY.md`).

## Good first issues
1. **Validation with real photos:** take clear road photos with a known phone height and pitch, run `scripts/validate_estimator.py --photos <dir>`, and add the table to the docs.
2. **Amazon Location route matrix:** replace `Planner.dist` with `CalculateRouteMatrix` behind a feature flag.
3. **Landscape mounts:** use the `gamma` angle from DeviceOrientation when the phone is mounted sideways.
4. **More languages:** Punjabi and Bengali alert text in `speech.py` (Polly voice permitting).
5. **Night mode research:** collect frames with headlights and document how the airlight estimate fails.
