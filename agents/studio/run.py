"""Charlin's Studio — the design & merch agent.

Team (see CLAUDE.md): Opus DIRECTOR plans + verifies, Haiku WORKERS do the jobs from skills/*.md,
CHECK gates send failed work back with reasons, lessons.md makes each run better than the last.

  python -m agents.studio.run pitch   # scheduled: plan, design, produce, email digest
  python -m agents.studio.run inbox   # read John's emails; if he asked for something, pitch it now
  python -m agents.studio.run inbox-check / requests   # the same, split in two (hourly GitHub run)
  python -m agents.studio.run testmail  # send a test email to DIGEST_TO
"""
import re
import sys
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date

import threading
from network import bus, config, images, mail, printful, printify
from network.memory import Memory
from . import critic, designer, director, inbox, pitcher, producer, team

AGENT = "studio"
MAX_REVISIONS = 2
IMAGE_QUOTA_HIT = threading.Event()  # set when the free image allowance runs out mid-run
MAX_WORKERS = int(config.env("STUDIO_WORKERS", "5"))  # products built at the same time


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40]


def sync_order_status(memory):
    """Learn which on-hold/draft orders John paid for. Printify: anything past 'on-hold' (except
    canceled) means paid. Printful: anything past 'draft' except canceled/archived means paid."""
    changed = False
    for p in memory.data["pitches"]:
        order = (p.get("production") or {}).get("order") or {}
        oid, provider = order.get("order_id"), order.get("provider") or "Printful"
        if not oid or p.get("status") not in ("pitched", None):
            continue
        if (provider == "Printify" and config.OFFLINE_PRINTIFY) or (provider != "Printify" and config.OFFLINE_PRINTFUL):
            continue
        try:
            st = (printify.order_status(oid) if provider == "Printify" else printful.order_status(oid)) or ""
        except Exception as e:
            print(f"[orders] #{p.get('no')} {provider} status check failed: {e}")
            continue
        waiting = {"on-hold", "draft", "failed", ""}
        dead = {"canceled", "cancelled", "archived"}
        if st in waiting:
            continue
        p["status"] = "canceled" if st in dead else "paid"
        changed = True
        bus.post("studio.order_paid" if p["status"] == "paid" else "studio.order_canceled", AGENT,
                 {"pitch_no": p["no"], "order_id": oid, "provider": provider, "status": st})
    if changed:
        memory.save()


def build_one(brief, company, rejected, min_score=7, revisions=None, reuse=None):
    """One product through the worker pipeline. Runs in parallel with the other products.
    product worker → CHECK → design worker (several images, palette gate) → Brand Critic picks the best
    and CHECKs it (send back up to 2x) → production.
    reuse: {"art", "spec"} of an approved design from this batch to re-lay-out for this product."""
    t = brief["title"]
    team.log(t, "start" + (f" (reusing #{reuse['pitch_no']})" if reuse and reuse.get("pitch_no")
                           else f" (reusing '{brief.get('reuse_design_of')}')" if reuse else ""))
    selection, product_issues = producer.select_checked(brief)      # real product first...
    aspect = selection["aspect"]
    notes, png, art, spec, review, sent_back = None, None, None, None, {}, []
    if reuse:                                                        # matching set: no new images
        spec, art = reuse["spec"], reuse["art"]
        if reuse.get("pitch_no"):                                    # John's liked past design, bigger
            keep = brief.get("reuse_keep_text", True) not in (False, "false", "no")
            png = images.big_layout(art, reuse.get("text") if keep else None, aspect)
            brief = dict(brief, design_brief=brief.get("design_brief", "") + f" NOTE FOR THE CRITIC: this is "
                         f"John's own pick, pitch #{reuse['pitch_no']}'s artwork unchanged, enlarged to fill the print "
                         "area" + (" (wordmark beside it on wide hat areas)" if keep else ", with its old text REMOVED as John asked")
                         + (f"; the image shows FRONT and BACK side by side: the back is '{brief['back_print']}' + the real rooster logo, made in code, embroidered on the back of the cap" if brief.get("back_print") else "")
                         + ". The drawing is ALREADY APPROVED: do not "
                         "score the concept or style. Score only print problems: clipping, blur, unreadable text.")
        else:
            png = designer.compose(art, spec, brief, company, aspect)
        # a design John picked keeps its earlier approval; the critic only gates print defects
        review = critic.review(_review_sheet(png, brief), brief, company, spec, 5 if reuse.get("pitch_no") else min_score)
        team.log(t, f"critic {review.get('score')}/10 {'PASS' if review.get('approve') else 'FAIL'} (reused art)")
        if not review.get("approve"):
            sent_back.append("reused art failed: " + (review.get("issues") or "")[:400])
            if reuse.get("pitch_no"):  # he asked for THAT drawing: never swap in a different one
                bus.post("studio.rejected", AGENT, {"title": t, "score": review.get("score"), "issues": review.get("issues")})
                rejected.append({"title": t, "score": review.get("score"), "issues": review.get("issues"),
                                 "sent_back": sent_back})
                team.log(t, f"dropped — critic failed #{reuse['pitch_no']}'s reused art")
                return None
            team.log(t, "reused art failed — designing from scratch")
    if not review.get("approve"):
        for attempt in range((revisions or MAX_REVISIONS) + 1):      # ...then design to its exact shape
            pngs, spec, arts = designer.make(brief, company, notes, aspect)
            review = critic.review(pngs, brief, company, spec, min_score)
            png, art = pngs[review["best"]], arts[review["best"]]
            team.log(t, f"critic {review.get('score')}/10 {'PASS' if review.get('approve') else 'FAIL'}"
                        f" (best of {len(pngs)})")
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
    try:
        production = producer.produce(brief, png, slug, selection)
    except Exception as e:  # an APPROVED design must not be lost to a print-shop hiccup: re-pick, retry
        team.log(t, f"production failed ({str(e)[:160]}); picking the product again")
        selection, more = producer.select_checked(dict(brief, design_brief=brief.get("design_brief", "") +
                                                       f" (LAST PRODUCT FAILED AT THE PRINT SHOP: {str(e)[:200]})"))
        product_issues = (product_issues or []) + more
        production = producer.produce(brief, png, slug + "-r", selection)
    team.log(t, f"produced via {production.get('route')}")
    return {"date": date.today().isoformat(), "title": t, "use": brief["use"], "why": brief["why"],
            "needed_by": brief.get("needed_by"), "brief": brief, "critic": review, "production": production,
            "status": "pitched", "product": production.get("product_name"), "sent_back": sent_back,
            "product_issues": product_issues, "total": (production.get("costs") or {}).get("total"),
            "_art": art, "_spec": spec}


