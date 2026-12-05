"""Helper 4 — Producer. Picks the real product, makes mockups and prices it. On Printify it only
creates the PRODUCT in John's store — never an order (John orders it himself).

Three routes:
  printify  cheapest print-on-demand (default when PRINTIFY_TOKEN is set) — product only, no order
  printful  print-on-demand fallback — draft order
  bulk      stickers/labels/flyers in quantity — print-ready file + best bulk shop link (5-10x cheaper)
"""
import json
from network import assets, config, images, llm, printful, printify
from . import team

def system():
    return team.skill("produce", with_rules=False)


PRINTFUL_TOOLS = [
    {"name": "search_catalog", "description": "Search Printful catalog by keyword",
     "input_schema": {"type": "object", "properties": {"keyword": {"type": "string"}}, "required": ["keyword"]}},
    {"name": "get_variants", "description": "List variants (size/color/base price) of a product",
     "input_schema": {"type": "object", "properties": {"product_id": {"type": "integer"}}, "required": ["product_id"]}},
]

PRINTIFY_TOOLS = [
    {"name": "search_catalog", "description": "Search Printify catalog (blueprints) by keyword",
     "input_schema": {"type": "object", "properties": {"keyword": {"type": "string"}}, "required": ["keyword"]}},
    {"name": "get_providers", "description": "Print providers (factories) for a blueprint; prefer US-based ones",
     "input_schema": {"type": "object", "properties": {"blueprint_id": {"type": "integer"}}, "required": ["blueprint_id"]}},
    {"name": "get_variants", "description": "Variants (size/color) + print area for a blueprint at a provider",
     "input_schema": {"type": "object", "properties": {"blueprint_id": {"type": "integer"},
                                                       "provider_id": {"type": "integer"}},
                      "required": ["blueprint_id", "provider_id"]}},
]

# Bulk shops: no ordering API for new designs, so John uploads the file (2 minutes).
BULK_SHOPS = {
    "sticker": [("Order at StickerApp — die cut stickers", "https://stickerapp.com/custom-stickers/die-cut-stickers")],
    "label": [("StickerApp — labels", "https://stickerapp.com/custom-labels"),
              ("Sticker Mule — roll labels", "https://www.stickermule.com/products/roll-labels")],
    "flyer": [("Sticker Mule — flyers", "https://www.stickermule.com/products/flyers"),
              ("Vistaprint — flyers", "https://www.vistaprint.com/marketing-materials/flyers")],
}


def is_sticker(brief):
    text = " ".join(str(brief.get(k, "")) for k in ("title", "product_search", "printful_search", "bulk_kind")).lower()
    return "sticker" in text


def route(brief):
    # John's rule: stickers ALWAYS go to StickerApp (print file + link), never print-on-demand.
    if is_sticker(brief):
        brief["fulfillment"], brief["bulk_kind"] = "bulk", "sticker"
        return "bulk"
    if brief.get("fulfillment") == "bulk":
        return "bulk"
    if config.PRINTIFY_TOKEN:
        return "printify"
    if config.PRINTFUL_TOKEN:
        return "printful"
    return "offline"


def select(brief, feedback=None):
    """Pick the real product first so the design can match its print-area shape."""
    r = route(brief)
    fb = ("\n\nTHE PRODUCT CHECK SENT YOUR LAST PICK BACK. Fix: " + "; ".join(feedback)) if feedback else ""
    if r == "printify":
        p = llm.run_tools(system(), f"""BRIEF: {json.dumps(brief)}
Return {{"blueprint_id": int, "provider_id": int, "variant_id": int, "product_name": "...",
"variant_name": "...", "quantity": int, "reason": "one sentence"}}""" + fb, PRINTIFY_TOOLS,
                          {"search_catalog": printify.search_catalog, "get_providers": printify.get_providers,
                           "get_variants": printify.get_variants}, model=team.WORKER)
        area = printify.print_area(p["blueprint_id"], p["provider_id"], p["variant_id"])
        return {"route": r, "pick": p, "pf": {"placement": area["position"], "width": area["width"],
                                               "height": area["height"], "areas": area.get("all", {})},
                "aspect": area["width"] / area["height"]}
    if r == "printful":
        p = llm.run_tools(system(), f"""BRIEF: {json.dumps(brief)}
Return {{"product_id": int, "variant_id": int, "product_name": "...", "variant_name": "...",
"quantity": int, "reason": "one sentence"}}""" + fb, PRINTFUL_TOOLS,
                          {"search_catalog": printful.search_catalog, "get_variants": printful.get_variants},
                          model=team.WORKER)
        pf = printful.printfile_for(p["product_id"], p["variant_id"])
        return {"route": r, "pick": p, "pf": pf, "aspect": pf["width"] / pf["height"]}
    if r == "bulk":
        w, h = brief.get("bulk_size_in") or [3, 3]
        return {"route": r, "aspect": w / h, "size_in": [w, h]}
    return {"route": "offline", "aspect": 1.0}


