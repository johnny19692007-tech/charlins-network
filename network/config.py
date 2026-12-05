"""Shared settings for every agent in the Charlin's network."""
import os
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "out"
OUT.mkdir(exist_ok=True)


def env(name, default=None):
    v = os.environ.get(name, "").strip()
    return v or default


# Brain: Claude via the Anthropic API.
# A stronger model for creative decisions, a cheaper/faster one for routine helper work.
ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY")
MODEL_DIRECTOR = env("MODEL_DIRECTOR", "claude-opus-5-5")     # plans, briefs, verifies
MODEL_WORKER = env("MODEL_WORKER", "claude-haiku-5-5")         # research, design prompts, product picks, inbox
MODEL_CHECK = env("MODEL_CHECK", "claude-sonnet-5-5")          # Brand Critic (needs sharp vision)
MODEL_HELPER = MODEL_WORKER                                    # default for anything unassigned

# Images: Cloudflare Workers AI free daily allowance.
CF_ACCOUNT_ID = env("CF_ACCOUNT_ID")
CF_API_TOKEN = env("CF_API_TOKEN")
IMAGE_MODEL = env("IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell")
PRINTFUL_TOKEN = env("PRINTFUL_TOKEN")
PRINTFUL_STORE_ID = env("PRINTFUL_STORE_ID")
PRINTIFY_TOKEN = env("PRINTIFY_TOKEN")
PRINTIFY_SHOP_ID = env("PRINTIFY_SHOP_ID")
GMAIL_USER = env("AGENT_GMAIL_USER")              # the agent's inbox, e.g. charlinsjerk@gmail.com
GMAIL_APP_PASSWORD = env("AGENT_GMAIL_APP_PASSWORD")
DIGEST_TO = env("DIGEST_TO", "johnranno48@gmail.com")
GITHUB_TOKEN = env("GITHUB_TOKEN")
GITHUB_REPO = env("ASSET_REPO") or env("GITHUB_REPOSITORY")   # owner/repo, must be public for print files
PITCHES_PER_DIGEST = int(env("PITCHES_PER_DIGEST", "3"))

# Shipping address for print orders lives in a secret, never in the repo.
SHIP_TO = {
    "name": env("SHIP_NAME", "John Ranno"),
    "address1": env("SHIP_ADDRESS1", ""),
    "city": env("SHIP_CITY", "Woburn"),
    "state_code": env("SHIP_STATE", "MA"),
    "country_code": "US",
    "zip": env("SHIP_ZIP", ""),
    "email": DIGEST_TO,
}

# Anything missing switches that part into a safe offline mode.
OFFLINE_LLM = not ANTHROPIC_API_KEY
OFFLINE_IMAGES = not (CF_ACCOUNT_ID and CF_API_TOKEN)
OFFLINE_PRINTFUL = not PRINTFUL_TOKEN
OFFLINE_PRINTIFY = not PRINTIFY_TOKEN
OFFLINE_MAIL = not (GMAIL_USER and GMAIL_APP_PASSWORD)


def company():
    with open(DATA / "charlins.yaml") as f:
        return yaml.safe_load(f)
