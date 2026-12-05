"""DIRECTOR (Opus) + its research worker (Haiku).

  research()  Haiku worker gathers facts with web search
  plan()      Opus writes the briefs  → check gate → sent back with reasons if it fails
  verify()    Opus reviews the finished batch, writes the email intro, notes and LESSONS
"""
import json
from datetime import date

from network import config, llm
from . import team

BRIEF_SCHEMA = """{"briefs": [{
  "title": "short product name",
  "use": "giveaway" | "internal",
  "why": "2-3 sentences: the business reason and which event/deadline it serves",
  "needed_by": "YYYY-MM-DD or null",
  "fulfillment": "pod" | "bulk",
  "product_search": "one catalog keyword, e.g. 'apron', 'tote', 'trucker hat', 'poster', 'mug' (pod only)",
  "bulk_kind": "sticker" | "label" | "flyer" (bulk only),
  "bulk_size_in": [width_inches, height_inches] (bulk only, e.g. [3, 3]),
  "bulk_est_total": estimated USD total at the bulk shop (bulk only),
  "preferred_color": "product color name",
  "product_color_hex": "#hex of that product color",
  "quantity": integer,
  "design_brief": "the ONE illustration to draw, the exact text lines (max 3, max 28 chars each), brand colors",
  "include_logo": true/false,
  "from_request": "request id or null",
  "reuse_pitch": "number of a PAST pitch whose finished artwork goes on this product as-is (e.g. John: 'I like 19,
     put it on the trucker, bigger') — the art is reused and fills the new print area; null otherwise",
  "reuse_keep_text": "with reuse_pitch: false to drop the old design's words and keep only the illustration",
  "back_print": "words for a SECOND print on the BACK of the product (e.g. back of a hat), drawn in code with the
     rooster logo beside them, e.g. \"CHARLIN'S\"; null otherwise",
  "reuse_design_of": "exact title of ANOTHER brief in this batch whose approved artwork this product should
     reuse (e.g. a hat that matches a shirt with the same theme) — saves a whole design round; null otherwise"
}]}"""


def research(company):
    if config.OFFLINE_LLM and llm.MOCK is None:
        return {}
    try:
        return llm.ask_json(team.skill("research", with_rules=False, with_lessons=False),
                            f"Today is {date.today().isoformat()}.\nCOMPANY FILE:\n{json.dumps(company, default=str)}",
                            model=team.WORKER, web=True, max_tokens=8000)
    except Exception as e:  # research is helpful, not required
        print(f"[research] skipped: {e}")
        return {}


PICTURE_NOTE = """JOHN ATTACHED PICTURES (shown above, in request order). When a request says "these designs" or
"like this", it means THESE pictures. Study them: subject, style, character, colours, layout, product. Each
brief for that request must name the picture's product type unless he asks otherwise, and its design_brief
must describe concretely what to carry over (style, mood, composition) and what to make new. Never copy
someone else's artwork, logo or characters: take the idea and the energy, draw it as Charlin's own."""

def plan(company, memory_summary, requests, n, notes, objective=None, avoid=None, direction=None, pictures=None):
    system = team.skill("brief")
    obj = ""
    if objective:
        obj = f"""
THIS RUN'S OBJECTIVE FROM JOHN (overrides your usual mix — follow it exactly):
{objective.get('focus')}
Every design must be good enough to score {objective.get('min_score', 7)}/10 with a tough brand critic, so
keep each design simple, bold and clearly on-brand.
"""
    if avoid:
        obj += f"""
ALREADY DONE OR FAILED THIS RUN — make {n} NEW, different briefs (learn from the failures):
{json.dumps(avoid, indent=1)}
"""
    rnd = f"""
THIS WEEK'S DIRECTION FROM R&D (season, calendar and trends, checked against John's taste). Follow it
unless John's request or this run's objective says otherwise:
{json.dumps(direction, indent=1)}
""" if direction else ""
    base = f"""Today is {date.today().isoformat()}.
{obj}{rnd}

COMPANY FILE:
{json.dumps(company, indent=1, default=str)}

RESEARCH WORKER'S NOTES:
{json.dumps(notes, indent=1)}

HISTORY + JOHN'S FEEDBACK:
{json.dumps(memory_summary, indent=1)}

JOHN'S OPEN REQUESTS (handle these first, they count toward the total):
{json.dumps(requests, indent=1)}
{PICTURE_NOTE if pictures else ""}

Produce exactly {n} product briefs as JSON:
{BRIEF_SCHEMA}"""
    prompt, briefs = base, []
    for attempt in range(3):
        briefs = llm.ask_json(system, prompt, model=team.DIRECTOR, max_tokens=6000, images=pictures)["briefs"]
        errs = team.check_briefs(briefs, n, (objective or {}).get("allowed_products"))
        print(f"[director] briefs check {'PASS' if not errs else 'FAIL: ' + '; '.join(errs)}")
        if not errs:
            break
        prompt = base + "\n\nYOUR LAST ATTEMPT FAILED THE CHECK. Fix every problem:\n- " + "\n- ".join(errs) \
            + "\n\nLAST ATTEMPT:\n" + json.dumps({"briefs": briefs})
    return briefs


def verify(pitches, rejected):
    """Final pass: intro for the email, a note per pitch, and lessons for next time."""
    if not (pitches or rejected) or (config.OFFLINE_LLM and llm.MOCK is None):
        return {"intro": None, "notes": {}}
    view = [{"no": p["no"], "title": p["title"], "use": p["use"], "why": p["why"], "needed_by": p.get("needed_by"),
             "product": p["production"].get("product_name"), "qty": p["production"].get("quantity"),
             "total": p.get("total"), "route": p["production"].get("route"),
             "critic": {k: p["critic"].get(k) for k in ("score", "strengths")},
             "sent_back": p.get("sent_back", [])} for p in pitches]
    out = llm.ask_json(team.skill("verify", with_rules=False), f"""PITCHES THAT PASSED:
{json.dumps(view, indent=1)}

WORK REJECTED OR SENT BACK THIS RUN:
{json.dumps(rejected, indent=1)}

Return {{"intro": "1-2 sentences", "notes": {{"<pitch no>": "one line"}}, "lessons": ["..."]}}""",
                       model=team.DIRECTOR, max_tokens=2000)
    team.add_lessons(out.get("lessons"))
    print(f"[director] verify done, {len(out.get('lessons') or [])} new lesson(s)")
    return out
