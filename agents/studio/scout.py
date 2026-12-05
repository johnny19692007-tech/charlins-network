"""Helper 1 — Scout / Creative Director.
Decides WHAT Charlin's needs next and writes a brief for each product."""
import json
from datetime import date
from network import config, llm
from .rules import DESIGN_RULES

SYSTEM = """You are the creative director of Charlin's Studio, the design agent for Charlin's,
a Jamaican jerk chicken startup run by two Bentley University students. You decide which
physical branded products Charlin's should get printed next, either as GIVEAWAYS (to grow the
customer base, Instagram following and pre-orders) or for INTERNAL use (booth, packaging, team gear).

You think like a scrappy founder: every product must earn its cost by driving sales, visibility
or looking legit to judges and customers. Time products to upcoming events (allow ~10 days for
print + shipping). Do not re-pitch things that were already pitched unless John asked for it.
Learn from John's feedback. Printful is print-on-demand, so each unit is priced like a single
item (a sticker is about $2-3, a tote $15-20). Keep quantities small and purposeful (giveaway
runs of 15-50, internal items 1-4) unless John asks for more.
FULFILLMENT: stickers ALWAYS go "bulk" (StickerApp), any quantity. Labels and flyers in quantities of 50+ go "bulk" (bulk print shops are
5-10x cheaper per piece; e.g. ~100 3" die-cut stickers ≈ $70-90). Everything else, and small runs, goes "pod". Products must be printable on Printful (apparel, aprons, hats,
stickers, kiss-cut sticker sheets, labels, posters, banners, totes, mugs, etc).

Use web search when useful (food-truck merch that works, local event timing, what sells).

"""+DESIGN_RULES


def plan(company, memory_summary, requests, n):
    prompt = f"""Today is {date.today().isoformat()}.

COMPANY FILE:
{json.dumps(company, indent=1, default=str)}

HISTORY + JOHN'S FEEDBACK:
{json.dumps(memory_summary, indent=1)}

JOHN'S OPEN REQUESTS (handle these first, they count toward the total):
{json.dumps(requests, indent=1)}

Produce exactly {n} product briefs as JSON:
{{"briefs": [{{
  "title": "short product name",
  "use": "giveaway" | "internal",
  "why": "2-3 sentences: the business reason and which event/deadline it serves",
  "needed_by": "YYYY-MM-DD or null",
  "fulfillment": "pod" | "bulk",
  "product_search": "one catalog keyword, e.g. 'apron', 'tote', 'trucker hat', 'poster', 'mug' (pod only)",
  "bulk_kind": "sticker" | "label" | "flyer" (bulk only),
  "bulk_size_in": [width_inches, height_inches] (bulk only, e.g. [3, 3]),
  "bulk_est_total": estimated USD total at a bulk shop like StickerApp/Sticker Mule (bulk only),
  "preferred_color": "product color name, e.g. black, white, yellow",
  "product_color_hex": "#hex of that product color",
  "quantity": integer,
  "design_brief": "the ONE illustration to draw, the exact text lines (max 3), and which brand colors — must fit the design rules",
  "include_logo": true/false,
  "from_request": "request id or null"
}}]}}"""
    return llm.ask_json(SYSTEM, prompt, model=config.MODEL_DIRECTOR, web=True, max_tokens=6000)["briefs"]
