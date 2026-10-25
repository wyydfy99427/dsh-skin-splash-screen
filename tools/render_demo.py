# -*- coding: utf-8 -*-
"""Render the deterministic walkthrough MP4 (synthetic cursor, real gate, real exit).

Timeline (24 fps):
  0.00 .. 17.85   play, cursor enters 16.15 and travels to the button
  17.85           click  -> exit sequence
  17.85 .. 20.65  exit (2.8 s)
  20.65 .. 21.00  black
"""
import os
import argparse, os, shutil, subprocess, sys
from playwright.sync_api import sync_playwright

import _env

sys.stdout.reconfigure(encoding="utf-8")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = "file:///" + os.path.join(ROOT, "boot.html").replace("\\", "/")
FFMPEG = _env.ffmpeg()

FPS = 24
CLICK = 17.85
EXIT_S = 2.8
END = 21.0
BTN = (306.0, 781.0)          # stage-space centre of #enter


def clamp01(v):
    return 0.0 if v < 0 else (1.0 if v > 1 else v)


def smoothstep(a, b, x):
    t = clamp01((x - a) / (b - a)) if b != a else 0.0
    return t * t * (3 - 2 * t)


def ease_out(t):
    return 1 - (1 - clamp01(t)) ** 3


def cursor_at(t):
    """Return the demo-cursor descriptor for time t, or None when hidden."""
    appear, arrive = 16.15, 17.55
    if t < appear:
        return None
    a = smoothstep(appear, appear + 0.45, t)
    p = ease_out(clamp01((t - appear) / (arrive - appear)))
    # slight arc so the travel reads as a hand, not a tween
    x0, y0 = 470.0, 905.0
    x = x0 + (BTN[0] - x0) * p
    y = y0 + (BTN[1] - y0) * p - 26.0 * p * (1 - p) * 4.0
    hover = t >= arrive - 0.18
    hp = smoothstep(arrive - 0.20, CLICK, t)          # hover fill progress
    click = t >= CLICK - 0.02
    # fade the pointer away while the exit bloom takes over
    if t > CLICK:
        a *= 1.0 - smoothstep(CLICK, CLICK + 0.30, t)
    return {"x": x, "y": y, "a": a, "hover": hover, "hp": hp,
            "click": click, "press": click}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "render", "seq_demo"))
    ap.add_argument("--mp4", default=os.path.join(ROOT, "boot_DEMO.mp4"))
    ap.add_argument("--crf", default="17")
    a = ap.parse_args()

    if os.path.isdir(a.out):
        shutil.rmtree(a.out)
    os.makedirs(a.out)

    n = int(round(END * FPS))
    errs = []
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--force-color-profile=srgb", "--disable-lcd-text",
                                    "--font-render-hinting=none", "--hide-scrollbars"])
        pg = b.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.goto(PAGE)
        pg.wait_for_timeout(1400)

        for i in range(n):
            t = i / FPS
            if t < CLICK:
                pg.evaluate("(t)=>{window.__reset(0);window.__freeze(t);window.__render(t)}", t)
                cur = cursor_at(t)
                pg.evaluate("(c)=>{window.__demoCursor(c)}", cur)
            else:
                k = (t - CLICK) / EXIT_S
                if k <= 1.0:
                    pg.evaluate("(t)=>{window.__reset(0);window.__freeze(t);window.__render(t)}", CLICK)
                    cur = cursor_at(t)
                    pg.evaluate("(c)=>{window.__demoCursor(c)}", cur)
                    pg.evaluate("(a)=>{window.__exitAt(a[0],a[1],a[2])}",
                                [min(k, 1.0), BTN[0], BTN[1]])
                else:
                    pg.evaluate("()=>{window.__reset(0);window.__freeze(0)}")
                    pg.evaluate("()=>{window.__demoCursor(null)}")
            pg.wait_for_timeout(16)
            pg.screenshot(path=os.path.join(a.out, "f_%04d.png" % i))
            if i % 48 == 0:
                print("frame %d/%d  t=%.2f" % (i, n, t), flush=True)
        b.close()

    print("frames:", n, "errors:", errs[:4])
    wav = os.path.join(ROOT, "render", "demo_audio.wav")
    have_audio = os.path.exists(wav)
    cmd = [FFMPEG, "-y", "-framerate", str(FPS), "-i", os.path.join(a.out, "f_%04d.png")]
    if have_audio:
        cmd += ["-i", wav, "-c:a", "aac", "-b:a", "192k", "-shortest"]
    cmd += ["-c:v", "libx264", "-preset", "slow", "-crf", a.crf,
            "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart"]
    if not have_audio:
        cmd += ["-an"]
    cmd += [a.mp4]
    print(subprocess.run(cmd, capture_output=True, text=True).stderr[-600:])
    print("wrote", a.mp4, os.path.getsize(a.mp4), "B", "audio:", have_audio)


if __name__ == "__main__":
    main()
