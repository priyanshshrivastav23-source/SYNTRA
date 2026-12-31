/* Syntra Meet Activity & Active-Speaker Observer
 * 1. Observes local Google Meet mic & camera controls (aria-label).
 * 2. Best-effort observes active-speaker tile indicators for participant-name mapping.
 * 3. Sends heartbeat, capture_lost, and buffered retries to Syntra backend.
 * Never fabricates states when controls or tiles are unavailable.
 */
(() => {
  const MEET_CODE_RE = /([a-z]{3}-[a-z]{4}-[a-z]{3})/i;
  const DEFAULT_BACKEND_BASE = "http://localhost:8000";
  const HEARTBEAT_INTERVAL_MS = 20000;
  const MISSING_DOM_THRESHOLD_MS = 10000;
  const MAX_RETRY_QUEUE = 50;

  let backendBase = DEFAULT_BACKEND_BASE;
  let lastMicState = null;
  let lastCamState = null;
  let lastActiveSpeaker = null;
  let controlsEverDetected = false;
  let controlsMissingSince = null;
  let captureLostReported = false;
  const retryQueue = [];

  if (typeof chrome !== "undefined" && chrome.storage?.sync) {
    chrome.storage.sync.get(["syntraBackendUrl"], (res) => {
      if (res && typeof res.syntraBackendUrl === "string" && res.syntraBackendUrl.trim()) {
        backendBase = res.syntraBackendUrl.trim().replace(/\/+$/, "");
      }
    });
  }

  function getMeetingCode() {
    const m = window.location.pathname.match(MEET_CODE_RE);
    return m ? m[1].toLowerCase() : null;
  }

  async function postPayload(code, payload, keepalive = false) {
    try {
      const resp = await fetch(`${backendBase}/meetings/${encodeURIComponent(code)}/analytics/events`, {
        method: "POST",
        credentials: "include",
        keepalive,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      return resp.ok;
    } catch {
      return false;
    }
  }

  async function flushRetryQueue(code) {
    while (retryQueue.length > 0) {
      const next = retryQueue[0];
      const ok = await postPayload(code, next);
      if (!ok) break;
      retryQueue.shift();
    }
  }

  async function sendEvent(eventType, extra = {}, keepalive = false) {
    const code = getMeetingCode();
    if (!code) return false;
    const payload = {
      event_type: eventType,
      timestamp: new Date().toISOString(),
      source: "chrome_extension_dom",
      user_agent: navigator.userAgent,
      capture_status: captureLostReported ? "capture_lost" : "active",
      ...extra,
    };
    const ok = await postPayload(code, payload, keepalive);
    if (!ok && !keepalive && eventType !== "heartbeat") {
      if (retryQueue.length >= MAX_RETRY_QUEUE) retryQueue.shift();
      retryQueue.push(payload);
    }
    return ok;
  }

  function detectActiveSpeakerTile() {
    // Best-effort detection of Google Meet active speaker tile via data-participant-id + speaking attributes/classes
    const tiles = document.querySelectorAll("[data-participant-id]");
    let speakingName = null;
    let speakingPid = null;
    for (const tile of tiles) {
      const pid = tile.getAttribute("data-participant-id") || "";
      const isSpeaking =
        tile.querySelector('[aria-label*="speaking" i]') ||
        tile.querySelector('[data-is-speaking="true"]') ||
        tile.getAttribute("data-is-speaking") === "true";
      if (isSpeaking) {
        const nameEl = tile.querySelector("[data-self-name]") || tile.querySelector("[data-tooltip]");
        const rawName =
          (nameEl && (nameEl.textContent || nameEl.getAttribute("data-self-name"))) ||
          tile.getAttribute("aria-label") ||
          "";
        const cleaned = rawName.replace(/\s+/g, " ").trim();
        if (cleaned) {
          speakingName = cleaned;
          speakingPid = pid || cleaned;
          break;
        }
      }
    }

    if (speakingName && speakingName !== lastActiveSpeaker) {
      if (lastActiveSpeaker) {
        sendEvent("speech_off", {
          participant_name: lastActiveSpeaker,
          previous_state: "speaking",
          new_state: "silent",
        });
      }
      lastActiveSpeaker = speakingName;
      sendEvent("speech_on", {
        participant_name: speakingName,
        provider_participant_id: speakingPid,
        previous_state: "silent",
        new_state: "speaking",
      });
    } else if (!speakingName && lastActiveSpeaker) {
      const prev = lastActiveSpeaker;
      lastActiveSpeaker = null;
      sendEvent("speech_off", {
        participant_name: prev,
        previous_state: "speaking",
        new_state: "silent",
      });
    }
  }

  function inspectControls() {
    const micBtn = document.querySelector('button[aria-label*="microphone" i]');
    const camBtn = document.querySelector('button[aria-label*="camera" i]');
    const anyControlsPresent = Boolean(micBtn || camBtn);

    if (anyControlsPresent) {
      controlsEverDetected = true;
      controlsMissingSince = null;
      captureLostReported = false;
    } else if (controlsEverDetected) {
      if (controlsMissingSince === null) {
        controlsMissingSince = Date.now();
      } else if (!captureLostReported && Date.now() - controlsMissingSince >= MISSING_DOM_THRESHOLD_MS) {
        captureLostReported = true;
        sendEvent("capture_lost", { capture_status: "capture_lost" });
      }
    }

    if (micBtn) {
      const label = (micBtn.getAttribute("aria-label") || "").toLowerCase();
      const nextMic = label.includes("turn on") ? "mic_off" : label.includes("turn off") ? "mic_on" : null;
      if (nextMic && nextMic !== lastMicState) {
        const prev = lastMicState;
        lastMicState = nextMic;
        sendEvent(nextMic, { previous_state: prev || "unknown", new_state: nextMic });
      }
    }

    if (camBtn) {
      const label = (camBtn.getAttribute("aria-label") || "").toLowerCase();
      const nextCam = label.includes("turn on") ? "camera_off" : label.includes("turn off") ? "camera_on" : null;
      if (nextCam && nextCam !== lastCamState) {
        const prev = lastCamState;
        lastCamState = nextCam;
        sendEvent(nextCam, { previous_state: prev || "unknown", new_state: nextCam });
      }
    }

    detectActiveSpeakerTile();
  }

  const observer = new MutationObserver(() => inspectControls());
  observer.observe(document.body, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["aria-label", "data-is-speaking"],
  });

  const heartbeatTimer = window.setInterval(() => {
    const code = getMeetingCode();
    if (!code) return;
    inspectControls();
    flushRetryQueue(code);
    sendEvent("heartbeat").then((ok) => {
      if (!ok && controlsEverDetected && !captureLostReported) {
        captureLostReported = true;
      }
    });
  }, HEARTBEAT_INTERVAL_MS);

  window.addEventListener("pagehide", () => {
    window.clearInterval(heartbeatTimer);
    if (lastActiveSpeaker) {
      sendEvent("speech_off", { participant_name: lastActiveSpeaker }, true);
    }
    if (controlsEverDetected && !captureLostReported) {
      captureLostReported = true;
      sendEvent("capture_lost", { capture_status: "capture_lost" }, true);
    }
  });

  // Relay MAIN-world Vexa-adapted active-speaker & channel-binding events to Syntra backend
  window.addEventListener("message", (ev) => {
    if (ev.source !== window || !ev.data || ev.data.__syntra !== true) return;
    if (ev.data.type === "speech_event" && ev.data.participant_name) {
      sendEvent(ev.data.event_type, {
        participant_name: ev.data.participant_name,
        provider_participant_id: ev.data.participant_name,
        timestamp: ev.data.timestamp || new Date().toISOString(),
      });
    } else if (ev.data.type === "channel_bound" && ev.data.participant_name) {
      sendEvent("speech_on", {
        participant_name: ev.data.participant_name,
        provider_participant_id: `ch_${ev.data.channel}`,
        timestamp: ev.data.timestamp || new Date().toISOString(),
      });
    } else if (ev.data.type === "video_tile_sample" && ev.data.participant_name) {
      const code = getMeetingCode();
      if (!code) return;
      fetch(`${backendBase}/meetings/${encodeURIComponent(code)}/analytics/video-device-observation`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          participant_id: ev.data.participant_id,
          participant_name: ev.data.participant_name,
          tile_width: ev.data.tile_width,
          tile_height: ev.data.tile_height,
          video_content_width: ev.data.video_content_width,
          video_content_height: ev.data.video_content_height,
          source_video_width: ev.data.source_video_width,
          source_video_height: ev.data.source_video_height,
          observed_at: ev.data.observed_at || new Date().toISOString(),
        }),
      }).catch(() => {});
    }
  });

  inspectControls();
})();
