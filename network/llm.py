"""The agent's brain — Claude via the Anthropic API: JSON answers, tool loops, web search, image review."""
import base64
import json
import re
import time
from . import config

_client = None
MOCK = None  # offline test hook: function(system, prompt) -> dict

WEB_SEARCH = {"type": "web_search_20250305", "name": "web_search", "max_uses": 5}


def client():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY, max_retries=5)
    return _client


def _extract_json(text):
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    starts = [i for i in (text.find("{"), text.find("[")) if i != -1]
    return json.loads(text[min(starts):].strip() if starts else text)


def _cached(system):
    """Skill prompts (CLAUDE.md + skill + rules + lessons) repeat on every call: cache them."""
    return [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}] if system else system


def _offline(system, prompt):
    if MOCK:
        return MOCK(system, prompt)
    raise RuntimeError("ANTHROPIC_API_KEY missing")


def ask_json(system, prompt, model=None, web=False, images=None, max_tokens=6000, web_uses=None):
    """Ask Claude for a JSON answer. images: list of PNG bytes for it to look at."""
    if config.OFFLINE_LLM:
        return _offline(system, prompt)
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                            "data": base64.b64encode(img).decode()}}
               for img in images or []]
    content.append({"type": "text", "text": prompt + "\n\nReply with JSON only."})
    kw = dict(model=model or config.MODEL_HELPER, max_tokens=max_tokens, system=_cached(system),
              messages=[{"role": "user", "content": content}])
    if web:
        kw["tools"] = [{**WEB_SEARCH, "max_uses": web_uses or WEB_SEARCH["max_uses"]}]
    resp = client().messages.create(**kw)
    return _extract_json("".join(b.text for b in resp.content if b.type == "text"))


def run_tools(system, prompt, tools, handlers, model=None, max_turns=12):
    """Let Claude call our Python tools until it gives a final JSON answer."""
    if config.OFFLINE_LLM:
        return _offline(system, prompt)
    messages = [{"role": "user", "content": prompt + "\n\nWhen finished, reply with JSON only."}]
    for _ in range(max_turns):
        resp = client().messages.create(model=model or config.MODEL_HELPER, max_tokens=4000,
                                        system=_cached(system), tools=tools, messages=messages)
        messages.append({"role": "assistant", "content": resp.content})
        calls = [b for b in resp.content if b.type == "tool_use"]
        if not calls:
            return _extract_json("".join(b.text for b in resp.content if b.type == "text"))
        results = []
        for c in calls:
            try:
                out = handlers[c.name](**c.input)
            except Exception as e:  # tell Claude what went wrong so it can adjust
                out = {"error": str(e)}
            results.append({"type": "tool_result", "tool_use_id": c.id, "content": json.dumps(out)[:15000]})
        messages.append({"role": "user", "content": results})
    raise RuntimeError("tool loop did not finish")
