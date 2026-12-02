"""Shocker plugin for OSC-DreamChatbox – OpenShock only (rebuild).

Real-time via SignalR user hub (/1/hubs/user).
No log polling — Log events are pushed the moment a shock happens.

Placeholders: {shocker}, {shocker_last}, {shocker_by}, …
Optional live event: temporarily replaces the whole chatbox via on_text().
"""

# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import json
import ssl
import threading
import time
import urllib.error
import urllib.request
import http.client
from typing import Any, Optional

_api = None
_lock = threading.Lock()

_state: dict[str, Any] = {
    "status": "not configured",
    "last": "",
    "intensity": None,
    "duration": "",
    "type": "",
    "device": "",
    "shocker_id": "",
    "by": "",
    "error": "",
    "shockers": [],
    "last_ok_at": 0.0,
    "last_log_id": None,
    "event_until": 0.0,
    "event_line": "",
    "signalr_connected": False,
}

_stop = threading.Event()
_signalr_thread: Optional[threading.Thread] = None

_OS_UA = "OSC-DreamChatbox-Shocker/2.4"
PLUGIN_NAME = "Shocker"
_TYPE_MAP = {0: "Stop", 1: "Shock", 2: "Vibrate", 3: "Sound"}


def _log(msg: str) -> None:
    if _api is not None:
        try:
            _api.log(f"[shocker] {msg}")
        except Exception:
            pass


def _set_status(text: str, error: str = "") -> None:
    with _lock:
        _state["status"] = text
        _state["error"] = error
    if _api is not None and _api.supports("api.set"):
        try:
            _api.set("status_label", text if not error else f"{text}: {error}")
        except Exception:
            pass


def _set_live_status(text: str) -> None:
    """Update the live connection indicator."""
    if _api is not None and _api.supports("api.set"):
        try:
            _api.set("os_live_status", text)
        except Exception:
            pass


def _http_json(method, url, headers, body=None, timeout=8.0):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            code = resp.getcode()
            if not raw:
                return code, None
            try:
                return code, json.loads(raw.decode("utf-8"))
            except Exception:
                return code, raw.decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode("utf-8", errors="replace")
        except Exception:
            detail = str(e)
        raise RuntimeError(f"HTTP {e.code}: {detail[:200]}") from e
    except Exception as e:
        raise RuntimeError(str(e)) from e
