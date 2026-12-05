"""Publish design files to a public URL so Printful can fetch them.

Uses the GitHub Contents API to commit the file into the (public) asset repo,
then returns its raw.githubusercontent.com URL.
"""
import base64
import threading
import time
import requests
from . import config


def _shrink(png, limit=20_000_000):
    """Flat brand art compresses hugely to a 256-color palette with no visible change."""
    if len(png) <= limit:
        return png
    import io
    from PIL import Image
    img = Image.open(io.BytesIO(png)).convert("RGBA")
    q = img.quantize(colors=256, method=Image.Quantize.FASTOCTREE)
    b = io.BytesIO()
    q.save(b, "PNG", optimize=True)
    print(f"  print file compressed {len(png)//1_000_000}MB -> {b.tell()//1_000_000}MB")
    return b.getvalue()


_upload_lock = threading.Lock()


def publish(png, path):
    png = _shrink(png)
    local = config.OUT / path
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_bytes(png)
    if not (config.GITHUB_TOKEN and config.GITHUB_REPO):
        return local.resolve().as_uri()
    repo_path = f"assets/designs/{path}"
    url = f"https://api.github.com/repos/{config.GITHUB_REPO}/contents/{repo_path}"
    h = {"Authorization": f"Bearer {config.GITHUB_TOKEN}", "Accept": "application/vnd.github+json"}
    # Parallel workers commit to the same branch: one upload at a time, and retry the rare
    # 409/422 conflict GitHub returns when two commits race.
    with _upload_lock:
        for attempt in range(5):
            sha = None
            existing = requests.get(url, headers=h, timeout=30)
            if existing.status_code == 200:
                sha = existing.json()["sha"]
            body = {"message": f"studio: design {path}", "content": base64.b64encode(png).decode()}
            if sha:
                body["sha"] = sha
            r = requests.put(url, headers=h, json=body, timeout=60)
            if r.status_code in (409, 422) and attempt < 4:
                time.sleep(2 + attempt * 3)
                continue
            r.raise_for_status()
            break
    return f"https://raw.githubusercontent.com/{config.GITHUB_REPO}/HEAD/{repo_path}"
