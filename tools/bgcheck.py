# -*- coding: utf-8 -*-
"""Measure the *background only* luminance under every text box.

Hides all text layers, captures the plate at t, then samples the boxes
recorded from the normal frame. Acceptance: mean bg luminance <= 0.10.
"""
import os
import json, os, sys
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = "file:///" + os.path.join(ROOT, "boot.html").replace("\\", "/")
OUT = os.path.join(ROOT, "render", "bgonly")
T = 16.5

HIDE = """
() => {
  const ids = ['Aw','As2','Ar','cn1','cn2','Aen','proto','hint','topl','foot','meta','rail',
               'enter','confirmMsg','cursor','black','iris','flash','shock'];
  for (const i of ids) { const e = document.getElementById(i); if (e) e.style.visibility='hidden'; }
  const r = document.querySelector('.rail'); if (r) r.style.visibility='hidden';
}
"""
# #scrim is a background gradient that ships with the design, not a text layer:
# it stays visible so the measurement matches the delivered frame.

BOXES = ["Aw", "As2", "cn1", "cn2", "Aen", "proto", "enter", "hint",
         "topl", "foot", "meta", "rail"]


def lum(a):
    a = a.astype(np.float32) / 255.0
    return 0.2126 * a[..., 0] + 0.7152 * a[..., 1] + 0.0722 * a[..., 2]


def main():
    os.makedirs(OUT, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--force-color-profile=srgb"])
        pg = b.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        pg.goto(PAGE)
        pg.wait_for_timeout(1200)
        pg.evaluate("(t)=>{window.__reset(0);window.__freeze(t);window.__render(t)}", T)
        pg.wait_for_timeout(250)
        # boxes with text visible
        got = pg.evaluate("""(ids)=>{
          const o={}; for(const i of ids){const e=document.getElementById(i);
            if(!e){o[i]=null;continue;} const r=e.getBoundingClientRect();
            o[i]={x:Math.round(r.left),y:Math.round(r.top),w:Math.round(r.width),h:Math.round(r.height)};}
          return o;}""", BOXES)
        pg.evaluate(HIDE)
        pg.wait_for_timeout(250)
        fp = os.path.join(OUT, "bg_t1650.png")
        pg.screenshot(path=fp)
        b.close()

    a = np.array(Image.open(fp).convert("RGB"))
    L = lum(a)
    print("=== background-only luminance under text boxes (limit 0.10) ===")
    worst = 0.0
    bad = []
    for k in BOXES:
        v = got.get(k)
        if not v or v["w"] < 2 or v["h"] < 2:
            print("  %-8s (no box)" % k)
            continue
        x, y = max(0, v["x"]), max(0, v["y"])
        w = min(v["w"], L.shape[1] - x)
        h = min(v["h"], L.shape[0] - y)
        m = float(L[y:y + h, x:x + w].mean())
        worst = max(worst, m)
        ok = m <= 0.10
        if not ok:
            bad.append(k)
        print("  %-8s box(%4d,%4d %4dx%-3d)  bgMeanL %.4f  %s" % (
            k, x, y, w, h, m, "OK" if ok else "TOO BRIGHT"))
    print("\nworst %.4f   offenders: %s" % (worst, bad if bad else "none"))
    json.dump({"boxes": got, "bg": fp}, open(os.path.join(OUT, "_m.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
