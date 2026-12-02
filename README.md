# Shocker plugin for OSC-DreamChatbox (rebuild)

OpenShock only. **Real-time via SignalR** — no log polling.

- Live shock events arrive over the WebSocket the moment they happen.
- API is only hit on startup / Refresh (to list shockers) and when you press a button.
- Automatic reconnect with a ~13 s keepalive.

**Plugin id:** `shocker`

## Install

1. Unzip so the folder is named `shocker`.
2. Put it in your OSC-DreamChatbox plugins folder.
3. Enable the plugin and open settings.
4. Paste your OpenShock API token (needs **Shockers → Use**).
5. Hit **Refresh** — the Available list shows each tracker on its own line. Copy the UUID into the Shocker ID field if you want a specific one (leave empty to auto-pick the first).

Placeholders: `{shocker}`, `{shocker_last}`, `{shocker_by}`, `{shocker_type}`, `{shocker_intensity}`, `{shocker_duration}`, `{shocker_device}`.

Duration is clamped to 30 000 ms. Names are clamped to 20 characters (control chars stripped).
