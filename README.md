# Charlin's Network — Agent #1: Charlin's Studio

An autonomous design & merch agent for Charlin's. Twice a week it decides what branded product
Charlin's needs next (giveaways or things you use), designs it, has its Brand Critic reject weak
work, turns it into a real Printful product with mockups and exact price, creates a **draft order**,
and emails you a digest. **Paying the order is your approval** — nothing prints until you pay.

Email the agent any time (`NEXT: aprons for the booth`, `PASS 2 — too busy`, `REDO 1 — greener`)
and it answers within the hour. See `NETWORK.md` for how future agents plug in.

## Setup (≈30 minutes, once)

1. **GitHub repo** — create a **public** repo `charlins-network` and push this folder.
   (Public is needed so Printful can download the print files. No passwords live in the code;
   your address and keys go in Secrets.)
2. **Accounts & keys** — add each in the repo under *Settings → Secrets and variables → Actions*:

| Secret | Where to get it (free) |
|---|---|
| `ANTHROPIC_API_KEY` | console.anthropic.com → API keys (pay-as-you-go; add ~$10 credit and set a monthly limit) |
| `CF_ACCOUNT_ID`, `CF_API_TOKEN` | dash.cloudflare.com → free account → Workers AI → "Use REST API" (makes the token, shows the account ID) |
| `PRINTFUL_TOKEN` | printful.com → free account, add your card (charged only when you pay an order) → Stores → add a "Manual order / API" store → developers.printful.com → Private token |
| `PRINTFUL_STORE_ID` | only if your token covers several stores |
| `PRINTIFY_TOKEN` | printify.com → free account → add a store of type **API** → Account → Connections → Generate token. When set, Studio uses Printify (cheaper) instead of Printful |
| `PRINTIFY_SHOP_ID` | optional — only if you have more than one Printify store |
| `AGENT_GMAIL_USER` | the agent's inbox, e.g. your charlinsjerk Gmail |
| `AGENT_GMAIL_APP_PASSWORD` | that Google account → Security → 2-Step Verification on → App passwords |
| `DIGEST_TO` | johnranno48@gmail.com |
| `SHIP_NAME`, `SHIP_ADDRESS1`, `SHIP_CITY`, `SHIP_STATE`, `SHIP_ZIP` | where printed stuff ships |

   Optional *Variables* (same page, Variables tab): `MODEL_DIRECTOR` (default `claude-opus-5-5`, plans and
   decides) and `MODEL_HELPER` (default `claude-sonnet-5-5`, routine work). Set `MODEL_DIRECTOR` to
   `claude-sonnet-5-5` too if you want to cut cost further.

3. **Logo** — put the rooster as `assets/logo.png` (transparent background). The agent stamps the
   real logo on designs, since image AI can't copy a logo exactly.
4. **First run** — Actions tab → *Charlin's Studio agent* → *Run workflow* → mode `pitch`.

## Where things get printed
- **Printify** (default when connected): cheapest print-on-demand for apparel, totes, mugs, banners. Orders are
  created on hold; open Printify → Orders → *Send to production* to pay. Set the store's order approval to **manual**.
- **Printful**: fallback print-on-demand (draft orders).
- **Bulk mode**: stickers, labels and flyers in quantities of 50+. The digest gives you a 300 DPI print file and
  links to StickerApp / Sticker Mule — upload and pay there (5-10x cheaper per piece than print-on-demand).

Test email: Actions → Charlin's Studio agent → Run workflow → mode `testmail`.

## Running costs
- Claude API: roughly $1–3 per pitch digest (~$10–25/month at 2 digests a week). Set a monthly spend limit
  in the Anthropic console so it can never surprise you.
- Everything else is free: Cloudflare Workers AI images (free daily allowance), rembg background removal,
  Real-ESRGAN upscaling, GitHub Actions (public repo), Gmail. Printful charges only when you pay an order.

## Files
- `data/charlins.yaml` — brand, products, events. **Keep events updated** — the agent plans around them.
- `agents/studio/` — `run.py` (boss) + helpers `scout`, `designer`, `critic`, `producer`, `pitcher`, `inbox`.
- `network/` — shared tools: Claude, images, Real-ESRGAN upscaler, Printful, Gmail, message board, memory.
- `data/studio/memory.json` — every pitch and your feedback (how it learns your taste).
- `python -m tests.dry_run` — offline rehearsal without any keys.

## Known limits
- Designs start at 1024px and are upscaled with Real-ESRGAN (up to 4x, ~1 min each) to the exact print
  area, so shirts and banners print sharp. Very large banners may still be slightly soft up close.
- Fully custom printed stand-up pouches aren't on Printful; the agent designs labels for stock pouches.
