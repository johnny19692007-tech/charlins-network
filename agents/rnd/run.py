"""Charlin's R&D — the research & development agent.

Every Sunday evening (for Monday's team presentation) it researches the season, the calendar and
current merch / marketing trends, compares them with what John actually loved, paid for or passed on,
and writes THIS WEEK'S DIRECTION. The Studio's Director reads that direction on every run, so what the
Studio designs shifts with the season and the trends. John also gets an email + a slide deck.

  python -m agents.rnd.run          # research, save direction, email summary + deck
"""
import json
from datetime import date, timedelta
from pathlib import Path

from network import bus, config, llm, mail
from network.memory import Memory
from agents.studio import team
from . import deck

AGENT = "rnd"
HERE = Path(__file__).resolve().parent
OUT = config.DATA / "rnd"
DIRECTION = OUT / "direction.json"
FRESH_DAYS = 8  # a direction older than this is ignored by the Studio

SCHEMA = """{
 "week_of": "YYYY-MM-DD (the Monday)",
 "headline": "the ONE big takeaway for the team, max 120 chars",
 "season": "2-3 short sentences on the season and mood in Boston / at Bentley",
 "calendar": [{"date": "Dec 8", "event": "max 60 chars", "why": "why it matters to Charlin's, max 90 chars"}],
 "trends": [{"trend": "max 70 chars", "implication": "what WE do about it, max 110 chars", "source": "https://..."}],
 "our_results": {"worked": ["max 100 chars each"], "didnt": ["max 100 chars each"]},
 "studio_direction": {
   "themes": ["max 70 chars each"],
   "make": [{"product": "e.g. trucker hat", "idea": "specific design idea, max 110 chars", "when": "date or event"}],
   "do": ["design do, max 90 chars"], "dont": ["design don't, max 90 chars"],
   "colors": "which brand colours / garment colours to lead with, max 120 chars"},
 "marketing": [{"idea": "max 100 chars", "channel": "Instagram / campus / pop-up ...", "when": "max 30 chars", "effort": "low | medium"}],
 "experiments": ["a small test to run this week + how we'll know it worked, max 120 chars"],
 "sources": ["every URL you used"]
}
Sizes: calendar 3-6, trends 3-5, worked/didnt 1-4 each, themes 2-4, make 3-6, do/dont 2-5 each,
marketing 3-5, experiments 1-3."""


def system():
    return "\n\n".join([(HERE.parent / "studio" / "CLAUDE.md").read_text(), (HERE / "skill.md").read_text(),
                        "STUDIO LESSONS (what the design team has learned):\n" + team.lessons()])


def history():
    """What John actually did with the Studio's work: the strongest signal."""
    m = Memory("studio").data
    fb = {}
    for f in m["feedback"]:
        fb.setdefault(f.get("pitch_no"), []).append(f"{f.get('verdict')}: {f.get('text')}")
    pitches = [{"no": p["no"], "date": p.get("date"), "title": p["title"], "product": p.get("product"),
                "status": p.get("status"), "john_said": fb.get(p["no"], [])} for p in m["pitches"][-40:]]
    general = [f"{f.get('verdict')}: {f.get('text')}" for f in m["feedback"] if not f.get("pitch_no")][-15:]
    return {"pitches": pitches, "general_feedback": general}


def check(d):
    errs = []
    for k in ("headline", "season", "calendar", "trends", "our_results", "studio_direction", "marketing", "sources"):
        if not d.get(k):
            errs.append(f"missing {k}")
    for t in d.get("trends") or []:
        if not str(t.get("source", "")).startswith("http"):
            errs.append(f"trend '{t.get('trend')}' has no source URL")
    sd = d.get("studio_direction") or {}
    if not sd.get("make"):
        errs.append("studio_direction.make is empty: tell the Studio what to make")
    if len(d.get("headline", "")) > 160:
        errs.append("headline too long for a slide")
    return errs


