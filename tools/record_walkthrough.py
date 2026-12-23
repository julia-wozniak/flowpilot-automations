"""Render a walkthrough video of a FlowPilot workflow from its real n8n canvas.

Usage:
    python tools/record_walkthrough.py 01              # full render -> .tmp/video/
    python tools/record_walkthrough.py 01 --stills     # one PNG per shot (entrance finished), no video
    python tools/record_walkthrough.py 01 --show       # visible browser window (e.g. to sign in)
    python tools/record_walkthrough.py 01 --script     # voice-over script to record, with what is missing

Input:  projects/<nn-name>/video/storyboard.json (scenes, camera shots, captions, panels)
Output: .tmp/video/<nn-name>-walkthrough.mp4 (1920x1080, 30 fps, H.264, no audio),
        or .tmp/video/<nn-name>-stills-<n>/ with --stills.

Scene types: "card" (full-frame title or text), "canvas" (an n8n execution,
camera shots with captions and panels), "website" (a page of the project, such
as website-mockup/index.html with the live Tally form, in a browser window;
form fields are typed in with values from an execution, and the form is never
submitted: the cursor only points at the button).

How it works
- Rendered frame by frame, not screen-recorded: for every frame the script sets
  the canvas camera and the overlay animation state, takes a screenshot and pipes
  it to ffmpeg. Timing is exact and every run gives the same video.
- Canvas scenes open a saved n8n execution (/workflow/<id>/executions/<exec>):
  the green path is the route a real input took. Nothing is executed, no AI
  credits are used.
- The n8n UI around the canvas is hidden, node groups are expanded, and the
  camera is the vue-flow transform, set directly. Shots name the nodes or group
  labels to frame.
- Values in captions, cards and panels can come from the execution through the
  n8n API: "{{Node name::field.path}}" reads the first item; "{{Node name[3]::field}}"
  reads item 3 and "{{Node name[1:0]::field}}" item 0 of output 1 (an IF's false
  branch); "{{Node::list.2.field}}" indexes into a list field. Only what
  the storyboard names is shown;
  "mask" templates in a panel are replaced with dots, for IDs that must not appear.
- Visual language follows the portfolio site (portfolio-site/src/styles.css):
  cream #faf8f5, ink #1e1b18, burgundy #6e2639, Plus Jakarta Sans with
  Instrument Serif italic accents (*phrase* in any text), hairline rules with
  small uppercase corner captions, burgundy-tinted layered shadows, ease-out-expo.
  No em dashes, counters, gradients or glow.

Voice-over
- A card or a canvas shot can carry "voice": {"id": "04-rules", "text": "..."}.
  The recording is projects/<nn-name>/video/voice/<id>.<m4a|mp3|wav|ogg|webm|aac>
  (a phone voice memo is fine). --script writes the lines to read, with a
  target length, to .tmp/video/<nn-name>-voice-script.md.
- Each recording is cleaned before use: low rumble filtered, light noise
  reduction, silence and taps trimmed at both ends, loudness set to -16 LUFS.
- The voice starts VOICE_LEAD_S after the card appears or the camera stops,
  and the card or shot is lengthened when the recording needs more time than
  its duration or hold. A line without a recording is skipped with a warning,
  so a partly recorded video still renders.

Needs: .env N8N_BASE_URL, N8N_API_KEY; playwright; imageio-ffmpeg; a signed-in
browser profile in .tmp/n8n-browser-profile (shared with
screenshot_n8n_workflows.py; if the session expired, run with --show and sign in).
"""

import html
import json
import math
import re
import subprocess
import sys
import time
import urllib.request
import wave
from pathlib import Path

import imageio_ffmpeg
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PROFILE_DIR = ROOT / ".tmp" / "n8n-browser-profile"
OUT_DIR = ROOT / ".tmp" / "video"
W, H = 1920, 1080
FPS = 30
FADE_S = 0.5          # scene cross-fade through cream
ENTER_S = 1.8         # entrance animations are finished by then
EXIT_S = 0.35         # overlay fade-out at the start of a camera move
LOGIN_TIMEOUT_S = 300
VOICE_LEAD_S = 0.6    # silence before a voice line starts
VOICE_TAIL_S = 0.9    # silence after it, before the next move or fade
VOICE_EXT = (".m4a", ".mp3", ".wav", ".ogg", ".webm", ".aac")
VOICE_FILTER = ("highpass=f=80,afftdn=nf=-25,"
                "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,"
                "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.15,areverse,"
                "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000")

# Layout (px). The camera frames nodes inside the area left free by the top
# bar, the caption (bottom left) and the panel (right).
TOPBAR_H = 64
MARGIN = 72
CAPTION_RESERVE = 250
PANEL_RESERVE = 600 + 64 + 40

FONTS = ('<link rel="stylesheet" href="https://fonts.googleapis.com/css2?'
         'family=Instrument+Serif:ital@1&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=block">')

CHROME_CSS = """
html, body { background: #faf8f5 !important; }
.vue-flow { position: fixed !important; inset: 0 !important; width: 100vw !important;
  height: 100vh !important; background: #faf8f5 !important; }
.vue-flow__background, [data-test-id="canvas-controls"], [data-test-id="canvas-minimap"],
[data-test-id="canvas-node-toolbar"], [data-test-id="canvas-node-group-toolbar"],
[data-test-id="canvas-node-group-toggle"], button[aria-label="Select trigger node"],
[data-test-id*="execute-workflow"] { display: none !important; }
.vue-flow__transformationpane { transition: none !important; }
.vue-flow__node:has([data-node-type="n8n-nodes-base.stickyNote"]) { display: none !important; }
.vue-flow__node.fp-hl { outline: 3px solid #6e2639; outline-offset: 6px; border-radius: 14px; }
"""

