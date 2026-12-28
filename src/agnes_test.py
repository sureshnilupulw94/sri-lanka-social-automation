"""Test only: make one Agnes background clip and build a sample video with it. Nothing is posted.

Run by the "Agnes clip test" workflow. Uploads the raw clip and the test video to media/dryrun/
and prints their links.
"""

import os
import subprocess
import tempfile
from datetime import datetime, timezone

from PIL import Image, ImageDraw

from .agnes import make_clip
from .brand import theme
from .card import DISPLAY, LEFT, RIGHT, H, W, draw_card, fit, follow_slide, font
from .storage import upload
from .supabase_db import get_client

SCALE = 0.88  # cards shrink a little so the moving background shows round them


def _framed(im: Image.Image) -> Image.Image:
    """Cut the card out of its flat outer colour and shrink it, keeping rounded corners transparent."""
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle((40, 40, W - 40, H - 40), 40, fill=255)
    cut = im.convert("RGBA")
    cut.putalpha(mask)
    cut = cut.crop((40, 40, W - 40, H - 40))
    return cut.resize((int(cut.width * SCALE), int(cut.height * SCALE)), Image.LANCZOS)


def _intro(t: dict, headline: str) -> Image.Image:
    """Transparent overlay for the opening seconds: dark fade at the bottom, pill, headline, handle."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fade = Image.new("L", (1, H))
    for y in range(H):
        fade.putpixel((0, y), int(225 * max(0.0, (y - H * 0.35) / (H * 0.65)) ** 1.2))
    shade = Image.new("RGBA", (W, H), (8, 10, 16, 255))
    shade.putalpha(fade.resize((W, H)))
    im.alpha_composite(shade)
    d = ImageDraw.Draw(im)
    pf = font("Inter-Bold.otf", 26)
    label = "AI TOOL · TRY IT"
    pw = d.textlength(label, font=pf)
    d.rounded_rectangle((LEFT, 760, LEFT + pw + 52, 812), 26, fill=t["accent"])
    d.text((LEFT + 26, 772), label, font=pf, fill=t["card"])
    size, lines = fit(d, headline.upper(), DISPLAY, RIGHT - LEFT, 3, 96, 60)
    y = 840
    for line in lines:
        d.text((LEFT, y), line, font=font(DISPLAY, size), fill=(255, 255, 255))
        y += int(size * 1.08)
    d.text((LEFT, 1210), "@suresh4rl", font=font("Inter-Bold.otf", 34), fill=(255, 255, 255))
    cf = font("Inter-Bold.otf", 28)
    x = LEFT + d.textlength("@suresh4rl", font=font("Inter-Bold.otf", 34)) + 24
    d.rounded_rectangle((x, 1204, x + 160, 1254), 25, fill=(255, 255, 255))
    d.text((x + 52, 1213), "Follow", font=cf, fill=(12, 14, 20))
    d.line((x + 22, 1229, x + 40, 1229), fill=(12, 14, 20), width=5)
    d.line((x + 31, 1220, x + 31, 1238), fill=(12, 14, 20), width=5)
    return im


def build_video(clip: str, out: str, t: dict, fields: dict) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        paths = {}
        for name, im in (("intro", _intro(t, fields["headline"])), ("card", _framed(draw_card(fields))),
                         ("follow", _framed(follow_slide(t, "tool")))):
            paths[name] = os.path.join(tmp, f"{name}.png")
            im.save(paths[name])
        graph = (
            f"[0:v]scale={W}:-2:force_original_aspect_ratio=increase,scale='max(iw,{W})':'max(ih,{H})',"
            f"crop={W}:{H},fps=24,setsar=1,format=yuv420p,split=3[b1][b2][b3];"
            "[b1]trim=0:4,setpts=PTS-STARTPTS[b1t];"
            "[b2]trim=3.5:7.5,setpts=PTS-STARTPTS,boxblur=10:2,eq=brightness=-0.10[b2t];"
            "[b3]trim=7:10,setpts=PTS-STARTPTS,boxblur=10:2,eq=brightness=-0.10[b3t];"
            "[b1t][1:v]overlay=0:0:format=auto[s1];"
            "[b2t][2:v]overlay=(W-w)/2:(H-h)/2:format=auto[s2];"
            "[b3t][3:v]overlay=(W-w)/2:(H-h)/2:format=auto[s3];"
            "[s1][s2]xfade=transition=fade:duration=0.5:offset=3.5[x1];"
            "[x1][s3]xfade=transition=fade:duration=0.5:offset=7,format=yuv420p[v]"
        )
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "-1", "-t", "11", "-i", clip,
               "-loop", "1", "-t", "4", "-i", paths["intro"], "-loop", "1", "-t", "4", "-i", paths["card"],
               "-loop", "1", "-t", "3", "-i", paths["follow"], "-filter_complex", graph, "-map", "[v]",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-movflags", "+faststart", out]
        subprocess.run(cmd, check=True)


def _hex(colour) -> str:
    return colour if isinstance(colour, str) else "#%02x%02x%02x" % tuple(colour[:3])


def main() -> None:
    t = theme(os.getenv("AGNES_THEME", "kraft"), "dark")
    prompt = os.getenv("AGNES_PROMPT", "").strip() or (
        "Slow cinematic camera drift through an abstract field of glowing data lines and soft light particles, "
        f"colours {_hex(t['accent'])} and {_hex(t['accent2'])} on a deep {_hex(t['outer'])} background, "
        "shallow depth of field, "
        "calm and smooth, seamless motion, no text, no logos, no people")
    fields = dict(headline="Clone any voice in 600+ languages", subline="Free on Hugging Face",
                  ticks=["Runs in your browser", "No sign-up needed", "Export WAV in one click"],
                  badge_value="600+", badge_label="languages", pill="AI TOOL · TRY IT", source="Hugging Face",
                  follow_bar="@suresh4rl · AI TOOLS I'D ACTUALLY TRY", theme=t, template="checklist")
    print(f"Prompt: {prompt}")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    url = os.environ["SUPABASE_URL"]
    db = get_client(url, os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    with tempfile.TemporaryDirectory() as tmp:
        clip, out = os.path.join(tmp, "clip.mp4"), os.path.join(tmp, "test.mp4")
        make_clip(prompt, clip, aspect="3:4")
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height,duration",
                                "-of", "csv=p=0", clip], capture_output=True, text=True)
        print(f"Clip size and length: {probe.stdout.strip()}")
        with open(clip, "rb") as f:
            print("Raw clip:", upload(db, url, f"dryrun/{stamp}-agnes-raw.mp4", f.read(), "video/mp4"))
        build_video(clip, out, t, fields)
        with open(out, "rb") as f:
            print("Test video:", upload(db, url, f"dryrun/{stamp}-agnes-test.mp4", f.read(), "video/mp4"))
    print("Test only: nothing was posted.")


if __name__ == "__main__":
    main()
