"""Charlin's Studio — the design & merch agent.

Team (see CLAUDE.md): Opus DIRECTOR plans + verifies, Haiku WORKERS do the jobs from skills/*.md,
CHECK gates send failed work back with reasons, lessons.md makes each run better than the last.

  python -m agents.studio.run pitch   # scheduled: plan, design, produce, email digest
  python -m agents.studio.run inbox   # hourly: read John's emails; if he asked for something, pitch it now
  python -m agents.studio.run testmail  # send a test email to DIGEST_TO
"""
import re
import sys
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date

from network import bus, config, mail, printful
from network.memory import Memory
from . import critic, designer, director, inbox, pitcher, producer, team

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


def build_one(brief, company, rejected, min_score=7, revisions=None):
    """One product through the worker pipeline. Runs in parallel with the other products.
    product worker → CHECK → design worker → Brand Critic CHECK (send back up to 2x) → production."""
    t = brief["title"]
    team.log(t, "start")
    selection, product_issues = producer.select_checked(brief)      # real product first...
    aspect = selection["aspect"]
    notes, png, review, sent_back = None, None, {}, []
    for attempt in range((revisions or MAX_REVISIONS) + 1):          # ...then design to its exact shape
        png, spec = designer.make(brief, company, notes, aspect)
        review = critic.review(png, brief, company, spec, min_score)
        team.log(t, f"critic {review.get('score')}/10 {'PASS' if review.get('approve') else 'FAIL'}")
        if review.get("approve"):
            break
        notes = (review.get("issues") or "")[:600]
        sent_back.append(notes)
    if not review.get("approve"):
        rejected.append({"title": t, "score": review.get("score"), "issues": review.get("issues"),
                         "sent_back": sent_back})
        bus.post("studio.rejected", AGENT, {"title": t, "score": review.get("score"), "issues": review.get("issues")})
        team.log(t, "dropped — critic never approved it")
        return None
    slug = f"{date.today():%Y%m%d}-{slugify(t)}-{uuid.uuid4().hex[:4]}"
    production = producer.produce(brief, png, slug, selection)
    team.log(t, f"produced via {production.get('route')}")
    return {"date": date.today().isoformat(), "title": t, "use": brief["use"], "why": brief["why"],
            "needed_by": brief.get("needed_by"), "brief": brief, "critic": review, "production": production,
            "status": "pitched", "product": production.get("product_name"), "sent_back": sent_back,
            "product_issues": product_issues, "total": (production.get("costs") or {}).get("total")}


def pitch_cycle(only_requests=False):
    company = config.company()
    memory = Memory(AGENT)
    sync_order_status(memory)
    reqs = bus.read("studio.request", unhandled_by=AGENT)
    req_view = [{"id": r["id"], "text": r["payload"]["text"]} for r in reqs]
    n = max(len(reqs), 1) if only_requests else max(config.PITCHES_PER_DIGEST, len(reqs))

    obj = None if only_requests else team.objective()
    if obj:
        n = int(obj.get("pitches", n))
        print(f"[director] objective active: {n} pitches, min score {obj.get('min_score')}")
    min_score = int((obj or {}).get("min_score", 7))
    revisions = 3 if obj else MAX_REVISIONS

    notes = {} if only_requests else director.research(company)          # Haiku research worker
    rejected, results, avoid = [], [], []
    for rnd in range(3 if obj else 1):                                    # objective: replace failures
        need = n - len(results)
        if need <= 0:
            break
        briefs = director.plan(company, memory.summary(), req_view if rnd == 0 else [], need, notes,
                               obj, avoid)                                # Opus plans → check gate
        with ThreadPoolExecutor(max_workers=3) as pool:                   # workers in parallel
            futures = {pool.submit(build_one, b, company, rejected, min_score, revisions): b for b in briefs}
            for f in as_completed(futures):
                b = futures[f]
                try:
                    r = f.result()
                except Exception as e:
                    traceback.print_exc()  # one failed product shouldn't kill the digest
                    r = None
                    rejected.append({"title": b.get("title"), "issues": f"crashed: {e}"})
                if r:
                    results.append(r)
                avoid.append({"title": b.get("title"), "product": b.get("product_search"),
                              "result": "passed" if r else "failed"})
        print(f"[director] round {rnd + 1}: {len(results)}/{n} passed")
    results = results[:n]

    pitches = []
    for p in results:                                                     # number + record in order
        p["no"] = memory.next_pitch_no()
        memory.add_pitch(p)
        pitches.append(p)
        bus.post("studio.pitch", AGENT, {"no": p["no"], "title": p["title"], "total": p["total"]})
        if p["production"].get("order"):
            bus.post("studio.order_drafted", AGENT, {"no": p["no"], **p["production"]["order"], "title": p["title"]})

    review = director.verify(pitches, rejected)                          # Opus verifies + writes lessons
    if obj:
        team.finish_objective(obj, f"{len(pitches)}/{n} pitches at {min_score}+/10")
    for p in pitches:
        p["director_note"] = (review.get("notes") or {}).get(str(p["no"]))
    memory.save()
    for r in reqs:
        bus.mark_handled(AGENT, r["id"])
    if pitches:
        intro = review.get("intro") or ("Your requests, ready to order." if only_requests else None)
        mail.send(f"Charlin's Studio — {len(pitches)} new product pitch{'es' if len(pitches) > 1 else ''}",
                  pitcher.render(pitches, intro))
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


def scheduled():
    """Daily morning run: pitch on Mondays/Thursdays, or any day a one-off goal is due."""
    if date.today().weekday() in (0, 3) or team.objective():
        pitch_cycle()
    else:
        print("nothing scheduled today")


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
        {"pitch": pitch_cycle, "inbox": inbox_cycle, "testmail": testmail, "scheduled": scheduled}[args[0]]()
