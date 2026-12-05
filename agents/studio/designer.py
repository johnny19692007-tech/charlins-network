"""Helper 2 — Designer. Turns a brief into print-ready artwork.

Image AI is bad at spelling, so the art is generated WITHOUT any words and the Designer
typesets the exact text itself with a real font (Anton). Spelling is always perfect.
"""
import json
from network import config, images, llm
from .rules import DESIGN_RULES

SYSTEM = """You art-direct PRINT artwork for Charlin's (Jamaican jerk chicken brand).
You write a prompt for an image model that draws the ILLUSTRATION ONLY, and you separately
specify the exact words, which we typeset ourselves in a bold condensed font.

Image prompt rules: flat vector / screen-print illustration, bold shapes, thick clean outlines,
limited palette using the brand hex colors, centered single subject, NO words, NO letters,
NO numbers, NO logos, NO product mockup. Under 900 characters.
Text rules: short and punchy (max 3 lines, max ~28 characters per line), spelled exactly as
the brief asks. Use brand colors that contrast with the product color (product_color_hex).

"""+DESIGN_RULES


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
    return llm.ask_json(SYSTEM, p)


def make(brief, company, revision_notes=None, aspect=1.0):
    shape = "wide (landscape)" if aspect >= 1.4 else "tall (portrait)" if aspect <= 0.72 else "roughly square"
    spec = write_spec(brief, company["brand"], revision_notes, shape)
    art = images.generate(spec["image_prompt"][:1500])
    png = images.compose(art, spec.get("text_lines") or [], spec.get("text_position", "below"),
                         aspect, config.ROOT / "assets/fonts/Anton-Regular.ttf")
    if brief.get("include_logo"):
        png = images.add_logo(png, config.ROOT / company["brand"]["logo_file"])
    return png, spec
