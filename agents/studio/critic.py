"""Helper 3 — Brand Critic. Looks at the actual artwork and sends it back if it's not good enough."""
import json
from network import config, images, llm

SYSTEM = """You are a tough brand and print-production reviewer for Charlin's (Jamaican jerk chicken).
Look at the artwork image and judge it against the brief and brand. Check: text spelled exactly
right, readable at print size, on-brand colors, nothing stereotyped or off-brand, would a customer
actually want/keep this, print-safe (no tiny details, no photo backgrounds, no fake mockup).
Score 1-10. Approve only at 8+."""


def review(png, brief, company):
    logo_ok = (config.ROOT / company["brand"]["logo_file"]).exists()
    p = f"""BRIEF: {json.dumps(brief)}
{"" if logo_ok else "NOTE: the logo file isn't uploaded yet, so do NOT mark the design down for a missing logo."}
BRAND: {json.dumps(company['brand'])}
Return {{"score": int, "approve": bool, "issues": "specific fixes, empty if approved", "strengths": "..."}}"""
    if config.OFFLINE_LLM and llm.MOCK is None:
        return {"score": 0, "approve": True, "issues": "", "strengths": "offline"}
    return llm.ask_json(SYSTEM, p, images=[images.thumb(png)])
