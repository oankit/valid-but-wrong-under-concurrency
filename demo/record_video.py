"""Record demo/demo.py as a terminal-style video (demo/demo.mp4) for the slides.

  python demo/record_video.py     # needs Pillow; the demo itself runs in .venv (dogwood-py)

Runs the demo with its normal pauses, timestamps each printed line, then draws one frame per
1/15 s (dark terminal, ANSI colours) and encodes them with ffmpeg (must be on PATH). It also
writes demo/demo-poster.png, the last frame, for the slide's poster image.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT, POSTER = ROOT / "demo/demo.mp4", ROOT / "demo/demo-poster.png"
W, H, FPS, HOLD = 1280, 720, 15, 3.0
BG, FG = (24, 26, 33), (220, 220, 220)
PALETTE = {"91": (240, 90, 90), "92": (110, 210, 120), "93": (240, 200, 80), "94": (110, 160, 245),
           "37": (190, 190, 190), "38;5;208": (255, 140, 40)}
SGR = re.compile(r"\x1b\[([0-9;]*)m")


def font(bold: bool) -> ImageFont.FreeTypeFont:
    name = "consolab.ttf" if bold else "consola.ttf"
    for d in (Path("C:/Windows/Fonts"), Path("/usr/share/fonts/truetype/dejavu")):
        if (d / name).exists():
            return ImageFont.truetype(str(d / name), 15)
    return ImageFont.truetype("DejaVuSansMono-Bold.ttf" if bold else "DejaVuSansMono.ttf", 15)


FONTS = {False: font(False), True: font(True)}
CW = FONTS[False].getbbox("M")[2]
LH = 18


def capture() -> list[tuple[float, str]]:
    venv = ROOT / ".venv/Scripts/python.exe"
    py = str(venv) if venv.exists() else sys.executable
    p = subprocess.Popen([py, "-u", str(ROOT / "demo/demo.py")], stdout=subprocess.PIPE,
                         text=True, encoding="utf-8", cwd=ROOT)
    t0, lines = time.monotonic(), []
    for ln in p.stdout:
        lines.append((time.monotonic() - t0, ln.rstrip("\n")))
    p.wait()
    return lines


def spans(line: str):
    """Split a line with ANSI codes into (text, colour, bold) runs."""
    col, bold, dim, pos = FG, False, False, 0
    for m in SGR.finditer(line):
        if m.start() > pos:
            yield line[pos:m.start()], tuple(c // 2 + 30 for c in col) if dim else col, bold
        for code in [m.group(1)] if m.group(1).startswith("38;") else m.group(1).split(";"):
            if code in ("", "0"):
                col, bold, dim = FG, False, False
            elif code == "1":
                bold = True
            elif code == "2":
                dim = True
            elif code in PALETTE:
                col = PALETTE[code]
        pos = m.end()
    if pos < len(line):
        yield line[pos:], tuple(c // 2 + 30 for c in col) if dim else col, bold


def frame(lines: list[str]) -> Image.Image:
    im = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(im)
    dr.rectangle([0, 0, W, 30], fill=(45, 48, 58))
    for i, c in enumerate([(240, 90, 90), (240, 200, 80), (110, 210, 120)]):
        dr.ellipse([14 + i * 22, 9, 26 + i * 22, 21], fill=c)
    dr.text((W // 2 - 140, 6), "python demo/demo.py", font=FONTS[False], fill=(170, 170, 170))
    rows = (H - 50) // LH
    for r, ln in enumerate(lines[-rows:]):
        x = 24
        for txt, col, bold in spans(ln):
            dr.text((x, 42 + r * LH), txt, font=FONTS[bold], fill=col)
            x += CW * len(txt)
    return im


def main() -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        sys.exit("ffmpeg not found on PATH")
    shown = [(0.0, "$ python demo/demo.py")] + [(t + 0.6, ln) for t, ln in capture()]
    end = shown[-1][0] + HOLD
    enc = subprocess.Popen([ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                            "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                            "-movflags", "+faststart", str(OUT)], stdin=subprocess.PIPE)
    last, img = None, None
    for k in range(int(end * FPS) + 1):
        visible = [ln for t, ln in shown if t <= k / FPS]
        if visible != last:
            img, last = frame(visible), visible
        enc.stdin.write(img.tobytes())
    enc.stdin.close()
    enc.wait()
    img.save(POSTER)
    print(f"wrote {OUT} ({end:.1f} s) and {POSTER}")


if __name__ == "__main__":
    main()
