"""Charlin's Studio — the design & merch agent.

  python -m agents.studio.run pitch   # scheduled: plan, design, produce, email digest
  python -m agents.studio.run inbox   # hourly: read John's emails; if he asked for something, pitch it now
  python -m agents.studio.run testmail  # send a test email to DIGEST_TO
"""
import re
import sys
import traceback
from datetime import date

from network import bus, config, mail, printful
from network.memory import Memory
from . import critic, designer, inbox, pitcher, producer, scout

AGENT = "studio"
MAX_REVISIONS = 2


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40]


def sync_order_status(memory):
    """Learn which drafts John paid for (Printful order moved past 'draft')."""
    if config.OFFLINE_PRINTFUL:
        return
    for p in memory.data["pitches"]:
        order = (p.get("production") or {}).get("order") or {}
        if order.get("provider") == "Printify":
            continue
        oid = order.get("order_id")
        if oid and p.get("status") in ("pitched", None):
            try:
                st = printful.order_status(oid)
            except Exception:
                continue
            if st != "draft":
                p["status"] = "paid" if st != "canceled" else "canceled"
                bus.post("studio.order_paid", AGENT, {"pitch_no": p["no"], "order_id": oid, "status": st})
    memory.save()


def build_one(brief, company, memory):
    notes, png, review = None, None, {}
    selection = producer.select(brief)           # real product first...
    aspect = selection["aspect"] if selection else 1.0
    for attempt in range(MAX_REVISIONS + 1):     # ...then design to its exact shape
        png, spec = designer.make(brief, company, notes, aspect)
        review = critic.review(png, brief, company, spec)
        print(f"  critic: {review.get('score')}/10 approve={review.get('approve')}")
        if review.get("approve"):
            break
        notes = (review.get("issues") or "")[:600]
    if not review.get("approve"):
        # Never pitch work the critic wouldn't sign off on — log it and move on.
        bus.post("studio.rejected", AGENT, {"title": brief["title"], "score": review.get("score"),
                                           "issues": review.get("issues")})
        print(f"  dropped '{brief['title']}' — critic never approved it")
        return None
    no = memory.next_pitch_no()
    slug = f"{date.today():%Y%m%d}-{no}-{slugify(brief['title'])}"
    production = producer.produce(brief, png, slug, selection)
    pitch = {"no": no, "date": date.today().isoformat(), "title": brief["title"], "use": brief["use"],
             "why": brief["why"], "needed_by": brief.get("needed_by"), "brief": brief,
             "critic": review, "production": production, "status": "pitched",
             "product": production.get("product_name"),
             "total": (production.get("costs") or {}).get("total")}
    memory.add_pitch(pitch)
    bus.post("studio.pitch", AGENT, {"no": no, "title": brief["title"], "total": pitch["total"]})
    if production.get("order"):
        bus.post("studio.order_drafted", AGENT, {"no": no, **production["order"], "title": brief["title"]})
    return pitch


def pitch_cycle(only_requests=False):
    company = config.company()
    memory = Memory(AGENT)
    sync_order_status(memory)
    reqs = bus.read("studio.request", unhandled_by=AGENT)
    req_view = [{"id": r["id"], "text": r["payload"]["text"]} for r in reqs]
    n = max(len(reqs), 1) if only_requests else max(config.PITCHES_PER_DIGEST, len(reqs))
    briefs = scout.plan(company, memory.summary(), req_view, n)
    pitches = []
    for b in briefs:
        print(f"▶ {b['title']}")
        try:
            p = build_one(b, company, memory)
            if p:
                pitches.append(p)
        except Exception:
            traceback.print_exc()  # one failed product shouldn't kill the digest
    for r in reqs:
        bus.mark_handled(AGENT, r["id"])
    if pitches:
        mail.send(f"Charlin's Studio — {len(pitches)} new product pitch{'es' if len(pitches) > 1 else ''}",
                  pitcher.render(pitches, "Your requests, ready to order." if only_requests else None))
    return pitches


