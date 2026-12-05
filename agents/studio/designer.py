"""Helper 2 — Designer. Turns a brief into print-ready artwork.

Image AI is bad at spelling, so the art is generated WITHOUT any words and the Designer
typesets the exact text itself with a real font (Anton). Spelling is always perfect.
"""
import json
from network import config, images, llm
from . import team

def system():
    return team.skill("design")


def write_spec(brief, brand, revision_notes=None, shape="square"):
    p = f"""BRIEF: {json.dumps(brief)}
BRAND: {json.dumps(brand)}
{"FIX THESE ISSUES FROM THE BRAND CRITIC: " + revision_notes if revision_notes else ""}
Return {{
 "image_prompt": "illustration only, no text, under 900 chars",
 "text_lines": [{{"text": "EXACT WORDS", "color": "#hex", "size": "xl" | "l" | "m"}}],
 "text_position": "below" | "above" | "none"
}}
The print area on the real product is {shape} — compose for that shape."""
    return llm.ask_json(system(), p, model=team.WORKER)


def make(brief, company, revision_notes=None, aspect=1.0):
    shape = "wide (landscape)" if aspect >= 1.4 else "tall (portrait)" if aspect <= 0.72 else "roughly square"
    spec = write_spec(brief, company["brand"], revision_notes, shape)
    for _ in range(2):  # check gate on the worker's spec: send back with reasons
        errs = team.check_design_spec(spec)
        if not errs:
            break
        team.log(brief["title"], "design spec check FAIL: " + "; ".join(errs))
        spec = write_spec(brief, company["brand"], ((revision_notes or "") + " SPEC CHECK FAILED: " + "; ".join(errs)), shape)
    art = images.generate(spec["image_prompt"][:1500])
    png = images.compose(art, spec.get("text_lines") or [], spec.get("text_position", "below"),
                         aspect, config.ROOT / "assets/fonts/Anton-Regular.ttf",
                         logo_path=(config.ROOT / company["brand"]["logo_file"]) if brief.get("include_logo") else None)
    return png, spec
