"""Helper 6 — Inbox. Reads John's emails and turns them into requests and feedback."""
import json
from network import bus, config, llm, mail

SYSTEM = """You read emails John sends to Charlin's Studio (the design/merch agent) and classify them.
John can: request a new product, PASS on a numbered pitch (with a reason), ask to REDO a numbered
pitch with changes, say he paid/approved a pitch, or give general taste feedback."""


def parse(e):
    p = f"""EMAIL subject: {e['subject']}\nbody:\n{e['body']}
Return {{"actions": [{{"type": "request" | "pass" | "redo" | "approved" | "feedback",
"pitch_no": int or null, "text": "what he wants or why, in his words"}}]}}"""
    return llm.ask_json(SYSTEM, p)["actions"]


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
            if t in ("pass", "approved", "feedback", "redo"):
                memory.add_feedback(a["text"], a.get("pitch_no"), t)
                for p in memory.data["pitches"]:
                    if p["no"] == a.get("pitch_no") and t in ("pass", "approved"):
                        p["status"] = "passed" if t == "pass" else "approved"
                memory.save()
        summary = "; ".join(f"{a['type']}{' #' + str(a['pitch_no']) if a.get('pitch_no') else ''}" for a in actions)
        mail.send(f"Re: {e['subject']}", f"<p>Got it — {summary or 'noted'}. "
                  f"{'New pitches coming within the hour.' if new else ''}</p><p>— Charlin's Studio</p>",
                  to=e["from"], reply_to_msgid=e["message_id"])
    return new
