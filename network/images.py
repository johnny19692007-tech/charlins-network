"""Image generation + print-file prep."""
import base64
import re
import io
import textwrap
from PIL import Image, ImageDraw, ImageFont
from . import config

import requests


class ImageQuotaError(RuntimeError):
    """Cloudflare's free daily image allowance is used up (resets 00:00 UTC). Retrying is pointless."""


def generate(prompt, size="1024x1024", transparent=True, _retry=False, seed=None):
    """Returns PNG bytes. Free: Cloudflare Workers AI (Flux) + local background removal."""
    if config.OFFLINE_IMAGES:
        return _placeholder(prompt, size)
    url = (f"https://api.cloudflare.com/client/v4/accounts/{config.CF_ACCOUNT_ID}"
           f"/ai/run/{config.IMAGE_MODEL}")
    r = requests.post(url, headers={"Authorization": f"Bearer {config.CF_API_TOKEN}"},
                      json={"prompt": (prompt[:1700] + ". Plain solid white background, flat vector print artwork, no text."),
                            "steps": 8}, timeout=120)  # this model has no seed: each call already differs
    if r.status_code >= 400 and "NSFW" in r.text and not _retry:
        safe = prompt
        for w, rep in (("thighs", "chicken pieces"), ("thigh", "chicken piece"), ("breast", "chicken"), ("flesh", ""),
                       ("raw", ""), ("meat", "chicken"), ("blood", ""), ("skin", "surface"), ("bare", ""), ("juicy", "")):
            safe = re.sub(w, rep, safe, flags=re.I)
        return generate("Family-friendly cartoon food illustration. " + safe, size, transparent, _retry=True, seed=seed)
    if r.status_code == 429 or "daily free allocation" in r.text:
        raise ImageQuotaError(f"Cloudflare free daily image allowance used up: {r.text[:200]}")
    if r.status_code >= 400:
        raise RuntimeError(f"Cloudflare image {r.status_code}: {r.text[:300]}")
    img = Image.open(io.BytesIO(base64.b64decode(r.json()["result"]["image"]))).convert("RGBA")
    if transparent:
        img = remove_background(img)
    return to_png(img)


_rembg = None


def remove_background(img):
    """Free, runs on the GitHub server (rembg, small isnet model). Skips quietly if not installed."""
    global _rembg
    try:
        from rembg import new_session, remove
    except ImportError:
        return img
    if _rembg is None:
        _rembg = new_session("isnet-general-use")
    return remove(img, session=_rembg)


# Brand palette (black, yellow, green, red) + white. Checked and snapped in code, before the Critic.
PALETTE = ["#111111", "#F7C600", "#0E8A3A", "#D7261E", "#FFFFFF"]
OFF_PALETTE_MAX = 0.8    # only images almost entirely off-brand (photo look, neon, pastel) are dropped
_FAR = 90                 # RGB distance that counts as "far" from every palette colour


def palette_check(png, palette=PALETTE):
    """Share of visible pixels that are far from every brand colour (0 = perfectly on palette)."""
    img = Image.open(io.BytesIO(png)).convert("RGBA")
    img.thumbnail((256, 256))
    pal = [_hex(c)[:3] for c in palette]
    px = [p for p in img.getdata() if p[3] > 128]
    if not px:
        return 1.0
    far = sum(1 for p in px if min((p[0]-c[0])**2 + (p[1]-c[1])**2 + (p[2]-c[2])**2 for c in pal) > _FAR * _FAR)
    return far / len(px)


def snap_to_palette(png, palette=PALETTE):
    """Flatten the art to exactly the brand colours (keeps transparency). Prints clean, no muddy shading."""
    img = Image.open(io.BytesIO(png)).convert("RGBA")
    alpha = img.getchannel("A").point(lambda a: 255 if a > 128 else 0)
    flat = []
    for c in palette:
        flat += list(_hex(c)[:3])
    pal_img = Image.new("P", (1, 1))
    pal_img.putpalette(flat + flat[:3] * (256 - len(palette)))
    snapped = img.convert("RGB").quantize(palette=pal_img, dither=Image.Dither.NONE).convert("RGBA")
    snapped.putalpha(alpha)
    return to_png(snapped)


SIZES = {"xl": 0.16, "l": 0.11, "m": 0.075}  # text height as a share of canvas width


def _hex(c):
    c = (c or "#111111").lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) + (255,)