def _review_sheet(front_png, brief):
    """What the critic looks at: the front, plus the back print beside it when the brief has one."""
    if not brief.get("back_print"):
        return front_png
    import io
    from PIL import Image, ImageDraw
    back = images.name_and_logo(brief["back_print"], config.ROOT / "assets/logo.png",
                                config.ROOT / "assets/fonts/Anton-Regular.ttf", 2.3)
    f, b = (Image.open(io.BytesIO(x)).convert("RGBA") for x in (front_png, back))
    h = 500
    f, b = (im.resize((int(im.width * h / im.height), h)) for im in (f, b))
    sheet = Image.new("RGBA", (f.width + b.width + 120, h + 90), (255, 255, 255, 255))
    sheet.alpha_composite(f, (40, 60)); sheet.alpha_composite(b, (f.width + 80, 60))
    d = ImageDraw.Draw(sheet)
    d.text((40, 20), "FRONT (printed)", fill=(17, 17, 17, 255))
    d.text((f.width + 80, 20), "BACK (embroidered, drawn in code from the real logo)", fill=(17, 17, 17, 255))
    return images.to_png(sheet)


def past_art(no):
    """A past pitch's finished artwork (from its print file), split into illustration + text so it can be
    laid out as big as the new product allows. Used when John says "I like #19, put it on the trucker"."""
    import io
    import requests
    from PIL import Image
    try:
        old = next(p for p in Memory(AGENT).data["pitches"] if p["no"] == int(no))
        im = Image.open(io.BytesIO(requests.get(old["production"]["print_file"], timeout=60).content)).convert("RGBA")
        art, text = images.split_print(im)
        print(f"[reuse] #{no} artwork loaded: art {art.size}, text {text.size if text else None}")
        return {"art": art, "text": text, "pitch_no": int(no),
                "spec": {"text_lines": [], "text_position": "none", "image_prompt": old["title"]}}
    except Exception as e:
        print(f"[reuse] #{no} artwork not available: {e}")
        return None