OVERLAY_CSS = """
#fp-root { position: fixed; inset: 0; z-index: 2147483000; pointer-events: none;
  font-family: "Plus Jakarta Sans", system-ui, sans-serif; color: #1e1b18;
  -webkit-font-smoothing: antialiased; }
#fp-root * { box-sizing: border-box; }
#fp-root .acc { font-family: "Instrument Serif", Georgia, serif; font-style: italic;
  font-weight: 400; color: #6e2639; font-size: 1.12em; letter-spacing: 0; }
.fp-k { font-size: 15px; font-weight: 700; letter-spacing: .16em; text-transform: uppercase;
  color: #6e2639; display: flex; align-items: center; gap: 12px; }
.fp-k::before { content: ""; width: 8px; height: 8px; border-radius: 2px; background: #6e2639; }

/* top bar: hairline with small uppercase corner captions */
.fp-top { position: absolute; left: 0; right: 0; top: 0; height: 64px; padding: 0 72px;
  display: flex; align-items: center; justify-content: space-between;
  background: #faf8f5; border-bottom: 1px solid rgba(30, 27, 24, .09);
  font-size: 13px; font-weight: 600; letter-spacing: .16em; text-transform: uppercase; color: #5c5650; }
.fp-top .live { display: inline-flex; align-items: center; gap: 10px; }
.fp-top .live::before { content: ""; width: 8px; height: 8px; border-radius: 50%; background: #3f7a5a; }

/* caption: paper card, lower left */
.fp-cap { position: absolute; left: 72px; bottom: 64px; max-width: 1060px;
  background: #fff; border: 1px solid rgba(30, 27, 24, .09); border-radius: 18px;
  padding: 26px 36px 30px;
  box-shadow: 0 4px 8px rgb(110 38 57 / .07), 0 28px 60px -20px rgb(110 38 57 / .28); }
.fp-cap .fp-k { margin-bottom: 12px; }
.fp-cap .t { font-size: 31px; line-height: 1.32; font-weight: 600; letter-spacing: -.01em; }

/* panel: paper card, right */
.fp-panel { position: absolute; right: 64px; top: 104px; width: 600px; background: #fff;
  border: 1px solid rgba(30, 27, 24, .09); border-radius: 18px; padding: 28px 32px 18px;
  box-shadow: 0 4px 8px rgb(110 38 57 / .07), 0 28px 60px -20px rgb(110 38 57 / .28); }
.fp-panel .src { font-size: 14px; color: #5c5650; margin: 8px 0 14px; }
.fp-row { padding: 14px 0; border-top: 1px solid rgba(30, 27, 24, .09); }
.fp-row .l { font-size: 12.5px; font-weight: 700; letter-spacing: .14em; text-transform: uppercase;
  color: #5c5650; margin-bottom: 6px; }
.fp-row .v { font-size: 22px; line-height: 1.4; font-weight: 600; }
.fp-row .v.long { font-size: 19px; font-weight: 500; line-height: 1.5; }
.fp-row .v.quote { font-size: 19px; font-weight: 500; line-height: 1.5; padding-left: 16px;
  border-left: 3px solid #e6e1d9; color: #3a352f; }
.fp-row .v.bad { color: #a3332b; }
.fp-row .v.letter { font-size: 16.5px; font-weight: 500; line-height: 1.45; white-space: pre-line;
  color: #3a352f; }
.pill { display: inline-block; padding: 4px 16px; border-radius: 999px; font-size: 18px; font-weight: 700;
  background: rgb(110 38 57 / .1); color: #6e2639; }
.pill.solid { background: #6e2639; color: #fff; }
.score { display: flex; align-items: baseline; gap: 6px; }
.score .n { font-size: 44px; font-weight: 800; letter-spacing: -.03em; line-height: 1; }
.score .of { font-size: 18px; color: #5c5650; font-weight: 600; }
.bar { height: 6px; border-radius: 6px; background: #efece6; margin-top: 12px; overflow: hidden; }
.bar i { display: block; height: 100%; background: #6e2639; border-radius: 6px; transform-origin: left; }
.fp-check { display: flex; gap: 16px; padding: 15px 0; border-top: 1px solid rgba(30, 27, 24, .09); }
.fp-check .ic { flex: none; width: 30px; height: 30px; border-radius: 50%; background: #3f7a5a;
  color: #fff; display: grid; place-items: center; font-size: 16px; font-weight: 800; margin-top: 1px; }
.fp-check .ti { font-size: 21px; font-weight: 700; }
.fp-check .de { font-size: 16.5px; color: #5c5650; line-height: 1.45; margin-top: 3px; }
.fp-msg { border-top: 1px solid rgba(30, 27, 24, .09); padding-top: 18px; margin-bottom: 10px;
  font-size: 19px; line-height: 1.55; color: #1e1b18; }
.fp-msg .who { display: flex; align-items: center; gap: 12px; margin-bottom: 10px; }
.fp-msg .av { width: 36px; height: 36px; border-radius: 9px; background: #6e2639; color: #fff;
  display: grid; place-items: center; font-weight: 800; font-size: 14px; }
.fp-msg .nm { font-weight: 700; font-size: 18px; }
.fp-msg .ts { color: #5c5650; font-size: 15px; }
.fp-msg .dot { display: inline-block; width: 14px; height: 14px; border-radius: 50%;
  background: #3f7a5a; margin-right: 8px; vertical-align: -1px; }
.fp-msg .dot.red { background: #a3332b; }
.fp-msg blockquote { margin: 6px 0; padding-left: 14px; border-left: 3px solid #e6e1d9; color: #3a352f; }

/* full-frame cards */
.fp-card { position: absolute; inset: 0; background: #faf8f5; }
.fp-card .hl { position: absolute; left: 72px; right: 72px; height: 1px; background: rgba(30, 27, 24, .16); }
.fp-card .cc { position: absolute; font-size: 13px; font-weight: 600; letter-spacing: .16em;
  text-transform: uppercase; color: #5c5650; }
.fp-card .body { position: absolute; left: 160px; right: 160px; top: 50%; transform: translateY(-50%); }
.fp-card h1 { font-size: 104px; line-height: 1.02; font-weight: 800; letter-spacing: -.035em;
  margin: 26px 0 34px; max-width: 1500px; }
.fp-card h1 .acc { font-size: 1.1em; letter-spacing: -.01em; }
.fp-card h1 .acc, .fp-card h2 .acc { margin-right: -.12em; }
.fp-cap .acc { margin-right: -.06em; }
.fp-card h2 { font-size: 80px; line-height: 1.04; font-weight: 800; letter-spacing: -.03em;
  margin: 24px 0 30px; max-width: 1450px; }
.fp-card .sub { font-size: 33px; line-height: 1.45; color: #5c5650; font-weight: 500; max-width: 1320px; }
.fp-stats { display: flex; margin-top: 64px; border-top: 1px solid rgba(30, 27, 24, .16); }
.fp-stat { flex: 1; padding: 28px 40px 0 0; }
.fp-stat + .fp-stat { padding-left: 40px; border-left: 1px solid rgba(30, 27, 24, .16); }
.fp-stat .n { font-size: 64px; font-weight: 800; letter-spacing: -.03em; line-height: 1; }
.fp-stat .n small { font-size: 30px; font-weight: 700; margin-left: 6px; color: #5c5650; letter-spacing: 0; }
.fp-stat .d { font-size: 20px; color: #5c5650; margin-top: 12px; line-height: 1.4; max-width: 400px; }
.fp-grid { display: grid; grid-template-columns: 1fr 1fr; column-gap: 72px; margin-top: 50px;
  border-top: 1px solid rgba(30, 27, 24, .16); }
.fp-grid div { padding: 28px 0; border-bottom: 1px solid rgba(30, 27, 24, .09);
  font-size: 24px; line-height: 1.45; font-weight: 500; color: #5c5650; }
.fp-grid div b { display: block; font-size: 30px; font-weight: 700; margin-bottom: 8px; color: #1e1b18;
  letter-spacing: -.01em; }

/* website scenes: text column right of the browser window */
.fp-side { position: absolute; left: 1338px; right: 72px; top: 50%; transform: translateY(-50%); }
.fp-side .fp-k { margin-bottom: 22px; }
.fp-side .t { font-size: 36px; line-height: 1.3; font-weight: 700; letter-spacing: -.015em; }
.fp-side .n { margin-top: 34px; padding-top: 18px; border-top: 1px solid rgba(30, 27, 24, .16);
  font-size: 17px; line-height: 1.5; color: #5c5650; font-weight: 500; }

#fp-fade { position: absolute; inset: 0; background: #faf8f5; opacity: 0; }
"""

