"""Persistence. One DynamoDB table (single-table design), or memory for local dev/tests.

Item layout (pk / sk):
  R#<geohash5>   <epoch_ms>#<id>   one visibility reading      TTL 24 h
  ACTIVE         <geohash5>        cell seen in last 24 h        TTL 24 h
  F#<geohash5>   LATEST            hourly visibility forecast    TTL 48 h
  BRIEF          LATEST            latest station briefing       TTL 7 d

Privacy: readings hold location, visibility and confidence only. No image,
no driver id, no vehicle id. Everything expires on its own via TTL.
"""
from __future__ import annotations

import json
import os
import threading
import time
from decimal import Decimal
from typing import Any

DAY = 86400


def now_ms() -> int:
    return int(time.time() * 1000)


def _to_ddb(v: Any) -> Any:
    if isinstance(v, float):
        return Decimal(str(round(v, 6)))
    if isinstance(v, dict):
        return {k: _to_ddb(x) for k, x in v.items() if x is not None}
    if isinstance(v, (list, tuple)):
        return [_to_ddb(x) for x in v]
    return v


def _from_ddb(v: Any) -> Any:
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    if isinstance(v, dict):
        return {k: _from_ddb(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_from_ddb(x) for x in v]
    return v


class MemoryStore:
    def __init__(self):
        self.items: dict[tuple[str, str], dict] = {}
        self.lock = threading.Lock()

    def _put(self, item: dict):
        with self.lock:
            self.items[(item["pk"], item["sk"])] = json.loads(json.dumps(item))

    def _query(self, pk: str, sk_from: str | None = None) -> list[dict]:
        t = time.time()
        with self.lock:
            out = [v for (p, s), v in self.items.items()
                   if p == pk and (sk_from is None or s >= sk_from) and v.get("expiresAt", t + 1) > t]
        return sorted(out, key=lambda x: x["sk"])

    def _get(self, pk: str, sk: str) -> dict | None:
        v = self.items.get((pk, sk))
        if v and v.get("expiresAt", time.time() + 1) > time.time():
            return v
        return None

    # --- shared API (same for DynamoStore) ---
    def put_reading(self, r: dict) -> None:
        self._put(_reading_item(r))
        self._put({"pk": "ACTIVE", "sk": r["gh5"], "lastSeen": r["ts"], "expiresAt": int(time.time()) + DAY})

    def query_readings(self, gh5: str, since_ms: int) -> list[dict]:
        return [_strip(x) for x in self._query(f"R#{gh5}", f"{since_ms:013d}")]

    def active_cells(self) -> list[str]:
        return [x["sk"] for x in self._query("ACTIVE")]

    def put_forecast(self, gh5: str, hourly: list[dict], fetched_ms: int, source: str) -> None:
        self._put({"pk": f"F#{gh5}", "sk": "LATEST", "hourly": hourly, "fetchedAt": fetched_ms,
                   "source": source, "expiresAt": int(time.time()) + 2 * DAY})

    def get_forecast(self, gh5: str) -> dict | None:
        v = self._get(f"F#{gh5}", "LATEST")
        return _strip(v) if v else None

    def put_briefing(self, b: dict) -> None:
        self._put({"pk": "BRIEF", "sk": "LATEST", **b, "expiresAt": int(time.time()) + 7 * DAY})

    def get_briefing(self) -> dict | None:
        v = self._get("BRIEF", "LATEST")
        return _strip(v) if v else None


class DynamoStore(MemoryStore):
    def __init__(self, table_name: str):
        import boto3  # available in the Lambda runtime

        self.table = boto3.resource("dynamodb").Table(table_name)

    def _put(self, item: dict):
        self.table.put_item(Item=_to_ddb(item))

    def _query(self, pk: str, sk_from: str | None = None) -> list[dict]:
        from boto3.dynamodb.conditions import Key

        cond = Key("pk").eq(pk)
        if sk_from is not None:
            cond = cond & Key("sk").gte(sk_from)
        items, kw = [], {"KeyConditionExpression": cond}
        t = time.time()
        while True:
            resp = self.table.query(**kw)
            # TTL deletion is lazy (can lag), so filter expired items ourselves
            items += [x for x in resp.get("Items", []) if float(x.get("expiresAt", t + 1)) > t]
            if "LastEvaluatedKey" not in resp:
                break
            kw["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
        return [_from_ddb(x) for x in items]

    def _get(self, pk: str, sk: str) -> dict | None:
        v = self.table.get_item(Key={"pk": pk, "sk": sk}).get("Item")
        if v and float(v.get("expiresAt", time.time() + 1)) > time.time():
            return _from_ddb(v)
        return None


def _reading_item(r: dict) -> dict:
    return {
        "pk": f"R#{r['gh5']}",
        "sk": f"{r['ts']:013d}#{r['id']}",
        **r,
        "expiresAt": int(r["ts"] / 1000) + DAY,
    }


def _strip(x: dict) -> dict:
    return {k: v for k, v in x.items() if k not in ("pk", "sk", "expiresAt")}


_store = None


def get_store():
    global _store
    if _store is None:
        table = os.environ.get("TABLE_NAME")
        _store = DynamoStore(table) if table else MemoryStore()
    return _store


def set_store(s) -> None:
    global _store
    _store = s
