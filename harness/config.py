"""Resolve IDMP connection settings for any instance."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


def mcp_config_path() -> Path:
    return Path(os.environ.get("IDMP_MCP_CONFIG", "~/.cursor/mcp.json")).expanduser()


def mcp_server_name() -> str:
    return os.environ.get("IDMP_MCP_SERVER", "tdengine-idmp")


def _mcp_entry() -> dict[str, Any] | None:
    path = mcp_config_path()
    if not path.is_file():
        return None
    cfg = json.loads(path.read_text(encoding="utf-8"))
    servers = cfg.get("mcpServers") or {}
    name = mcp_server_name()
    if name in servers and isinstance(servers[name], dict):
        return servers[name]
    for key, value in servers.items():
        if key.lower() == name.lower() and isinstance(value, dict):
            return value
    for key, value in servers.items():
        if "idmp" in key.lower() and isinstance(value, dict):
            return value
    return None


def infer_base_url_from_mcp() -> str | None:
    entry = _mcp_entry()
    if not entry:
        return None
    url = str(entry.get("url") or "").strip()
    if not url:
        return None
    # http://host:7142/api/v1/mcp/stream -> http://host:7142
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        return None
    base = f"{parsed.scheme}://{parsed.netloc}"
    # Strip /api/... suffixes if somehow present in netloc path already handled
    path = parsed.path or ""
    m = re.match(r"^(.*?)/api(?:/|$)", path)
    if m and m.group(1):
        return f"{base}{m.group(1)}".rstrip("/")
    return base.rstrip("/")


def resolve_base_url() -> str:
    url = (os.environ.get("IDMP_URL") or os.environ.get("IDMP_BASE_URL") or "").strip()
    if url:
        return url.rstrip("/")
    inferred = infer_base_url_from_mcp()
    if inferred:
        return inferred
    raise RuntimeError(
        "IDMP_URL is required (or configure a Cursor MCP server URL for IDMP). "
        "Example: export IDMP_URL=https://idmp.example.com:6042"
    )


def connection_summary() -> dict[str, Any]:
    url = None
    url_error = None
    try:
        url = resolve_base_url()
    except Exception as exc:
        url_error = str(exc)
    auth_mode = None
    if os.environ.get("IDMP_API_KEY", "").strip():
        auth_mode = "IDMP_API_KEY"
    elif os.environ.get("IDMP_TOKEN_FILE", "").strip():
        auth_mode = "IDMP_TOKEN_FILE"
    elif os.environ.get("IDMP_USER", "").strip() and os.environ.get("IDMP_PASSWORD", "").strip():
        auth_mode = "IDMP_USER/IDMP_PASSWORD"
    elif _mcp_entry() is not None:
        auth_mode = f"MCP:{mcp_server_name()}"
    return {
        "idmp_url": url,
        "idmp_url_error": url_error,
        "auth_mode": auth_mode,
        "mcp_config": str(mcp_config_path()),
        "mcp_server": mcp_server_name(),
        "batch_size": int(os.environ.get("BATCH_SIZE", "6")),
        "interval_seconds": int(os.environ.get("INTERVAL_SECONDS", "120")),
        "allow_write": os.environ.get("ALLOW_WRITE", "0") in ("1", "true", "yes"),
    }