def build_batch(briefs, company, rejected, min_score, revisions):
    """Build every brief in parallel. Briefs that reuse another brief's design wait for it to pass,
    then re-lay-out its approved art (no new images, no new design rounds)."""
    by_title = {b["title"].lower(): b for b in briefs}
    first = [b for b in briefs if not (b.get("reuse_design_of") and str(b["reuse_design_of"]).lower() in by_title)
             or b.get("reuse_pitch")]
    second = [b for b in briefs if b not in first]
    done = {}

    def run_wave(wave, pool):
        futures = {}
        for b in wave:
            src = done.get(str(b.get("reuse_design_of") or "").lower())
            reuse = {"art": src["_art"], "spec": src["_spec"]} if src and src.get("_art") else None
            if b.get("reuse_pitch"):
                reuse = past_art(b["reuse_pitch"]) or reuse
            futures[pool.submit(build_one, b, company, rejected, min_score, revisions, reuse)] = b
        for f in as_completed(futures):
            b = futures[f]
            try:
                r = f.result()
            except images.ImageQuotaError as e:
                IMAGE_QUOTA_HIT.set()
                r = None
                print(f"[{b.get('title', '')[:24]}] stopped: {e}")
            except Exception as e:
                traceback.print_exc()  # one failed product shouldn't kill the digest
                r = None
                rejected.append({"title": b.get("title"), "issues": f"crashed: {e}"})
            done[b["title"].lower()] = r
            yield b, r

    with ThreadPoolExecutor(max_workers=max(1, min(len(briefs), MAX_WORKERS))) as pool:
        for b, r in run_wave(first, pool):
            yield b, r
        for b, r in run_wave(second, pool):
            yield b, r


def _count(req):
    """How many designs a request asked for ("make 5 new ones" -> 5). Capped so a typo can't run up a bill."""
    try:
        return max(1, min(int(req["payload"].get("count") or 1), 10))
    except (TypeError, ValueError):
        return 1


def _pitch_label(memory, no):
    p = next((x for x in memory.data["pitches"] if x["no"] == no), None) if no else None
    return f"#{no} {p['title']} ({p.get('product')})" if p else None


def pitch_cycle(only_requests=False):
    company = config.company()
    memory = Memory(AGENT)
    sync_order_status(memory)
    reqs = bus.read("studio.request", unhandled_by=AGENT)
    req_view = [{"id": r["id"], "text": r["payload"]["text"], "designs_wanted": _count(r),
                 "about_pitch": _pitch_label(memory, r["payload"].get("pitch_no")),
                 "inspiration_pictures": len(r["payload"].get("images") or []),
                 "email_showed_pitches": [_pitch_label(memory, n) for n in r["payload"].get("replying_to_pitches") or []]}
                for r in reqs]
    pictures = [(config.ROOT / f).read_bytes() for r in reqs for f in r["payload"].get("images") or []
                if (config.ROOT / f).exists()][:6]
    wanted = sum(_count(r) for r in reqs)
    n = max(wanted, 1) if only_requests else max(config.PITCHES_PER_DIGEST, wanted)

    obj = None if only_requests else team.objective()
    if obj:
        n = int(obj.get("pitches", n))
        print(f"[director] objective active: {n} pitches, min score {obj.get('min_score')}")
    min_score = int((obj or {}).get("min_score", 7))
    revisions = 3 if (obj or only_requests) else MAX_REVISIONS

    from agents.rnd.run import current as rnd_direction
    direction = rnd_direction()                                           # R&D agent's weekly direction
    # Haiku web research only on regular pitch days with no fresh R&D direction (R&D already searched)
    notes = {} if (only_requests or obj or direction) else director.research(company)
    rejected, results, avoid = [], [], []
    IMAGE_QUOTA_HIT.clear()
    for rnd in range(3 if (obj or only_requests) else 1):  # goals + John's requests: replace failures (rule 8)
        need = n - len(results)
        if need <= 0:
            break
        briefs = director.plan(company, memory.summary(), req_view if (rnd == 0 or only_requests) else [], need, notes,
                               obj, avoid, direction, pictures)           # Opus plans → check gate
        for b, r in build_batch(briefs, company, rejected, min_score, revisions):   # workers in parallel
            if r:
                results.append(r)
            avoid.append({"title": b.get("title"), "product": b.get("product_search"),
                          "result": "passed" if r else "failed"})
        print(f"[director] round {rnd + 1}: {len(results)}/{n} passed")
        if IMAGE_QUOTA_HIT.is_set():
            print("[director] free image allowance used up (resets 00:00 UTC) — stopping; the rest waits for the next run")
            break
    results = results[:n]

    pitches = []
    for p in results:                                                     # number + record in order
        p.pop("_art", None); p.pop("_spec", None)
        p["no"] = memory.next_pitch_no()
        memory.add_pitch(p)
        pitches.append(p)
        bus.post("studio.pitch", AGENT, {"no": p["no"], "title": p["title"], "total": p["total"]})
        if p["production"].get("order"):
            bus.post("studio.order_drafted", AGENT, {"no": p["no"], **p["production"]["order"], "title": p["title"]})

    quota = IMAGE_QUOTA_HIT.is_set()
    # Opus verifies + writes lessons (no lessons from an outage: nothing to learn about design)
    review = director.verify(pitches, [] if quota else rejected) if (pitches or not quota) else {"notes": {}}
    if obj:
        team.finish_objective(obj, f"{len(pitches)}/{n} pitches at {min_score}+/10", len(pitches),
                              [f"{p['title']} ({p.get('product')})" for p in pitches], outage=quota)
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
    """Read John's emails; if he asked for something, pitch it now."""
    company = config.company()
    memory = Memory(AGENT)
    if inbox.process(memory, company):
        pitch_cycle(only_requests=True)


