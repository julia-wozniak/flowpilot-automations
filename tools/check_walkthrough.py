"""Check a finished walkthrough video: does every voice line play in full, on its own shot?

Usage:
    python tools/check_walkthrough.py 07                 # voice timing and a contact sheet
    python tools/check_walkthrough.py 07 --upload-copy   # also write a copy under 10 MB

Input:  .tmp/video/<nn-name>-walkthrough.mp4, the storyboard, and the cleaned
        voice lines that tools/record_walkthrough.py left in .tmp/video/<nn-name>-voice/
Output: a table of the lines with their times and text
        .tmp/video/<nn-name>-check.png   one frame per line, left to right, in table order
        .tmp/video/upload/<nn-name>-walkthrough.mp4   (with --upload-copy)

Each line is searched for in the sound of the finished video, so the times are
measured, not taken from the recorder. Exit code 1 when a line is missing, does
not match its recording, or starts before the previous one has ended.
Pronunciation is not checked: a person still has to listen.

Free: everything runs locally.
"""

import array
import json
import math
import re
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / ".tmp" / "video"
FF = imageio_ffmpeg.get_ffmpeg_exe()
RATE = 8000
STEP = 160               # samples per loudness value: 20 ms
PER_S = RATE // STEP
SEARCH_S = 40            # how far after the previous line the next one may start
BACK_S = 1               # how far before its end, so an overlap is found too
MAX_ERROR = 0.3          # share of the loudness curve that may differ
MIN_GAP_S = 0.3
MAX_BYTES = 9_800_000    # the browser upload tool takes 10 MB
MIN_SSIM = 0.995


def ffmpeg(*args):
    return subprocess.run([FF, "-y", "-loglevel", "error", *map(str, args)], check=True, capture_output=True).stdout


def loudness(path):
    raw = ffmpeg("-i", path, "-vn", "-ac", 1, "-ar", RATE, "-f", "s16le", "-")
    pcm = array.array("h")
    pcm.frombytes(raw[:len(raw) // 2 * 2])
    return [math.sqrt(sum(x * x for x in pcm[i:i + STEP]) / STEP) for i in range(0, len(pcm) - STEP, STEP)]


def locate(track, clip, prev_end):
    """Best position of the clip in the track, and how much of its loudness curve differs there."""
    best, at = float("inf"), 0
    first = max(0, prev_end - BACK_S * PER_S)
    last = min(len(track) - len(clip) // 2, prev_end + SEARCH_S * PER_S)
    for start in range(first, last):
        err = 0
        for j in range(0, len(clip), 2):
            err += abs((track[start + j] if start + j < len(track) else 0) - clip[j])
            if err >= best:
                break
        else:
            best, at = err, start
    return at, best / (sum(clip[::2]) or 1)


def check_voice(name, video):
    board = json.loads((ROOT / "projects" / name / "video" / "storyboard.json").read_text(encoding="utf-8"))
    lines = [i["voice"] for s in board["scenes"] for i in [s] + s.get("shots", []) if i.get("voice")]
    if not lines:
        sys.exit("The storyboard has no voice lines")
    track = loudness(video)
    problems, frames, prev_end = 0, [], 0
    for line in lines:
        wav = OUT_DIR / f"{name}-voice" / f"{line['id']}.wav"
        if not wav.exists():
            print(f"{line['id']:24} NO RECORDING | {line['text']}")
            problems += 1
            continue
        clip = loudness(wav)
        at, error = locate(track, clip, prev_end)
        notes = []
        if error > MAX_ERROR:
            notes.append("NOT FOUND")
        elif (at - prev_end) / PER_S < MIN_GAP_S:
            notes.append("OVERLAP")
        if at + len(clip) > len(track) + PER_S // 5:
            notes.append("CUT OFF")
        problems += bool(notes)
        start, length = at / PER_S, len(clip) / PER_S
        print(f"{line['id']:24} {start:6.1f} to {start + length:6.1f} s  {' '.join(notes) or 'ok'} | {line['text']}")
        if "NOT FOUND" not in notes:
            prev_end = at + len(clip)
            frames.append(min(start + length / 2, len(track) / PER_S - 0.2))
    if frames:
        contact_sheet(name, video, frames)
    print(f"{len(lines)} lines, {problems} with a problem, video {len(track) / PER_S:.0f} s")
    return problems


def contact_sheet(name, video, frames):
    tmp = [OUT_DIR / f"{name}-check-{i:02}.png" for i in range(len(frames))]
    for t, png in zip(frames, tmp):
        ffmpeg("-ss", f"{t:.2f}", "-i", video, "-frames:v", 1, "-vf", "scale=640:-1", png)
    out = OUT_DIR / f"{name}-check.png"
    ffmpeg("-i", OUT_DIR / f"{name}-check-%02d.png", "-vf",
           f"tile=3x{math.ceil(len(frames) / 3)}:padding=6", "-frames:v", 1, out)
    for png in tmp:
        png.unlink()
    print(f"saved {out.relative_to(ROOT)}: compare each frame with its line")


def upload_copy(video):
    out = OUT_DIR / "upload" / video.name
    out.parent.mkdir(exist_ok=True)
    for crf in (20, 23, 25, 27):
        ffmpeg("-i", video, "-c:v", "libx264", "-threads", 8, "-preset", "medium", "-crf", crf,
               "-tune", "stillimage", "-pix_fmt", "yuv420p", "-color_range", "tv",
               "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", out)
        if out.stat().st_size <= MAX_BYTES:
            break
    log = subprocess.run([FF, "-i", str(video), "-i", str(out), "-lavfi",
                          "[0:v]fps=2[a];[1:v]fps=2[b];[a][b]ssim", "-an", "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    ssim = float(re.findall(r"All:([\d.]+)", log)[-1])
    size = out.stat().st_size
    ok = size <= MAX_BYTES and ssim >= MIN_SSIM
    print(f"saved {out.relative_to(ROOT)}: {size / 1e6:.1f} MB, crf {crf}, SSIM {ssim:.4f}"
          f" {'ok' if ok else 'NOT OK: too big or visibly worse'}")
    return ok


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    nn = next((x for x in args if not x.startswith("--")), None)
    if not nn:
        sys.exit(__doc__)
    proj = next((p for p in (ROOT / "projects").iterdir() if p.name.startswith(nn + "-")), None)
    if not proj:
        sys.exit(f"No project folder projects/{nn}-*")
    video = OUT_DIR / f"{proj.name}-walkthrough.mp4"
    if not video.exists():
        sys.exit(f"No video: run python tools/record_walkthrough.py {nn} first")
    failed = bool(check_voice(proj.name, video))
    if "--upload-copy" in args:
        failed |= not upload_copy(video)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
