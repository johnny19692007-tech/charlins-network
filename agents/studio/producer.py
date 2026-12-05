"""Helper 4 — Producer. Picks the real Printful product, makes mockups, prices it,
and creates a DRAFT order John only has to pay for."""
import json
from network import assets, config, images, llm, printful

SYSTEM = """You pick the best real product from the Printful catalog for a design.
Use the tools to search the catalog and look at variants. Prefer good quality at a sensible
cost, in stock, a color that makes the brand colors pop. For apparel pick a sensible single
size (L) unless the brief says otherwise; quantity comes from the brief.
Only printed products (DTG, sublimation, UV, sticker print) — never embroidered ones."""

TOOLS = [
    {"name": "search_catalog", "description": "Search Printful catalog by keyword",
     "input_schema": {"type": "object", "properties": {"keyword": {"type": "string"}}, "required": ["keyword"]}},
    {"name": "get_variants", "description": "List variants (size/color/base price) of a product",
     "input_schema": {"type": "object", "properties": {"product_id": {"type": "integer"}}, "required": ["product_id"]}},
]


def choose(brief):
    p = f"""BRIEF: {json.dumps(brief)}
Return {{"product_id": int, "variant_id": int, "product_name": "...", "variant_name": "...",
"quantity": int, "reason": "one sentence"}}"""
    return llm.run_tools(SYSTEM, p, TOOLS, {"search_catalog": printful.search_catalog,
                                            "get_variants": printful.get_variants})


def select(brief):
    """Pick the real product first so the design can match its print-area shape."""
    if config.OFFLINE_PRINTFUL:
        return None
    pick = choose(brief)
    pf = printful.printfile_for(pick["product_id"], pick["variant_id"])
    return {"pick": pick, "pf": pf, "aspect": pf["width"] / pf["height"]}


def produce(brief, png, slug, selection):
    if selection is None:
        url = assets.publish(png, f"{slug}.png")
        return {"product_name": f"(offline) {brief['printful_search']}", "variant_name": "-",
                "quantity": brief.get("quantity", 1), "mockups": [url], "costs": None,
                "order": None, "print_file": url, "reason": "Printful not connected yet"}
    pick, pf = selection["pick"], selection["pf"]
    print_png = images.fit_to_printfile(png, pf["width"], pf["height"])
    url = assets.publish(print_png, f"{slug}.png")
    mocks = printful.mockups(pick["product_id"], pick["variant_id"], pf["placement"], url, pf["width"], pf["height"])
    order = printful.draft_order(pick["variant_id"], pick["quantity"], pf["placement"], url, slug)
    costs = order.get("costs") or printful.estimate(pick["variant_id"], pick["quantity"], pf["placement"], url)
    return {**pick, "placement": pf["placement"], "print_file": url, "mockups": mocks,
            "costs": costs, "order": order}
