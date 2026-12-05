"""Helper 2 — Designer. Turns a brief into print-ready artwork.

Image AI is bad at spelling, so the art is generated WITHOUT any words and the Designer
typesets the exact text itself with a real font (Anton). Spelling is always perfect.
"""
import json
from network import config, images, llm
from . import team

def system():
    return team.skill("design")


HAT_WORDS = ("hat", "cap", "trucker", "snapback", "visor")


HAT_NOTE = """THIS IS A HAT: the layout is one big centred illustration with exactly ONE short text line
underneath (max 16 characters). Draw ONE large, simple, chunky subject that reads from across a
room — no small details, no busy scenes. text_lines must have exactly 1 entry."""


def is_hat(brief):
    return any(w in (str(brief.get("product_search", "")) + " " + brief.get("title", "")).lower() for w in HAT_WORDS)


def write_spec(brief, brand, revision_notes=None, shape="square"):
    p = f"""BRIEF: {json.dumps(brief)}
BRAND: {json.dumps(brand)}
{"FIX THESE ISSUES FROM THE BRAND CRITIC: " + revision_notes if revision_notes else ""}
Return {{
 "image_prompt": "illustration only, no text, under 900 chars",
 "text_lines": [{{"text": "EXACT WORDS", "color": "#hex", "size": "xl" | "l" | "m"}}],
 "text_position": "below" | "above" | "none"
}}
The print area on the real product is {shape} — compose for that shape.
{HAT_NOTE if is_hat(brief) else ""}
A thick white die-cut outline is added around the whole illustration in code afterwards: don't ask
the image model for an outer outline; spend the prompt on the subject's shape and colours."""
    return llm.ask_json(system(), p, model=team.WORKER)


CANDIDATES = int(config.env("DESIGN_CANDIDATES", "3"))  # images per prompt; the Critic picks the best
# Flatten art to exactly the 4 brand colours? Off by default: it kills shading and detail.
PALETTE_SNAP = config.env("PALETTE_SNAP", "0") == "1"


def _candidate_arts(prompt, brief):
    """Generate a few variations of one prompt (different seeds) and drop only the ones that are
    almost entirely off-brand. Shading and detail are kept (snap only if PALETTE_SNAP=1).
    Always returns at least one."""
    import random
    from concurrent.futures import ThreadPoolExecutor
    seeds = [random.randint(1, 2**31 - 1) for _ in range(max(1, CANDIDATES))]
    with ThreadPoolExecutor(max_workers=len(seeds)) as pool:
        arts = [a for a in pool.map(lambda sd: _safe_generate(prompt, sd), seeds) if a]
    if not arts:
        raise RuntimeError("image generation failed for every candidate")
    scored = sorted(((images.palette_check(a), a) for a in arts), key=lambda x: x[0])
    keep = [a for off, a in scored if off <= images.OFF_PALETTE_MAX] or [scored[0][1]]
    dropped = len(arts) - len(keep)
    team.log(brief["title"], f"{len(arts)} images, {dropped} off-palette dropped"
             + (f" (best was {scored[0][0]:.0%} off)" if dropped == len(arts) - 1 and scored[0][0] > images.OFF_PALETTE_MAX else ""))
    return [images.snap_to_palette(a) for a in keep] if PALETTE_SNAP else keep


def _safe_generate(prompt, seed):
    try:
        return images.generate(prompt, seed=seed)
    except images.ImageQuotaError:
        raise  # stop the whole run, see run.pitch_cycle
    except Exception as e:
        print(f"[designer] image failed: {e}")
        return None


def compose(art, spec, brief, company, aspect):
    hat = is_hat(brief)
    lines = (spec.get("text_lines") or [])[:1] if hat else (spec.get("text_lines") or [])
    return images.compose(art, lines, "below" if hat else spec.get("text_position", "below"),
                          aspect, config.ROOT / "assets/fonts/Anton-Regular.ttf",
                          logo_path=(config.ROOT / company["brand"]["logo_file"]) if brief.get("include_logo") else None,
                          stack=hat)


def make(brief, company, revision_notes=None, aspect=1.0):
    """Returns (candidate PNGs, spec, raw arts). Each candidate is fully composed for the product shape."""
    shape = "wide (landscape)" if aspect >= 1.4 else "tall (portrait)" if aspect <= 0.72 else "roughly square"
    spec = write_spec(brief, company["brand"], revision_notes, shape)
    for _ in range(2):  # check gate on the worker's spec: send back with reasons
        errs = team.check_design_spec(spec)
        if not errs:
            break
        team.log(brief["title"], "design spec check FAIL: " + "; ".join(errs))
        spec = write_spec(brief, company["brand"], ((revision_notes or "") + " SPEC CHECK FAILED: " + "; ".join(errs)), shape)
    arts = _candidate_arts(spec["image_prompt"][:1500], brief)
    return [compose(a, spec, brief, company, aspect) for a in arts], spec, arts