def produce(brief, png, slug, selection):
    r = selection["route"]
    if r == "offline":
        url = assets.publish(png, f"{slug}.png")
        return {"route": "offline", "product_name": f"(offline) {brief.get('product_search') or brief.get('printful_search')}", "variant_name": "-",
                "quantity": brief.get("quantity", 1), "mockups": [url], "costs": None,
                "order": None, "print_file": url, "reason": "No print shop connected yet"}
    if r == "bulk":
        w, h = selection["size_in"]
        print_png = images.fit_to_printfile(png, int(w * 300), int(h * 300))  # 300 DPI print file
        url = assets.publish(print_png, f"{slug}.png")
        kind = brief.get("bulk_kind", "sticker")
        return {"route": "bulk", "product_name": f"{w}\" × {h}\" {kind}s (bulk)", "variant_name": "print-ready PNG, 300 DPI",
                "quantity": brief.get("quantity"), "mockups": [url], "print_file": url,
                "costs": {"total": brief.get("bulk_est_total")} if brief.get("bulk_est_total") else None,
                "shops": BULK_SHOPS.get(kind, BULK_SHOPS["sticker"]), "order": None}
    pick, pf = selection["pick"], selection["pf"]
    print_png = images.fit_to_printfile(png, pf["width"], pf["height"])
    url = assets.publish(print_png, f"{slug}.png")
    if r == "printify":
        extra, back_note = {}, None
        if brief.get("back_print"):
            back = next((k for k in (pf.get("areas") or {}) if "back" in k.lower()), None)
            if back:
                bw, bh = pf["areas"][back]
                bpng = images.fit_to_printfile(images.name_and_logo(brief["back_print"], config.ROOT / "assets/logo.png",
                                                                    config.ROOT / "assets/fonts/Anton-Regular.ttf", bw / bh), bw, bh)
                extra[back] = assets.publish(bpng, f"{slug}-{back}.png")
            else:
                back_note = (f"This product has no back print area at this print shop "
                             f"(it has: {', '.join(pf.get('areas') or {}) or 'front only'}), so the back print was left off.")
        prod = printify.create_product(brief["title"], pick["blueprint_id"], pick["provider_id"],
                                       pick["variant_id"], pf["placement"], url, extra)
        costs = printify.estimate(prod["product_id"], pick["variant_id"], pick["quantity"], prod["unit_cost_cents"])
        return {**pick, "route": r, "placement": pf["placement"], "print_file": url,
                "mockups": prod["mockups"] or [url], "costs": costs, "order": None,
                "printify_product_id": prod["product_id"], "extra_prints": extra, "back_note": back_note}
    mocks = printful.mockups(pick["product_id"], pick["variant_id"], pf["placement"], url, pf["width"], pf["height"])
    order = printful.draft_order(pick["variant_id"], pick["quantity"], pf["placement"], url, slug)
    costs = order.get("costs") or printful.estimate(pick["variant_id"], pick["quantity"], pf["placement"], url)
    order["provider"] = "Printful"
    return {**pick, "route": r, "placement": pf["placement"], "print_file": url, "mockups": mocks,
            "costs": costs, "order": order}


def select_checked(brief):
    """Worker picks a product → check gate → sent back with reasons (max 2 retries)."""
    feedback, sel = None, None
    for _ in range(3):
        try:
            sel = select(brief, feedback)
        except ValueError as e:  # e.g. a variant the provider doesn't offer: send it back
            team.log(brief["title"], f"product check FAIL: {e}")
            feedback = [str(e)]
            continue
        errs = team.check_product(brief, sel)
        if not errs:
            team.log(brief["title"], f"product check PASS ({sel['route']})")
            return sel, feedback or []
        team.log(brief["title"], "product check FAIL: " + "; ".join(errs))
        feedback = errs
    if sel is None:
        raise RuntimeError("no valid product found after 3 tries: " + "; ".join(feedback or []))
    return sel, feedback  # best effort after retries; noted in the pitch
