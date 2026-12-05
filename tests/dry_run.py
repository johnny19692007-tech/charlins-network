"""Offline rehearsal: runs the whole Studio pipeline with fake AI answers, no keys needed.

  python -m tests.dry_run      -> writes out/digest.html
"""
from network import bus, llm
from agents.studio import run


def fake(system, prompt):
    if "# Skill: research" in system:
        return {"insights": ["test"], "ideas": [], "prices": {}}
    if "# Skill: verify" in system:
        return {"intro": "Test batch.", "notes": {}, "lessons": ["Test lesson from dry run"]}
    if "# Skill: brief" in system:
        return {"briefs": [
            {"title": "Pickup Day Sticker Sheet", "use": "giveaway",
             "why": "Hand these out with every pre-order bag on Jan 17 so customers stick the rooster on laptops around Bentley.",
             "needed_by": "2027-01-12", "fulfillment": "bulk", "bulk_kind": "sticker", "bulk_size_in": [3, 3],
             "bulk_est_total": 79, "preferred_color": "white",
             "quantity": 50, "product_color_hex": "#FFFFFF", "design_brief": "Rooster + 'CHARLIN'S JERK' + '@charlinsjerk'", "include_logo": True,
             "from_request": None},
            {"title": "Booth Apron", "use": "internal",
             "why": "Looks legit at Boston Public Market and in E-Hub photos.", "needed_by": "2027-01-15",
             "fulfillment": "pod", "product_search": "apron", "preferred_color": "black", "product_color_hex": "#111111", "quantity": 2,
             "design_brief": "Yellow 'CHARLIN'S' wordmark", "include_logo": True, "from_request": "x"}]}
    if "# Skill: design" in system:
        return {"image_prompt": "Flat screen-print rooster badge, yellow/green/red on transparent, text CHARLIN'S JERK",
                "size": "1024x1024"}
    if "# Skill: review" in system:
        return {"score": 9, "approve": True, "issues": "", "strengths": "bold, readable, on-brand"}
    if "# Skill: inbox" in system:
        return {"actions": []}
    raise ValueError("unexpected prompt")


if __name__ == "__main__":
    llm.MOCK = fake
    bus.post("studio.request", "test", {"text": "Aprons for the market booth"})
    pitches = run.pitch_cycle()
    print(f"OK: {len(pitches)} pitches")
