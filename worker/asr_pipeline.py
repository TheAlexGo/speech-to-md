from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from faster_whisper import WhisperModel

TMP_WAV = Path("/data/tmp_norm.wav")


def normalize_audio(source: Path, target: Path) -> None:
    """Normalize and resample audio into a mono 16 kHz WAV file."""
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(source),
        "-ac",
        "1",
        "-ar",
        "16000",
        "-af",
        "loudnorm",
        str(target),
    ]
    subprocess.run(cmd, check=True)


def transcribe_audio(wav_path: Path, model_size: str = "medium") -> dict[str, Any]:
    """Transcribe audio file with faster-whisper and return JSON-friendly payload."""
    model = WhisperModel(
        model_size,
        device="cpu",
        compute_type="int8",
    )

    segments, info = model.transcribe(
        str(wav_path),
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
        word_timestamps=False,
    )

    payload = {
        "language": info.language,
        "segments": [
            {
                "start": round(seg.start, 3),
                "end": round(seg.end, 3),
                "text": seg.text.strip(),
            }
            for seg in segments
        ],
    }
    return payload


def main(argv: list[str]) -> None:
    if len(argv) != 1:
        print("Usage: asr_pipeline.py <audio_path>", file=sys.stderr)
        raise SystemExit(2)

    source = Path(argv[0]).resolve()
    if not source.exists():
        print(f"File not found: {source}", file=sys.stderr)
        raise SystemExit(3)

    normalize_audio(source, TMP_WAV)
    result = transcribe_audio(TMP_WAV)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main(sys.argv[1:])
