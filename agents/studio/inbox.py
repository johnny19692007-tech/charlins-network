"""Helper 6 — Inbox. Reads John's emails and turns them into requests and feedback."""
import json
import re
from network import bus, config, llm, mail
from . import team

def system():
    return team.skill("inbox", with_rules=False, with_lessons=False)


# Quick replies, one per line:  LOVE 2   PASS 3 too busy   REDO 4 make the rooster bigger   PAID 5
QUICK = re.compile(r"^\s*(love|like|pass|redo|paid|approved?|ok)\s*#?\s*(\d+)\b[\s:,.\-—]*(.*)$", re.I)
QUICK_TYPE = {"love": "love", "like": "love", "pass": "pass", "redo": "redo",
              "paid": "approved", "approve": "approved", "approved": "approved", "ok": "approved"}


def quick_parse(body):
    """Parse quick replies without a model call. Returns actions, or None if any line isn't one."""
    lines = []
    for ln in (body or "").splitlines():
        if ln.strip().startswith(">") or re.match(r"^\s*On .+wrote:\s*$", ln):
            break  # quoted reply below
        if ln.strip():
            lines.append(ln)
    if not lines:
        return None
    actions = []
    for ln in lines:
        m = QUICK.match(ln)
        if not m:
            return None
        word, no, rest = m.group(1).lower(), int(m.group(2)), m.group(3).strip()
        actions.append({"type": QUICK_TYPE[word], "pitch_no": no, "text": rest or ln.strip()})
    return actions


def parse(e):
    quick = quick_parse(e.get("body"))
    if quick:
        return quick
    p = f"""EMAIL subject: {e['subject']}\nbody:\n{e['body']}
Return {{"actions": [{{"type": "request" | "pass" | "redo" | "approved" | "love" | "feedback",
"pitch_no": int or null, "text": "what he wants or why, in his words"}}]}}"""
    return llm.ask_json(system(), p, model=team.WORKER)["actions"]


def process(memory, company):
    """Returns number of new requests queued."""
    new = 0
    for e in mail.fetch_new(company.get("owners", [])):
        actions = parse(e)
        for a in actions:
            t = a["type"]
            if t in ("request", "redo"):
                text = a["text"] if t == "request" else f"REDO pitch #{a['pitch_no']}: {a['text']}"
                bus.post("studio.request", "john@email", {"text": text, "pitch_no": a.get("pitch_no")})
                new += 1
            if t in ("pass", "approved", "feedback", "redo", "love"):
                memory.add_feedback(a["text"], a.get("pitch_no"), t)
                for p in memory.data["pitches"]:
                    if p["no"] == a.get("pitch_no") and t in ("pass", "approved"):
                        p["status"] = "passed" if t == "pass" else "approved"
                memory.save()
        summary = "; ".join(f"{a['type']}{' #' + str(a['pitch_no']) if a.get('pitch_no') else ''}" for a in actions)
        mail.send(f"Re: {e['subject']}", f"<p>Got it — {summary or 'noted'}. "
                  f"{'New pitches coming within the hour.' if new else ''}</p><p>— Charlin's Studio</p>",
                  to=e["from"], reply_to_msgid=e["message_id"])
        mail.mark_handled(e["message_id"])
    return new
