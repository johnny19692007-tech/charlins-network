"""Helper 5 — Pitch Writer. Packages everything into the email digest."""
import html
from datetime import date

C = {"black": "#111111", "yellow": "#F7C600", "green": "#0E8A3A", "red": "#D7261E"}


def _money(costs):
    if not costs:
        return "Price shows once Printful is connected"
    if costs.get("estimate"):
        ship = f"${costs['shipping']:.2f}" if costs.get("shipping") is not None else "shown at checkout"
        return (f"About ${costs.get('subtotal'):.2f} + shipping {ship} + tax at checkout"
                f" ≈ <b>${costs.get('total'):.2f}</b>")
    return (f"Product ${costs.get('subtotal')} + shipping ${float(costs.get('shipping') or 0):.2f} + tax ${costs.get('tax', 0)}"
            f" = <b>${costs.get('total')}</b>")


def _unit(prod):
    try:
        return f" &nbsp;(${float(prod['costs']['total']) / int(prod['quantity']):.2f} each)"
    except Exception:
        return ""


def render(pitches, note=None):
    cards = []
    for p in pitches:
        prod = p["production"]
        img = prod["mockups"][0] if prod.get("mockups") else ""
        order = prod.get("order")
        if prod.get("route") == "bulk":
            links = " ".join(f'<a href="{u}" style="display:inline-block;margin:4px 6px 0 0;background:{C["green"]};color:#fff;'
                             f'padding:10px 16px;border-radius:8px;text-decoration:none;font-weight:700">{html.escape(n)}</a>'
                             for n, u in prod.get("shops", []))
            button = (f'<p><a href="{prod["print_file"]}">⬇ Download print file</a> — upload it at one of these '
                      f'(bulk is 5-10× cheaper per piece):</p>{links}')
        elif order:
            prov = order.get("provider", "Printful")
            button = (f'<a href="{order["pay_url"]}" style="display:inline-block;background:{C["green"]};color:#fff;'
                      f'padding:12px 22px;border-radius:8px;text-decoration:none;font-weight:700">Approve &amp; pay '
                      f'({prov} order #{order["order_id"]})</a>')
        elif prod.get("route") == "printify":
            button = (f'<a href="https://printify.com/app/store/products" style="display:inline-block;background:{C["green"]};'
                      f'color:#fff;padding:12px 22px;border-radius:8px;text-decoration:none;font-weight:700">'
                      f'Order it yourself in Printify</a><p style="color:#555;font-size:13px">It\'s in your store as '
                      f'"[Studio] {html.escape(p["title"])}". No order was created — your cart stays clear.</p>')
        else:
            button = '<i>Order will appear here once a print shop is connected.</i>'
        cards.append(f"""
<div style="border:3px solid {C['black']};border-radius:14px;margin:22px 0;overflow:hidden">
  <div style="background:{C['black']};color:{C['yellow']};padding:10px 16px;font-weight:800">
    #{p['no']} · {html.escape(p['title'])} <span style="color:#fff;font-weight:400">· {p['use']}</span></div>
  <div style="padding:16px">
    {f'<img src="{img}" style="width:100%;max-width:520px;border-radius:8px">' if img else ''}
    {f'<p style="background:#FFF6CC;border-left:4px solid {C["yellow"]};padding:8px 10px"><b>Director:</b> {html.escape(p["director_note"])}</p>' if p.get("director_note") else ''}
    <p><b>Why:</b> {html.escape(p['why'])}</p>
    <p><b>Needed by:</b> {p.get('needed_by') or 'flexible'} &nbsp; <b>Qty:</b> {prod.get('quantity')}</p>
    <p><b>Product:</b> {html.escape(str(prod.get('product_name')))} — {html.escape(str(prod.get('variant_name')))}</p>
    {''.join(f'<p><b>{html.escape(k.replace('_', ' ').title())}:</b><br><img src="{u}" style="max-width:260px;background:#eee;border-radius:6px"></p>' for k, u in (prod.get("extra_prints") or {}).items())}
    {f'<p style="color:#a33"><b>Note:</b> {html.escape(prod["back_note"])}</p>' if prod.get("back_note") else ''}
    <p><b>Cost:</b> {_money(prod.get('costs'))}{_unit(prod)}</p>
    <p style="color:#555;font-size:13px">Brand critic: {p['critic'].get('score')}/10 — {html.escape(p['critic'].get('strengths', ''))}</p>
    {button}
  </div>
</div>""")
    return f"""<div style="font-family:Helvetica,Arial,sans-serif;max-width:640px;margin:auto;color:{C['black']}">
  <div style="background:{C['yellow']};padding:18px 20px;border-radius:14px">
    <div style="font-size:24px;font-weight:900">Charlin's Studio</div>
    <div>{date.today().strftime('%A, %B %-d')} · {len(pitches)} new product pitch{'es' if len(pitches) != 1 else ''}</div>
  </div>
  {f'<p>{html.escape(note)}</p>' if note else ''}
  {''.join(cards)}
  <div style="background:#f3f3f3;padding:14px 18px;border-radius:10px;font-size:14px">
    <b>Talk back by replying to this email:</b><br>
    • <code>LOVE 3</code> tell it which designs you like (one per line: <code>LOVE 3</code> / <code>PASS 2</code>)<br>
    • <code>PASS 2 — too busy</code> skip a pitch and say why (it learns your taste)<br>
    • <code>REDO 1 — make it green, bigger text</code> redesign a pitch<br>
    • <code>NEXT: tote bags for the Fretto pop-up</code> request your next product any time<br>
    Nothing is ordered for you: Printify designs are saved as products in your store. Order the ones you want yourself.
  </div>
</div>"""
