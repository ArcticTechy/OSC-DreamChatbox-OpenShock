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
