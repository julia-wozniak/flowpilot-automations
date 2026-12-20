"""Export an n8n workflow as JSON that is safe to publish.

Usage:
    python tools/export_sanitized_workflow.py <workflowId> <output.json>
    python tools/export_sanitized_workflow.py --from-file <raw.json> <output.json>

The first form downloads the workflow through the n8n public API, using
N8N_BASE_URL and N8N_API_KEY from .env. The second sanitizes a file that was
exported by hand (Workflow menu > Download).

What is removed or replaced:
- credentials blocks on every node (n8n asks for new ones on import)
- workflow id, versionId, instance id, webhookIds, pinData, staticData
- email addresses           -> user@example.com
- Google document/sheet IDs  -> REPLACE_WITH_YOUR_SHEET_ID
- Slack channel IDs         -> REPLACE_WITH_YOUR_CHANNEL_ID
- URLs of the n8n instance   -> https://your-n8n-instance.example.com

After writing, the file is scanned again. If anything that looks like a
secret survives, the script exits with code 2 and names what it found.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@(?!example\.com)[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
GOOGLE_ID_RE = re.compile(r"\b1[A-Za-z0-9_-]{30,60}\b")
# Slack channel ids (C... or G..., upper case with at least one digit), wherever they appear,
# e.g. in a Config node as well as in the Slack node's own channel field.
SLACK_CHANNEL_RE = re.compile(r"\b[CG](?=[A-Z0-9]*\d)[A-Z0-9]{8,12}\b")
SECRET_PATTERNS = {
    "API key (sk-...)": re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),
    "Slack token": re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),
    "Bearer token": re.compile(r"Bearer\s+[A-Za-z0-9._-]{20,}"),
    "Google OAuth secret": re.compile(r"GOCSPX-[A-Za-z0-9_-]{10,}"),
    "email address": EMAIL_RE,
}
TOP_LEVEL_DROP = {"id", "versionId", "activeVersionId", "pinData", "staticData",
                  "shared", "homeProject", "scopes", "activeVersion",
                  "publicationStatus", "createdAt", "updatedAt", "triggerCount"}
NODE_DROP = {"credentials", "webhookId"}


def load_env() -> None:
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def download(workflow_id: str) -> dict:
    load_env()
    base = os.environ.get("N8N_BASE_URL", "").rstrip("/")
    key = os.environ.get("N8N_API_KEY", "")
    if not base or not key:
        sys.exit("Set N8N_BASE_URL and N8N_API_KEY in .env, or use --from-file.")
    req = urllib.request.Request(
        f"{base}/api/v1/workflows/{workflow_id}",
        headers={"X-N8N-API-KEY": key, "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def scrub_string(value: str, instance_host: str | None) -> str:
    value = EMAIL_RE.sub("user@example.com", value)
    if instance_host:
        value = re.sub(rf"https?://{re.escape(instance_host)}[^\s\"']*",
                       "https://your-n8n-instance.example.com", value)
    return value


def scrub(obj, instance_host: str | None, key: str = ""):
    if isinstance(obj, dict):
        # Resource locators for Google Sheets / Drive documents
        if obj.get("__rl") and key in {"documentId", "sheetName", "fileId", "folderId", "driveId"}:
            if key == "sheetName":
                return {**obj, "cachedResultUrl": ""}
            return {"__rl": True, "mode": "id", "value": "REPLACE_WITH_YOUR_SHEET_ID"
                    if key == "documentId" else "REPLACE_WITH_YOUR_ID"}
        if obj.get("__rl") and key == "channelId":
            return {"__rl": True, "mode": "id", "value": "REPLACE_WITH_YOUR_CHANNEL_ID"}
        return {k: scrub(v, instance_host, k) for k, v in obj.items()
                if k not in {"cachedResultUrl"}}
    if isinstance(obj, list):
        return [scrub(v, instance_host, key) for v in obj]
    if isinstance(obj, str):
        out = scrub_string(obj, instance_host)
        out = GOOGLE_ID_RE.sub("REPLACE_WITH_YOUR_ID", out)
        out = SLACK_CHANNEL_RE.sub("REPLACE_WITH_YOUR_CHANNEL_ID", out)
        return out
    return obj


def sanitize(wf: dict) -> dict:
    instance_host = None
    base = os.environ.get("N8N_BASE_URL", "")
    if base:
        instance_host = re.sub(r"^https?://", "", base).rstrip("/")

    clean = {k: v for k, v in wf.items() if k not in TOP_LEVEL_DROP}
    meta = dict(clean.get("meta") or {})
    meta.pop("instanceId", None)
    clean["meta"] = meta
    settings = dict(clean.get("settings") or {})
    settings.pop("errorWorkflow", None)  # instance-specific ID
    clean["settings"] = settings

    nodes = []
    for node in clean.get("nodes", []):
        node = {k: v for k, v in node.items() if k not in NODE_DROP}
        nodes.append(node)
    clean["nodes"] = nodes
    return scrub(clean, instance_host)


def find_leaks(text: str) -> list[str]:
    leaks = []
    for label, pattern in SECRET_PATTERNS.items():
        for match in pattern.findall(text):
            leaks.append(f"{label}: {match[:40]}")
    if '"credentials"' in text:
        leaks.append('a "credentials" key')
    return leaks


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[0] == "--from-file":
        load_env()
        raw = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        out_path = Path(argv[2])
    elif len(argv) == 2:
        raw = download(argv[0])
        out_path = Path(argv[1])
    else:
        print(__doc__)
        return 1

    clean = sanitize(raw)
    text = json.dumps(clean, indent=2, ensure_ascii=False)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text + "\n", encoding="utf-8")

    leaks = find_leaks(text)
    if leaks:
        print(f"WROTE {out_path}, BUT possible secrets remain:")
        for leak in leaks:
            print("  -", leak)
        return 2
    print(f"OK: {out_path} ({len(clean.get('nodes', []))} nodes, no secrets found)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