# Website scenes: the page runs in a browser window drawn in the portfolio
# style, left of a text column. No CSS scale on the page: in a scaled iframe
# clicks miss and screenshots lag behind scrolling.
SITE_VW, SITE_VH = 1178, 810
SITE_LEFT, SITE_TOP, SITE_BAR = 72, 120, 46

SITE_HOST = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html, body { margin: 0; background: #faf8f5; overflow: hidden; }
#bw { position: absolute; left: %(left)dpx; top: %(top)dpx; width: %(bw)dpx; height: %(bh)dpx;
  border-radius: 14px; overflow: hidden; background: #fff; border: 1px solid rgba(30, 27, 24, .12);
  box-shadow: 0 4px 8px rgb(110 38 57 / .07), 0 36px 80px -24px rgb(110 38 57 / .32); }
#bw .chrome { height: %(bar)dpx; background: #f1eee9; border-bottom: 1px solid rgba(30, 27, 24, .09);
  display: flex; align-items: center; gap: 8px; padding: 0 18px; }
#bw .chrome i { width: 12px; height: 12px; border-radius: 50%%; background: #dcd5cb; }
#bw .addr { margin-left: 16px; width: 520px; height: 28px; border-radius: 8px; background: #fff;
  border: 1px solid rgba(30, 27, 24, .08); display: flex; align-items: center; padding: 0 14px;
  font: 500 14px "Plus Jakarta Sans", system-ui, sans-serif; color: #5c5650; }
#vp { width: %(vw)dpx; height: %(vh)dpx; overflow: hidden; }
#vp iframe { width: %(vw)dpx; height: %(vh)dpx; border: 0; display: block; }
#cur { position: absolute; left: 0; top: 0; width: 30px; height: 30px; opacity: 0; z-index: 5; }
#ring { position: absolute; border: 3px solid #6e2639; border-radius: 12px; opacity: 0; z-index: 4; }
</style></head><body>
<div id="bw"><div class="chrome"><i></i><i></i><i></i><div class="addr">%(label)s</div></div>
<div id="vp"><iframe id="site" src="%(src)s"></iframe></div></div>
<div id="ring"></div>
<svg id="cur" viewBox="0 0 24 24"><path d="M4 2.5v17.2l4.6-4.4 3 6.7 3-1.3-3-6.6h6.4z"
  fill="#1e1b18" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>
