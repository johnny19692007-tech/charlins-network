"""Printify API client (https://developers.printify.com/).

Cheaper print-on-demand than Printful. Orders are created but NOT sent to production —
John reviews and sends/pays in Printify (set the shop's order approval to manual).
"""
import time
import requests
from . import config

API = "https://api.printify.com/v1"


def _h():
    return {"Authorization": f"Bearer {config.PRINTIFY_TOKEN}", "User-Agent": "charlins-studio"}


def _get(path, **params):
    r = requests.get(API + path, headers=_h(), params=params, timeout=60)
    if r.status_code >= 400:
        raise RuntimeError(f"Printify {path} {r.status_code}: {r.text[:400]}")
    return r.json()


def _post(path, body):
    r = requests.post(API + path, headers=_h(), json=body, timeout=90)
    if r.status_code >= 400:
        raise RuntimeError(f"Printify {path} {r.status_code}: {r.text[:400]}")
    return r.json()


def shop_id():
    if config.PRINTIFY_SHOP_ID:
        return config.PRINTIFY_SHOP_ID
    shops = _get("/shops.json")
    if not shops:
        raise RuntimeError("No Printify shop found — create one (Manage stores → Add → API)")
    return shops[0]["id"]


_blueprints = None


def search_catalog(keyword):
    global _blueprints
    if _blueprints is None:
        _blueprints = _get("/catalog/blueprints.json")
    kw = keyword.lower()
    hits = [b for b in _blueprints
            if kw in (b["title"] + " " + b.get("description", "")[:200]).lower()
            and "embroider" not in b["title"].lower()]
    return [{"blueprint_id": b["id"], "title": b["title"], "brand": b.get("brand")} for b in hits[:25]]


def get_providers(blueprint_id):
    ps = _get(f"/catalog/blueprints/{blueprint_id}/print_providers.json")
    return [{"provider_id": p["id"], "title": p["title"],
             "location": (p.get("location") or {}).get("country")} for p in ps]


def get_variants(blueprint_id, provider_id):
    r = _get(f"/catalog/blueprints/{blueprint_id}/print_providers/{provider_id}/variants.json")
    out = []
    for v in r.get("variants", [])[:60]:
        ph = [p for p in v.get("placeholders", []) if p.get("position") in ("front", "default")] \
            or v.get("placeholders", [])
        out.append({"variant_id": v["id"], "title": v["title"], "options": v.get("options"),
                    "print_area": ({"position": ph[0]["position"], "width": ph[0]["width"],
                                    "height": ph[0]["height"]} if ph else None)})
    return out


def print_area(blueprint_id, provider_id, variant_id):
    """Look through ALL variants (get_variants only shows the worker the first 60)."""
    r = _get(f"/catalog/blueprints/{blueprint_id}/print_providers/{provider_id}/variants.json")
    vs = r.get("variants", [])
    v = next((x for x in vs if x["id"] == variant_id), None)
    if not v:  # never silently fall back: Printify rejects the product later (error 8251)
        raise ValueError(f"variant_id {variant_id} is not offered by print provider {provider_id} for "
                         f"blueprint {blueprint_id}; pick a variant_id from get_variants for that provider")
    phs = (v or {}).get("placeholders") or []
    ph = next((p for p in phs if p.get("position") in ("front", "default")), phs[0] if phs else None)
    if not ph:
        raise RuntimeError("variant has no print area")
    return {"position": ph["position"], "width": ph["width"], "height": ph["height"]}


def create_product(title, blueprint_id, provider_id, variant_id, position, image_url):
    img = _post("/uploads/images.json", {"file_name": title[:40] + ".png", "url": image_url})
    sid = shop_id()
    prod = _post(f"/shops/{sid}/products.json", {
        "title": f"[Studio] {title}", "description": "Made by Charlin's Studio agent",
        "blueprint_id": blueprint_id, "print_provider_id": provider_id,
        "variants": [{"id": variant_id, "price": 3000, "is_enabled": True}],
        "print_areas": [{"variant_ids": [variant_id], "placeholders": [{
            "position": position, "images": [{"id": img["id"], "x": 0.5, "y": 0.5, "scale": 1, "angle": 0}]}]}],
    })
    mocks = [i["src"] for i in prod.get("images", []) if variant_id in i.get("variant_ids", [])][:3]
    cost = next((v.get("cost") for v in prod.get("variants", []) if v["id"] == variant_id), None)
    return {"product_id": prod["id"], "mockups": mocks, "unit_cost_cents": cost}


def order_status(order_id):
    """on-hold (waiting for John), pending / sending-to-production / in-production / fulfilled
    (paid), canceled ..."""
    return _get(f"/shops/{shop_id()}/orders/{order_id}.json").get("status")


def create_order(product_id, variant_id, quantity, label):
    s = config.SHIP_TO
    first, _, last = (s["name"] or "John Ranno").partition(" ")
    sid = shop_id()
    order = _post(f"/shops/{sid}/orders.json", {
        "external_id": f"{label[:30]}-{int(time.time())}", "label": label[:40],
        "line_items": [{"product_id": product_id, "variant_id": variant_id, "quantity": quantity}],
        "shipping_method": 1, "send_shipping_notification": False,
        "address_to": {"first_name": first, "last_name": last or "-", "email": s["email"],
                       "country": "US", "region": s["state_code"], "address1": s["address1"],
                       "city": s["city"], "zip": s["zip"]},
    })  # created on hold — NOT sent to production
    oid = order["id"]
    detail = {}
    for _ in range(6):  # totals are calculated a few seconds after creation
        time.sleep(4)
        detail = _get(f"/shops/{sid}/orders/{oid}.json")
        if detail.get("total_price"):
            break
    c = lambda k: round((detail.get(k) or 0) / 100, 2)
    costs = {"subtotal": c("total_price"), "shipping": c("total_shipping"), "tax": c("total_tax"),
             "total": round(c("total_price") + c("total_shipping") + c("total_tax"), 2)}
    return {"order_id": oid, "provider": "Printify",
            "pay_url": "https://printify.com/app/store/orders", "costs": costs}
