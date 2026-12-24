"""Take high-resolution screenshots of the FlowPilot workflow canvases in n8n.

Usage:
    python tools/screenshot_n8n_workflows.py            # all projects 01-07
    python tools/screenshot_n8n_workflows.py 01 03      # only these projects
    python tools/screenshot_n8n_workflows.py --headless # no window (needs a saved login)

Each project folder projects/<nn-name>/ is matched to the n8n workflow named
"FlowPilot <nn> ..." (looked up through the n8n public API, .env: N8N_BASE_URL,
N8N_API_KEY).

Output, in projects/<nn-name>/screenshots/:
  workflow-canvas.png         the whole workflow, cropped to the nodes (no n8n
                              sidebar, header, toolbars or empty background)
  workflow-canvas-part1.png   only for long, flat workflows (width > 4x height):
  workflow-canvas-part2.png   the same image split in two at the gap between
                              nodes nearest the middle, each half cropped to its
                              own nodes, so each is readable in a README

How the size is chosen: the browser window is resized so that the workflow fits
at about 100% zoom, then n8n's "zoom to fit" is used and the node area is
cropped. A small workflow is not blown up and a long one is not shrunk to an
unreadable strip.

The n8n UI needs a browser login, which the API key does not give. The script
uses a persistent browser profile in .tmp/n8n-browser-profile and opens a
visible window: on the first run, sign in there and the script continues by
itself (it waits up to 5 minutes).
"""

import io
import json
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PROFILE_DIR = ROOT / ".tmp" / "n8n-browser-profile"
VIEWPORT = {"width": 1920, "height": 1080}
SCALE = 2
LOGIN_TIMEOUT_S = 300
TARGET_ZOOM = 1.0       # canvas zoom to aim for (n8n's 100%)
MAX_CSS_WIDTH = 6000    # cap for very long workflows (image = this x SCALE)
PAD = 40                # css px of margin around the nodes
SPLIT_RATIO = 4.0       # split into two parts when width > this x height

# Hide everything that is not part of the workflow: banners, toasts, the
# floating Execute button, the logs bar, canvas controls, toolbars, minimap.
HIDE_CSS = """
[data-test-id*="banner"], [class*="banner"], .el-notification, .el-message,
[data-test-id*="execute-workflow"], [class*="executeButtons"], [class*="executeWorkflow"],
button[aria-label="Select trigger node"],
[data-test-id*="logs-overview"], [data-test-id="logs-panel"],
[data-test-id="canvas-controls"], [data-test-id="canvas-toolbar-column"],
[data-test-id="canvas-minimap"], [data-test-id="canvas-node-toolbar"],
[data-test-id="canvas-node-group-toolbar"], [data-test-id="version-updates-panel"],
[data-test-id="ask-assistant-sidebar"],
[data-reka-popper-content-wrapper], .el-popper, [role="dialog"] { display: none !important; }
"""

JS_LAYOUT = """() => {
  const flow = document.querySelector('.vue-flow').getBoundingClientRect();
  const pane = document.querySelector('.vue-flow__transformationpane');
  const zoom = new DOMMatrix(getComputedStyle(pane).transform).a || 1;
  // Nodes and everything inside them: labels under a node overflow its box.
  const rects = [...document.querySelectorAll('.vue-flow__node, .vue-flow__node *')]
    .map(n => n.getBoundingClientRect())
    .filter(b => b.width > 0 && b.height > 0)
    .map(b => [b.left, b.top, b.right, b.bottom]);
  const nodes = [...document.querySelectorAll('.vue-flow__node')].map(n => {
    const b = n.getBoundingClientRect();
    return [b.left, b.top, b.right, b.bottom];
  });
  return {flow: [flow.left, flow.top, flow.right, flow.bottom], zoom, rects, nodes};
}"""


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


def fit(page):
    page.locator('[data-test-id="zoom-to-fit"]').first.evaluate("el => el.click()")
    page.mouse.move(0, 0)  # no hover states on nodes
    page.wait_for_timeout(1200)  # fit-view animation


def bbox(rects):
    return (min(r[0] for r in rects), min(r[1] for r in rects),
            max(r[2] for r in rects), max(r[3] for r in rects))


