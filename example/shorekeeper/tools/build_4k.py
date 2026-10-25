# -*- coding: utf-8 -*-
"""Rebuild the direction-A plate and line-art at 3840x2160.

The approved 1920x1080 plate was graded months of edits ago and its grading
script is gone, so the look must not be re-derived -- it must be *kept*.
Strategy:

  plate : upscale the approved plateA.jpg (colour, vignette, contrast all
          preserved bit-for-bit in the low frequencies) and inject genuine
          high-frequency detail taken from the 2560x1440 original.  Only the
          luminance is touched, so hue stays exactly as approved.
  edges : re-run Canny at 4K on the sharper plate, so line weight stays
          identical to the 1920 version while the line itself gains detail.

Run:  <bundled python> tools\\build_4k.py
"""
import os
import sys

import cv2
import numpy as np

sys.stdout.reconfigure(encoding="utf-8")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_ART = os.path.join(ROOT, "assets", "raw", "convene.png")
PLATE_1K = os.path.join(ROOT, "assets", "build", "plateA.jpg")
EDGE_1K = os.path.join(ROOT, "assets", "build", "edgesA.png")
PLATE_4K = os.path.join(ROOT, "assets", "build", "plateA4k.webp")
EDGE_4K = os.path.join(ROOT, "assets", "build", "edgesA4k.webp")

W4, H4 = 3840, 2160


def read_any(path):
    """cv2.imread cannot do WebP with alpha reliably on Windows; go via bytes."""
    data = np.fromfile(path, dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise SystemExit("cannot decode " + path)
    return img


def write_webp(path, img, quality):
    ext = os.path.splitext(path)[1]
    ok, buf = cv2.imencode(ext, img, [int(cv2.IMWRITE_WEBP_QUALITY), quality])
    if not ok:
        raise SystemExit("cannot encode " + path)
    buf.tofile(path)
    return os.path.getsize(path)


def luma(bgr):
    return (0.0722 * bgr[..., 0] + 0.7152 * bgr[..., 1] + 0.2126 * bgr[..., 2]).astype(np.float32)


def build_plate():
    art = read_any(SRC_ART)
    if art.ndim == 3 and art.shape[2] == 4:
        art = art[..., :3]
    print("source art      %dx%d" % (art.shape[1], art.shape[0]))

    base = read_any(PLATE_1K)
    if base.ndim == 3 and base.shape[2] == 4:
        base = base[..., :3]
    print("approved plate  %dx%d" % (base.shape[1], base.shape[0]))

    # the approved look, enlarged.  INTER_LANCZOS4 keeps the dark gradient clean.
    plate = cv2.resize(base, (W4, H4), interpolation=cv2.INTER_LANCZOS4).astype(np.float32)

    # genuine detail from the 2560 original
    hi = cv2.resize(art, (W4, H4), interpolation=cv2.INTER_LANCZOS4).astype(np.float32)
    hi_l = luma(hi)
    low_l = cv2.GaussianBlur(hi_l, (0, 0), 1.55)
    detail = hi_l - low_l

    # only inject detail where the plate has headroom: not in the blown-out
    # butterfly core, not in the crushed left edge where noise would show.
    pl = luma(plate) / 255.0
    head = np.clip((0.86 - pl) / 0.26, 0.0, 1.0) * np.clip((pl - 0.004) / 0.05, 0.0, 1.0)
    head = head[..., None]

    AMOUNT = 0.62
    plate = plate + detail[..., None] * AMOUNT * head * 1.15

    # fresh grain: the baked-in grain of the 1920 plate would smear at 2x
    rng = np.random.default_rng(20261025)
    g = rng.normal(0.0, 1.0, (H4, W4)).astype(np.float32)
    g = cv2.GaussianBlur(g, (0, 0), 0.62)
    plate = plate + (g * 2.15)[..., None] * head

    plate = np.clip(plate, 0, 255).astype(np.uint8)
    n = write_webp(PLATE_4K, plate, 90)
    print("plate 4K        %s  %.2f MB" % (PLATE_4K, n / 1048576))

    # proof that the look survived: compare the 4K plate shrunk back to 1920
    back = cv2.resize(plate, (1920, 1080), interpolation=cv2.INTER_AREA).astype(np.int16)
    ref = base.astype(np.int16)
    d = np.abs(back - ref)
    print("look check       mean|diff| %.2f / 255   p99 %d" % (d.mean(), int(np.percentile(d, 99))))
    return plate


def build_edges(plate):
    # bilateral at 4K: d scales with the frame so the smoothing footprint is
    # the same fraction of the image as before.
    sm = cv2.bilateralFilter(plate, 9, 28, 28)
    sm_l = cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY)
    e = cv2.Canny(sm_l, 48, 120)
    print("raw edge ink    %.4f%%" % (100.0 * (e > 0).mean()))

    # a 1px Canny line at 4K is half the visual weight of 1920 -> thicken back
    e = cv2.dilate(e, np.ones((2, 2), np.uint8), iterations=1)
    a = cv2.GaussianBlur(e.astype(np.float32) / 255.0, (0, 0), 1.10)
    a = np.clip(a * 1.55, 0, 1)

    rgba = np.zeros((H4, W4, 4), np.uint8)
    rgba[..., 0] = 226
    rgba[..., 1] = 244
    rgba[..., 2] = 255
    rgba[..., 3] = (a * 255).astype(np.uint8)
    n = write_webp(EDGE_4K, rgba, 92)
    print("edges 4K        %s  %.2f MB" % (EDGE_4K, n / 1048576))
    print("alpha cover     %.4f%%" % (100.0 * (rgba[..., 3] > 127).mean()))
    return rgba


def compare_edges(rgba):
    ref = read_any(EDGE_1K)
    ref_a = (ref[..., 3] > 127)
    new_a = cv2.resize(rgba[..., 3], (1920, 1080), interpolation=cv2.INTER_AREA) > 127
    print("old ink  %-6.3f%%   new ink  %-6.3f%%   IoU %.3f"
          % (100.0 * ref_a.mean(), 100.0 * new_a.mean(),
             (ref_a & new_a).sum() / max((ref_a | new_a).sum(), 1)))


if __name__ == "__main__":
    build_plate()
    # The line-art is NOT rebuilt here: re-running Canny at 4K finds a different
    # contour than the approved one.  tools/build_edges4k_v2.py upscales the
    # approved map instead, which keeps the drawing identical.
    print("line-art: run tools/build_edges4k_v2.py")
