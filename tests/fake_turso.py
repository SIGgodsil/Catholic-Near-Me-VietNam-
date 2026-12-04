"""Turso giả để test: nhận yêu cầu Hrana qua HTTP (POST /v2/pipeline) và chạy trên SQLite trong bộ nhớ."""
import base64
import json
import sqlite3

import httpx

URL = "libsql://thu-nghiem.turso.io"
TOKEN = "token-thu"


def _arg(v: dict):
    kind = v["type"]
    if kind == "null":
        return None
    if kind == "integer":
        return int(v["value"])
    if kind == "float":
        return float(v["value"])
    if kind == "blob":
        return base64.b64decode(v["base64"])
    return v["value"]


def _cell(v) -> dict:
    if v is None:
        return {"type": "null"}
    if isinstance(v, int):
        return {"type": "integer", "value": str(v)}
    if isinstance(v, float):
        return {"type": "float", "value": v}
    return {"type": "text", "value": v}


class FakeTurso:
    def __init__(self):
        self.con = sqlite3.connect(":memory:", isolation_level=None, check_same_thread=False)
        self.requests = 0

    def _execute(self, stmt: dict) -> dict:
        cur = self.con.execute(stmt["sql"], [_arg(a) for a in stmt.get("args", [])])
        cols = [{"name": d[0]} for d in cur.description or []]
        rows = [[_cell(v) for v in row] for row in cur.fetchall()]
        return {"cols": cols, "rows": rows, "affected_row_count": cur.rowcount,
                "last_insert_rowid": str(cur.lastrowid) if cur.lastrowid else None}

    def _ok(self, cond: dict | None, results: list, errors: list) -> bool:
        if cond is None:
            return True
        if cond["type"] == "ok":
            return results[cond["step"]] is not None
        if cond["type"] == "not":
            return not self._ok(cond["cond"], results, errors)
        raise ValueError(cond)

    def _batch(self, steps: list[dict]) -> dict:
        results, errors = [], []
        for step in steps:
            if not self._ok(step.get("condition"), results, errors):
                results.append(None)
                errors.append(None)
                continue
            try:
                results.append(self._execute(step["stmt"]))
                errors.append(None)
            except sqlite3.Error as e:
                results.append(None)
                errors.append({"message": str(e)})
        return {"step_results": results, "step_errors": errors}

    def _handle(self, req: dict) -> dict:
        try:
            if req["type"] == "execute":
                return {"type": "ok", "response": {"type": "execute", "result": self._execute(req["stmt"])}}
            if req["type"] == "batch":
                return {"type": "ok", "response": {"type": "batch", "result": self._batch(req["batch"]["steps"])}}
            return {"type": "ok", "response": {"type": "close"}}
        except sqlite3.Error as e:
            return {"type": "error", "error": {"message": str(e)}}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v2/pipeline" and request.url.scheme == "https"
        if request.headers.get("authorization") != f"Bearer {TOKEN}":
            return httpx.Response(401)
        self.requests += 1
        body = json.loads(request.content)
        return httpx.Response(200, json={"results": [self._handle(r) for r in body["requests"]]})
