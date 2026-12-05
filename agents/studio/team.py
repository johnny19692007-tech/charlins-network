"""The Studio team: memory (CLAUDE.md + lessons), skill files, models, and check gates.

Every model call is built as:  CLAUDE.md  +  skills/<job>.md  +  design rules  +  lessons learned.
"""
import threading
from datetime import date
from pathlib import Path

from network import config
from .rules import DESIGN_RULES

HERE = Path(__file__).resolve().parent
LESSONS = config.DATA / "studio" / "lessons.md"
MAX_LESSONS = 40
_lock = threading.Lock()

DIRECTOR, WORKER, CHECK = config.MODEL_DIRECTOR, config.MODEL_WORKER, config.MODEL_CHECK


def skill(name, with_rules=True, with_lessons=True):
    parts = [(HERE / "CLAUDE.md").read_text(), (HERE / "skills" / f"{name}.md").read_text()]
    if with_rules:
        parts.append(DESIGN_RULES)
    if with_lessons:
        parts.append("LESSONS LEARNED ON EARLIER RUNS (apply them):\n" + lessons())
    return "\n\n".join(parts)


def lessons():
    return LESSONS.read_text() if LESSONS.exists() else "(none yet)"


def add_lessons(new):
    """Director's lessons are appended (newest last) and capped so prompts stay short."""
    new = [l.strip().lstrip("-• ").strip() for l in new or [] if l and l.strip()]
    if not new:
        return
    with _lock:
        lines = [l for l in (LESSONS.read_text().splitlines() if LESSONS.exists() else []) if l.startswith("- ")]
        lines += [f"- {l} ({date.today().isoformat()})" for l in new]
        LESSONS.parent.mkdir(parents=True, exist_ok=True)
        LESSONS.write_text("\n".join(lines[-MAX_LESSONS:]) + "\n")


OBJECTIVE = config.DATA / "studio" / "objective.yaml"


def _load():
    import yaml
    data = yaml.safe_load(OBJECTIVE.read_text()) if OBJECTIVE.exists() else {}
    data = data or {}
    if "objectives" not in data:  # old single-goal format
        data = {"objectives": [data]} if data else {"objectives": []}
    return data


def objective():
    """The first active one-off goal that is due today, if any."""
    for i, o in enumerate(_load()["objectives"]):
        due = not o.get("run_on_or_after") or date.today() >= date.fromisoformat(str(o["run_on_or_after"]))
        if o.get("active") and due:
            return {**o, "_index": i}
    return None


MAX_CARRY_OVERS = 3  # extra same-day attempts before a goal is closed short


def finish_objective(obj, result, made=0, made_titles=(), outage=False):
    """Mark a goal done — or, if the run fell short, keep the shortfall active for the next morning
    (at most MAX_CARRY_OVERS times, so a goal that keeps failing doesn't run forever)."""
    import yaml
    with _lock:
        data = _load()
        o = data["objectives"][obj["_index"]]
        need = int(o.get("pitches", 0)) - made
        carried = int(o.get("carry_overs", 0))
        if need > 0 and outage:  # not the goal's fault: keep it due, don't use up a carry-over
            o["pitches"] = need
            if made_titles:
                o["focus"] = (o.get("focus") or "").rstrip() + (
                    f"\nALREADY MADE: {', '.join(made_titles)}. Make the remaining {need}.")
            print(f"[director] goal short by {need} because of the image outage — still due")
        elif need > 0 and carried < MAX_CARRY_OVERS:
            o.setdefault("original_pitches", o.get("pitches"))
            o["pitches"] = need
            o["carry_overs"] = carried + 1
            o["run_on_or_after"] = date.today().isoformat()  # John's rule 8: finish it TODAY, never tomorrow
            o["history"] = (o.get("history") or []) + [f"{date.today().isoformat()}: {result}"]
            if made_titles:
                o["focus"] = (o.get("focus") or "").rstrip() + (
                    f"\nRETRY {carried + 1}: already made {', '.join(made_titles)}. "
                    f"Make the remaining {need} so the full set above is complete.")
            print(f"[director] goal short by {need} — trying again today")
        else:
            o.update({"active": False, "completed": date.today().isoformat(), "result": result})
        OBJECTIVE.write_text(yaml.safe_dump(data, sort_keys=False, width=100))


def log(title, msg):
    """Parallel workers print with a tag so the run log stays readable."""
    with _lock:
        print(f"[{title[:24]}] {msg}", flush=True)


# ---------------------------------------------------------------- check gates

