"""Generate the voice-over lines of a walkthrough video with ElevenLabs.

Usage:
    python tools/generate_voice_elevenlabs.py --voices          # list the voices on the account
    python tools/generate_voice_elevenlabs.py --credits         # characters left this period (free call)
    python tools/generate_voice_elevenlabs.py 06 --dry-run      # lines and character count, no API call
    python tools/generate_voice_elevenlabs.py 06                # generate the lines not generated yet
    python tools/generate_voice_elevenlabs.py 06 --only 04-rules,08-ai   # regenerate these lines
    python tools/generate_voice_elevenlabs.py 06 --force        # regenerate every line

Input:  the "voice" lines in projects/<nn-name>/video/storyboard.json
Output: projects/<nn-name>/video/voice/<id>.mp3, picked up by tools/record_walkthrough.py

Needs .env ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID (a voice from --voices,
or a cloned voice). Optional ELEVENLABS_MODEL (default eleven_multilingual_v2).
Paid: every generated character uses ElevenLabs credits. --dry-run shows the
count first. Existing files are kept unless --force or --only names them, so a
rerun never pays twice for the same line.

Each request passes the lines before and after it (previous_text, next_text),
so separate lines keep one consistent tone, and a fixed seed, so a rerun with
the same text sounds the same.
"""

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.elevenlabs.io/v1"
SEED = 2027
SETTINGS = {"stability": 0.5, "similarity_boost": 0.75, "style": 0.0, "use_speaker_boost": True}


def load_env():
    env = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def call(path, key, body=None):
    req = urllib.request.Request(API + path, headers={"xi-api-key": key, "Content-Type": "application/json"},
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        sys.exit(f"ElevenLabs {e.code} on {path}: {e.read().decode(errors='replace')[:500]}")


def lines(board):
    for scene in board["scenes"]:
        for item in [scene] + scene.get("shots", []):
            if item.get("voice"):
                yield item["voice"]["id"], item["voice"]["text"]


def main():
    args = sys.argv[1:]
    env = load_env()
    key = env.get("ELEVENLABS_API_KEY")
    if "--voices" in args:
        if not key:
            sys.exit("Add ELEVENLABS_API_KEY to .env")
        for v in json.loads(call("/voices", key))["voices"]:
            labels = ", ".join(f"{k} {x}" for k, x in (v.get("labels") or {}).items())
            print(f"{v['voice_id']}  {v['name']}  ({v.get('category', '')}; {labels})")
        return

    if "--credits" in args:
        if not key:
            sys.exit("Add ELEVENLABS_API_KEY to .env")
        s = json.loads(call("/user/subscription", key))
        used, limit = s.get("character_count", 0), s.get("character_limit", 0)
        reset = s.get("next_character_count_reset_unix")
        when = time.strftime("%Y-%m-%d", time.localtime(reset)) if reset else "unknown"
        print(f"tier {s.get('tier')}: {used} of {limit} characters used, {limit - used} left, resets {when}")
        return

    nn = next((x for x in args if not x.startswith("--")), None)
    if not nn:
        sys.exit(__doc__)
    proj = next((p for p in (ROOT / "projects").iterdir() if p.name.startswith(nn + "-")), None)
    if not proj:
        sys.exit(f"No project folder projects/{nn}-*")
    board = json.loads((proj / "video" / "storyboard.json").read_text(encoding="utf-8"))
    items = list(lines(board))
    out_dir = proj / "video" / "voice"
    only = next((a.split(",") for i, a in enumerate(args) if i and args[i - 1] == "--only"), None)
    if "--only" in args and only is None:
        only = next((a[len("--only="):].split(",") for a in args if a.startswith("--only=")), None)

    todo = []
    for i, (vid, text) in enumerate(items):
        exists = (out_dir / f"{vid}.mp3").exists()
        if only is not None:
            if vid in only:
                todo.append(i)
        elif "--force" in args or not exists:
            todo.append(i)
    chars = sum(len(items[i][1]) for i in todo)
    print(f"{len(todo)} of {len(items)} lines to generate, {chars} characters")
    if "--dry-run" in args:
        for i in todo:
            print(f"  {items[i][0]}: {items[i][1]}")
        return
    if not todo:
        return
    voice = env.get("ELEVENLABS_VOICE_ID")
    if not key or not voice:
        sys.exit("Add ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID to .env (python tools/generate_voice_elevenlabs.py --voices)")
    model = env.get("ELEVENLABS_MODEL", "eleven_multilingual_v2")
    out_dir.mkdir(parents=True, exist_ok=True)
    for i in todo:
        vid, text = items[i]
        body = {"text": text, "model_id": model, "voice_settings": SETTINGS, "seed": SEED,
                "previous_text": items[i - 1][1] if i > 0 else None,
                "next_text": items[i + 1][1] if i + 1 < len(items) else None}
        audio = call(f"/text-to-speech/{voice}?output_format=mp3_44100_128", key, body)
        (out_dir / f"{vid}.mp3").write_bytes(audio)
        print(f"  {vid}.mp3  {len(audio) // 1024} KB")


if __name__ == "__main__":
    main()
