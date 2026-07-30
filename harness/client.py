"""Instance-agnostic IDMP REST client."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


def _extract_bearer(value: str) -> str:
    value = value.strip()
    if value.lower().startswith("bearer "):
        return value.split(" ", 1)[1].strip()
    return value


def _token_from_mcp_json(path: Path, server_name: str) -> str | None:
    if not path.is_file():
        return None
    cfg = json.loads(path.read_text(encoding="utf-8"))
    servers = cfg.get("mcpServers") or {}
    # Exact name, then case-insensitive, then first server whose key/url mentions idmp.
    entry = servers.get(server_name)
    if entry is None:
        for key, value in servers.items():
            if key.lower() == server_name.lower():
                entry = value
                break
    if entry is None:
        for key, value in servers.items():
            blob = f"{key} {json.dumps(value)}".lower()
            if "idmp" in blob:
                entry = value
                break
    if not isinstance(entry, dict):
        return None
    auth = (entry.get("headers") or {}).get("Authorization", "")
    return _extract_bearer(auth) if auth else None


def _token_from_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    for pattern in (
        r'(?im)^\s*(?:IDMP_API_KEY|token|api_key)\s*[=:]\s*["\']?([^"\'\s]+)["\']?',
        r'(?im)^\s*Authorization\s*[=:]\s*["\']?Bearer\s+([^"\'\s]+)["\']?',
    ):
        m = re.search(pattern, text)
        if m:
            return m.group(1).strip()
    return None


def load_base_url() -> str:
    from .config import resolve_base_url

    return resolve_base_url()


def load_token(*, allow_login: bool = True) -> str:
    env_key = os.environ.get("IDMP_API_KEY", "").strip()
    if env_key:
        return _extract_bearer(env_key)

    token_file = os.environ.get("IDMP_TOKEN_FILE", "").strip()
    if token_file:
        token = _token_from_file(Path(token_file).expanduser())
        if token:
            return token
        raise RuntimeError(f"No token found in IDMP_TOKEN_FILE={token_file}")

    from .config import mcp_config_path, mcp_server_name

    token = _token_from_mcp_json(mcp_config_path(), mcp_server_name())
    if token:
        return token

    if allow_login:
        user = os.environ.get("IDMP_USER", "").strip()
        password = os.environ.get("IDMP_PASSWORD", "").strip()
        if user and password:
            return login_for_token(load_base_url(), user, password)

    raise RuntimeError(
        "No IDMP credentials found. Set IDMP_API_KEY, or IDMP_USER+IDMP_PASSWORD, "
        "or IDMP_TOKEN_FILE, or a Cursor MCP entry named by IDMP_MCP_SERVER."
    )


def login_for_token(base_url: str, login_name: str, password: str) -> str:
    client = IdmpRestClient(base_url=base_url, token="", skip_auth=True)
    data = client.request(
        "POST",
        "/api/v1/users/login",
        body={"login_name": login_name, "password": password},
    )
    if isinstance(data, dict):
        for key in ("token", "accessToken", "access_token", "jwt"):
            if data.get(key):
                return str(data[key])
        nested = data.get("data")
        if isinstance(nested, dict):
            for key in ("token", "accessToken", "access_token", "jwt"):
                if nested.get(key):
                    return str(nested[key])
    raise RuntimeError("Login succeeded but no token field was found in the response.")


class IdmpRestClient:
    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        *,
        skip_auth: bool = False,
    ) -> None:
        self.base_url = (base_url or load_base_url()).rstrip("/")
        self.timeout = float(os.environ.get("IDMP_REQUEST_TIMEOUT", "30"))
        if skip_auth:
            self.token = token or ""
        else:
            self.token = token if token is not None else load_token()

    def request(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, Any] | None = None,
        body: Any = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        if query:
            url = f"{url}?{urllib.parse.urlencode({k: v for k, v in query.items() if v is not None})}"
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(
            url,
            data=data,
            method=method.upper(),
            headers=headers,
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
                if not raw:
                    return {"_status": resp.status, "_empty": True}
                try:
                    return json.loads(raw)
                except json.JSONDecodeError:
                    return {
                        "_status": resp.status,
                        "_raw": raw.decode("utf-8", "replace")[:500],
                    }
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"HTTP {exc.code} {method} {path}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"Cannot reach IDMP at {self.base_url} ({exc.reason}). "
                "Check IDMP_URL and network access."
            ) from exc