</body></html>"""

# Entrance animation of every [data-in] element at overlay time t (s);
# `out` (0..1) fades the animated elements out. Only opacity, transform and
# clip-path are animated, with ease-out-expo, as on the site.
ANIM_JS = """([t, out]) => {
  const expo = p => p >= 1 ? 1 : 1 - Math.pow(2, -10 * p);
  for (const el of document.querySelectorAll('#fp-root [data-in]')) {
    const d = parseFloat(el.dataset.in), dur = parseFloat(el.dataset.dur || '0.9');
    const e = expo(Math.min(1, Math.max(0, (t - d) / dur)));
    const kind = el.dataset.a || 'rise';
    if (kind === 'wipe') { el.style.clipPath = `inset(0 ${(1 - e) * 100}% 0 0)`; el.style.opacity = 1 - out; }
    else if (kind === 'grow') { el.style.transform = `scaleX(${e})`; }
    else if (kind === 'fade') { el.style.opacity = e * (1 - out); }
    else { el.style.opacity = e * (1 - out); el.style.transform = `translateY(${(1 - e) * 26}px)`; }
  }
}"""

JS_LAYOUT = """() => {
  const pane = document.querySelector('.vue-flow__transformationpane');
  const m = new DOMMatrix(getComputedStyle(pane).transform);
  const flow = document.querySelector('.vue-flow').getBoundingClientRect();
  const z = m.a || 1, tx = m.e, ty = m.f;
  const toFlow = r => [(r.left - flow.left - tx) / z, (r.top - flow.top - ty) / z,
                       (r.right - flow.left - tx) / z, (r.bottom - flow.top - ty) / z];
  const out = {};
  for (const n of document.querySelectorAll('.vue-flow__node')) {
    const c = n.querySelector('[data-node-name]');
    const name = c ? c.dataset.nodeName : (n.innerText || '').trim().split('\\n')[0];  // group label
    if (!name) continue;
    const rs = [n, ...n.querySelectorAll('*')].map(e => e.getBoundingClientRect())
      .filter(r => r.width > 0 && r.height > 0).map(toFlow);
    if (!rs.length) continue;  // hidden (sticky notes)
    out[name] = [Math.min(...rs.map(r => r[0])), Math.min(...rs.map(r => r[1])),
                 Math.max(...rs.map(r => r[2])), Math.max(...rs.map(r => r[3]))];
  }
  return {nodes: out, flow: [flow.left, flow.top, flow.width, flow.height]};
}"""

HIDE_UI_JS = """() => {
  let el = document.querySelector('.vue-flow');
  while (el && el.parentElement) {
    for (const sib of el.parentElement.children)
      if (sib !== el && sib.id !== 'fp-root') sib.style.setProperty('visibility', 'hidden', 'important');
    el = el.parentElement;
  }
}"""


# ---------------------------------------------------------------- n8n API and values

def load_env():
    env = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


ENV = {}
_EXEC = {}


def api(path):
    req = urllib.request.Request(ENV["N8N_BASE_URL"].rstrip("/") + path,
                                 headers={"X-N8N-API-KEY": ENV["N8N_API_KEY"]})
    return json.load(urllib.request.urlopen(req))


def workflow_id(nn):
    for w in api("/api/v1/workflows?limit=250")["data"]:
        parts = w["name"].split()
        if len(parts) >= 2 and parts[0] == "FlowPilot" and parts[1] == nn:
            return w["id"]
    sys.exit(f"No n8n workflow named 'FlowPilot {nn} ...'")


def lookup(exec_id, node, path):
    if exec_id not in _EXEC:
        _EXEC[exec_id] = api(f"/api/v1/executions/{exec_id}?includeData=true")
    rd = _EXEC[exec_id]["data"]["resultData"]["runData"]
    # "Node[3]" = item 3 of output 0, "Node[1:0]" = item 0 of output 1 (e.g. an IF's false branch)
    out_i, item_i = 0, 0
    m = re.fullmatch(r"(.+?)\[(?:(\d+):)?(\d+)\]", node)
    if m:
        node, out_i, item_i = m.group(1), int(m.group(2) or 0), int(m.group(3))
    if node not in rd:
        sys.exit(f"Execution {exec_id}: node '{node}' did not run")
    try:
        v = rd[node][0]["data"]["main"][out_i][item_i]["json"]
    except (IndexError, TypeError):
        sys.exit(f"Execution {exec_id}: node '{node}' has no item {item_i} on output {out_i}")
    for part in path.split("."):
        if isinstance(v, list) and part.isdigit() and int(part) < len(v):
            v = v[int(part)]  # "metrics.3.current": item 3 of a list field
            continue
        if not isinstance(v, dict) or part not in v:
            sys.exit(f"Execution {exec_id}: node '{node}' has no field '{path}'")
        v = v[part]
    if isinstance(v, bool) or v in ("TRUE", "FALSE"):
        return "yes" if v in (True, "TRUE") else "no"
    if isinstance(v, list):
        items = [str(x) for x in v]
        # sentences already end in a full stop: join them with a space, not "; "
        return (" " if all(x.endswith(".") for x in items) else "; ").join(items)
    return "" if v is None else str(v)


def fill(text, exec_id, mask=()):
    """{{Node::field.path}} -> value from the execution; masked values -> dots."""
    s = str(text)
    if exec_id:
        s = re.sub(r"\{\{(.+?)::(.+?)\}\}", lambda m: lookup(exec_id, m.group(1), m.group(2)), s)
        for m in mask:
            s = s.replace(fill(m, exec_id), "••••")
    return s


def rich(text, exec_id=None, mask=()):
    """Fill values, escape, then *phrase* -> serif accent."""
    s = html.escape(fill(text, exec_id, mask))
    return re.sub(r"\*(.+?)\*", r'<span class="acc">\1</span>', s)


# ---------------------------------------------------------------- overlay HTML

def a(delay, kind="rise", dur=0.9):
    return f'data-in="{delay:.2f}" data-a="{kind}" data-dur="{dur}"'


def topbar(left, right, live=False):
    r = f'<span class="live">{right}</span>' if live else f"<span>{right}</span>"
    return f'<div class="fp-top"><span>{left}</span>{r}</div>'


def caption_html(shot, exec_id):
    if not shot.get("caption"):
        return ""
    k = f'<div class="fp-k" {a(0.05)}>{rich(shot["kicker"])}</div>' if shot.get("kicker") else ""
    return (f'<div class="fp-cap" {a(0, "fade", 0.6)}>{k}'
            f'<div class="t" {a(0.12)}>{rich(shot["caption"], exec_id)}</div></div>')


def side_html(step, note, exec_id):
    k = f'<div class="fp-k" {a(0.05)}>{rich(step["kicker"])}</div>' if step.get("kicker") else ""
    n = f'<div class="n" {a(0.3)}>{rich(note, exec_id)}</div>' if note else ""
    return f'<div class="fp-side">{k}<div class="t" {a(0.14)}>{rich(step["caption"], exec_id)}</div>{n}</div>'


def value_html(row, exec_id, mask):
    fmt = row.get("format", "text")
    v = fill(row["value"], exec_id, mask)
    if fmt == "score":
        n = int(float(v))
        return (f'<div class="score"><span class="n">{n}</span><span class="of">/ 100</span></div>'
                f'<div class="bar"><i style="width:{n}%" {a(0.55, "grow", 1.4)}></i></div>')
    if fmt in ("pill", "pill-solid"):
        return f'<div><span class="pill{" solid" if fmt == "pill-solid" else ""}">{html.escape(v)}</span></div>'
    cls = {"long": "v long", "quote": "v quote", "bad": "v bad", "letter": "v letter"}.get(fmt, "v")
    return f'<div class="{cls}">{html.escape(v)}</div>'


# Slack emoji codes drawn as a small coloured dot (no emoji font in the render)
SLACK_DOTS = {":large_green_circle:": "", ":rotating_light:": "red"}


def message_html(panel, exec_id, mask):
    # Slack text is already escaped (&amp; &lt; &gt;): unescape, then escape once for HTML
    raw = fill(panel["text"], exec_id, mask)
    lines = []
    for ln in raw.split("\n"):
        quote = ln.startswith("&gt;")
        t = html.escape(html.unescape(ln[4:].strip() if quote else ln))
        for code, dot in SLACK_DOTS.items():
            t = t.replace(code, f'<span class="dot {dot}"></span>')
        t = re.sub(r"\*(.+?)\*", r"<b>\1</b>", t)
        lines.append(f"<blockquote>{t}</blockquote>" if quote else f"<div>{t}</div>")
    return (f'<div class="fp-msg" {a(0.35)}><div class="who"><div class="av">FP</div>'
            f'<div><div class="nm">{html.escape(panel.get("sender", ""))}</div>'
            f'<div class="ts">{html.escape(panel.get("sender_note", ""))}</div></div></div>{"".join(lines)}</div>')


def panel_html(panel, exec_id):
    if not panel:
        return ""
    mask = panel.get("mask", [])
    head = (f'<div class="fp-k" {a(0.15)}>{rich(panel["title"])}</div>'
            f'<div class="src" {a(0.2)}>{rich(panel.get("source", ""), exec_id)}</div>')
    kind = panel.get("type", "fields")
    if kind == "fields":
        body = [f'<div class="fp-row" {a(0.3 + 0.12 * i)}><div class="l">{html.escape(fill(r["label"], exec_id, mask))}</div>'
                f'{value_html(r, exec_id, mask)}</div>' for i, r in enumerate(panel["rows"])]
    elif kind == "checklist":
        body = [f'<div class="fp-check" {a(0.3 + 0.16 * i)}><div class="ic">✓</div><div>'
                f'<div class="ti">{rich(r["title"], exec_id, mask)}</div>'
                f'<div class="de">{rich(r["detail"], exec_id, mask)}</div></div></div>'
                for i, r in enumerate(panel["rows"])]
    elif kind == "message":
        body = [message_html(panel, exec_id, mask)]
    else:
        sys.exit(f"Unknown panel type {kind}")
    return f'<div class="fp-panel" {a(0.1, "fade", 0.7)}>{head}{"".join(body)}</div>'


def card_html(scene):
    ex = scene.get("execution")
    parts = [f'<div class="hl" style="top:96px" {a(0.0, "wipe", 1.4)}></div>',
             f'<div class="cc" style="left:72px;top:62px" {a(0.1, "fade")}>{rich(scene.get("corner_tl", ""))}</div>',
             f'<div class="cc" style="right:72px;top:62px" {a(0.1, "fade")}>{rich(scene.get("corner_tr", ""))}</div>',
             f'<div class="hl" style="bottom:96px" {a(0.15, "wipe", 1.4)}></div>',
             f'<div class="cc" style="left:72px;bottom:62px" {a(0.25, "fade")}>{rich(scene.get("corner_bl", ""))}</div>',
             f'<div class="cc" style="right:72px;bottom:62px" {a(0.25, "fade")}>{rich(scene.get("corner_br", ""))}</div>']
    body, d = [], 0.2
    if scene.get("kicker"):
        body.append(f'<div class="fp-k" {a(d)}>{rich(scene["kicker"], ex)}</div>')
        d += 0.12
    if scene.get("title"):
        tag = "h1" if scene.get("size", "large") == "large" else "h2"
        body.append(f'<{tag} {a(d, dur=1.1)}>{rich(scene["title"], ex)}</{tag}>')
        d += 0.18
    if scene.get("text"):
        body.append(f'<div class="sub" {a(d)}>{rich(scene["text"], ex)}</div>')
        d += 0.15
    if scene.get("stats"):
        cells = []
        for i, st in enumerate(scene["stats"]):
            unit = f'<small>{html.escape(st["unit"])}</small>' if st.get("unit") else ""
            cells.append(f'<div class="fp-stat" {a(d + 0.12 * i)}><div class="n">{rich(st["value"], ex)}{unit}</div>'
                         f'<div class="d">{rich(st["label"], ex)}</div></div>')
        body.append(f'<div class="fp-stats">{"".join(cells)}</div>')
    if scene.get("points"):
        cells = [f'<div {a(d + 0.1 * i)}><b>{rich(p["title"])}</b>{rich(p["text"])}</div>'
                 for i, p in enumerate(scene["points"])]
        body.append(f'<div class="fp-grid">{"".join(cells)}</div>')
    return f'<div class="fp-card">{"".join(parts)}<div class="body">{"".join(body)}</div></div>'


# ---------------------------------------------------------------- camera

def ease(t):
    return 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def frame_box(nodes, focus):
    names = list(nodes) if focus == "all" else focus
    missing = [n for n in names if n not in nodes]
    if missing:
        sys.exit(f"Shot focus not found on canvas: {missing}. Known: {sorted(nodes)}")
    boxes = [nodes[n] for n in names]
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def camera_for(box, has_panel, has_caption, max_zoom):
    """(cx, cy, z, ax, ay): flow point (cx, cy) shown at screen point (ax, ay), zoom z."""
    sx0, sy0 = MARGIN, TOPBAR_H + 40
    sx1 = W - (PANEL_RESERVE if has_panel else MARGIN)
    sy1 = H - (CAPTION_RESERVE if has_caption else MARGIN)
    bw, bh = box[2] - box[0], box[3] - box[1]
    z = min(max_zoom, (sx1 - sx0) / max(bw, 1), (sy1 - sy0) / max(bh, 1))
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2, z, (sx0 + sx1) / 2, (sy0 + sy1) / 2)


def lerp_cam(c0, c1, t):
    e = ease(t)
    z = math.exp(math.log(c0[2]) + (math.log(c1[2]) - math.log(c0[2])) * e)
    # keep the point under the screen anchor moving in screen space, not flow space,
    # so a zoom change does not swing the canvas
    lin = [c0[i] + (c1[i] - c0[i]) * e for i in range(5)]
    return (lin[0], lin[1], z, lin[3], lin[4])


# ---------------------------------------------------------------- voice-over

def voice_items(board):
    """Every voice line in order: (id, text)."""
    for scene in board["scenes"]:
        for item in [scene] + scene.get("shots", []):
            if item.get("voice"):
                yield item["voice"]["id"], item["voice"]["text"]


def voice_source(proj, vid):
    return next((p for p in sorted((proj / "video" / "voice").glob(vid + ".*"))
                 if p.suffix.lower() in VOICE_EXT), None)


def prepare_voice(board, proj):
    """Clean every recording that exists into a 48 kHz WAV; returns id -> (path, seconds)."""
    out_dir = OUT_DIR / f"{proj.name}-voice"
    out_dir.mkdir(parents=True, exist_ok=True)
    clips = {}
    for vid, _ in voice_items(board):
        src = voice_source(proj, vid)
        if not src:
            print(f"  voice {vid}: no recording, skipped")
            continue
        dst = out_dir / f"{vid}.wav"
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(src),
                        "-ac", "1", "-af", VOICE_FILTER, "-c:a", "pcm_s16le", str(dst)], check=True)
        with wave.open(str(dst)) as w:
            clips[vid] = (dst, w.getnframes() / w.getframerate())
        print(f"  voice {vid}: {clips[vid][1]:.1f} s")
    return clips


def write_script(board, proj):
    lines = [f"# Voice-over script · {board['label']}", "",
             f"Record each line as a separate file in `projects/{proj.name}/video/voice/`, "
             "named exactly as the id (for example `04-rules.m4a`). A phone voice memo is fine: "
             "a quiet room, the phone about 20 cm away, a calm pace. Pauses and taps at the start "
             "and end are trimmed automatically. If a line comes out longer than the target, "
             "the shot simply gets longer.", ""]
    for vid, text in voice_items(board):
        words = len(text.split())
        done = "recorded" if voice_source(proj, vid) else "to record"
        lines += [f"## {vid} · {done}", "", f"About {words / 2.2:.0f} s · {words} words", "", f"> {text}", ""]
    out = OUT_DIR / f"{proj.name}-voice-script.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"saved {out.relative_to(ROOT)}")


def mix_voice(video, starts):
    """Mux the voice lines into the video at their start times (a silent track if none)."""
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    tmp = video.with_name(video.stem + "-mix.mp4")
    cmd = [ff, "-y", "-loglevel", "error", "-i", str(video)]
    if starts:
        parts = []
        for i, (t, path) in enumerate(starts, 1):
            cmd += ["-i", str(path)]
            ms = int(round(t * 1000))
            parts.append(f"[{i}:a]adelay={ms}:all=1[a{i}]")
        graph = ";".join(parts) + ";" + "".join(f"[a{i}]" for i in range(1, len(starts) + 1)) + \
            f"amix=inputs={len(starts)}:normalize=0:duration=longest,apad[out]"
        cmd += ["-filter_complex", graph, "-map", "0:v", "-map", "[out]", "-shortest"]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-map", "0:v", "-map", "1:a", "-shortest"]
    cmd += ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)]
    subprocess.run(cmd, check=True)
    tmp.replace(video)


# ---------------------------------------------------------------- renderer

class Renderer:
    def __init__(self, page, wf_id, sink, stills_dir=None, voice=None):
        self.page, self.wf_id, self.sink, self.stills_dir = page, wf_id, sink, stills_dir
        self.voice = voice or {}
        self.voice_starts = []      # (seconds into the video, cleaned wav)
        self.nodes, self.flow = {}, [0, 0, W, H]
        self.frames = self.stills = 0
        self.on_canvas = False
        self._t = 0.0

    def set_overlay(self, inner):
        self.page.evaluate(
            """([inner, css]) => {
              let root = document.getElementById('fp-root');
              if (!root) {
                const st = document.createElement('style'); st.textContent = css;
                document.head.appendChild(st);
                root = document.createElement('div'); root.id = 'fp-root';
                document.body.appendChild(root);
              }
              if (root.dataset.inner !== inner) {
                root.innerHTML = inner + '<div id="fp-fade"></div>';
                root.dataset.inner = inner;
              }
            }""",
            [inner, OVERLAY_CSS],
        )

    def anim(self, t, out=0.0, fade=0.0):
        self.page.evaluate(ANIM_JS, [t, out])
        self.page.evaluate("(f) => { document.getElementById('fp-fade').style.opacity = f; }", fade)

    def set_camera(self, cam):
        cx, cy, z, ax, ay = cam
        tx, ty = ax - self.flow[0] - cx * z, ay - self.flow[1] - cy * z
        self.page.evaluate(
            "([tx, ty, z]) => { document.querySelector('.vue-flow__transformationpane')"
            ".style.transform = `translate(${tx}px, ${ty}px) scale(${z})`; }",
            [tx, ty, z],
        )

    def set_highlight(self, names):
        self.page.evaluate(
            """(names) => {
              for (const n of document.querySelectorAll('.vue-flow__node')) {
                const c = n.querySelector('[data-node-name]');
                n.classList.toggle('fp-hl', !!c && names.includes(c.dataset.nodeName));
              }
            }""",
            names or [],
        )

    def with_voice(self, item, seconds, lead=VOICE_LEAD_S):
        """Schedule the item's voice line from now + lead; returns the seconds to hold."""
        vid = (item.get("voice") or {}).get("id")
        if vid not in self.voice:
            return seconds
        path, length = self.voice[vid]
        self.voice_starts.append((self.frames / FPS + lead, path))
        return max(seconds, lead + length + VOICE_TAIL_S)

    def emit(self, count=1):
        if count <= 0 or self.stills_dir is not None:
            return
        self.sink(self.page.screenshot(type="jpeg", quality=95), count)
        self.frames += count

    def still(self, label):
        p = self.stills_dir / f"{self.stills:03d}.png"
        self.page.screenshot(path=str(p))
        self.stills += 1
        print(f"  still {p.name}: {label}")

    def load_fonts(self):
        # wait for the stylesheet itself: before it loads, fonts.load() and
        # fonts.check() succeed vacuously and the fallback font is rendered
        self.page.evaluate("""(f) => new Promise((ok, fail) => {
          const box = document.createElement('div'); box.innerHTML = f;
          const link = box.firstChild;
          link.onload = ok; link.onerror = () => fail(new Error('font stylesheet failed'));
          document.head.appendChild(link); })""", FONTS)
        self.page.evaluate("""async () => {
          await document.fonts.load('600 30px "Plus Jakarta Sans"');
          await document.fonts.load('800 30px "Plus Jakarta Sans"');
          await document.fonts.load('italic 400 30px "Instrument Serif"');
          await document.fonts.ready; }""")
        ok = self.page.evaluate("""() => document.fonts.check('800 30px "Plus Jakarta Sans"')
                                        && document.fonts.check('italic 400 30px "Instrument Serif"')""")
        if not ok:
            sys.exit("Fonts did not load (Plus Jakarta Sans, Instrument Serif)")

    def hold(self, n, fade_in=0, fade_out=0):
        """n frames of the current overlay: one screenshot per frame while it
        animates or fades, one screenshot repeated for the still part."""
        anim_n = int(ENTER_S * FPS)
        i = 0
        while i < n:
            if i < max(anim_n, fade_in) or i >= n - fade_out:
                fade = 0.0
                if i < fade_in:
                    fade = 1 - (i + 1) / fade_in
                if i >= n - fade_out:
                    fade = (i - (n - fade_out) + 1) / fade_out
                self.anim(i / FPS, 0, fade)
                self.emit()
                i += 1
            else:
                self.anim(i / FPS, 0, 0)
                still_n = n - fade_out - i
                self.emit(still_n)
                i += still_n

    def open_execution(self, exec_id):
        url = f"{ENV['N8N_BASE_URL'].rstrip('/')}/workflow/{self.wf_id}/executions/{exec_id}"
        self.page.goto(url)
        deadline, told = time.time() + LOGIN_TIMEOUT_S, False
        while not self.page.locator(".vue-flow__node").count():
            if "/signin" in self.page.url and not told:
                print("  Not signed in: run with --show and sign in to n8n in the window...")
                told = True
            if told and "/signin" not in self.page.url and "/executions/" not in self.page.url:
                self.page.goto(url)
            if time.time() > deadline:
                sys.exit("Canvas did not load within 5 minutes.")
            self.page.wait_for_timeout(1000)
        self.page.wait_for_timeout(2000)
        sel = '[data-test-id="canvas-node-group-toggle"][aria-label="Expand"]'
        n = 0
        while self.page.locator(sel).count() and n < 100:
            self.page.locator(sel).first.evaluate("el => el.click()")
            n += 1
            self.page.wait_for_timeout(250)
        self.page.add_style_tag(content=CHROME_CSS)
        self.page.evaluate(HIDE_UI_JS)
        self.page.mouse.move(W - 5, H - 5)
        self.load_fonts()
        self.page.wait_for_timeout(1200)
        lay = self.page.evaluate(JS_LAYOUT)
        self.nodes, self.flow = lay["nodes"], lay["flow"]
        self.on_canvas = True

    def card(self, scene):
        if not self.on_canvas and "fp-root" not in self.page.content():
            self.page.set_content("<html><head></head><body style='margin:0;background:#faf8f5'></body></html>")
            self.load_fonts()
        self.set_overlay(card_html(scene))
        if self.stills_dir is not None:
            self.anim(9)
            self.still(scene.get("title", "card"))
            return
        f = int(FADE_S * FPS)
        dur = self.with_voice(scene, scene.get("duration", 4), lead=FADE_S + VOICE_LEAD_S)
        self.hold(int(dur * FPS), fade_in=f, fade_out=f)

    # ------------------------------------------------------------ website scenes

    def tick(self):
        """One frame of an action sequence: overlay animation runs on."""
        self.anim(self._t)
        self.emit()
        self._t += 1 / FPS

    def pause(self, s):
        for _ in range(int(s * FPS)):
            self.tick()

    def swap(self, over):
        """Fade the current overlay text out, then show `over` from t = 0."""
        n = int(EXIT_S * FPS)
        for i in range(n):
            self.anim(9, (i + 1) / n)
            self.emit()
        self.set_overlay(over)
        self._t = 0.0

    def website(self, scene, project_label, browser, proj):
        """A page of the project (e.g. the website with the live form) in a
        browser window. Form fields are typed in frame by frame with values
        from the execution. The form is never submitted: the cursor only
        points at the button."""
        ex = scene.get("execution")
        src = (proj / scene["page"]).resolve()
        host = OUT_DIR / "site-host.html"
        host.write_text(SITE_HOST % dict(
            left=SITE_LEFT, top=SITE_TOP, bw=SITE_VW, bar=SITE_BAR,
            bh=SITE_VH + SITE_BAR, vw=SITE_VW, vh=SITE_VH,
            label=html.escape(scene.get("address", "")), src=src.as_uri()), encoding="utf-8")
        ctx = browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=1)  # no saved form state
        page = ctx.new_page()
        saved, self.page = self.page, page
        try:
            page.goto(host.as_uri())
            page.wait_for_load_state("load")
            self.load_fonts()
            site = next(f for f in page.frames if f.parent_frame == page.main_frame)
            site.wait_for_load_state("load")
            site.evaluate("document.fonts.ready")
            page.wait_for_timeout(1500)
            # load the lazy Tally embed now, not when it scrolls into view
            site.evaluate("""() => document.querySelectorAll('iframe').forEach(f => {
              f.loading = 'eager';
              if (f.dataset.tallySrc && !f.getAttribute('src')) f.src = f.dataset.tallySrc; })""")
            deadline = time.time() + 30
            form = None
            while form is None:
                form = next((f for f in page.frames if "tally.so" in f.url), None)
                if time.time() > deadline:
                    sys.exit("The Tally form did not load in the website page.")
                page.wait_for_timeout(300)
            form.wait_for_selector("button[type=submit]")
            page.wait_for_timeout(2500)  # dynamic height settles
            target = site.evaluate(f"""() => document.querySelector({json.dumps(scene["scroll_to"])})
                                     .getBoundingClientRect().top + scrollY""") + scene.get("scroll_offset", 0)
            pan = "(y) => window.scrollTo(0, y)"

            bar = topbar(rich(project_label), rich(scene.get("bar", ""), ex))
            note = scene.get("note", "")
            steps = scene["steps"]
            fields = scene["fields"]
            f = int(FADE_S * FPS)

            if self.stills_dir is not None:
                self.set_overlay(bar + side_html(steps[0], note, ex)); self.anim(9)
                self.still(steps[0]["kicker"])
                site.evaluate(pan, target)
                for fd in fields:
                    self.type_field(form, fd, ex, instant=True)
                form.evaluate("() => document.activeElement && document.activeElement.blur()")
                self.set_overlay(bar + side_html(steps[1], note, ex)); self.anim(9)
                self.still(steps[1]["kicker"])
                self.point_at_submit(form, frames=False)
                self.set_overlay(bar + side_html(steps[2], note, ex)); self.anim(9)
                self.still(steps[2]["kicker"])
                return

            # 1. the page as a visitor sees it
            self.set_overlay(bar + side_html(steps[0], note, ex))
            self.hold(int(steps[0].get("hold", 3) * FPS), fade_in=f)
            # 2. scroll to the form and fill it in
            self.swap(bar + side_html(steps[1], note, ex))
            n = int(scene.get("scroll", 1.4) * FPS)
            for i in range(n):
                site.evaluate(pan, target * ease((i + 1) / n))
                self.tick()
            self.pause(0.3)
            for fd in fields:
                self.type_field(form, fd, ex)
            form.evaluate("() => document.activeElement && document.activeElement.blur()")
            self.pause(0.4)
            # 3. point at Submit (not clicked)
            self.swap(bar + side_html(steps[2], note, ex))
            self.point_at_submit(form)
            hold_n = int(steps[2].get("hold", 3) * FPS)
            for i in range(hold_n):
                fade = max(0.0, (i - (hold_n - f) + 1) / f)
                self.anim(self._t, 0, fade)
                self.emit()
                self._t += 1 / FPS
        finally:
            self.page = saved
            ctx.close()
        self.on_canvas = False

    def type_field(self, form, fd, ex, instant=False):
        value = fill(fd["value"], ex)
        if fd.get("combobox"):
            box = form.get_by_placeholder(fd["combobox"])
            box.click()
            if not instant:
                self.pause(0.6)
            opt = form.get_by_role("option", name=value, exact=True)
            if not opt.count():
                names = [o.inner_text().strip() for o in form.get_by_role("option").all()]
                sys.exit(f"Option '{value}' not in the dropdown: {names}")
            opt.first.hover()
            if not instant:
                self.pause(0.3)
            opt.first.click()
            if not instant:
                self.pause(0.4)
            return
        box = form.get_by_placeholder(fd["placeholder"])
        if instant:
            box.fill(value)
            return
        box.focus()
        self.pause(0.15)
        step = max(1, round(fd.get("cps", 24) / FPS))
        every = max(1, round(FPS / fd.get("cps", 24)))  # frames per character when slower than 1/frame
        k = 0
        while k < len(value):
            k = min(len(value), k + step)
            box.fill(value[:k])
            for _ in range(every):
                self.tick()
        self.pause(fd.get("after", 0.25))

    def point_at_submit(self, form, frames=True):
        b = form.locator("button[type=submit]").bounding_box()
        tx, ty = b["x"] + b["width"] * 0.56, b["y"] + b["height"] * 0.62
        sx, sy = tx + 170, ty - 190
        js_cur = "([x, y, o, s]) => { const c = document.getElementById('cur');" \
                 " c.style.opacity = o; c.style.transform = `translate(${x}px, ${y}px) scale(${s})`; }"
        js_ring = "([x, y, w, h, o, s]) => { const r = document.getElementById('ring');" \
                  " Object.assign(r.style, {left: x + 'px', top: y + 'px', width: w + 'px', height: h + 'px'," \
                  " opacity: o, transform: `scale(${s})`}); }"
        ring = [b["x"] - 7, b["y"] - 7, b["width"] + 14, b["height"] + 14]
        if not frames:
            self.page.evaluate(js_cur, [tx, ty, 1, 1])
            self.page.evaluate(js_ring, ring + [1, 1])
            return
        n = int(0.9 * FPS)
        for i in range(n):
            e = ease((i + 1) / n)
            self.page.evaluate(js_cur, [sx + (tx - sx) * e, sy + (ty - sy) * e, min(1, (i + 1) / 6), 1])
            self.tick()
        self.pause(0.15)
        n = int(0.6 * FPS)
        for i in range(n):
            p = (i + 1) / n
            press = 1 - 0.12 * math.sin(math.pi * min(1, p * 2.5))
            self.page.evaluate(js_cur, [tx, ty, 1, press])
            e = 1 - math.pow(2, -10 * p)
            self.page.evaluate(js_ring, ring + [e, 1.08 - 0.08 * e])
            self.tick()

    def canvas(self, scene, project_label):
        exec_id = scene["execution"]
        self.open_execution(exec_id)
        bar = topbar(rich(project_label), rich(scene.get("bar", f"n8n execution #{exec_id}"), exec_id),
                     live=scene.get("bar_live", False))
        shots = scene["shots"]
        cams = [camera_for(frame_box(self.nodes, s.get("focus", "all")), bool(s.get("panel")),
                           bool(s.get("caption")), s.get("max_zoom", 1.2)) for s in shots]
        f = int(FADE_S * FPS)
        prev_cam = None
        for k, (s, cam) in enumerate(zip(shots, cams)):
            over = bar + caption_html(s, exec_id) + panel_html(s.get("panel"), exec_id)
            if self.stills_dir is not None:
                self.set_highlight(s.get("highlight"))
                self.set_camera(cam)
                self.set_overlay(over)
                self.anim(9)
                self.page.wait_for_timeout(100)
                self.still(s.get("kicker") or s.get("caption", "")[:40])
                continue
            if prev_cam is not None:
                move_n, exit_n = int(s.get("move", 1.5) * FPS), int(EXIT_S * FPS)
                for i in range(move_n):
                    self.set_camera(lerp_cam(prev_cam, cam, (i + 1) / move_n))
                    self.anim(9, min(1, (i + 1) / exit_n), 0)
                    if i == move_n // 2:
                        self.set_highlight(s.get("highlight"))
                    self.emit()
            else:
                self.set_highlight(s.get("highlight"))
            self.set_camera(cam)
            self.set_overlay(over)
            hold = self.with_voice(s, s.get("hold", 5), lead=VOICE_LEAD_S + (FADE_S if k == 0 else 0))
            self.hold(int(hold * FPS),
                      fade_in=f if k == 0 else 0, fade_out=f if k == len(shots) - 1 else 0)
            prev_cam = cam


