"""Publish design files to a public URL so Printful can fetch them.

Uses the GitHub Contents API to commit the file into the (public) asset repo,
then returns its raw.githubusercontent.com URL.
"""
import base64
import requests
from . import config


def publish(png, path):
    local = config.OUT / path
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_bytes(png)
    if not (config.GITHUB_TOKEN and config.GITHUB_REPO):
        return local.resolve().as_uri()
    repo_path = f"assets/designs/{path}"
    url = f"https://api.github.com/repos/{config.GITHUB_REPO}/contents/{repo_path}"
    h = {"Authorization": f"Bearer {config.GITHUB_TOKEN}", "Accept": "application/vnd.github+json"}
    sha = None
    existing = requests.get(url, headers=h, timeout=30)
    if existing.status_code == 200:
        sha = existing.json()["sha"]
    body = {"message": f"studio: design {path}", "content": base64.b64encode(png).decode()}
    if sha:
        body["sha"] = sha
    r = requests.put(url, headers=h, json=body, timeout=60)
    r.raise_for_status()
    return f"https://raw.githubusercontent.com/{config.GITHUB_REPO}/HEAD/{repo_path}"
