"""Helper 3 — Brand Critic. Looks at the actual artwork and sends it back if it's not good enough."""
import json
from network import config, images, llm
from .rules import DESIGN_RULES

SYSTEM = """You are a tough brand and print-production reviewer for Charlin's (Jamaican jerk chicken).
Look at the artwork image and judge it against the brief and brand. Check: text spelled exactly
right, readable at print size, on-brand colors, nothing stereotyped or off-brand, would a customer
actually want/keep this, print-safe (no tiny details, no photo backgrounds, no fake mockup).
Judge the design for what it is meant to be under the design rules below. Don't mark it down for things
the rules exclude (QR codes, sticker sheets, background fills, panels). The image you see is the design
shown ON the product color. Score 1-10. Approve at 7+.

"""+DESIGN_RULES


def review(png, brief, company, spec=None):
    logo_ok = (config.ROOT / company["brand"]["logo_file"]).exists()
    p = f"""BRIEF: {json.dumps(brief)}
{"" if logo_ok else "NOTE: the logo file isn't uploaded yet, so do NOT mark the design down for a missing logo."}
BRAND: {json.dumps(company['brand'])}
INTENDED TEXT (typeset exactly): {json.dumps((spec or {}).get('text_lines'))}
Return {{"score": int, "approve": bool, "issues": "specific fixes, empty if approved", "strengths": "..."}}"""
    if config.OFFLINE_LLM and llm.MOCK is None:
        return {"score": 0, "approve": True, "issues": "", "strengths": "offline"}
    preview = images.on_color(png, brief.get("product_color_hex") or "#FFFFFF")
    return llm.ask_json(SYSTEM, p, images=[images.thumb(preview)])
