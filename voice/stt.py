#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# dependencies = ["mediapipe==1.2.0", "numpy"]
# ///
# stt.py <wav>: speech to text on this machine. Text to stdout. voice-stream and voice.py import load() from here.
# Cohere Transcribe 2 Nano int8 (~/models/litert-community/cohere-transcribe-2.0-nano/cohere-transcribe-2.0-nano_int8.litertlm,
# Apache-2.0, LiteRT-LM via MediaPipe 1.2.0 AudioTranscriber on CPU): 30 s window.
# Long takes are cut at the quietest 20 ms between 15 and 25 s so every chunk fits comfortably in the 30 s window.
import os, sys, subprocess
import numpy as np

M = os.path.expanduser("~/models/litert-community/cohere-transcribe-2.0-nano/cohere-transcribe-2.0-nano_int8.litertlm")


def pieces(x):
    at, F = 0, 320
    while len(x) - at > 25 * 16000:
        e = x[at + 15 * 16000 : at + 25 * 16000].astype(np.float32) ** 2
        e = e[: len(e) // F * F].reshape(-1, F).sum(1)
        cut = at + 15 * 16000 + int(e.argmin()) * F + F // 2
        yield x[at:cut]
        at = cut
    yield x[at:]


# returns transcribe(16 kHz int16 pcm) -> text
def load():
    from mediapipe.tasks.python.audio import audio_transcriber
    from mediapipe.tasks.python.core import base_options

    opts = audio_transcriber.AudioTranscriberOptions(
        base_options=base_options.BaseOptions(
            model_asset_path=M,
            delegate=base_options.BaseOptions.Delegate.CPU,
        ),
        sample_rate_hz=16000,
    )
    t = audio_transcriber.AudioTranscriber.create_from_options(opts)
    one = lambda p: t.transcribe(np.ascontiguousarray(p.astype(np.float32) / 32768.0), end_of_stream=True).text.strip()
    return lambda pcm: " ".join(w for w in (one(p) for p in pieces(pcm) if len(p) >= 1600) if w)


if __name__ == "__main__":
    # any input format; Mod+Ctrl+E already records 16 kHz mono
    pcm = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", sys.argv[1], "-ar", "16000", "-ac", "1", "-f", "s16le", "-"], capture_output=True, check=True).stdout, np.int16)
    print(load()(pcm))
