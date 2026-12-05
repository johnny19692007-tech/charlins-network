"""Real-ESRGAN upscaler (free, open source) — makes 1024px AI art sharp at print size.

Uses the realesrgan-ncnn-vulkan binary. On GitHub's servers (no GPU) it runs on the CPU through
Mesa's software Vulkan driver: ~1 minute to take a 1024px design to 4096px.
If the binary isn't installed, falls back to normal resizing so the agent never breaks.
"""
import io
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from PIL import Image
from . import config

# realesr-animevideov3 is fast and great on flat, bold, vector-style art (what Studio makes).
MODEL = config.env("ESRGAN_MODEL", "realesr-animevideov3")


def _binary():
    for p in (config.env("ESRGAN_BIN"), config.ROOT / "tools/realesrgan/realesrgan-ncnn-vulkan",
              shutil.which("realesrgan-ncnn-vulkan")):
        if p and Path(p).exists():
            return Path(p)
    return None


def upscale(img, target_w, target_h):
    """Return an RGBA image at least as big as needed for target size (or as-is if already big enough)."""
    need = max(target_w / img.width, target_h / img.height)
    if need <= 1.15:
        return img
    if max(img.size) > 2200:
        # Already big (e.g. a finished print file) — AI upscaling would take hours on CPU; plain resize is fine.
        print(f"  upscale: {img.width}px is already large, plain resize")
        return img
    scale = 2 if need <= 2 else 3 if need <= 3 else 4
    binary = _binary()
    if not binary:
        print("  upscale: Real-ESRGAN not installed, using plain resize")
        return img
    alpha = img.getchannel("A")
    rgb = Image.new("RGB", img.size, (255, 255, 255))
    rgb.paste(img, mask=alpha)
    with tempfile.TemporaryDirectory() as d:
        src, dst = os.path.join(d, "in.png"), os.path.join(d, "out.png")
        rgb.save(src)
        r = subprocess.run([str(binary), "-i", src, "-o", dst, "-n", MODEL, "-s", str(scale),
                            "-m", str(binary.parent / "models")], capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(dst):
            print("  upscale failed, using plain resize:", r.stderr[-300:])
            return img
        big = Image.open(dst).convert("RGBA")
    # Real-ESRGAN sharpens the colors; the transparency mask is scaled smoothly to match.
    big.putalpha(alpha.resize(big.size, Image.LANCZOS))
    print(f"  upscale: {img.width}px -> {big.width}px (Real-ESRGAN x{scale})")
    return big
