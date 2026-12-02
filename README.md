# Shocker plugin for OSC-DreamChatbox (v3.0.0)

OpenShock only. **Real-time via SignalR** — no log polling.

**Changes in v3**
- Removed PiShock support (no device available to test it).
- Switched live events from log polling to SignalR (WebSocket) so shocks appear instantly without spamming the API.
- Available list shows each tracker on its own line after Refresh.
- Duration shown as `1s` / `3s` / `0,3s`.
- Default chatbox template uses the action type (Shocked / Vibrated / Beep).

**Plugin id:** `shocker`

## Install

1. Unzip so the folder is named `shocker`.
2. Put it in your OSC-DreamChatbox plugins folder.
3. Enable the plugin and open settings.
4. Paste your OpenShock API token (needs **Shockers → Use**).
5. Hit **Refresh** — the Available list shows each tracker on its own line. Copy the UUID into the Shocker ID field if you want a specific one (leave empty to auto-pick the first).

Placeholders: `{shocker}`, `{shocker_last}`, `{shocker_by}`, `{shocker_type}`, `{shocker_intensity}`, `{shocker_duration}`, `{shocker_device}`.

Duration is clamped to 30 000 ms. Names are clamped to 20 characters (control chars stripped).
