/* Syntra Meet MAIN-world Per-Participant Audio & Glow Correlator
 *
 * Adapted from Vexa (`https://github.com/Vexa-ai/vexa`, Apache-2.0 License):
 *   - meetings/bot/modules/gmeet-capture/src/audio.ts   (per-<audio>/<video> MediaStream tap)
 *   - meetings/bot/modules/gmeet-capture/src/speakers.ts (KNOWN_SPEAKING_CLASSES + data-self-name)
 *   - meetings/bot/modules/gmeet-capture/src/naming.ts   (GmeetChannelBinder energy<->glow correlation)
 *
 * Runs in MAIN world so it can inspect `el.srcObject` MediaStreams directly.
 * Never guesses a participant name when confidence is below `MIN_SCORE` or tied.
 */
(() => {
  if (window.__syntraInpageActive) return;
  window.__syntraInpageActive = true;

  const KNOWN_SPEAKING_CLASSES = [
    "Oaajhc",
    "HX2H7",
    "wEsLMd",
    "OgVli",
    "speaking",
    "active-speaker",
    "speaker-active",
    "speaking-indicator",
  ];
  const TAU_MS = 2500;
  const LOUD_THRESHOLD = 0.02;
  const MIN_SCORE = 2.5;
  const SILENCE_THRESHOLD = 0.005;
  const POLL_MS = 250;
  const RESCAN_MS = 10000;

  let selfName = null;
  const glowing = new Set();
  const agree = new Map(); // channel -> Map<name, { score, ts }>
  const connectedStreamIds = new Set();
  const lastBoundByChannel = new Map();
  let nextChannel = 0;

  function shownName(el) {
    const nt = el.querySelector("span.notranslate");
    let t = (nt && nt.textContent ? nt.textContent : "").trim();
    if (!t) {
      const labeled = el.querySelector("[data-self-name]");
      t = (labeled ? labeled.getAttribute("data-self-name") || "" : "").trim();
    }
    if (!t || t.length < 2 || t.length > 50) return null;
    if (/^Google Participant \(|spaces\/|devices\//.test(t)) return null;
    return t;
  }

  function selfParticipantId() {
    const marker = document.querySelector("[data-self-name]");
    const tile = marker ? marker.closest("[data-participant-id]") : null;
    return tile ? tile.getAttribute("data-participant-id") : null;
  }

  function tileSpeaking(el) {
    for (const cls of KNOWN_SPEAKING_CLASSES) {
      if (el.classList.contains(cls) || el.querySelector("." + CSS.escape(cls))) {
        return true;
      }
    }
    return false;
  }

  function setSelfName(name) {
    if (!name || selfName === name) return;
    selfName = name;
    glowing.delete(name);
    for (const m of agree.values()) m.delete(name);
  }

  function recordGlow(name, isEnd) {
    if (name === selfName) return;
    if (isEnd) glowing.delete(name);
    else glowing.add(name);
  }

  function decayedScore(channel, name, tsMs) {
    const e = agree.get(channel)?.get(name);
    return e ? e.score * Math.exp(-(tsMs - e.ts) / TAU_MS) : 0;
  }

  function nameForChannel(channel, tsMs, energy) {
    if (energy > LOUD_THRESHOLD && glowing.size > 0) {
      let m = agree.get(channel);
      if (!m) {
        m = new Map();
        agree.set(channel, m);
      }
      for (const x of glowing) {
        const prev = m.get(x);
        const dec = prev ? prev.score * Math.exp(-(tsMs - prev.ts) / TAU_MS) : 0;
        m.set(x, { score: dec + 1, ts: tsMs });
      }
    }
    const m = agree.get(channel);
    if (!m) return null;
    let best = null;
    let bestScore = 0;
    for (const name of m.keys()) {
      if (name === selfName) continue;
      const s = decayedScore(channel, name, tsMs);
      if (s > bestScore) {
        bestScore = s;
        best = name;
      }
    }
    if (!best || bestScore < MIN_SCORE) return null;
    for (const other of agree.keys()) {
      if (other !== channel && decayedScore(other, best, tsMs) > bestScore) return null;
    }
    return best;
  }

  function emitToContent(type, payload) {
    window.postMessage({ __syntra: true, type, ...payload }, "*");
  }

  // Poll Meet tiles for speaking glow + self-exclusion
  window.setInterval(() => {
    const selfId = selfParticipantId();
    const tiles = document.querySelectorAll("[data-participant-id]");
    const litNow = new Set();

    tiles.forEach((el) => {
      const id = el.getAttribute("data-participant-id") || "";
      if (!id) return;
      const name = shownName(el);
      const isSelf =
        el.hasAttribute("data-self-name") ||
        Boolean(el.querySelector("[data-self-name]")) ||
        (selfId !== null && id === selfId);
      if (isSelf) {
        if (name) setSelfName(name);
        return;
      }
      if (name && tileSpeaking(el)) {
        litNow.add(name);
      }
    });

    for (const name of litNow) {
      if (!glowing.has(name)) {
        recordGlow(name, false);
        emitToContent("speech_event", {
          event_type: "speech_on",
          participant_name: name,
          timestamp: new Date().toISOString(),
        });
      }
    }
    for (const name of [...glowing]) {
      if (!litNow.has(name)) {
        recordGlow(name, true);
        emitToContent("speech_event", {
          event_type: "speech_off",
          participant_name: name,
          timestamp: new Date().toISOString(),
        });
      }
    }
  }, POLL_MS);

  // Tap each remote <audio>/<video> MediaStream separately for energy<->glow binding
  function tapMediaElements() {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const media = Array.from(document.querySelectorAll("audio, video")).filter(
      (el) => !el.paused && el.srcObject instanceof MediaStream && el.srcObject.getAudioTracks().length > 0
    );
    for (const el of media) {
      const stream = el.srcObject;
      if (!stream || connectedStreamIds.has(stream.id)) continue;
      const ch = nextChannel++;
      connectedStreamIds.add(stream.id);
      try {
        const ctx = new AudioCtx({ sampleRate: 16000 });
        ctx.resume().catch(() => {});
        const src = ctx.createMediaStreamSource(stream);
        const proc = ctx.createScriptProcessor(4096, 1, 1);
        const silent = ctx.createGain();
        silent.gain.value = 0;
        proc.onaudioprocess = (ev) => {
          const data = ev.inputBuffer.getChannelData(0);
          let maxVal = 0;
          for (let i = 0; i < data.length; i++) {
            const a = Math.abs(data[i]);
            if (a > maxVal) maxVal = a;
          }
          if (maxVal <= SILENCE_THRESHOLD) return;
          const bound = nameForChannel(ch, Date.now(), maxVal);
          if (bound && lastBoundByChannel.get(ch) !== bound) {
            lastBoundByChannel.set(ch, bound);
            emitToContent("channel_bound", {
              channel: ch,
              participant_name: bound,
              timestamp: new Date().toISOString(),
            });
          }
        };
        src.connect(proc);
        proc.connect(silent);
        silent.connect(ctx.destination);
        const track = stream.getAudioTracks()[0];
        if (track) {
          track.addEventListener("ended", () => {
            connectedStreamIds.delete(stream.id);
            try {
              ctx.close();
            } catch {}
          });
        }
      } catch {
        // Ignore elements blocked by autoplay/context limits
      }
    }
  }

  tapMediaElements();
  window.setInterval(tapMediaElements, RESCAN_MS);

  // Low-frequency (10s) experimental video tile aspect-ratio sampler (visible active videos only)
  const VIDEO_SAMPLE_MS = 10000;
  const lastSampleSigByTile = new Map();

  function sampleVisibleVideoTiles() {
    const tiles = document.querySelectorAll("[data-participant-id]");
    const nowIso = new Date().toISOString();
    tiles.forEach((tile) => {
      const pid = (tile.getAttribute("data-participant-id") || "").trim();
      const name = shownName(tile);
      if (!pid || !name) return;

      const video = tile.querySelector("video");
      if (!video || video.readyState < 2 || !video.videoWidth || !video.videoHeight) return;

      const tileRect = tile.getBoundingClientRect();
      const vidRect = video.getBoundingClientRect();
      if (tileRect.width < 20 || tileRect.height < 20 || vidRect.width < 20 || vidRect.height < 20) return;

      const sig = `${Math.round(tileRect.width)}x${Math.round(tileRect.height)}|${Math.round(vidRect.width)}x${Math.round(vidRect.height)}|${video.videoWidth}x${video.videoHeight}`;
      if (lastSampleSigByTile.get(pid) === sig) return;
      lastSampleSigByTile.set(pid, sig);

      emitToContent("video_tile_sample", {
        participant_id: pid,
        participant_name: name,
        tile_width: Math.round(tileRect.width),
        tile_height: Math.round(tileRect.height),
        video_content_width: Math.round(vidRect.width),
        video_content_height: Math.round(vidRect.height),
        source_video_width: video.videoWidth,
        source_video_height: video.videoHeight,
        observed_at: nowIso,
      });
    });
  }

  window.setInterval(sampleVisibleVideoTiles, VIDEO_SAMPLE_MS);
})();
