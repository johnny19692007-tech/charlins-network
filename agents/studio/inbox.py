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


def parse(e, recent=None):
    quick = quick_parse(e.get("body"))
    if quick:
        return quick
    shown = e.get("replying_to_pitches") or []
    ctx = (f"He is REPLYING TO AN EMAIL THAT SHOWED PITCHES {shown} (in that order). 'First', 'second', "
           f"'both', 'neither', 'this one' etc. refer to THOSE pitch numbers.\n" if shown else "")
    ctx += f"RECENT PITCHES (no, title): {json.dumps(recent or [])}\n"
    ctx += "pitch_no must be a real pitch number from these lists, or null. Never number by position.\n"
    p = f"""{ctx}EMAIL subject: {e['subject']}\nbody:\n{e['body']}
Return {{"actions": [{{"type": "request" | "pass" | "redo" | "approved" | "love" | "feedback",
"pitch_no": int or null, "count": int (requests only: how many designs he asked for, e.g. "5 new ones" = 5; default 1),
"text": "what he wants or why, in his words"}}]}}"""
    return llm.ask_json(system(), p, model=team.WORKER)["actions"]


INSPIRATION = config.DATA / "studio" / "inspiration"


def save_images(e):
    """Store the pictures from John's email so the Director and designers can look at them."""
    import hashlib
    paths = []
    if e.get("images"):
        INSPIRATION.mkdir(parents=True, exist_ok=True)
        key = hashlib.sha1(e["message_id"].encode()).hexdigest()[:10]
        for i, png in enumerate(e["images"]):
            f = INSPIRATION / f"{key}_{i + 1}.png"
            f.write_bytes(png)
            paths.append(str(f.relative_to(config.ROOT)))
    return paths


def process(memory, company, reread_matching=None):
    """Returns number of new requests queued. reread_matching: one-off redo of a handled email's requests."""
    new = 0
    for e in mail.fetch_new(company.get("owners", []), reread_matching):
        pics = save_images(e)
        print(f"[inbox] email '{e['subject'][:50]}': {len(pics)} picture(s), replying to pitches {e.get('replying_to_pitches')}")
        if pics:
            e["body"] += f"\n\n[He attached {len(pics)} picture(s): 'these designs' / 'this' means those pictures.]"
        recent = [[p["no"], p["title"]] for p in memory.data["pitches"][-15:]]
        actions = parse(e, recent)
        shown, known = e.get("replying_to_pitches") or [], {p["no"] for p in memory.data["pitches"]}
        for a in actions:  # guard: a positional number ("1", "2") in a reply maps to the pitches shown
            n = a.get("pitch_no")
            if shown and n is not None and n not in shown and 1 <= n <= len(shown):
                a["pitch_no"] = shown[n - 1]
            elif n is not None and n not in known:
                a["pitch_no"] = None
        if reread_matching:
            actions = [a for a in actions if a["type"] == "request"]
        for a in actions:
            t = a["type"]
            if t in ("request", "redo"):
                text = a["text"] if t == "request" else f"REDO pitch #{a['pitch_no']}: {a['text']}"
                bus.post("studio.request", "john@email", {"text": text, "pitch_no": a.get("pitch_no"),
                                                          "count": a.get("count") or 1,
                                                          "images": pics,
                                                          "replying_to_pitches": e.get("replying_to_pitches") or []})
                new += 1
            if t in ("pass", "approved", "feedback", "redo", "love"):
                memory.add_feedback(a["text"], a.get("pitch_no"), t)
                for p in memory.data["pitches"]:
                    if p["no"] == a.get("pitch_no") and t in ("pass", "approved") \
                            and p.get("status") not in ("paid", "canceled"):  # never undo a real order
                        p["status"] = "passed" if t == "pass" else "approved"
                memory.save()
        if reread_matching:
            mail.mark_handled(e["message_id"])
            continue
        summary = "; ".join(f"{a['type']}{' #' + str(a['pitch_no']) if a.get('pitch_no') else ''}" for a in actions)
        mail.send(f"Re: {e['subject']}", f"<p>Got it — {summary or 'noted'}. "
                  f"{'New pitches coming within the hour.' if new else ''}</p><p>— Charlin's Studio</p>",
                  to=e["from"], reply_to_msgid=e["message_id"])
        mail.mark_handled(e["message_id"])
    return new
