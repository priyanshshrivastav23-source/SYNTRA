# Syntra Transcription & Diarization Evaluation (`eval/`)

Benchmarks **Word Error Rate (WER)** and **Speaker Attribution Accuracy** on consented multilingual (English, Hindi, Hinglish) meeting recordings without committing raw audio to git (`.gitignore` excludes `*.wav`, `*.pcm`, `*.mp3`, `*.webm`, `*.ogg`, `*.m4a`).

## Usage
```bash
D:\SYNTRA\syntra-poc\venv\Scripts\python.exe eval\benchmark.py
```

Pass `--manifest path\to\manifest.json` to evaluate consented local recordings against reference transcripts:
```json
[
  {
    "id": "demo_hinglish_1",
    "reference": [
      {"speaker_id": "Speaker 1", "text": "Hello everyone let us start"},
      {"speaker_id": "Speaker 2", "text": "Haan backend integration complete hai"}
    ],
    "hypothesis": [
      {"speaker_id": "Speaker 1", "text": "Hello everyone let us start"},
      {"speaker_id": "Speaker 2", "text": "Haan backend integration complete hai"}
    ]
  }
]
```

## Provider Cost Reference (per hour)
- **Gemini Live (`gemini-3.5-transcribe-live`)**: active real-time streaming provider (10-min session limit mitigated by 9-min rotation + 3s overlap).
- **Gemini Batch (`gemini-3.5-transcribe`)**: optional consented post-meeting pass (`<30m` chunks, up to 8 speakers).
- **Deepgram Nova-3** (alternative): ~$0.26/hr batch, ~$0.29–$0.46/hr streaming (+$0.12/hr diarization).
- **Sarvam Saaras** (alternative for Indic/Hinglish): ₹30/hr (~$0.36/hr) standard, ₹45/hr with diarization.
