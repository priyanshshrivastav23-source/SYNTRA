# Syntra Meet Activity Observer (Chrome Extension — Optional)

This Manifest V3 extension provides **best-effort** local microphone and camera state observation inside `https://meet.google.com/*` using accessible `aria-label` attributes.

## Limitations
- Observes only the local user's accessible Meet controls; Google Meet hides off-screen participant tiles and may update DOM attributes without notice.
- Requires your Syntra backend (`http://localhost:8000`) to be running with an active `syntra_session` cookie in Chrome.

## Load Unpacked in Chrome
1. Open `chrome://extensions` and enable **Developer mode**.
2. Click **Load unpacked** and select `D:\SYNTRA\syntra-poc\chrome-extension`.
3. Join a Google Meet call — mic/camera transitions are sent to Syntra automatically.
