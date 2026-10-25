# -*- coding: utf-8 -*-
"""Wider search for the 4K line-art post-processing.

The approved 1920 map is a thin bright core plus a soft halo: ink 2.524% but
alpha mass 0.0350 (mass/ink = 1.39).  A 4K Canny line has half the relative
width, so it must be spread further before it is downscaled back to stage size.
Sweep sigma, boost and the Canny low threshold together.
"""
import os
import sys

import cv2
import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def read_any(p):
    return cv2.imdecode(np.fromfile(p, dtype=np.uint8), cv2.IMREAD_UNCHANGED)


ref_a = read_any(os.path.join(ROOT, "assets", "build", "edgesA.png"))[..., 3]
m_ref = ref_a > 127
INK_T, MASS_T = 100.0 * m_ref.mean(), ref_a.mean() / 255.0
print("target ink %.3f%%  mass %.4f" % (INK_T, MASS_T))

plate = read_any(os.path.join(ROOT, "assets", "build", "plateA4k.webp"))
sm = cv2.bilateralFilter(plate, 9, 28, 28)
gray = cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY)

best = None
for lo, hi in ((36, 92), (42, 105), (48, 120), (56, 138)):
    e = cv2.Canny(gray, lo, hi).astype(np.float32) / 255.0
    raw = 100.0 * (e > 0).mean()
    for sigma in (0.8, 1.0, 1.2, 1.4, 1.7, 2.0, 2.4):
        b = cv2.GaussianBlur(e, (0, 0), sigma)
        for boost in np.arange(1.2, 4.01, 0.1):
            a = np.clip(b * boost, 0, 1)
            d = cv2.resize(a, (1920, 1080), interpolation=cv2.INTER_AREA)
            ink = 100.0 * (d > 0.5).mean()
            mass = float(d.mean())
            err = abs(ink - INK_T) / INK_T + abs(mass - MASS_T) / MASS_T
            if best is None or err < best[0]:
                best = (err, lo, hi, raw, sigma, boost, ink, mass)

err, lo, hi, raw, sigma, boost, ink, mass = best
print("BEST canny %d/%d (raw %.2f%%)  sigma %.2f  boost %.2f" % (lo, hi, raw, sigma, boost))
print("     -> ink %.3f%%  mass %.4f  err %.4f" % (ink, mass, err))
