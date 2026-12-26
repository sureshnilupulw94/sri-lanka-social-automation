"""Animated card videos: the card builds itself up while Kokoro reads a short script.

The card settles in with a gentle zoom, the headline types in, ticks or steps slide and fade in with
the voice, the number counts up, a thin progress bar runs along the top, and captions show the words
as they are spoken with the current word highlighted. It ends on the follow card. Frames are drawn with Pillow, encoded by ffmpeg.
"""

import os
import re
import subprocess
import tempfile

import numpy as np

from PIL import Image

from .card import H, W, draw_card, follow_slide, layout, theme_of

FPS = 24
MODEL_DIR = os.getenv("KOKORO_DIR", "models")
VOICE = os.getenv("KOKORO_VOICE", "am_michael")
INTRO = 1.0  # seconds of headline animation before the voice starts
OUTRO = 3.2  # seconds after the voice ends: the follow bar slides in, then the follow end card fades in
END_CARD_AT = 1.0  # seconds after the voice ends when the end card starts fading in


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


def caption_chunks(timings: list[tuple[float, float, str]], words_per_chunk: int = 4) -> list[tuple[float, float, str, list[float]]]:
    """Split each sentence into short caption chunks, timed by their share of the sentence's letters.

    Each chunk also carries the start time of every word in it, so the word being spoken can be lit up.
    """
    chunks = []
    for start, end, sentence in timings:
        words = sentence.split()
        total = sum(len(w) + 1 for w in words) or 1
        word_starts, t = [], start
        for w in words:
            word_starts.append(t)
            t += (end - start) * (len(w) + 1) / total
        for i in range(0, len(words), words_per_chunk):
            group = words[i : i + words_per_chunk]
            starts = word_starts[i : i + words_per_chunk]
            chunk_end = word_starts[i + words_per_chunk] if i + words_per_chunk < len(words) else end
            chunks.append((starts[0], chunk_end, " ".join(group), starts))
    return chunks


def _ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def _zoom(frame: bytes, scale: float) -> bytes:
    """Scale the frame up around its centre and crop back to size (used for the settle-in)."""
    im = Image.frombytes("RGB", (W, H), frame)
    w, h = int(W * scale), int(H * scale)
    im = im.resize((w, h), Image.BILINEAR)
    left, top = (w - W) // 2, (h - H) // 2
    return im.crop((left, top, left + W, top + H)).tobytes()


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

    end_card = follow_slide(theme_of(fields), "tool")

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
            caption = None
            for s, e, text, starts in captions:
                if s <= t < e:
                    hot = sum(1 for w in starts if t >= w) - 1
                    caption = (text, hot)
                    break
            state = {
                "head_chars": int(head_len * min(1.0, t / 1.2)),
                "sub": t >= 1.3,
                # Each tick slides and fades in over 0.4 s.
                "ticks": round(sum(_ease((t - tt) / 0.4) for tt in tick_times), 2),
                "badge": round(_ease((t - 1.6) / 1.4), 2),
                "bar": round(_ease((t - voice_end + 0.3) / 0.6), 2),
                "caption": caption,
                "progress": round(min(1.0, t / total) * 200) / 200,
            }
            scale = round(1.0 + 0.05 * (1 - _ease(t / 1.2)), 3)
            end_p = round(_ease((t - voice_end - END_CARD_AT) / 0.5), 2)
            if end_p > 0:
                state["caption"] = None
            key = tuple(sorted((k, str(v)) for k, v in state.items())) + (scale, end_p)
            if key not in cache:
                cache.clear()  # states only move forward, so only the latest frame is worth keeping
                card_im = draw_card(fields, lay, state)
                if end_p > 0:
                    card_im = Image.blend(card_im, end_card, end_p)
                image = card_im.tobytes()
                cache[key] = _zoom(image, scale) if scale > 1.0 else image
            proc.stdin.write(cache[key])
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg could not build the video")
    return total
