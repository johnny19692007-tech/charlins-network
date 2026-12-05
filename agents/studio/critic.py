"""Helper 3 — Brand Critic. Looks at the actual artwork and sends it back if it's not good enough."""
import json
from network import config, images, llm
from . import team

def system():
    return team.skill("review")


def review(pngs, brief, company, spec=None, min_score=7):
    """Judge one or several candidate designs in ONE call and pick the best.
    pngs: PNG bytes or a list of them. Returns the review of the best one, with "best" = its index."""
    if isinstance(pngs, (bytes, bytearray)):
        pngs = [pngs]
    logo_ok = (config.ROOT / company["brand"]["logo_file"]).exists()
    many = len(pngs) > 1
    p = f"""BRIEF: {json.dumps(brief)}
{"" if logo_ok else "NOTE: the logo file isn't uploaded yet, so do NOT mark the design down for a missing logo."}
BRAND: {json.dumps(company['brand'])}
INTENDED TEXT (typeset exactly): {json.dumps((spec or {}).get('text_lines'))}
{f"You are shown {len(pngs)} candidate versions of this design (image 1 = index 0, image 2 = index 1, ...). Pick the single best one and score THAT one." if many else ""}
Return {{"best": int (0-based index of the best candidate), "score": int, "approve": bool, "issues": "specific fixes for the best one, empty if approved", "strengths": "..."}}"""
    if config.OFFLINE_LLM and llm.MOCK is None:
        return {"best": 0, "score": 0, "approve": True, "issues": "", "strengths": "offline"}
    color = brief.get("product_color_hex") or "#FFFFFF"
    thumbs = [images.thumb(images.on_color(png, color), 768 if not many else 640) for png in pngs]
    out = llm.ask_json(system(), p + f"\nThis run requires a score of at least {min_score}/10 to approve.",
                       images=thumbs, model=team.CHECK)
    try:
        best = int(out.get("best") or 0)
    except (TypeError, ValueError):
        best = 0
    out["best"] = best if 0 <= best < len(pngs) else 0
    out["approve"] = bool(out.get("approve")) and int(out.get("score") or 0) >= min_score
    return out