def main():
    global ENV
    args = sys.argv[1:]
    nn = next((x for x in args if not x.startswith("--")), None)
    if not nn:
        sys.exit(__doc__)
    proj = next((p for p in (ROOT / "projects").iterdir() if p.name.startswith(nn + "-")), None)
    if not proj:
        sys.exit(f"No project folder projects/{nn}-*")
    board = json.loads((proj / "video" / "storyboard.json").read_text(encoding="utf-8"))
    ENV = load_env()
    wf_id = workflow_id(nn)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if "--script" in args:
        write_script(board, proj)
        return

    voice = {}
    proc = stills_dir = out = sink = None
    if "--stills" in args:
        i = 1
        while (OUT_DIR / f"{proj.name}-stills-{i}").exists():
            i += 1
        stills_dir = OUT_DIR / f"{proj.name}-stills-{i}"
        stills_dir.mkdir()
    else:
        voice = prepare_voice(board, proj)
        out = OUT_DIR / f"{proj.name}-walkthrough.mp4"
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
               "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(FPS), "-i", "-",
               "-vf", "scale=in_range=pc:out_range=tv,format=yuv420p", "-color_range", "tv",
               "-c:v", "libx264", "-preset", "slow", "-crf", "17", "-tune", "stillimage",
               "-movflags", "+faststart", str(out)]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

        def sink(img, n):
            for _ in range(n):
                proc.stdin.write(img)

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            str(PROFILE_DIR), headless="--show" not in args,
            viewport={"width": W, "height": H}, device_scale_factor=1)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        site_browser = pw.chromium.launch(headless="--show" not in args)  # clean state for website scenes
        r = Renderer(page, wf_id, sink, stills_dir, voice)
        for i, scene in enumerate(board["scenes"], 1):
            print(f"scene {i}/{len(board['scenes'])}: {scene['type']} {scene.get('execution', '')}")
            if scene["type"] == "card":
                r.card(scene)
            elif scene["type"] == "website":
                r.website(scene, board["label"], site_browser, proj)
            else:
                r.canvas(scene, board["label"])
        site_browser.close()
        ctx.close()

    if proc:
        proc.stdin.close()
        proc.wait()
        mix_voice(out, r.voice_starts)
        print(f"saved {out.relative_to(ROOT)}: {r.frames} frames, {r.frames / FPS:.1f} s")
    else:
        print(f"saved {r.stills} stills in {stills_dir.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
