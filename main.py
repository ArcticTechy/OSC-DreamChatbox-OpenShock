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


def _max_intensity() -> int:
    if _api is None:
        return 100
    try:
        return max(1, min(100, int(_api.get("max_intensity") or 100)))
    except Exception:
        return 100


def _max_name_len() -> int:
    if _api is None:
        return 20
    try:
        return max(3, min(64, int(_api.get("max_name_len") or 20)))
    except Exception:
        return 20


def _clamp_name(name: str) -> str:
    if not name:
        return ""
    cleaned = "".join(ch for ch in name if ch.isprintable() and ch not in "\r\n\t")
    cleaned = " ".join(cleaned.split())
    limit = _max_name_len()
    if len(cleaned) > limit:
        cleaned = cleaned[: limit - 1].rstrip() + "…"
    return cleaned


def _fmt_duration_ms(ms: int) -> str:
    if ms <= 0:
        return ""
    sec = ms / 1000.0
    if sec >= 10:
        return f"{int(sec)} s"
    if abs(sec - int(sec)) < 0.05:
        return f"{int(sec)} s"
    return f"{sec:.1f}".replace(".", ",") + " s"


def _record_action(typ: str, intensity, duration_text: str, by: str = "you", fire_event: bool = True) -> None:
    by = _clamp_name(by) or "you"
    with _lock:
        _state["type"] = typ
        _state["intensity"] = intensity
        _state["duration"] = duration_text or ""
        _state["by"] = by
        parts = [typ]
        if intensity is not None:
            parts.append(f"{intensity}%")
        if duration_text:
            parts.append(duration_text)
        parts.append(f"by {by}")
        _state["last"] = " ".join(parts)
        _state["last_ok_at"] = time.time()
    if fire_event and _api and bool(_api.get("event_enabled", True)):
        line = _render_event_template()
        secs = max(1, min(30, int(_api.get("event_seconds") or 4)))
        with _lock:
            _state["event_line"] = line
            _state["event_until"] = time.time() + secs
        if _api.supports("api.refresh"):
            try:
                _api.refresh()
            except Exception:
                pass


def _render_event_template() -> str:
    if _api is None:
        return ""
    tmpl = str(_api.get("event_template") or "⚡ '{shocker_device}' {shocker_intensity}%:{shocker_duration} by {shocker_by}")
    vals = {
        "shocker_device": _state.get("device") or "",
        "shocker_type": _state.get("type") or "",
        "shocker_intensity": "" if _state.get("intensity") is None else str(_state.get("intensity")),
        "shocker_duration": _state.get("duration") or "",
        "shocker_by": _state.get("by") or "",
        "shocker_last": _state.get("last") or "",
    }
    try:
        return tmpl.format(**vals)
    except Exception:
        return tmpl


def _os_token() -> str:
    return str(_api.get("os_token") or "").strip() if _api else ""


def _os_base() -> str:
    base = str(_api.get("os_base") or "https://api.openshock.app").strip() if _api else "https://api.openshock.app"
    return base.rstrip("/")


