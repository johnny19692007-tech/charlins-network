"""Helper 3 — Brand Critic. Looks at the actual artwork and sends it back if it's not good enough."""
import json
from network import config, images, llm
from . import team

def system():
    return team.skill("review")


def review(png, brief, company, spec=None, min_score=7):
    logo_ok = (config.ROOT / company["brand"]["logo_file"]).exists()
    p = f"""BRIEF: {json.dumps(brief)}
{"" if logo_ok else "NOTE: the logo file isn't uploaded yet, so do NOT mark the design down for a missing logo."}
BRAND: {json.dumps(company['brand'])}
INTENDED TEXT (typeset exactly): {json.dumps((spec or {}).get('text_lines'))}
Return {{"score": int, "approve": bool, "issues": "specific fixes, empty if approved", "strengths": "..."}}"""
    if config.OFFLINE_LLM and llm.MOCK is None:
        return {"score": 0, "approve": True, "issues": "", "strengths": "offline"}
    preview = images.on_color(png, brief.get("product_color_hex") or "#FFFFFF")
    out = llm.ask_json(system(), p + f"\nThis run requires a score of at least {min_score}/10 to approve.",
                       images=[images.thumb(preview)], model=team.CHECK)
    out["approve"] = bool(out.get("approve")) and int(out.get("score") or 0) >= min_score
    return out
