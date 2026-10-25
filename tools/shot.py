# -*- coding: utf-8 -*-
"""Render frames from boot.html at given times and measure layout boxes.

Usage:
  python shot.py --out render/final --times 2.0 4.0 6.5 9.5 11.5 14.0 16.5
  python shot.py --measure-only --times 16.5
"""
import os
import argparse, json, os, sys
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = "file:///" + os.path.join(ROOT, "boot.html").replace("\\", "/")

# ids we care about for the safety / layout audit
BOXES = ["Aw", "As2", "Ar", "cn1", "cn2", "Aen", "proto", "enter", "hint",
         "topl", "foot", "meta", "rail"]

MEASURE_JS = """
(ids) => {
  const out = {};
  for (const id of ids) {
    const el = document.getElementById(id);
    if (!el) { out[id] = null; continue; }
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    out[id] = {
      x: Math.round(r.left), y: Math.round(r.top),
      w: Math.round(r.width), h: Math.round(r.height),
      right: Math.round(r.right), bottom: Math.round(r.bottom),
      op: parseFloat(st.opacity),
      ff: st.fontFamily,
      fs: st.fontSize,
      vis: st.display === 'none' ? false : true
    };
  }
  return out;
}
"""

FONTS_JS = """
() => {
  const need = ['Grotesk', 'JBM', 'NotoSC'];
  const res = {};
  for (const f of need) res[f] = document.fonts.check('16px "' + f + '"');
  return res;
}
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "render", "final"))
    ap.add_argument("--times", nargs="*", type=float, default=[16.5])
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--measure-only", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    boxes = {}
    fonts = {}
    errors = []
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--force-color-profile=srgb",
                                    "--disable-lcd-text",
                                    "--font-render-hinting=none"])
        pg = b.new_page(viewport={"width": 1920, "height": 1080},
                        device_scale_factor=a.scale)
        pg.on("console", lambda m: errors.append("console:" + m.type + ":" + m.text)
              if m.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append("pageerror:" + str(e)))
        pg.goto(PAGE)
        pg.wait_for_timeout(1200)
        fonts = pg.evaluate(FONTS_JS)

        for t in a.times:
            # freeze, else the rAF loop overwrites the requested time on the next frame
            pg.evaluate("(t)=>{window.__reset(0);window.__freeze(t);window.__render(t)}", t)
            pg.wait_for_timeout(200)
            m = pg.evaluate(MEASURE_JS, BOXES)
            boxes["%.2f" % t] = m
            if not a.measure_only:
                fp = os.path.join(a.out, "t%05.2f.png" % t)
                pg.screenshot(path=fp)
                print("saved", fp, os.path.getsize(fp), "B")

        # hover state on the gate button
        if not a.measure_only and 16.5 in a.times:
            pg.evaluate("()=>{window.__render(16.5)}")
            pg.hover("#enter")
            pg.wait_for_timeout(500)
            fp = os.path.join(a.out, "hover.png")
            pg.screenshot(path=fp)
            print("saved", fp, os.path.getsize(fp), "B")
        b.close()

    print("\n=== fonts ===")
    print(json.dumps(fonts, ensure_ascii=False))
    print("=== errors ===")
    print(json.dumps(errors[:10], ensure_ascii=False, indent=1))
    print("=== boxes ===")
    for t, m in boxes.items():
        print("--- t=%s ---" % t)
        for k, v in m.items():
            if v is None:
                print("  %-8s MISSING" % k)
                continue
            oob = []
            if v["x"] < 24: oob.append("x<24")
            if v["y"] < 24: oob.append("y<24")
            if v["right"] > 1896: oob.append("r>1896")
            if v["bottom"] > 1056: oob.append("b>1056")
            print("  %-8s x%-5d y%-5d w%-5d h%-4d op%.2f %-26s %s %s" % (
                k, v["x"], v["y"], v["w"], v["h"], v["op"],
                v["ff"].split(",")[0].strip('"'), v["fs"],
                ("OOB:" + ",".join(oob)) if oob else "safe"))
    json.dump(boxes, open(os.path.join(a.out, "_boxes.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
