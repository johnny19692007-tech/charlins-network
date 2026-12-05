# The Charlin's agent network

Each agent owns one job, runs on its own schedule in GitHub Actions and talks to the others
through the **message board** (`data/bus/`). Everything shares one company file (`data/charlins.yaml`).

```
                ┌──────────── data/charlins.yaml (brand, products, events) ────────────┐
                │                                                                       │
   John ✉ ──►  STUDIO (live)          OUTREACH (next)     SALES (next)      SOCIAL (next)      FINANCE (next)
               design + merch          cold emails         Square orders     @charlinsjerk      expenses, P&L
               ├ Scout/Director                                                 posts            for E-Hub deck
               ├ Designer
               ├ Brand Critic
               ├ Producer (Printful)
               ├ Pitch Writer
               └ Inbox
                │                                                                       │
                └──────────────────── data/bus  (message board) ────────────────────────┘
```

## Message board topics

| Topic | Posted by | Meaning | Who listens |
|---|---|---|---|
| `studio.request` | John (email), any agent | "Studio, make this product" | Studio |
| `studio.pitch` | Studio | A product was pitched | Social (future: tease it) |
| `studio.order_drafted` | Studio | A Printful order is waiting for payment | Finance (future) |
| `studio.order_paid` | Studio | John paid; it's being printed | Finance, Social (future) |

Any future agent can ask Studio for something just by posting `studio.request`, e.g. the Social agent
asking for a giveaway graphic, or Sales asking for a promo sticker when pre-orders are slow.

## Adding the next agent
1. `agents/<name>/run.py` with its own helpers.
2. A workflow in `.github/workflows/<name>.yml`.
3. Pick topics it posts and listens to, add them to the table above.
