# -*- coding: utf-8 -*-
"""Rebuild the 4K line-art from the approved 1920 map.

Re-running Canny at 4K found a *different* contour (IoU 0.66 against the
approved map) -- the drawing that was signed off would visibly change.  The
contour is the signature of this splash, so it must be preserved: upscale the
approved alpha and re-sharpen its core, which doubles the resolution of the
stroke without moving it.
"""
import os
import sys

import cv2
import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE_1K = os.path.join(ROOT, "assets", "build", "edgesA.png")
EDGE_4K = os.path.join(ROOT, "assets", "build", "edgesA4k.webp")


def read_any(p):
    return cv2.imdecode(np.fromfile(p, dtype=np.uint8), cv2.IMREAD_UNCHANGED)


ref = read_any(EDGE_1K)
a0 = ref[..., 3].astype(np.float32) / 255.0
INK_T = 100.0 * (a0 > 0.5).mean()
MASS_T = float(a0.mean())
print("approved ink %.3f%%  mass %.4f" % (INK_T, MASS_T))

up = cv2.resize(a0, (3840, 2160), interpolation=cv2.INTER_LANCZOS4)
up = np.clip(up, 0, 1)
bl = cv2.GaussianBlur(up, (0, 0), 1.45)

best = None
for amt in np.arange(0.0, 2.01, 0.05):
    sh = np.clip(up + amt * (up - bl), 0, 1)
    d = cv2.resize(sh, (1920, 1080), interpolation=cv2.INTER_AREA)
    ink = 100.0 * (d > 0.5).mean()
    mass = float(d.mean())
    err = abs(ink - INK_T) / INK_T + abs(mass - MASS_T) / MASS_T
    if best is None or err < best[0]:
        best = (err, amt, ink, mass)

err, amt, ink, mass = best
print("sharpen amount %.2f -> ink %.3f%%  mass %.4f  err %.4f" % (amt, ink, mass, err))

sh = np.clip(up + amt * (up - bl), 0, 1)
rgba = np.zeros((2160, 3840, 4), np.uint8)
rgba[..., 0], rgba[..., 1], rgba[..., 2] = 226, 244, 255
rgba[..., 3] = (sh * 255).astype(np.uint8)
ok, buf = cv2.imencode(".webp", rgba, [int(cv2.IMWRITE_WEBP_QUALITY), 92])
buf.tofile(EDGE_4K)
print("edges 4K  %s  %.2f MB" % (EDGE_4K, os.path.getsize(EDGE_4K) / 1048576))

# structural identity check: the downscaled 4K map must reproduce the approved one
d = (cv2.resize(sh, (1920, 1080), interpolation=cv2.INTER_AREA) > 0.5)
r = a0 > 0.5
print("IoU vs approved %.3f   (ink %.2f%% vs %.2f%%)"
      % ((r & d).sum() / max((r | d).sum(), 1), 100 * d.mean(), 100 * r.mean()))
