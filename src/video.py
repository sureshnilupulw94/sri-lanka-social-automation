"""Animated card videos: the card builds itself up while Kokoro reads a short script, with captions.

The headline types in, the sub-line and ticks appear in step with the voice, the number badge counts
up, and the follow bar slides in at the end. Frames are drawn with Pillow and encoded by ffmpeg.
"""

import os
import re
import subprocess
import tempfile

import numpy as np

from .card import H, W, draw_card, layout

FPS = 24
MODEL_DIR = os.getenv("KOKORO_DIR", "models")
VOICE = os.getenv("KOKORO_VOICE", "am_michael")
INTRO = 1.0  # seconds of headline animation before the voice starts
OUTRO = 2.0  # seconds after the voice ends, with the follow bar showing


def synthesize(script: str) -> tuple[np.ndarray, int, list[tuple[float, float, str]]]:
    """Speak the script sentence by sentence. Returns audio, sample rate and (start, end, sentence)."""
    from kokoro_onnx import Kokoro

    kokoro = Kokoro(os.path.join(MODEL_DIR, "kokoro-v1.0.int8.onnx"), os.path.join(MODEL_DIR, "voices-v1.0.bin"))
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", script.strip()) if s.strip()]
    pieces, timings, t, sr = [], [], 0.0, 24000
    for sentence in sentences:
        audio, sr = kokoro.create(sentence, voice=VOICE, speed=1.05, lang="en-us")
        gap = np.zeros(int(sr * 0.25), dtype=np.float32)
        pieces += [audio.astype(np.float32), gap]
        duration = len(audio) / sr
        timings.append((t, t + duration, sentence))
        t += duration + 0.25
    return np.concatenate(pieces) if pieces else np.zeros(sr, dtype=np.float32), sr, timings


def caption_chunks(timings: list[tuple[float, float, str]], words_per_chunk: int = 4) -> list[tuple[float, float, str]]:
    """Split each sentence into short caption chunks, timed by their share of the sentence's letters."""
    chunks = []
    for start, end, sentence in timings:
        words = sentence.split()
        groups = [" ".join(words[i : i + words_per_chunk]) for i in range(0, len(words), words_per_chunk)]
        total = sum(len(g) for g in groups) or 1
        t = start
        for g in groups:
            d = (end - start) * len(g) / total
            chunks.append((t, t + d, g))
            t += d
    return chunks


def render_video(fields: dict, script: str, out_path: str) -> float:
    """Build the MP4. Returns its length in seconds."""
    audio, sr, timings = synthesize(script)
    timings = [(s + INTRO, e + INTRO, txt) for s, e, txt in timings]
    captions = caption_chunks(timings)
    voice_end = timings[-1][1] if timings else INTRO + 3
    total = voice_end + OUTRO
    lay = layout(fields, for_video=True)
    head_len = sum(len(line) + 1 for _, _, line in lay["head"])
    n_ticks = len(lay["ticks"])
    # Ticks appear one by one across the middle of the voice-over.
    tick_times = [INTRO + 1.5 + (voice_end - INTRO - 3) * (i + 0.5) / max(n_ticks, 1) for i in range(n_ticks)]

    with tempfile.TemporaryDirectory() as tmp:
        wav = os.path.join(tmp, "voice.wav")
        import soundfile as sf

        padded = np.concatenate([np.zeros(int(sr * INTRO), dtype=np.float32), audio])
        # Silence under the outro, so the soundtrack lasts as long as the pictures.
        padded = np.concatenate([padded, np.zeros(max(0, int(sr * total) - len(padded)), dtype=np.float32)])
        sf.write(wav, padded, sr)
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
            "-i", wav,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
            "-movflags", "+faststart", out_path,
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        cache: dict = {}
        for frame in range(int(total * FPS)):
            t = frame / FPS
            state = {
                "head_chars": int(head_len * min(1.0, t / 1.2)),
                "sub": t >= 1.3,
                "ticks": sum(1 for tt in tick_times if t >= tt),
                "badge": max(0.0, min(1.0, (t - 1.6) / 1.4)),
                "bar": max(0.0, min(1.0, (t - voice_end + 0.3) / 0.6)),
                "caption": next((c for s, e, c in captions if s <= t < e), None),
            }
            key = (state["head_chars"], state["sub"], state["ticks"], round(state["badge"], 2), round(state["bar"], 2), state["caption"])
            if key not in cache:
                cache.clear()  # states only move forward, so only the latest frame is worth keeping
                cache[key] = draw_card(fields, lay, state).tobytes()
            proc.stdin.write(cache[key])
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg could not build the video")
    return total
