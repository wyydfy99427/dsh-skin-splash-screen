# -*- coding: utf-8 -*-
"""Structural agreement check for the 4K line-art.

Thin lines make raw IoU meaningless (a 1px offset halves it), so compare with a
tolerance: dilate both masks by 1px and by 2px.  Also compare total alpha mass,
which is what actually reads as "how bright the line-art looks".
"""
import os
import sys

import cv2
import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def read_any(p):
    return cv2.imdecode(np.fromfile(p, dtype=np.uint8), cv2.IMREAD_UNCHANGED)


ref_img = read_any(os.path.join(ROOT, "assets", "build", "edgesA.png"))
ref_a = ref_img[..., 3]

plate = read_any(os.path.join(ROOT, "assets", "build", "plateA4k.webp"))
sm = cv2.bilateralFilter(plate, 9, 28, 28)
e = cv2.Canny(cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY), 48, 120)
a = cv2.GaussianBlur(e.astype(np.float32) / 255.0, (0, 0), 0.55)
a = np.clip(a * 1.30, 0, 1)

down = cv2.resize(a, (1920, 1080), interpolation=cv2.INTER_AREA)
down8 = (down * 255).astype(np.uint8)

m_ref = ref_a > 127
m_new = down8 > 127
print("ink          ref %.3f%%   new %.3f%%" % (100 * m_ref.mean(), 100 * m_new.mean()))
print("alpha mass   ref %.4f    new %.4f" % (ref_a.mean() / 255.0, down.mean()))

for k in (1, 2, 3):
    ker = np.ones((2 * k + 1, 2 * k + 1), np.uint8)
    A = cv2.dilate(m_ref.astype(np.uint8), ker) > 0
    B = cv2.dilate(m_new.astype(np.uint8), ker) > 0
    print("IoU tol=%dpx  %.3f" % (k, (A & B).sum() / max((A | B).sum(), 1)))

# where does the new map light up that the old one does not (and vice versa)?
extra = (m_new & ~cv2.dilate(m_ref.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool))
missing = (m_ref & ~cv2.dilate(m_new.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool))
print("new-only %.3f%%   old-only %.3f%%" % (100 * extra.mean(), 100 * missing.mean()))