MAX_LINE = 28


def check_briefs(briefs, n, allowed=None):
    """Deterministic gate on the Director's briefs. Returns a list of problems (empty = pass)."""
    errs = []
    if allowed:
        for b in briefs:
            ps = str(b.get("product_search", "")).lower()
            if b.get("fulfillment") != "pod" or not any(a in ps for a in allowed):
                errs.append(f"'{b.get('title')}': this run's objective only allows {', '.join(allowed)} "
                            f"(got product_search '{ps}', fulfillment '{b.get('fulfillment')}')")
    names = {str(b.get("title", "")).lower() for b in briefs}
    for b in briefs:
        r = b.get("reuse_design_of")
        if r and str(r).lower() not in names:
            errs.append(f"'{b.get('title')}': reuse_design_of '{r}' is not a title in this batch")
        elif r and any(str(x.get("title", "")).lower() == str(r).lower() and x.get("reuse_design_of") for x in briefs):
            errs.append(f"'{b.get('title')}': reuse_design_of must point at a brief that is designed from scratch")
    if len(briefs) != n:
        errs.append(f"expected exactly {n} briefs, got {len(briefs)}")
    titles = set()
    for i, b in enumerate(briefs, 1):
        t = b.get("title", f"#{i}")
        for k in ("title", "use", "why", "quantity", "design_brief", "product_color_hex", "fulfillment"):
            if not b.get(k):
                errs.append(f"'{t}': missing {k}")
        if t.lower() in titles:
            errs.append(f"'{t}': duplicate title")
        titles.add(t.lower())
        q = b.get("quantity") or 0
        is_sticker = "sticker" in (t + str(b.get("product_search", "")) + str(b.get("bulk_kind", ""))).lower()
        if is_sticker and b.get("fulfillment") != "bulk":
            errs.append(f"'{t}': stickers must be fulfillment 'bulk' (StickerApp)")
        if b.get("fulfillment") == "pod" and not b.get("product_search"):
            errs.append(f"'{t}': pod brief needs product_search")
        if b.get("fulfillment") == "pod" and q > 50 and not b.get("from_request"):
            errs.append(f"'{t}': quantity {q} too high for print-on-demand (max 50 unless John asked)")
        if "embroider" in (t + " " + str(b.get("product_search", ""))).lower() and not b.get("back_print"):  # not the prose: "never embroidered" is fine
            errs.append(f"'{t}': no embroidered products")
        if any(w in b.get("design_brief", "").lower() for w in ("qr", "sticker sheet", "menu", "price list")):
            errs.append(f"'{t}': design_brief asks for something the design rules exclude (QR/sheet/menu)")
    return errs


def check_design_spec(spec):
    errs = []
    lines = spec.get("text_lines") or []
    if len(lines) > 3:
        errs.append(f"{len(lines)} text lines — max 3")
    for ln in lines:
        if len(str(ln.get("text", ""))) > MAX_LINE:
            errs.append(f"text line too long ({len(ln['text'])} chars, max {MAX_LINE}): {ln['text']}")
    if len(spec.get("image_prompt", "")) > 1500:
        errs.append("image_prompt over 1500 characters")
    return errs


def check_product(brief, selection):
    """Gate on the product worker's pick."""
    errs = []
    if selection["route"] not in ("printify", "printful"):
        return errs
    pick = selection["pick"]
    want = (brief.get("product_search") or "").lower().rstrip("s")
    name = (pick.get("product_name", "") + " " + pick.get("variant_name", "")).lower()
    same = [{"hat", "cap", "trucker", "snapback", "visor"}, {"shirt", "tee", "t-shirt"}]
    last = want.split()[-1] if want else ""
    group = next((g for g in same if last in g), {last})
    if want and not any(w in name for w in group):
        errs.append(f"picked '{pick.get('product_name')}' but the brief wants a {want}")
    if int(pick.get("quantity") or 0) != int(brief.get("quantity") or 0):
        errs.append(f"quantity {pick.get('quantity')} but the brief says {brief.get('quantity')}")
    if "embroider" in name:
        errs.append("embroidered product — not allowed")
    areas = (selection.get("pf") or {}).get("areas") or {}
    if brief.get("back_print") and selection["route"] == "printify" and areas \
            and not any("back" in k.lower() for k in areas):
        errs.append(f"the brief needs a BACK print but this variant only has print areas {list(areas)}: pick a "
                    "blueprint/provider whose variant has a back placeholder (check get_variants)")
    return errs
