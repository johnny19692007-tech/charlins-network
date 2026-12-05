"""Printful API client (https://developers.printful.com/docs/).

Orders are created as DRAFTS — nothing is charged until John confirms and pays in Printful.
"""
import time
import requests
from . import config

API = "https://api.printful.com"


def _h():
    h = {"Authorization": f"Bearer {config.PRINTFUL_TOKEN}"}
    if config.PRINTFUL_STORE_ID:
        h["X-PF-Store-Id"] = config.PRINTFUL_STORE_ID
    return h


def _get(path, **params):
    r = requests.get(API + path, headers=_h(), params=params, timeout=60)
    r.raise_for_status()
    return r.json()["result"]


def _post(path, body, **params):
    r = requests.post(API + path, headers=_h(), json=body, params=params, timeout=90)
    if r.status_code >= 400:
        raise RuntimeError(f"Printful {path} {r.status_code}: {r.text[:500]}")
    return r.json()["result"]


_catalog = None


def search_catalog(keyword):
    """Find catalog products whose title/type matches keyword."""
    global _catalog
    if _catalog is None:
        _catalog = _get("/products")
    kw = keyword.lower()
    hits = [p for p in _catalog if not p.get("is_discontinued")
            and "embroider" not in (p["title"] + p.get("type_name", "") + str(p.get("techniques", ""))).lower()
            and (kw in p["title"].lower() or kw in p.get("type_name", "").lower())]
    return [{"product_id": p["id"], "title": p["title"], "type": p.get("type_name")} for p in hits[:25]]


def get_variants(product_id):
    r = _get(f"/products/{product_id}")
    return [{"variant_id": v["id"], "name": v["name"], "size": v.get("size"), "color": v.get("color"),
             "base_price": v.get("price"), "in_stock": v.get("in_stock", True)}
            for v in r["variants"]][:60]


def printfile_for(product_id, variant_id):
    """Which placement to print on and how many pixels the print area is."""
    r = _get(f"/mockup-generator/printfiles/{product_id}")
    pf_by_id = {p["printfile_id"]: p for p in r["printfiles"]}
    vp = next((v for v in r["variant_printfiles"] if v["variant_id"] == variant_id), r["variant_printfiles"][0])
    placements = list(vp["placements"].keys())
    placement = next((p for p in ("front", "default") if p in placements), placements[0])
    pf = pf_by_id[vp["placements"][placement]]
    return {"placement": placement, "width": pf["width"], "height": pf["height"], "dpi": pf.get("dpi")}


def mockups(product_id, variant_id, placement, image_url, width, height):
    task = _post(f"/mockup-generator/create-task/{product_id}", {
        "variant_ids": [variant_id], "format": "jpg",
        "files": [{"placement": placement, "image_url": image_url,
                   "position": {"area_width": width, "area_height": height,
                                "width": width, "height": height, "top": 0, "left": 0}}]})
    for _ in range(30):
        time.sleep(4)
        r = _get("/mockup-generator/task", task_key=task["task_key"])
        if r["status"] == "completed":
            return [m["mockup_url"] for m in r["mockups"]]
        if r["status"] == "failed":
            raise RuntimeError(r.get("error"))
    raise RuntimeError("mockup timed out")


def _order_body(variant_id, quantity, placement, image_url):
    return {"recipient": config.SHIP_TO,
            "items": [{"variant_id": variant_id, "quantity": quantity,
                       "files": [{"type": placement, "url": image_url}]}]}


def estimate(variant_id, quantity, placement, image_url):
    r = _post("/orders/estimate-costs", _order_body(variant_id, quantity, placement, image_url))
    return r["costs"]


def order_status(order_id):
    return _get(f"/orders/{order_id}")["status"]  # draft, pending, inprocess, fulfilled, canceled...


def draft_order(variant_id, quantity, placement, image_url, label):
    body = _order_body(variant_id, quantity, placement, image_url)
    body["external_id"] = f"{label[:20]}-{int(time.time())}"
    r = _post("/orders", body)  # no confirm=1 → stays a draft until John pays
    return {"order_id": r["id"],
            "pay_url": r.get("dashboard_url") or "https://www.printful.com/dashboard/default/orders",
            "costs": r.get("costs")}