def inbox_peek():
    """For the inbox watcher: list John's unhandled emails (IMAP only, no AI, changes nothing)."""
    for e in mail.fetch_new(config.company().get("owners", [])):
        print("NEW", e["message_id"].replace(" ", ""))


def inbox_check():
    """Hourly GitHub run, light install: read emails only. If new requests were queued, tell the
    workflow (requests=N) so it installs the image tools and runs `requests` next."""
    import os
    company = config.company()
    memory = Memory(AGENT)
    sync_order_status(memory)
    new = inbox.process(memory, company)
    pending = len(bus.read("studio.request", unhandled_by=AGENT))
    print(f"[inbox] {new} new request(s), {pending} waiting")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"requests={pending}\n")


def reread(match):
    """Re-read an email John already sent (e.g. its pictures were missed) and build its requests now."""
    company, memory = config.company(), Memory(AGENT)
    n = inbox.process(memory, company, reread_matching=match)
    print(f"[inbox] re-read: {n} request(s)")
    if n:
        pitch_cycle(only_requests=True)


def requests_cycle():
    """Build pitches for any requests waiting on the bus."""
    if bus.read("studio.request", unhandled_by=AGENT):
        pitch_cycle(only_requests=True)
    else:
        print("no requests waiting")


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
    """Daily morning run: pitch on Mondays/Thursdays, plus every one-off goal that is due.
    A goal that falls short is retried the same day (John's rule 8), up to team.MAX_CARRY_OVERS times."""
    ran = False
    for _ in range(8):  # every due goal, plus same-day retries of a goal that fell short (rule 8)
        if not team.objective():
            break
        pitch_cycle()
        ran = True
        if IMAGE_QUOTA_HIT.is_set():
            break
    if date.today().weekday() in (0, 3) and not ran:
        pitch_cycle()
    elif not ran:
        print("nothing scheduled today")


def _rnd():
    from agents.rnd.run import main
    main()


def testmail():
    mail.send("Charlin's Studio — test email",
              "<p>If you can read this, digests will reach you. — Charlin's Studio</p>")


def cancel_orders():
    """One-off cleanup John asked for: cancel the on-hold Printify orders the Studio made. Only
    orders in our memory, only while still on hold (never a paid one). The product stays in the store."""
    memory = Memory("studio")
    done = 0
    for p in memory.data["pitches"]:
        order = (p.get("production") or {}).get("order") or {}
        if order.get("provider") != "Printify" or not order.get("order_id") or p.get("status") == "paid":
            continue
        oid = order["order_id"]
        try:
            st = printify.order_status(oid)
            if st == "on-hold":
                printify.cancel_order(oid)
                print(f"[orders] #{p['no']} {oid} canceled")
                done += 1
            else:
                print(f"[orders] #{p['no']} {oid} is '{st}', left alone")
                if st not in ("canceled", "cancelled"):
                    continue
        except Exception as e:
            print(f"[orders] #{p['no']} {oid} cancel failed: {e}")
            continue
        p["production"]["order"] = None  # the pitch stays as it was; John orders from the store himself
        p["production"]["printify_canceled_order"] = oid
    memory.save()
    print(f"[orders] canceled {done} on-hold order(s)")


if __name__ == "__main__":
    args = (sys.argv[1] if len(sys.argv) > 1 else "pitch").split()
    if args[0] == "remake":
        remake(args[1] if len(args) > 1 else "")
    elif args[0] == "reread":
        reread(" ".join(args[1:]))
    elif args[0] == "resend":
        resend(args[1] if len(args) > 1 else "")
    else:
        {"pitch": pitch_cycle, "inbox": inbox_cycle, "inbox-check": inbox_check, "inbox-peek": inbox_peek, "hat-areas": printify.find_back_hats, "requests": requests_cycle,
         "rnd": _rnd, "cancel-orders": cancel_orders,
         "testmail": testmail, "scheduled": scheduled}[args[0]]()
