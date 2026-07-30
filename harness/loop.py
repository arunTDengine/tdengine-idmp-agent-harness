"""Self-sustaining probe loop over all IDMP REST/MCP functions."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any

from .client import IdmpRestClient, load_base_url, load_token
from .config import connection_summary
from .state import DATA, LAST_TICK_PATH, STATE_PATH, load_state, save_last_tick, save_state, utc_now

ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = ROOT / "catalog" / "functions.json"
LOG_DIR = ROOT / "logs"


def load_catalog() -> dict[str, Any]:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def _first_id(payload: Any) -> int | None:
    if isinstance(payload, dict):
        rows = payload.get("rows")
        if isinstance(rows, list) and rows:
            rid = rows[0].get("id")
            return int(rid) if rid is not None else None
        if "id" in payload and payload["id"] is not None:
            return int(payload["id"])
    if isinstance(payload, list) and payload:
        item = payload[0]
        if isinstance(item, dict) and item.get("id") is not None:
            return int(item["id"])
    return None


def _collect_ids(payload: Any, limit: int = 5) -> list[int]:
    ids: list[int] = []
    rows = None
    if isinstance(payload, dict):
        rows = payload.get("rows")
    elif isinstance(payload, list):
        rows = payload
    if not isinstance(rows, list):
        return ids
    for row in rows:
        if isinstance(row, dict) and row.get("id") is not None:
            ids.append(int(row["id"]))
        if len(ids) >= limit:
            break
    return ids


def refresh_context(client: IdmpRestClient, state: dict[str, Any]) -> dict[str, Any]:
    ctx = dict(state.get("ctx") or {})
    try:
        elements = client.request("GET", "/api/v1/elements", query={"limit": 20})
        ids = _collect_ids(elements)
        if ids:
            ctx["element_id"] = ids[0]
            ctx["root_element_id"] = ids[0]
            ctx["element_ids"] = ids
            # Prefer a child with attributes when available
            for eid in ids:
                attrs = client.request("GET", f"/api/v1/elements/{eid}/attributes")
                attr_ids = _collect_ids(attrs)
                if attr_ids:
                    ctx["element_id"] = eid
                    ctx["attribute_id"] = attr_ids[0]
                    ctx["attribute_ids"] = attr_ids
                    break
        try:
            full = client.request("GET", f"/api/v1/elements/{ctx['element_id']}/fullpath")
            if isinstance(full, dict):
                path = full.get("fullPath") or full.get("path") or full.get("fullpath")
                if path:
                    ctx["element_path"] = path
        except Exception:
            pass
    except Exception as exc:
        ctx["_bootstrap_error"] = str(exc)[:300]

    try:
        events = client.request("GET", "/api/v1/events", query={"limit": 5, "size": 5})
        eid = _first_id(events)
        if eid is not None:
            ctx["event_id"] = eid
    except Exception:
        pass

    try:
        eid = ctx.get("element_id")
        if eid:
            panels = client.request("GET", f"/api/v1/elements/{eid}/panels")
            pid = _first_id(panels)
            if pid is not None:
                ctx["panel_id"] = pid
            analyses = client.request("GET", f"/api/v1/elements/{eid}/analyses")
            aid = _first_id(analyses)
            if aid is not None:
                ctx["analysis_id"] = aid
    except Exception:
        pass

    state["ctx"] = ctx
    return ctx


def format_path(path: str, ctx: dict[str, Any]) -> str:
    out = path
    for key, value in ctx.items():
        out = out.replace("{" + key + "}", str(value))
    return out


def run_rest_probe(client: IdmpRestClient, fn: dict[str, Any], ctx: dict[str, Any]) -> Any:
    rest = fn.get("rest") or {}
    method = rest.get("method", "GET")
    path = format_path(rest.get("path", ""), ctx)
    if "{" in path and "}" in path:
        raise RuntimeError(f"Unresolved path template: {path}")
    query = dict(rest.get("query") or {})
    return client.request(method, path, query=query)


def should_run(fn: dict[str, Any], state: dict[str, Any], allow_write: bool) -> tuple[bool, str]:
    risk = fn.get("risk", "read")
    probe = fn.get("probe") or {}
    kind = probe.get("kind", "skip")
    if kind == "skip":
        return False, probe.get("reason", "skipped")
    if risk == "write" and not allow_write:
        return False, "write disabled"
    every_n = int(probe.get("every_n_ticks") or 1)
    if every_n > 1 and (int(state.get("tick", 0)) % every_n) != 0:
        return False, f"deferred (every {every_n} ticks)"
    for key in probe.get("skip_if_missing") or []:
        if key not in (state.get("ctx") or {}):
            return False, f"missing ctx.{key}"
    if kind == "mcp":
        # Standalone REST harness cannot invoke Cursor MCP; mark as deferred for agent ticks.
        if os.environ.get("HARNESS_MODE", "rest") == "rest" and not fn.get("rest"):
            return False, "mcp-only (agent tick)"
        if os.environ.get("HARNESS_MODE", "rest") == "rest" and probe.get("kind") == "mcp" and not fn.get("rest"):
            return False, "mcp-only (agent tick)"
    return True, "ok"


def record_result(state: dict[str, Any], fn_id: str, ok: bool, detail: Any) -> None:
    results = state.setdefault("results", {})
    failures = state.setdefault("failures", {})
    entry = {
        "ok": ok,
        "at": utc_now(),
        "detail": detail if isinstance(detail, (str, int, float, bool, type(None))) else str(detail)[:500],
    }
    results[fn_id] = entry
    if ok:
        failures.pop(fn_id, None)
    else:
        failures[fn_id] = entry


def run_tick(
    *,
    batch_size: int | None = None,
    allow_write: bool = False,
    client: IdmpRestClient | None = None,
) -> dict[str, Any]:
    catalog = load_catalog()
    functions = catalog["functions"]
    state = load_state()
    client = client or IdmpRestClient()
    batch_size = batch_size or int(os.environ.get("BATCH_SIZE", "6"))
    allow_write = allow_write or os.environ.get("ALLOW_WRITE", "0") in ("1", "true", "yes")

    refresh_context(client, state)
    state["tick"] = int(state.get("tick", 0)) + 1
    cursor = int(state.get("cursor", 0)) % max(len(functions), 1)

    tick_results: list[dict[str, Any]] = []
    attempted = 0
    scanned = 0
    n = len(functions)

    while attempted < batch_size and scanned < n:
        fn = functions[cursor]
        cursor = (cursor + 1) % n
        scanned += 1
        fn_id = fn["id"]
        ok_to_run, reason = should_run(fn, state, allow_write)
        if not ok_to_run:
            tick_results.append({"id": fn_id, "status": "skipped", "reason": reason})
            continue

        attempted += 1
        started = utc_now()
        try:
            rest = fn.get("rest")
            if rest:
                payload = run_rest_probe(client, fn, state["ctx"])
            else:
                raise RuntimeError("No REST mapping; use agent MCP tick")
            record_result(state, fn_id, True, {"started": started, "preview": str(payload)[:240]})
            # capture helpers
            for capture in fn.get("captures") or []:
                if capture == "root_element_id":
                    rid = _first_id(payload)
                    if rid is not None:
                        state["ctx"]["root_element_id"] = rid
                        state["ctx"].setdefault("element_id", rid)
                elif capture.endswith("_id"):
                    val = _first_id(payload)
                    if val is not None:
                        state["ctx"][capture] = val
                elif capture == "element_ids":
                    ids = _collect_ids(payload)
                    if ids:
                        state["ctx"]["element_ids"] = ids
            tick_results.append({"id": fn_id, "status": "ok", "preview": str(payload)[:180]})
        except Exception as exc:
            record_result(state, fn_id, False, f"{exc}")
            tick_results.append({"id": fn_id, "status": "error", "error": str(exc)[:300]})

    state["cursor"] = cursor
    history = state.setdefault("history", [])
    summary = {
        "tick": state["tick"],
        "at": utc_now(),
        "attempted": attempted,
        "ok": sum(1 for r in tick_results if r.get("status") == "ok"),
        "error": sum(1 for r in tick_results if r.get("status") == "error"),
        "skipped": sum(1 for r in tick_results if r.get("status") == "skipped"),
        "results": tick_results,
        "ctx_keys": sorted(state.get("ctx", {}).keys()),
    }
    history.append({k: summary[k] for k in ("tick", "at", "attempted", "ok", "error", "skipped")})
    state["history"] = history[-100:]
    save_state(state)
    save_last_tick(summary)

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / f"tick-{state['tick']:05d}.json"
    log_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def coverage_report(state: dict[str, Any] | None = None) -> dict[str, Any]:
    catalog = load_catalog()
    state = state or load_state()
    results = state.get("results") or {}
    total = len(catalog["functions"])
    read_fns = [f for f in catalog["functions"] if f.get("risk") == "read"]
    write_fns = [f for f in catalog["functions"] if f.get("risk") == "write"]
    ok = [fid for fid, r in results.items() if r.get("ok")]
    failed = [fid for fid, r in results.items() if not r.get("ok")]
    never = [f["id"] for f in catalog["functions"] if f["id"] not in results]
    conn = connection_summary()
    return {
        "idmp_url": conn.get("idmp_url"),
        "auth_mode": conn.get("auth_mode"),
        "total_functions": total,
        "read": len(read_fns),
        "write": len(write_fns),
        "probed_ok": len(ok),
        "probed_failed": len(failed),
        "never_probed": never,
        "ok": ok,
        "failed": failed,
        "tick": state.get("tick", 0),
        "cursor": state.get("cursor", 0),
    }


def doctor() -> dict[str, Any]:
    summary = connection_summary()
    checks: list[dict[str, Any]] = []
    ok = True
    try:
        base = load_base_url()
        checks.append({"check": "idmp_url", "ok": True, "detail": base})
    except Exception as exc:
        ok = False
        checks.append({"check": "idmp_url", "ok": False, "detail": str(exc)})
        return {"ok": False, "connection": summary, "checks": checks}

    try:
        token = load_token()
        checks.append(
            {
                "check": "credentials",
                "ok": True,
                "detail": f"{summary.get('auth_mode')} (token len={len(token)})",
            }
        )
    except Exception as exc:
        ok = False
        checks.append({"check": "credentials", "ok": False, "detail": str(exc)})
        return {"ok": False, "connection": summary, "checks": checks}

    try:
        client = IdmpRestClient()
        cfg = client.request("GET", "/api/v1/system/config")
        product = cfg.get("productTitle") if isinstance(cfg, dict) else None
        version = cfg.get("version") if isinstance(cfg, dict) else None
        checks.append(
            {
                "check": "system_config",
                "ok": True,
                "detail": {"productTitle": product, "version": version},
            }
        )
        elements = client.request("GET", "/api/v1/elements", query={"limit": 1})
        total = elements.get("total") if isinstance(elements, dict) else None
        checks.append({"check": "list_elements", "ok": True, "detail": {"total": total}})
    except Exception as exc:
        ok = False
        checks.append({"check": "api_probe", "ok": False, "detail": str(exc)[:400]})
    return {"ok": ok, "connection": summary, "checks": checks}


def reset_runtime_state() -> dict[str, Any]:
    removed = []
    for path in (STATE_PATH, LAST_TICK_PATH):
        if path.is_file():
            path.unlink()
            removed.append(str(path.relative_to(ROOT)))
    if LOG_DIR.is_dir():
        for path in LOG_DIR.glob("tick-*.json"):
            path.unlink()
            removed.append(str(path.relative_to(ROOT)))
    DATA.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    return {"removed": removed, "message": "Runtime state cleared for a fresh instance."}


def daemon_loop(interval: int, batch_size: int, allow_write: bool) -> None:
    print(f"[harness] daemon start interval={interval}s batch={batch_size}", flush=True)
    while True:
        try:
            summary = run_tick(batch_size=batch_size, allow_write=allow_write)
            print(
                f"[harness] tick={summary['tick']} ok={summary['ok']} "
                f"error={summary['error']} skipped={summary['skipped']}",
                flush=True,
            )
        except Exception:
            traceback.print_exc()
        time.sleep(interval)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="TDengine IDMP agent harness loop")
    parser.add_argument(
        "command",
        choices=["tick", "daemon", "coverage", "catalog", "doctor", "reset"],
        help="command",
    )
    parser.add_argument("--batch-size", type=int, default=None)
    parser.add_argument("--interval", type=int, default=None)
    parser.add_argument("--allow-write", action="store_true")
    args = parser.parse_args(argv)

    if args.command == "catalog":
        cat = load_catalog()
        print(json.dumps({"count": len(cat["functions"]), "ids": [f["id"] for f in cat["functions"]]}, indent=2))
        return 0
    if args.command == "coverage":
        print(json.dumps(coverage_report(), indent=2))
        return 0
    if args.command == "doctor":
        report = doctor()
        print(json.dumps(report, indent=2))
        return 0 if report.get("ok") else 1
    if args.command == "reset":
        print(json.dumps(reset_runtime_state(), indent=2))
        return 0
    if args.command == "tick":
        summary = run_tick(batch_size=args.batch_size, allow_write=args.allow_write)
        print(json.dumps(summary, indent=2))
        # Non-zero only when nothing succeeded and something failed.
        if summary["error"] and not summary["ok"]:
            return 2
        return 0
    if args.command == "daemon":
        interval = args.interval or int(os.environ.get("INTERVAL_SECONDS", "120"))
        batch = args.batch_size or int(os.environ.get("BATCH_SIZE", "6"))
        daemon_loop(interval, batch, args.allow_write)
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
