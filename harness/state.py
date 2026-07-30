"""Persistent harness state."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
STATE_PATH = DATA / "state.json"
LAST_TICK_PATH = DATA / "last_tick.json"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_state() -> dict[str, Any]:
    return {
        "created_at": utc_now(),
        "updated_at": utc_now(),
        "tick": 0,
        "cursor": 0,
        "ctx": {},
        "results": {},
        "failures": {},
        "history": [],
    }


def load_state() -> dict[str, Any]:
    DATA.mkdir(parents=True, exist_ok=True)
    if not STATE_PATH.is_file():
        state = default_state()
        save_state(state)
        return state
    return json.loads(STATE_PATH.read_text(encoding="utf-8"))


def save_state(state: dict[str, Any]) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = utc_now()
    STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")


def save_last_tick(payload: dict[str, Any]) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    LAST_TICK_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