def _os_headers() -> dict:
    ua = str(_api.get("os_user_agent") or _OS_UA) if _api else _OS_UA
    return {
        "Open-Shock-Token": _os_token(),
        "User-Agent": ua,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


def _os_shocker_id() -> str:
    return str(_api.get("os_shocker_id") or "").strip() if _api else ""


def _os_ensure_shocker() -> str:
    sid = _os_shocker_id()
    if sid:
        return sid
    with _lock:
        items = _state.get("shockers") or []
    if items:
        return items[0].get("id") or ""
    return ""


def _update_shocker_choices(items: list) -> None:
    """Rewrite the choices in plugin.json so the dropdown shows name (id).
    Takes effect after the plugin is reloaded (toggle off/on)."""
    if not items or _api is None:
        return
    try:
        import os
        here = os.path.dirname(os.path.abspath(__file__))
        path = os.path.join(here, "plugin.json")
        if not os.path.isfile(path):
            return
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        choices = [{"value": "", "label": "(auto – first shocker)"}]
        for s in items:
            label = f"{s.get('name') or 'unnamed'} ({s['id']})"
            choices.append({"value": s["id"], "label": label})
        def walk(settings):
            for item in settings or []:
                if item.get("key") == "os_shocker_id":
                    item["choices"] = choices
                    return True
                if item.get("type") == "group" and walk(item.get("items")):
                    return True
            return False
        if walk(data.get("settings")):
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            _log(f"Wrote {len(choices)-1} shocker(s) into dropdown (reload plugin to see them)")
    except Exception as e:
        _log(f"Could not update dropdown choices: {e}")


def _os_refresh_shockers() -> None:
    if not _os_token():
        _set_status("not configured")
        return
    try:
        code, data = _http_json("GET", f"{_os_base()}/1/shockers/own", _os_headers())
        raw = (data or {}).get("data") or []
        items = []
        for entry in raw if isinstance(raw, list) else []:
            shockers = entry.get("shockers") or entry.get("Shockers") or []
            if isinstance(shockers, list) and shockers:
                for s in shockers:
                    sid = s.get("id") or s.get("Id") or ""
                    if sid:
                        items.append({
                            "id": sid,
                            "name": s.get("name") or s.get("Name") or "",
                        })
            else:
                sid = entry.get("id") or entry.get("Id") or ""
                if sid:
                    items.append({
                        "id": sid,
                        "name": entry.get("name") or entry.get("Name") or "",
                    })
        with _lock:
            _state["shockers"] = items
            _state["last_ok_at"] = time.time()
        # always show the list in the label right away (one per line)
        list_text = "\n".join(
            f"{s.get('name') or 'unnamed'} ({s['id']})" for s in items
        ) or "none"
        if _api and _api.supports("api.set"):
            try:
                _api.set("os_shocker_list", list_text)
            except Exception:
                pass
        if not items:
            _set_status("Connected (no shockers)")
            _log("OpenShock: no shockers found")
            return
        current = _os_shocker_id()
        valid_ids = {s["id"] for s in items if s.get("id")}
        if current and current not in valid_ids:
            _log(f"Configured shocker ID {current} not in own list — clearing")
            current = ""
            if _api and _api.supports("api.set"):
                try:
                    _api.set("os_shocker_id", "")
                except Exception:
                    pass
        if not current and items:
            current = items[0]["id"]
            if _api and _api.supports("api.set"):
                try:
                    _api.set("os_shocker_id", current)
                except Exception:
                    pass
            _log(f"Auto-selected shocker {current} ({items[0].get('name') or '?'})")
        name = next((s["name"] for s in items if s["id"] == current), "")
        with _lock:
            _state["shocker_id"] = current
            _state["device"] = name or (current[:8] + "…" if current else "")
        _set_status(f"OpenShock · {len(items)} shocker(s) · {name or current[:8]}")
        _log(f"OpenShock: loaded {len(items)} shocker(s)")
        _ensure_signalr()
    except Exception as e:
        _set_status("Error", str(e))
        _log(f"OpenShock refresh failed: {e}")


def _os_send(control_type: str, intensity: int, duration_ms: int) -> None:
    if not _os_token():
        _set_status("Error", "no OpenShock token")
        return
    sid = _os_ensure_shocker()
    if not sid and control_type != "Stop":
        _set_status("Error", "no shocker selected")
        return

    intensity = max(0, min(_max_intensity(), int(intensity)))
    duration_ms = max(300, min(30000, int(duration_ms)))
    body = {
        "shocks": [{
            "id": sid or "00000000-0000-0000-0000-000000000000",
            "type": control_type,
            "intensity": 0 if control_type == "Stop" else intensity,
            "duration": 300 if control_type == "Stop" else duration_ms,
            "exclusive": False,
        }],
        "customName": PLUGIN_NAME,
    }
    dur = "" if control_type == "Stop" else _fmt_duration_ms(duration_ms)
    inten = None if control_type in ("Stop", "Sound") else intensity
    if _state["status"].startswith("Error") or _state["status"] == "not configured":
        with _lock:
            _state["status"] = "OpenShock · Connected"
    _record_action(control_type, inten, dur, by=PLUGIN_NAME, fire_event=True)
    if _api and _api.supports("api.set"):
        try:
            _api.set("status_label", f"OK · {_state['last']}")
        except Exception:
            pass
    try:
        code, _ = _http_json("POST", f"{_os_base()}/2/shockers/control", _os_headers(), body=body)
        _log(f"OpenShock sent {_state['last']} (HTTP {code})")
    except Exception as e:
        msg = str(e)
        if "NotFound" in msg or "404" in msg:
            with _lock:
                known = [s.get("id") for s in (_state.get("shockers") or [])]
            msg = f"Shocker not found (ID {sid}). Known: {known or 'none'}. Clear the Shocker ID field and Refresh."
        _set_status("Error", msg)
        _log(f"OpenShock control failed: {msg}")


def _os_type_name(t: Any) -> str:
    if isinstance(t, str):
        return t
    try:
        return _TYPE_MAP.get(int(t), str(t))
    except Exception:
        return str(t)


def _handle_log_event(sender: dict, logs: list) -> None:
    """Process a Log event from SignalR."""
    if not logs:
        return
    # take the newest
    newest = logs[0] if isinstance(logs, list) else logs
    if not isinstance(newest, dict):
        return
    typ = _os_type_name(newest.get("type") or newest.get("Type"))
    intensity = newest.get("intensity") or newest.get("Intensity")
    duration = newest.get("duration") or newest.get("Duration")
    who = ""
    if isinstance(sender, dict):
        who = sender.get("name") or sender.get("Name") or sender.get("customName") or sender.get("CustomName") or ""
    who = _clamp_name(who) or "someone"
    # skip our own recent optimistic entry
    with _lock:
        recent_self = (
            time.time() - float(_state.get("last_ok_at") or 0) < 3.0
            and _state.get("by") in (PLUGIN_NAME, "you")
        )
    if recent_self and who in (PLUGIN_NAME, "you", "OSC-DreamChatbox", "ArcticTechy"):
        return
    dur = _fmt_duration_ms(int(duration)) if duration is not None else ""
    inten = None if typ in ("Stop", "Sound") else intensity
    _record_action(typ, inten, dur, by=who, fire_event=True)
    _log(f"live: {_state['last']}")


# ---------- Minimal SignalR client (pure stdlib) ----------

def _signalr_negotiate() -> Optional[str]:
    """POST negotiate, return connectionToken or connectionId."""
    url = f"{_os_base()}/1/hubs/user/negotiate?negotiateVersion=1"
    try:
        code, data = _http_json("POST", url, _os_headers(), body={})
        if isinstance(data, dict):
            return data.get("connectionToken") or data.get("connectionId")
    except Exception as e:
        _log(f"SignalR negotiate failed: {e}")
    return None


def _ws_connect(host: str, path: str, headers: dict) -> Optional[Any]:
    """Open a WebSocket connection using stdlib. Returns the socket or None."""
    try:
        ctx = ssl.create_default_context()
        conn = http.client.HTTPSConnection(host, 443, context=ctx, timeout=10)
        conn.putrequest("GET", path)
        conn.putheader("Host", host)
        conn.putheader("Upgrade", "websocket")
        conn.putheader("Connection", "Upgrade")
        conn.putheader("Sec-WebSocket-Key", "dGhlIHNhbXBsZSBub25jZQ==")
        conn.putheader("Sec-WebSocket-Version", "13")
        for k, v in headers.items():
            conn.putheader(k, v)
        conn.endheaders()
        resp = conn.getresponse()
        if resp.status != 101:
            _log(f"WS upgrade failed: {resp.status}")
            return None
        # switch to raw socket
        return conn.sock
    except Exception as e:
        _log(f"WS connect failed: {e}")
        return None


def _ws_send_text(sock, text: str) -> None:
    """Send a WebSocket text frame (masked)."""
    data = text.encode("utf-8")
    frame = bytearray()
    frame.append(0x81)  # FIN + text
    length = len(data)
    if length <= 125:
        frame.append(0x80 | length)
    elif length <= 65535:
        frame.append(0x80 | 126)
        frame.extend(length.to_bytes(2, "big"))
    else:
        frame.append(0x80 | 127)
        frame.extend(length.to_bytes(8, "big"))
    mask = b"\x00\x00\x00\x00"  # simple mask
    frame.extend(mask)
    frame.extend(data)  # masked with 0 == original
    sock.sendall(frame)


def _ws_recv(sock, timeout=30.0) -> Optional[str]:
    """Receive one WebSocket text frame. Returns decoded text or None."""
    sock.settimeout(timeout)
    try:
        hdr = sock.recv(2)
        if len(hdr) < 2:
            return None
        opcode = hdr[0] & 0x0F
        length = hdr[1] & 0x7F
        if length == 126:
            ext = sock.recv(2)
            length = int.from_bytes(ext, "big")
        elif length == 127:
            ext = sock.recv(8)
            length = int.from_bytes(ext, "big")
        if hdr[1] & 0x80:
            mask = sock.recv(4)
        else:
            mask = None
        data = b""
        while len(data) < length:
            chunk = sock.recv(length - len(data))
            if not chunk:
                break
            data += chunk
        if mask:
            data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        if opcode == 0x1:  # text
            return data.decode("utf-8", errors="replace")
        if opcode == 0x9:  # ping
            # respond with pong
            pong = bytearray([0x8A, 0x80])
            pong.extend(b"\x00\x00\x00\x00")
            sock.sendall(pong)
            return ""
        if opcode == 0x8:  # close
            return None
        return ""
    except Exception:
        return None


def _signalr_loop() -> None:
    """Background thread: connect to SignalR and listen for Log events."""
    while not _stop.is_set():
        if not _os_token():
            _set_live_status("🔴 no token")
            _stop.wait(5)
            continue
        token = _signalr_negotiate()
        if not token:
            _set_live_status("🔴 negotiate failed")
            _stop.wait(8)
            continue
        base = _os_base().replace("https://", "").replace("http://", "")
        host = base.split("/")[0]
        path = f"/1/hubs/user?id={token}"
        headers = {
            "User-Agent": _OS_UA,
            "Open-Shock-Token": _os_token(),
        }
        sock = _ws_connect(host, path, headers)
        if not sock:
            _set_live_status("🔴 WS failed")
            _stop.wait(8)
            continue
        try:
            # handshake
            _ws_send_text(sock, '{"protocol":"json","version":1}\x1e')
            _set_live_status("🟢 live")
            with _lock:
                _state["signalr_connected"] = True
            _log("SignalR connected")
            last_ping = time.time()
            while not _stop.is_set():
                msg = _ws_recv(sock, timeout=28.0)
                if msg is None:
                    break
                if not msg:
                    continue
                # messages are separated by \x1e
                for part in msg.split("\x1e"):
                    part = part.strip()
                    if not part:
                        continue
                    try:
                        obj = json.loads(part)
                    except Exception:
                        continue
                    if obj.get("type") == 1 and obj.get("target") == "Log":
                        args = obj.get("arguments") or []
                        if len(args) >= 2:
                            _handle_log_event(args[0], args[1])
                # keepalive — every ~13 s
                if time.time() - last_ping > 13:
                    try:
                        _ws_send_text(sock, '{"type":6}\x1e')  # ping
                    except Exception:
                        break
                    last_ping = time.time()
        except Exception as e:
            _log(f"SignalR loop error: {e}")
        finally:
            with _lock:
                _state["signalr_connected"] = False
            _set_live_status("🟡 reconnecting")
            try:
                sock.close()
            except Exception:
                pass
        if not _stop.is_set():
            _stop.wait(5)


def _ensure_signalr() -> None:
    global _signalr_thread
    if _signalr_thread and _signalr_thread.is_alive():
        return
    _stop.clear()
    _signalr_thread = threading.Thread(target=_signalr_loop, daemon=True, name="shocker-signalr")
    _signalr_thread.start()


def _stop_signalr() -> None:
    _stop.set()


def setup(api):
    global _api
    _api = api
    api.log("Shocker plugin loaded (OpenShock – SignalR live)")
    api.ensure_data_dir()
    _set_live_status("connecting…")
    if _os_token():
        _os_refresh_shockers()
    else:
        _set_status("not configured")
        _set_live_status("🔴 no token")


def on_settings(changed):
    if any(k.startswith("os_") for k in changed):
        _os_refresh_shockers()


def get_values():
    with _lock:
        return {
            "shocker": _state.get("event_line") or _idle_line(),
            "shocker_status": _state.get("status") or "",
            "shocker_last": _state.get("last") or "",
            "shocker_type": _state.get("type") or "",
            "shocker_intensity": "" if _state.get("intensity") is None else str(_state.get("intensity")),
            "shocker_duration": _state.get("duration") or "",
            "shocker_device": _state.get("device") or "",
            "shocker_by": _state.get("by") or "",
            "shocker_error": _state.get("error") or "",
        }


def _idle_line() -> str:
    if not _state.get("last"):
        return ""
    ttl = 0
    if _api:
        try:
            ttl = max(0, min(600, int(_api.get("last_ttl") or 0)))
        except Exception:
            ttl = 0
    if ttl and (time.time() - float(_state.get("last_ok_at") or 0)) > ttl:
        return ""
    prefix = str(_api.get("prefix") or "⚡") if _api else "⚡"
    return f"{prefix} {_state['last']}".strip()


def get_text():
    with _lock:
        line = _state.get("event_line") or _idle_line()
    if not line and _api and not bool(_api.get("show_when_offline", False)):
        return ""
    return line


def on_text(text):
    with _lock:
        if _state.get("event_line") and time.time() < float(_state.get("event_until") or 0):
            return _state["event_line"]
    return text


def on_action(key):
    if key == "btn_refresh":
        _os_refresh_shockers()
        return
    if key == "btn_stop":
        _os_send("Stop", 0, 300)
        return
    intensity = 30
    duration_ms = 1000
    if _api:
        try:
            intensity = int(_api.get("intensity") or 30)
            duration_ms = int(_api.get("duration_ms") or 1000)
        except Exception:
            pass
    if key == "btn_vibrate":
        _os_send("Vibrate", intensity, duration_ms)
    elif key == "btn_shock":
        _os_send("Shock", intensity, duration_ms)
    elif key == "btn_sound":
        _os_send("Sound", intensity, duration_ms)


def on_tick():
    pass


def unload():
    _stop_signalr()
