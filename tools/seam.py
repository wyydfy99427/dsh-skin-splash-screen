# -*- coding: utf-8 -*-
"""Measure the seam where the 16:9 stage meets the window edges.

The stage keeps a fixed 16:9 grid, so a window of another shape has bands above
and below it.  Those bands now show the blurred bleed, not flat black; this
script reports the luminance step across the seam so "does it still read as a
bar" is a number, not an opinion.
"""
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")

from PIL import Image
from playwright.sync_api import sync_playwright

import _env

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOOT = "file:///" + os.path.join(ROOT, "boot.html").replace("\\", "/")
CHROME = _env.chrome()
OUT = os.path.join(ROOT, "render", "seam")


def lum(path):
    im = Image.open(path).convert("L")
    w, h = im.size
    px = im.load()
    step = max(1, w // 240)
    cols_n = len(range(0, w, step))
    rows = []
    for y in range(h):
        total = 0
        for x in range(0, w, step):
            total += px[x, y]
        rows.append(total / cols_n / 255.0)
    stepy = max(1, h // 240)
    cols = []
    for x in range(w):
        total = 0
        n = 0
        for y in range(0, h, stepy):
            total += px[x, y]
            n += 1
        cols.append(total / n / 255.0)
    return rows, cols, w, h


os.makedirs(OUT, exist_ok=True)
sizes = [(1280, 820), (1600, 900), (2560, 1400), (1920, 1080)]

with sync_playwright() as play:
    b = play.chromium.launch(executable_path=CHROME)
    for w, h in sizes:
        pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
        pg.goto(BOOT)
        pg.wait_for_function("() => typeof window.__state === 'function'", timeout=60000)
        pg.evaluate("() => { window.__reset(0); window.__freeze(17.5); }")
        pg.wait_for_timeout(500)
        p = os.path.join(OUT, f"{w}x{h}.png")
        pg.screenshot(path=p)
        pg.close()

        rows, cols, ww, hh = lum(p)
        s = min(ww / 1920.0, hh / 1080.0)
        top = int(round((hh - 1080 * s) / 2))
        side = int(round((ww - 1920 * s) / 2))
        print(f"{ww}x{hh}  stage {1920*s:.0f}x{1080*s:.0f}  band top {top}px  side {side}px")

        def describe(axis, arr, band, n):
            if band <= 0:
                print(f"   {axis}: fills exactly")
                return
            outside = sum(arr[max(0, band - n):band]) / n
            inside = sum(arr[band:band + n]) / n
            # biggest single-row jump anywhere within 4px of the seam
            lo, hi = max(0, band - 4), min(len(arr) - 1, band + 4)
            jump = max(abs(arr[i + 1] - arr[i]) for i in range(lo, hi))
            print(f"   {axis}: outside {outside:.4f}  inside {inside:.4f}"
                  f"  step {abs(inside-outside):.4f}  sharpest adjacent jump {jump:.4f}")

        n = max(1, min(top or side or 1, 40))
        describe("rows   ", rows, top, n)
        describe("columns", cols, side, n)
        if top > 0:
            print("   rows near top   " + " ".join(f"{rows[y]:.3f}" for y in range(max(0, top - 2), min(hh, top + 3))))
    b.close()
