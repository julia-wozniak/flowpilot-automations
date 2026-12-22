"""Take high-resolution screenshots of the FlowPilot workflow canvases in n8n.

Usage:
    python tools/screenshot_n8n_workflows.py            # all projects 01-07
    python tools/screenshot_n8n_workflows.py 01 03      # only these projects
    python tools/screenshot_n8n_workflows.py --headless # no window (needs a saved login)

Each project folder projects/<nn-name>/ is matched to the n8n workflow named
"FlowPilot <nn> ..." (looked up through the n8n public API, .env: N8N_BASE_URL,
N8N_API_KEY). The canvas is fitted to view and saved as
projects/<nn-name>/screenshots/workflow-canvas.png (1920x1080 at 2x = 3840x2160).

The n8n UI needs a browser login, which the API key does not give. The script
uses a persistent browser profile in .tmp/n8n-browser-profile and opens a
visible window: on the first run, sign in there and the script continues by
itself (it waits up to 5 minutes).
"""

import json
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PROFILE_DIR = ROOT / ".tmp" / "n8n-browser-profile"
VIEWPORT = {"width": 1920, "height": 1080}
SCALE = 2
LOGIN_TIMEOUT_S = 300

# Hide UI that is not part of the workflow: announcement banners, toasts,
# the floating Execute button and the bottom logs bar.
HIDE_CSS = """
[data-test-id*="banner"], [class*="banner"], .el-notification, .el-message,
[data-test-id*="execute-workflow"], [class*="executeButtons"], [class*="executeWorkflow"],
button[aria-label="Select trigger node"],
[data-test-id*="logs-overview"], [data-test-id="logs-panel"] { display: none !important; }
"""


def load_env():
    env = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def workflow_ids(base_url, api_key):
    """Map 'nn' -> workflow id for workflows named 'FlowPilot nn ...'."""
    req = urllib.request.Request(
        base_url + "/api/v1/workflows?limit=250", headers={"X-N8N-API-KEY": api_key}
    )
    data = json.load(urllib.request.urlopen(req))["data"]
    ids = {}
    for w in data:
        parts = w["name"].split()
        if len(parts) >= 2 and parts[0] == "FlowPilot" and parts[1].isdigit():
            ids[parts[1]] = w["id"]
    return ids


def open_canvas(page, url):
    """Open the workflow; if n8n redirects to sign-in (it does so client-side,
    after the page loads), wait for the user to sign in, then reopen it."""
    page.goto(url)
    deadline = time.time() + LOGIN_TIMEOUT_S
    told = False
    while True:
        if page.locator(".vue-flow__node").count():
            return
        if "/signin" in page.url and not told:
            print("  Not signed in: sign in to n8n in the open browser window (do not close it)...")
            told = True
        if told and "/signin" not in page.url and "/workflow/" not in page.url:
            page.goto(url)  # signed in, but n8n landed on its home page
        if time.time() > deadline:
            sys.exit("Canvas did not load (or login not completed) within 5 minutes.")
        page.wait_for_timeout(1000)


def toggle_groups(page, label):
    """Click every node-group toggle whose label is `label` ("Expand"/"Collapse").
    Returns how many were clicked."""
    sel = f'[data-test-id="canvas-node-group-toggle"][aria-label="{label}"]'
    clicked = 0
    while page.locator(sel).count() and clicked < 100:
        # DOM click: a group off-screen cannot be clicked with the mouse
        page.locator(sel).first.evaluate("el => el.click()")
        clicked += 1
        page.wait_for_timeout(300)
    return clicked


def shoot(page, base_url, wf_id, out_path):
    open_canvas(page, f"{base_url}/workflow/{wf_id}")
    page.add_style_tag(content=HIDE_CSS)
    page.wait_for_timeout(1500)  # let nodes and edges settle
    expanded = toggle_groups(page, "Expand")
    if expanded:
        print(f"  expanded {expanded} node group(s)")
        page.wait_for_timeout(1000)
    fit = page.locator('[data-test-id="zoom-to-fit"]')
    if fit.count():
        fit.first.click()
    else:
        page.locator(".vue-flow").first.click(position={"x": 5, "y": 5})
        page.keyboard.press("1")
    page.mouse.move(0, VIEWPORT["height"] - 1)  # no hover states on nodes
    page.wait_for_timeout(1200)  # fit-view animation
    out_path.parent.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(out_path))
    if expanded:
        # Leave the groups as they were, in case n8n saves the collapsed state.
        toggle_groups(page, "Collapse")
        page.wait_for_timeout(1000)


def main():
    args = sys.argv[1:]
    headless = "--headless" in args
    wanted = {a for a in args if not a.startswith("--")}
    env = load_env()
    base_url = env["N8N_BASE_URL"].rstrip("/")
    ids = workflow_ids(base_url, env["N8N_API_KEY"])

    projects = sorted(p for p in (ROOT / "projects").iterdir() if p.is_dir())
    jobs = []
    for p in projects:
        nn = p.name[:2]
        if wanted and nn not in wanted:
            continue
        if nn not in ids:
            print(f"{p.name}: no n8n workflow named 'FlowPilot {nn} ...', skipped")
            continue
        jobs.append((p, ids[nn]))

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            str(PROFILE_DIR),
            headless=headless,
            viewport=VIEWPORT,
            device_scale_factor=SCALE,
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.on("crash", lambda: print("  ! page crashed"))
        page.on("close", lambda: print("  ! page closed"))
        ctx.on("close", lambda: print("  ! browser closed"))
        for p, wf_id in jobs:
            out = p / "screenshots" / "workflow-canvas.png"
            print(f"{p.name}: workflow {wf_id}")
            shoot(page, base_url, wf_id, out)
            print(f"  saved {out.relative_to(ROOT)}")
        ctx.close()


if __name__ == "__main__":
    main()
