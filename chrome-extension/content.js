/* Syntra Meet Activity Observer (Best-Effort DOM Telemetry)
 * Observes accessible aria-label changes on Google Meet's local mic & camera controls.
 * Never fabricates states when controls are unavailable or hidden.
 */
(() => {
  const MEET_CODE_RE = /([a-z]{3}-[a-z]{4}-[a-z]{3})/i;
  const BACKEND_BASE = "http://localhost:8000";

  let lastMicState = null;
  let lastCamState = null;

  function getMeetingCode() {
    const m = window.location.pathname.match(MEET_CODE_RE);
    return m ? m[1].toLowerCase() : null;
  }

  async function sendEvent(eventType) {
    const code = getMeetingCode();
    if (!code) return;
    try {
      await fetch(`${BACKEND_BASE}/meetings/${encodeURIComponent(code)}/analytics/events`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          event_type: eventType,
          timestamp: new Date().toISOString(),
          source: "chrome_extension_dom",
          user_agent: navigator.userAgent,
        }),
      });
    } catch {
      // Silently ignore when Syntra backend is offline or unauthenticated
    }
  }

  function inspectControls() {
    const micBtn = document.querySelector('button[aria-label*="microphone" i]');
    if (micBtn) {
      const label = (micBtn.getAttribute("aria-label") || "").toLowerCase();
      const nextMic = label.includes("turn on") ? "mic_off" : label.includes("turn off") ? "mic_on" : null;
      if (nextMic && nextMic !== lastMicState) {
        lastMicState = nextMic;
        sendEvent(nextMic);
      }
    }

    const camBtn = document.querySelector('button[aria-label*="camera" i]');
    if (camBtn) {
      const label = (camBtn.getAttribute("aria-label") || "").toLowerCase();
      const nextCam = label.includes("turn on") ? "camera_off" : label.includes("turn off") ? "camera_on" : null;
      if (nextCam && nextCam !== lastCamState) {
        lastCamState = nextCam;
        sendEvent(nextCam);
      }
    }
  }

  const observer = new MutationObserver(() => inspectControls());
  observer.observe(document.body, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["aria-label"],
  });

  inspectControls();
})();
