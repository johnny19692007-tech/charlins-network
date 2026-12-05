"""Helper 2 — Designer. Turns a brief into print-ready artwork."""
import json
from network import config, images, llm

SYSTEM = """You write prompts for an image model that makes PRINT artwork (not product photos).
Rules for the artwork: flat vector/screen-print style, bold shapes, crisp edges, transparent
background, no product mockup, no shadows of a shirt or mug, centered composition, spell all
text EXACTLY as given and keep text short, use the given brand hex colors, leave clean space at
the bottom when the real logo will be stamped on."""


def write_prompt(brief, brand, revision_notes=None):
    p = f"""BRIEF: {json.dumps(brief)}
BRAND: {json.dumps(brand)}
{"FIX THESE ISSUES FROM THE BRAND CRITIC: " + revision_notes if revision_notes else ""}
Return {{"image_prompt": "...", "size": "1024x1024" | "1536x1024" | "1024x1536"}}
(wide for banners, tall for posters, square otherwise)."""
    return llm.ask_json(SYSTEM, p)


def make(brief, company, revision_notes=None):
    spec = write_prompt(brief, company["brand"], revision_notes)
    png = images.generate(spec["image_prompt"], size=spec.get("size", "1024x1024"))
    if brief.get("include_logo"):
        png = images.add_logo(png, config.ROOT / company["brand"]["logo_file"])
    return png, spec