def _text_block(lines, width, font_path):
    """Render text lines centered, each shrunk to fit the width. Returns RGBA image."""
    rendered = []
    for ln in lines:
        txt = str(ln.get("text", "")).strip()
        if not txt:
            continue
        size = int(width * SIZES.get(ln.get("size", "l"), 0.11))
        while True:
            font = ImageFont.truetype(str(font_path), size)
            box = font.getbbox(txt, stroke_width=max(2, size // 25))
            if box[2] - box[0] <= width * 0.94 or size < 20:
                break
            size = int(size * 0.92)
        color = _hex(ln.get("color"))
        stroke = (17, 17, 17, 255) if color[:3] != (17, 17, 17) else (255, 255, 255, 255)
        sw = max(2, size // 25)
        w, h = box[2] - box[0], box[3] - box[1]
        im = Image.new("RGBA", (w + 4, h + 4), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((2 - box[0], 2 - box[1]), txt, font=font, fill=color,
                                stroke_width=sw, stroke_fill=stroke)
        rendered.append(im)
    if not rendered:
        return None
    gap = int(width * 0.02)
    block = Image.new("RGBA", (width, sum(r.height for r in rendered) + gap * (len(rendered) - 1)), (0, 0, 0, 0))
    y = 0
    for r in rendered:
        block.alpha_composite(r, ((width - r.width) // 2, y))
        y += r.height + gap
    return block


def compose(art_png, lines, position, aspect, font_path, logo_path=None, stack=False):
    """Put the AI illustration and perfectly-spelled text together on a transparent canvas
    shaped exactly like the product's print area (aspect = width / height).
    If a logo is given it gets its own reserved zone (top-left), never overlapping art or text."""
    out = _compose(art_png, lines, position, aspect, font_path, reserve_top=bool(logo_path and logo_path.exists()),
                   stack=stack)
    if not (logo_path and logo_path.exists()):
        return out
    canvas = Image.open(io.BytesIO(out)).convert("RGBA")
    logo = Image.open(logo_path).convert("RGBA")
    zone_h = int(canvas.height * LOGO_ZONE)
    lh = int(zone_h * 0.86)
    logo = logo.resize((int(logo.width * lh / logo.height), lh), Image.LANCZOS)
    # thin white outline so the black rooster still reads on dark products
    from PIL import ImageFilter
    ow = max(3, lh // 40)
    halo_a = logo.getchannel("A").filter(ImageFilter.MaxFilter(ow * 2 + 1))
    halo = Image.new("RGBA", logo.size, (255, 255, 255, 255)); halo.putalpha(halo_a)
    pad = int(min(canvas.size) * 0.03)
    pos = (pad, (zone_h - lh) // 2 + pad // 2)
    canvas.alpha_composite(halo, pos)
    canvas.alpha_composite(logo, pos)
    return to_png(canvas)


LOGO_ZONE = 0.16  # share of canvas height reserved at the top for the logo


OUTLINE = 0.035  # die-cut outline width as a share of the art's longest side


def outline(art, color=(255, 255, 255, 255), frac=OUTLINE):
    """Thick solid outline around the whole illustration (like a die-cut sticker border).
    Drawn in code so it is exactly right every time, whatever the image model did."""
    from PIL import ImageFilter
    w = max(4, int(max(art.size) * frac))
    m = w * 3  # margin wide enough that the grown outline never touches the edge
    big = Image.new("RGBA", (art.width + 2 * m, art.height + 2 * m), (0, 0, 0, 0))
    big.alpha_composite(art, (m, m))
    a = big.getchannel("A").point(lambda v: 255 if v > 100 else 0)
    # fast dilation: blur then threshold, then a light blur for a smooth edge
    grown = a.filter(ImageFilter.GaussianBlur(w * 0.6)).point(lambda v: 255 if v > 6 else 0)
    grown = grown.filter(ImageFilter.GaussianBlur(1.2))
    band = Image.new("RGBA", big.size, color)
    band.putalpha(grown)
    band.alpha_composite(big)
    return band.crop(band.getbbox() or (0, 0, *band.size))


def _compose(art_png, lines, position, aspect, font_path, reserve_top=False, stack=False):
    art = Image.open(io.BytesIO(art_png)).convert("RGBA")
    bbox = art.getbbox()
    if bbox:
        art = art.crop(bbox)  # trim empty space around the illustration
    aspect = aspect or 1.0
    W, H = (int(1024 * aspect), 1024) if aspect >= 1 else (1024, int(1024 / aspect))
    if reserve_top:  # lay everything out in the area below the logo zone, then place it there
        top = int(H * LOGO_ZONE)
        inner = _compose(art_png, lines, position, W / (H - top), font_path, stack=stack)
        inner_img = Image.open(io.BytesIO(inner)).convert("RGBA").resize((W, H - top), Image.LANCZOS)
        full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        full.alpha_composite(inner_img, (0, top))
        return to_png(full)
    art = outline(art)
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    has_text = font_path.exists() and position != "none" and lines
    if not has_text:
        art.thumbnail((int(W * 0.92), int(H * 0.92)))
        canvas.alpha_composite(art, ((W - art.width) // 2, (H - art.height) // 2))
        return to_png(canvas)
    if stack:  # hats: one big centred illustration, one line of text underneath
        text = _text_block(lines[:1], int(min(W * 0.92, H * 1.8)), font_path)
        if text and text.height > H * 0.2:
            text = text.resize((int(text.width * H * 0.2 / text.height), int(H * 0.2)), Image.LANCZOS)
        th = text.height if text else 0
        pad = int(H * 0.03)
        art.thumbnail((int(W * 0.92), H - th - pad * 3))
        top = (H - (art.height + pad + th)) // 2
        canvas.alpha_composite(art, ((W - art.width) // 2, top))
        if text:
            canvas.alpha_composite(text, ((W - text.width) // 2, top + art.height + pad))
        return to_png(canvas)
    if aspect >= 1.4:  # wide: art left, text right
        text = _text_block(lines, int(W * 0.5), font_path)
        art.thumbnail((int(W * 0.44), int(H * 0.9)))
        canvas.alpha_composite(art, (int(W * 0.03), (H - art.height) // 2))
        if text:
            canvas.alpha_composite(text, (int(W * 0.48), (H - text.height) // 2))
        return to_png(canvas)
    text = _text_block(lines, int(W * 0.92), font_path)
    th = text.height if text else 0
    pad = int(min(W, H) * 0.04)
    art.thumbnail((int(W * 0.9), H - th - pad * 3))
    total = art.height + pad + th
    top = (H - total) // 2
    if position == "above" and text:
        canvas.alpha_composite(text, ((W - text.width) // 2, top))
        canvas.alpha_composite(art, ((W - art.width) // 2, top + th + pad))
    else:
        canvas.alpha_composite(art, ((W - art.width) // 2, top))
        if text:
            canvas.alpha_composite(text, ((W - text.width) // 2, top + art.height + pad))
    return to_png(canvas)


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


def on_color(png, hex_color):
    """Preview the transparent design on the product's color."""
    art = Image.open(io.BytesIO(png)).convert("RGBA")
    try:
        bg = Image.new("RGBA", art.size, _hex(hex_color))
    except Exception:
        bg = Image.new("RGBA", art.size, (255, 255, 255, 255))
    bg.alpha_composite(art)
    return to_png(bg)


def thumb(png, max_side=768):
    img = Image.open(io.BytesIO(png)).convert("RGBA")
    img.thumbnail((max_side, max_side))
    return to_png(img)


def _runs(mask):
    out, start = [], None
    for i, v in enumerate(list(mask) + [False]):
        if v and start is None:
            start = i
        if not v and start is not None:
            out.append((start, i))
            start = None
    return out


def split_print(im):
    """A finished print file -> (main illustration, text band or None). Drops small detached corner
    marks (e.g. the little logo) so the reused art can be laid out bigger."""
    import numpy as np
    a = np.array(im.convert("RGBA"))[:, :, 3] > 20
    c0, c1 = max(_runs(a.any(0)), key=lambda r: r[1] - r[0])
    im, a = im.crop((c0, 0, c1, im.height)), a[:, c0:c1]
    rows = [r for r in _runs(a.any(1)) if r[1] - r[0] > 8]
    art = im.crop((0, rows[0][0], im.width, rows[0][1]))
    art = art.crop(art.getbbox())
    text = None
    if len(rows) > 1:
        text = im.crop((0, rows[-1][0], im.width, rows[-1][1]))
        text = text.crop(text.getbbox())
    return art, text


def big_layout(art, text, aspect):
    """Illustration as large as the print area allows; on a wide area (hats) the text goes beside it."""
    pad = max(6, art.height // 60)
    if text is None:
        return to_png(art)
    if aspect >= 1.4:
        th = min(int(art.height * 0.4), text.height * art.height // max(text.height, 1))
        ts = min(th / text.height, (art.height * aspect - art.width - 6 * pad) / text.width)
        t = text.resize((max(1, int(text.width * ts)), max(1, int(text.height * ts))), Image.LANCZOS)
        W = art.width + 4 * pad + t.width + 2 * pad
        canvas = Image.new("RGBA", (W, art.height + 2 * pad), (0, 0, 0, 0))
        canvas.alpha_composite(art, (pad, pad))
        canvas.alpha_composite(t, (pad + art.width + 4 * pad, (canvas.height - t.height) // 2))
        return to_png(canvas)
    ts = art.width * 0.9 / text.width
    t = text.resize((int(text.width * ts), int(text.height * ts)), Image.LANCZOS)
    canvas = Image.new("RGBA", (max(art.width, t.width) + 2 * pad, art.height + t.height + 4 * pad), (0, 0, 0, 0))
    canvas.alpha_composite(art, ((canvas.width - art.width) // 2, pad))
    canvas.alpha_composite(t, ((canvas.width - t.width) // 2, art.height + 3 * pad))
    return to_png(canvas)


def name_and_logo(text, logo_path, font_path, aspect):
    """Back-of-product print: the real rooster logo with the name beside it (wide areas) or under it."""
    logo = Image.open(logo_path).convert("RGBA")
    logo = logo.crop(logo.getbbox())
    logo = logo.resize((int(logo.width * 600 / logo.height), 600), Image.LANCZOS)
    logo = outline(logo)
    txt = _text_block([{"text": text, "color": "#111111", "size": "xl"}], 1400, font_path)
    txt = txt.crop(txt.getbbox())
    return big_layout(logo, txt, aspect)