def research(monday):
    company = config.company()
    last = json.loads(DIRECTION.read_text()) if DIRECTION.exists() else None
    base = f"""Today is {date.today().isoformat()}. Prepare the R&D research for the team presentation on
Monday {monday.isoformat()}, covering roughly {monday.isoformat()} to {(monday + timedelta(days=20)).isoformat()}.

COMPANY FILE:
{json.dumps(company, indent=1, default=str)}

STUDIO HISTORY (what John loved, paid for, passed on):
{json.dumps(history(), indent=1)}

LAST WEEK'S DIRECTION (build on it; say what changed):
{json.dumps(last, indent=1) if last else "(none: this is the first R&D week)"}

Return JSON exactly in this shape:
{SCHEMA}"""
    prompt, d = base, {}
    for _ in range(2):
        d = llm.ask_json(system(), prompt, model=team.DIRECTOR, web=True, web_uses=12, max_tokens=16000)
        errs = check(d)
        print(f"[rnd] check {'PASS' if not errs else 'FAIL: ' + '; '.join(errs)}")
        if not errs:
            break
        prompt = base + "\n\nYOUR LAST ANSWER FAILED THE CHECK. Fix: " + "; ".join(errs) + \
            "\nLAST ANSWER:\n" + json.dumps(d)
    d["week_of"] = monday.isoformat()
    d["generated"] = date.today().isoformat()
    return d


def current():
    """This week's direction for the Studio, or None if there is no fresh one."""
    if not DIRECTION.exists():
        return None
    d = json.loads(DIRECTION.read_text())
    try:
        age = (date.today() - date.fromisoformat(d.get("generated", "2000-01-01"))).days
    except ValueError:
        return None
    if age > FRESH_DAYS:
        return None
    keep = ("week_of", "headline", "season", "calendar", "studio_direction", "our_results")
    return {k: d.get(k) for k in keep}


def email_html(d):
    import html
    e = html.escape
    sd = d.get("studio_direction") or {}
    li = lambda xs: "".join(f"<li>{e(str(x))}</li>" for x in xs or [])
    return f"""<div style="font-family:Arial,sans-serif;max-width:680px;color:#111">
<div style="background:#111;color:#F7C600;padding:16px 20px;border-radius:10px">
  <div style="font-size:13px;color:#fff">CHARLIN'S R&amp;D · WEEK OF {e(d['week_of'])}</div>
  <div style="font-size:20px;font-weight:bold;margin-top:4px">{e(d.get('headline', ''))}</div></div>
<p>{e(d.get('season', ''))}</p>
<h3>The week ahead</h3><ul>{li(f"{c.get('date')}: {c.get('event')} ({c.get('why')})" for c in d.get('calendar', []))}</ul>
<h3>Trends</h3><ul>{"".join(f"<li><b>{e(t.get('trend',''))}</b>: {e(t.get('implication',''))} <a href='{e(t.get('source',''))}'>source</a></li>" for t in d.get('trends', []))}</ul>
<h3>What the Studio will make this week</h3><ul>{li(f"{m.get('product')}: {m.get('idea')} ({m.get('when')})" for m in sd.get('make', []))}</ul>
<p><b>Do:</b> {e('; '.join(sd.get('do', [])))}<br><b>Don't:</b> {e('; '.join(sd.get('dont', [])))}</p>
<h3>Marketing moves</h3><ul>{li(f"{m.get('idea')} ({m.get('channel')}, {m.get('when')}, {m.get('effort')} effort)" for m in d.get('marketing', []))}</ul>
<h3>Try this week</h3><ul>{li(d.get('experiments', []))}</ul>
<p style="color:#666;font-size:13px">The slide deck for Monday is attached. The Studio follows this direction on every run
this week. Reply to this email to change it.</p></div>"""


def main():
    monday = date.today() + timedelta(days=(7 - date.today().weekday()) % 7 or 7) \
        if date.today().weekday() != 0 else date.today()
    if config.OFFLINE_LLM and llm.MOCK is None:
        print("[rnd] offline: no ANTHROPIC_API_KEY")
        return None
    d = research(monday)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "history").mkdir(exist_ok=True)
    DIRECTION.write_text(json.dumps(d, indent=2))
    (OUT / "history" / f"{d['week_of']}.json").write_text(json.dumps(d, indent=2))
    bus.post("rnd.direction", AGENT, {"week_of": d["week_of"], "headline": d.get("headline")})
    pptx = deck.build(d, history())
    name = f"Charlins-RnD-{d['week_of']}.pptx"
    (OUT / "decks").mkdir(exist_ok=True)
    (OUT / "decks" / name).write_bytes(pptx)
    mail.send(f"Charlin's R&D — week of {d['week_of']}: {d.get('headline', '')[:70]}", email_html(d),
              attachments=[(name, pptx, "application/vnd.openxmlformats-officedocument.presentationml.presentation")])
    return d


if __name__ == "__main__":
    main()
