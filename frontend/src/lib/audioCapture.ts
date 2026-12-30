"use client";

export interface AudioCaptureOptions {
  captureMic: boolean;
  captureTabAudio: boolean;
  onChunk: (pcmBase64: string, offsetMs: number, source: "mic" | "tab" | "mixed") => void;
  onError: (message: string) => void;
}

export interface AudioCaptureController {
  pause: () => void;
  resume: () => void;
  stop: () => void;
  getElapsedMs: () => number;
  hasTabAudio: boolean;
}

function floatTo16BitPCMBase64(float32: Float32Array): string {
  const buffer = new ArrayBuffer(float32.length * 2);
  const view = new DataView(buffer);
  for (let i = 0; i < float32.length; i++) {
    const s = Math.max(-1, Math.min(1, float32[i]));
    view.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  const bytes = new Uint8Array(buffer);
  let binary = "";
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize));
  }
  return btoa(binary);
}

/**
 * Captures microphone and/or permitted browser tab audio, mixes them cleanly
 * into a single 16kHz mono 16-bit PCM stream without duplicating audio.
 */
export async function startMeetingAudioCapture(
  options: AudioCaptureOptions
): Promise<AudioCaptureController> {
  if (typeof window === "undefined" || !navigator.mediaDevices) {
    throw new Error("Audio capture is not supported in this browser environment.");
  }

  let micStream: MediaStream | null = null;
  let tabStream: MediaStream | null = null;

  try {
    if (options.captureMic) {
      try {
        micStream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          },
          video: false,
        });
      } catch (err) {
        const msg = err instanceof Error ? err.message : "Microphone permission denied.";
        throw new Error(`Microphone permission denied or unavailable: ${msg}`);
      }
    }

    if (options.captureTabAudio) {
      if (!navigator.mediaDevices.getDisplayMedia) {
        throw new Error("Tab audio capture is not supported in this browser.");
      }
      try {
        tabStream = await navigator.mediaDevices.getDisplayMedia({
          video: true,
          audio: true,
        });
        // Stop the video track immediately; we only need the shared tab's audio track.
        tabStream.getVideoTracks().forEach((t) => t.stop());
        if (tabStream.getAudioTracks().length === 0) {
          tabStream.getTracks().forEach((t) => t.stop());
          tabStream = null;
          throw new Error(
            'No audio track was shared. Please select the Google Meet tab and check "Share tab audio".'
          );
        }
      } catch (err) {
        if (micStream) micStream.getTracks().forEach((t) => t.stop());
        const msg = err instanceof Error ? err.message : "Tab audio permission denied.";
        throw new Error(`Tab audio capture unavailable: ${msg}`);
      }
    }

    if (!micStream && !tabStream) {
      throw new Error("Enable at least microphone or Google Meet tab audio to transcribe.");
    }

    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const audioCtx = new AudioCtx({ sampleRate: 16000 });
    if (audioCtx.state === "suspended") {
      await audioCtx.resume();
    }

    const mixer = audioCtx.createGain();
    mixer.gain.value = 1.0;

    if (micStream) {
      const micSource = audioCtx.createMediaStreamSource(micStream);
      micSource.connect(mixer);
    }
    if (tabStream) {
      const tabSource = audioCtx.createMediaStreamSource(tabStream);
      tabSource.connect(mixer);
    }

    // 4096 samples at 16kHz (~256ms); buffer ~4 blocks (~1s) for smooth streaming.
    const processor = audioCtx.createScriptProcessor(4096, 1, 1);
    const silentSink = audioCtx.createGain();
    silentSink.gain.value = 0;

    mixer.connect(processor);
    processor.connect(silentSink);
    silentSink.connect(audioCtx.destination);

    const startedAt = Date.now();
    let paused = false;
    let stopped = false;
    let pendingSamples: Float32Array[] = [];
    let pendingLength = 0;
    const targetChunkSamples = 16000; // 1.0s at 16kHz

    const sourceKind: "mic" | "tab" | "mixed" =
      micStream && tabStream ? "mixed" : tabStream ? "tab" : "mic";

    const flushBuffer = () => {
      if (pendingLength === 0) return;
      const merged = new Float32Array(pendingLength);
      let offset = 0;
      for (const part of pendingSamples) {
        merged.set(part, offset);
        offset += part.length;
      }
      pendingSamples = [];
      pendingLength = 0;
      const b64 = floatTo16BitPCMBase64(merged);
      options.onChunk(b64, Date.now() - startedAt, sourceKind);
    };

    processor.onaudioprocess = (event) => {
      if (paused || stopped) return;
      const input = event.inputBuffer.getChannelData(0);
      const copy = new Float32Array(input.length);
      copy.set(input);
      pendingSamples.push(copy);
      pendingLength += copy.length;
      if (pendingLength >= targetChunkSamples) {
        flushBuffer();
      }
    };

    if (tabStream) {
      const [audioTrack] = tabStream.getAudioTracks();
      if (audioTrack) {
        audioTrack.onended = () => {
          if (!stopped && !micStream) {
            options.onError("Google Meet tab audio sharing stopped.");
          }
        };
      }
    }

    return {
      hasTabAudio: Boolean(tabStream),
      pause: () => {
        paused = true;
      },
      resume: () => {
        paused = false;
      },
      getElapsedMs: () => Date.now() - startedAt,
      stop: () => {
        if (stopped) return;
        stopped = true;
        flushBuffer();
        try {
          processor.disconnect();
          mixer.disconnect();
          silentSink.disconnect();
          audioCtx.close().catch(() => undefined);
        } catch {
          // ignore cleanup errors
        }
        micStream?.getTracks().forEach((t) => t.stop());
        tabStream?.getTracks().forEach((t) => t.stop());
      },
    };
  } catch (err) {
    micStream?.getTracks().forEach((t) => t.stop());
    tabStream?.getTracks().forEach((t) => t.stop());
    throw err;
  }
}
