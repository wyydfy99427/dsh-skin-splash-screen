# -*- coding: utf-8 -*-
"""Numeric + ASCII audit of rendered frames (no vision model available)."""
import os
import sys, os, json
import numpy as np
from PIL import Image

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
F = os.path.join(ROOT, "render", "final")

CH = " .:-=+*#%@"


def lum(a):
    a = a.astype(np.float32) / 255.0
    return 0.2126 * a[..., 0] + 0.7152 * a[..., 1] + 0.0722 * a[..., 2]


def ascii_art(a, cols=96, lo=None, hi=None):
    L = lum(a) if a.ndim == 3 else a.astype(np.float32)
    h, w = L.shape
    rows = max(1, int(cols * h / w * 0.50))
    yi = np.linspace(0, h, rows + 1).astype(int)
    xi = np.linspace(0, w, cols + 1).astype(int)
    out = []
    lo = L.min() if lo is None else lo
    hi = L.max() if hi is None else hi
    rng = max(hi - lo, 1e-6)
    for r in range(rows):
        line = ""
        for c in range(cols):
            blk = L[yi[r]:yi[r + 1], xi[c]:xi[c + 1]]
            v = blk.mean() if blk.size else 0.0
            n = int(np.clip((v - lo) / rng, 0, 1) * (len(CH) - 1))
            line += CH[n]
        out.append(line)
    return "\n".join(out)


def box_mean(L, x, y, w, h):
    return float(L[y:y + h, x:x + w].mean())


def main():
    frames = sorted(f for f in os.listdir(F) if f.startswith("t") and f.endswith(".png"))
    boxes = json.load(open(os.path.join(F, "_boxes.json")))

    # --- 1. text legibility: background-only luminance under each text box ---
    print("=== frame stats ===")
    for f in frames:
        a = np.array(Image.open(os.path.join(F, f)).convert("RGB"))
        L = lum(a)
        print("%-12s meanL %.4f  dark(<0.10) %5.1f%%  maxL %.3f" % (
            f, L.mean(), (L < 0.10).mean() * 100, L.max()))

    # --- 2. per-box contrast: text ink vs local background ---
    t = "t17.50.png"
    if t in frames and "17.50" in boxes:
        a = np.array(Image.open(os.path.join(F, t)).convert("RGB"))
        L = lum(a)
        print("\n=== text box contrast @ %s ===" % t)
        for k, v in boxes["17.50"].items():
            if v is None or v["w"] < 2 or v["h"] < 2:
                continue
            x, y, w, h = v["x"], v["y"], v["w"], v["h"]
            x = max(0, x); y = max(0, y)
            w = min(w, L.shape[1] - x); h = min(h, L.shape[0] - y)
            if w < 2 or h < 2:
                continue
            blk = L[y:y + h, x:x + w]
            p10, p99 = np.percentile(blk, 10), np.percentile(blk, 99)
            print("  %-8s bg(p10) %.4f  ink(p99) %.4f  delta %.4f  %s" % (
                k, p10, p99, p99 - p10,
                "OK" if p99 - p10 > 0.12 else "LOW CONTRAST"))

    # --- 3. ASCII of the wordmark region (letterform sanity, tofu = hollow boxes) ---
    t = "t17.50.png"
    a = np.array(Image.open(os.path.join(F, t)).convert("RGB"))
    L = lum(a)
    print("\n=== wordmark crop x80..830 y300..470 (ASCII) ===")
    crop = a[300:470, 80:830]
    print(ascii_art(crop, cols=110, lo=0.0, hi=0.75))

    print("\n=== CJK line crop x90..530 y560..640 (ASCII) ===")
    crop = a[560:640, 90:530]
    print(ascii_art(crop, cols=100, lo=0.0, hi=0.70))

    print("\n=== protocol panel crop x90..600 y700..880 (ASCII) ===")
    crop = a[700:880, 90:600]
    print(ascii_art(crop, cols=100, lo=0.0, hi=0.45))


if __name__ == "__main__":
    main()
