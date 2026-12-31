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
 * Captures microphone and/or permitted browser tab audio as two separate 16kHz
 * mono 16-bit PCM channels (`mic` with echoCancellation, and `tab` for remote
 * participants) using AudioWorklet so local speech and remote speech are never
 * mixed before speaker attribution and diarization.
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

    const startedAt = Date.now();
    let paused = false;
    let stopped = false;
    const cleanups: Array<() => void> = [];

    const attachWorkletOrFallback = async (
      stream: MediaStream,
      sourceKind: "mic" | "tab"
    ) => {
      const srcNode = audioCtx.createMediaStreamSource(stream);
      const silentSink = audioCtx.createGain();
      silentSink.gain.value = 0;

      if (audioCtx.audioWorklet) {
        const workletNode = new AudioWorkletNode(audioCtx, "syntra-pcm-processor", {
          processorOptions: { targetSamples: 16000 },
        });
        workletNode.port.onmessage = (ev: MessageEvent<ArrayBuffer>) => {
          if (paused || stopped || !(ev.data instanceof ArrayBuffer)) return;
          const samples = new Float32Array(ev.data);
          options.onChunk(floatTo16BitPCMBase64(samples), Date.now() - startedAt, sourceKind);
        };
        srcNode.connect(workletNode);
        workletNode.connect(silentSink);
        silentSink.connect(audioCtx.destination);
        cleanups.push(() => {
          try {
            workletNode.port.onmessage = null;
            workletNode.disconnect();
            srcNode.disconnect();
            silentSink.disconnect();
          } catch {
            // ignore cleanup errors
          }
        });
        return;
      }

      // Fallback for browsers without AudioWorklet
      const processor = audioCtx.createScriptProcessor(4096, 1, 1);
      let pendingSamples: Float32Array[] = [];
      let pendingLength = 0;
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
        options.onChunk(floatTo16BitPCMBase64(merged), Date.now() - startedAt, sourceKind);
      };
      processor.onaudioprocess = (event) => {
        if (paused || stopped) return;
        const input = event.inputBuffer.getChannelData(0);
        const copy = new Float32Array(input.length);
        copy.set(input);
        pendingSamples.push(copy);
        pendingLength += copy.length;
        if (pendingLength >= 16000) flushBuffer();
      };
      srcNode.connect(processor);
      processor.connect(silentSink);
      silentSink.connect(audioCtx.destination);
      cleanups.push(() => {
        flushBuffer();
        try {
          processor.disconnect();
          srcNode.disconnect();
          silentSink.disconnect();
        } catch {
          // ignore cleanup errors
        }
      });
    };

    if (audioCtx.audioWorklet) {
      await audioCtx.audioWorklet.addModule("/pcm-worklet.js");
    }
    if (micStream) {
      await attachWorkletOrFallback(micStream, "mic");
    }
    if (tabStream) {
      await attachWorkletOrFallback(tabStream, "tab");
    }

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
        for (const fn of cleanups) fn();
        audioCtx.close().catch(() => undefined);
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
