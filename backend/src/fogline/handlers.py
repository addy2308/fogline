"""AWS Lambda entry points (API Gateway HTTP API payload v2 + EventBridge schedules)."""
from __future__ import annotations

import base64
import json
import os

from . import api

CORS_ORIGIN = os.environ.get("CORS_ORIGIN", "*")


def _http(event: dict, context=None) -> dict:
    ctx = event.get("requestContext", {}).get("http", {})
    body = event.get("body")
    if body and event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode()
    status, payload = api.dispatch(ctx.get("method", "GET"), event.get("rawPath", "/"),
                                   event.get("queryStringParameters") or {}, body)
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json", "access-control-allow-origin": CORS_ORIGIN},
        "body": json.dumps(payload),
    }


# One function per concern so each gets its own memory, timeout, IAM and alarms.
estimator = _http      # POST /readings
fogmap = _http         # GET /fogmap, GET /health
planner = _http        # POST /plan
speech = _http         # POST /speech
briefing = _http       # GET /briefing, POST /demo/seed


def forecast_job(event, context):
    result = api.run_forecast_refresh()
    print(json.dumps({"job": "forecast", **result}))
    return result


def briefing_job(event, context):
    b = api.make_briefing()
    print(json.dumps({"job": "briefing", "source": b["source"]}))
    return {"source": b["source"]}
