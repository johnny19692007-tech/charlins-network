"""Image generation + print-file prep."""
import base64
import io
import textwrap
from PIL import Image, ImageDraw, ImageFont
from . import config

import requests


def generate(prompt, size="1024x1024", transparent=True):
    """Returns PNG bytes. Free: Cloudflare Workers AI (Flux) + local background removal."""
    if config.OFFLINE_IMAGES:
        return _placeholder(prompt, size)
    url = (f"https://api.cloudflare.com/client/v4/accounts/{config.CF_ACCOUNT_ID}"
           f"/ai/run/{config.IMAGE_MODEL}")
    r = requests.post(url, headers={"Authorization": f"Bearer {config.CF_API_TOKEN}"},
                      json={"prompt": prompt + ". Plain solid white background, flat vector print artwork.",
                            "steps": 8}, timeout=120)
    if r.status_code >= 400:
        raise RuntimeError(f"Cloudflare image {r.status_code}: {r.text[:300]}")
    img = Image.open(io.BytesIO(base64.b64decode(r.json()["result"]["image"]))).convert("RGBA")
    if transparent:
        img = remove_background(img)
    return to_png(img)


def remove_background(img):
    """Free, runs on the GitHub server (rembg). Skips quietly if not installed."""
    try:
        from rembg import remove
    except ImportError:
        return img
    return remove(img)


def _placeholder(prompt, size):
    w, h = map(int, size.split("x"))
    img = Image.new("RGBA", (w, h), (247, 198, 0, 255))
    d = ImageDraw.Draw(img)
    d.rectangle([20, 20, w - 20, h - 20], outline=(17, 17, 17, 255), width=12)
    font = ImageFont.load_default()
    d.multiline_text((60, 60), "OFFLINE DESIGN PLACEHOLDER\n\n" + "\n".join(textwrap.wrap(prompt, 60)[:25]),
                     fill=(17, 17, 17, 255), font=font, spacing=6)
    return to_png(img)


def to_png(img):
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def add_logo(png, logo_path, corner="bottom", scale=0.22):
    """Stamp the real rooster logo onto a design (image models can't copy a logo exactly)."""
    if not logo_path.exists():
        return png
    art = Image.open(io.BytesIO(png)).convert("RGBA")
    logo = Image.open(logo_path).convert("RGBA")
    lw = int(art.width * scale)
    logo = logo.resize((lw, int(logo.height * lw / logo.width)), Image.LANCZOS)
    x = (art.width - logo.width) // 2
    y = art.height - logo.height - int(art.height * 0.04) if corner == "bottom" else int(art.height * 0.04)
    art.alpha_composite(logo, (x, y))
    return to_png(art)


def fit_to_printfile(png, width, height):
    """Upscale with Real-ESRGAN, then fit to the print area (keeps proportions, transparent padding)."""
    from .upscale import upscale
    art = Image.open(io.BytesIO(png)).convert("RGBA")
    art = upscale(art, width, height)
    ratio = min(width / art.width, height / art.height)
    art = art.resize((int(art.width * ratio), int(art.height * ratio)), Image.LANCZOS)
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    canvas.alpha_composite(art, ((width - art.width) // 2, (height - art.height) // 2))
    return to_png(canvas)


def thumb(png, max_side=768):
    img = Image.open(io.BytesIO(png)).convert("RGBA")
    img.thumbnail((max_side, max_side))
    return to_png(img)