def inbox_cycle():
    company = config.company()
    memory = Memory(AGENT)
    if inbox.process(memory, company):
        pitch_cycle(only_requests=True)


def remake(nos):
    """Re-run existing pitches' designs through the current print shop (e.g. move them to Printify)."""
    import io
    import requests
    from PIL import Image
    from network import images
    memory = Memory(AGENT)
    pitches = []
    for no in [int(n) for n in nos.split(",") if n.strip()]:
        old = next((p for p in memory.data["pitches"] if p["no"] == no), None)
        if not old:
            print(f"no pitch #{no}"); continue
        brief = dict(old["brief"])
        art = Image.open(io.BytesIO(requests.get(old["production"]["print_file"], timeout=60).content)).convert("RGBA")
        art = art.crop(art.getbbox())
        shape = "tall/portrait" if art.height > art.width * 1.3 else "wide/landscape" if art.width > art.height * 1.3 else "square-ish"
        brief["design_brief"] = brief.get("design_brief", "") + f" (EXISTING ARTWORK is {shape}: pick a product whose print area has that shape)"
        brief["fulfillment"] = "pod"
        print(f"▶ remake #{no} {brief['title']}")
        try:
            selection = producer.select(brief)
            new_no = memory.next_pitch_no()
            slug = f"{date.today():%Y%m%d}-{new_no}-{slugify(brief['title'])}-remake"
            production = producer.produce(brief, images.to_png(art), slug, selection)
        except Exception:
            traceback.print_exc(); continue
        pitch = {**{k: old.get(k) for k in ("title", "use", "why", "needed_by", "critic")}, "no": new_no,
                 "date": date.today().isoformat(), "brief": brief, "production": production, "status": "pitched",
                 "product": production.get("product_name"), "total": (production.get("costs") or {}).get("total"),
                 "remake_of": no}
        memory.add_pitch(pitch)
        pitches.append(pitch)
    if pitches:
        mail.send(f"Charlin's Studio — {len(pitches)} remade pitch{'es' if len(pitches) > 1 else ''}",
                  pitcher.render(pitches, "Same designs, new print shop — compare the prices."))


def resend(nos):
    """Email past pitches again. Stickers are converted to the StickerApp print-file route."""
    import io
    import requests
    from PIL import Image
    from network import images
    memory = Memory(AGENT)
    out = []
    for no in [int(n) for n in nos.split(",") if n.strip()]:
        p = next((x for x in memory.data["pitches"] if x["no"] == no), None)
        if not p:
            print(f"no pitch #{no}"); continue
        if producer.is_sticker(p["brief"]) and p["production"].get("route") != "bulk":
            art = Image.open(io.BytesIO(requests.get(p["production"]["print_file"], timeout=60).content)).convert("RGBA")
            art = art.crop(art.getbbox())
            brief = dict(p["brief"]); brief["bulk_size_in"] = brief.get("bulk_size_in") or [3, 3]
            sel = producer.select(brief)
            p["production"] = {**producer.produce(brief, images.to_png(art), f"{p['date'].replace('-', '')}-{no}-sticker", sel),
                               "quantity": p["production"].get("quantity")}
            p["brief"], p["total"] = brief, None
            memory.save()
        out.append(p)
    if out:
        mail.send(f"Charlin's Studio — pitch{'es' if len(out) > 1 else ''} #{', #'.join(str(p['no']) for p in out)}",
                  pitcher.render(out))


def testmail():
    mail.send("Charlin's Studio — test email",
              "<p>If you can read this, digests will reach you. — Charlin's Studio</p>")


if __name__ == "__main__":
    args = (sys.argv[1] if len(sys.argv) > 1 else "pitch").split()
    if args[0] == "remake":
        remake(args[1] if len(args) > 1 else "")
    elif args[0] == "resend":
        resend(args[1] if len(args) > 1 else "")
    else:
        {"pitch": pitch_cycle, "inbox": inbox_cycle, "testmail": testmail}[args[0]]()