def split_x(rects, left, right):
    """x (css px) of the vertical gap between nodes closest to the middle."""
    mid = (left + right) / 2
    spans = sorted((r[0], r[2]) for r in rects)
    best = mid
    reach = spans[0][1]
    for a, b in spans[1:]:
        if a - reach > 10:  # a gap from reach to a
            x = (reach + a) / 2
            if abs(x - mid) < abs(best - mid) or best == mid:
                best = x
        reach = max(reach, b)
    return best


def shoot(page, base_url, wf_id, out_dir):
    page.set_viewport_size(VIEWPORT)
    open_canvas(page, f"{base_url}/workflow/{wf_id}")
    page.add_style_tag(content=HIDE_CSS)
    page.wait_for_timeout(1500)  # let nodes and edges settle
    expanded = toggle_groups(page, "Expand")
    if expanded:
        print(f"  expanded {expanded} node group(s)")
        page.wait_for_timeout(1000)
    fit(page)

    # Resize the window so the workflow fits at about TARGET_ZOOM, then refit.
    lay = page.evaluate(JS_LAYOUT)
    l, t, r, b = bbox(lay["rects"])
    w1, h1 = (r - l) / lay["zoom"], (b - t) / lay["zoom"]  # size at zoom 1
    chrome_w = VIEWPORT["width"] - (lay["flow"][2] - lay["flow"][0])
    chrome_h = VIEWPORT["height"] - (lay["flow"][3] - lay["flow"][1])
    canvas_w = min(w1 * TARGET_ZOOM * 1.15 + 2 * PAD, MAX_CSS_WIDTH)
    canvas_h = max(h1 * canvas_w / (w1 * 1.15 + 2 * PAD) * 1.15 + 2 * PAD, 400)
    page.set_viewport_size({"width": int(canvas_w + chrome_w), "height": int(canvas_h + chrome_h)})
    page.wait_for_timeout(800)
    fit(page)

    # n8n's fit leaves little margin and node labels overflow it: grow the
    # window until everything sits inside the canvas with PAD to spare.
    for _ in range(6):
        lay = page.evaluate(JS_LAYOUT)
        fl, ft, fr, fb = lay["flow"]
        l, t, r, b = bbox(lay["rects"])
        if l - PAD >= fl and t - PAD >= ft and r + PAD <= fr and b + PAD <= fb:
            break
        vp = page.viewport_size
        page.set_viewport_size({"width": int(vp["width"] * 1.1), "height": int(vp["height"] * 1.1)})
        page.wait_for_timeout(800)
        fit(page)
    clip = {"x": max(l - PAD, fl), "y": max(t - PAD, ft)}
    clip["width"] = min(r + PAD, fr) - clip["x"]
    clip["height"] = min(b + PAD, fb) - clip["y"]
    png = page.screenshot(clip=clip)
    out_dir.mkdir(parents=True, exist_ok=True)
    main_path = out_dir / "workflow-canvas.png"
    main_path.write_bytes(png)
    img = Image.open(io.BytesIO(png))
    print(f"  saved {main_path.relative_to(ROOT)} {img.size[0]}x{img.size[1]}, zoom {lay['zoom']:.2f}")

    for old in out_dir.glob("workflow-canvas-part*.png"):
        old.unlink()
    if (r - l) > SPLIT_RATIO * (b - t):
        x = split_x(lay["rects"], l, r)
        halves = [[q for q in lay["rects"] if q[2] <= x], [q for q in lay["rects"] if q[0] >= x]]
        for i, rs in enumerate(halves, 1):
            hl, ht, hr, hb = bbox(rs)
            box = [max(hl - PAD, clip["x"]), max(ht - PAD, clip["y"]),
                   min(hr + PAD, clip["x"] + clip["width"]), min(hb + PAD, clip["y"] + clip["height"])]
            px = [int((box[0] - clip["x"]) * SCALE), int((box[1] - clip["y"]) * SCALE),
                  int((box[2] - clip["x"]) * SCALE), int((box[3] - clip["y"]) * SCALE)]
            part = img.crop(px)
            p = out_dir / f"workflow-canvas-part{i}.png"
            part.save(p, optimize=True)
            print(f"  saved {p.relative_to(ROOT)} {part.size[0]}x{part.size[1]}")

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
        for p, wf_id in jobs:
            print(f"{p.name}: workflow {wf_id}")
            shoot(page, base_url, wf_id, p / "screenshots")
        ctx.close()


if __name__ == "__main__":
    main()
