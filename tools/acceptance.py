# -*- coding: utf-8 -*-
"""Final acceptance test on boot.html: gate blocking, real click, timing, layout boxes."""
import os, sys
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = "file:///" + os.path.join(ROOT, "boot.html").replace("\\", "/")

BOXES = ["Aw", "As2", "cn2", "Aen", "proto", "enter", "hint", "topl", "foot", "meta", "rail"]


def main():
    ok = True
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--force-color-profile=srgb", "--hide-scrollbars"])
        pg = b.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.goto(PAGE)
        pg.wait_for_timeout(1500)

        # --- 1. gate must reject a programmatic confirm before GATE_T
        early = pg.evaluate("()=>{window.__reset(0);window.__freeze(6.0);"
                            "const r=window.__confirm();return [r, window.__state()];}")
        print("gate @t=6.0  accepted=%s  mode=%s  -> %s"
              % (early[0], early[1], "PASS" if early[0] is False else "FAIL"))
        ok &= early[0] is False

        # --- 2. gate must reject a REAL mouse click before GATE_T
        pg.evaluate("()=>{window.__reset(0);window.__freeze(6.0)}")
        pg.wait_for_timeout(120)
        pg.mouse.click(306, 781)
        st = pg.evaluate("()=>window.__state()")
        print("real click @t=6.0  mode=%s  -> %s" % (st, "PASS" if st == "play" else "FAIL"))
        ok &= st == "play"

        # --- 3. gate must accept a real click after GATE_T
        pg.evaluate("()=>{window.__reset(0);window.__freeze(17.0)}")
        pg.wait_for_timeout(120)
        pg.mouse.move(306, 781)
        pg.wait_for_timeout(150)
        pg.mouse.click(306, 781)
        pg.wait_for_timeout(150)
        st2 = pg.evaluate("()=>window.__state()")
        print("real click @t=17.0 mode=%s  -> %s" % (st2, "PASS" if st2 == "exit" else "FAIL"))
        ok &= st2 == "exit"

        # --- 4. layout boxes stay in the safe area
        pg.evaluate("()=>{window.__reset(0);window.__freeze(16.5)}")
        pg.wait_for_timeout(200)
        print("\n%-8s %-22s %s" % ("id", "box", "status"))
        for i in BOXES:
            r = pg.evaluate("(id)=>{const e=document.getElementById(id);if(!e)return null;"
                            "const b=e.getBoundingClientRect();const f=window.__fitInv||1;"
                            "return [b.left*f,b.top*f,b.width*f,b.height*f];}", i)
            if r is None:
                print("%-8s MISSING" % i)
                ok = False
                continue
            x, y, w, h = [round(v, 1) for v in r]
            safe = x >= 24 and y >= 24 and x + w <= 1896 and y + h <= 1056
            print("%-8s x%-6g y%-6g w%-6g h%-5g %s" % (i, x, y, w, h, "ok" if safe else "OUT"))
            ok &= safe

        # --- 5. no console errors
        print("\nconsole errors:", errs[:4] if errs else "none")
        ok &= not errs

        # --- 6. skip control: present early, retired at the gate
        for tt, want in ((6.0, "visible"), (16.5, "hidden")):
            pg.evaluate("(t)=>{window.__reset(0);window.__freeze(t);window.__render(t)}", tt)
            pg.wait_for_timeout(120)
            op = pg.evaluate("()=>parseFloat(getComputedStyle(document.getElementById("
                             "'skipwrap')).opacity)")
            hit = pg.evaluate("()=>{const e=document.getElementById('skipwrap');"
                              "return getComputedStyle(e).pointerEvents!=='none';}")
            good = (op > 0.5 and hit) if want == "visible" else (op < 0.05 and not hit)
            print("skip @t=%.1f  opacity=%.2f clickable=%s -> %s"
                  % (tt, op, hit, "PASS" if good else "FAIL"))
            ok &= good

        # --- 7. skip must land in the harness (bypasses the gate by confirming)
        pg.evaluate("()=>{window.__reset(0);window.__freeze(6.0)}")
        pg.wait_for_timeout(120)
        rb = pg.evaluate("()=>{const r=document.getElementById('skip').getBoundingClientRect();"
                         "return [r.left+r.width/2, r.top+r.height/2];}")
        pg.mouse.click(rb[0], rb[1])
        pg.wait_for_timeout(200)
        st3 = pg.evaluate("()=>window.__state()")
        print("real skip click @t=6.0  mode=%s -> %s" % (st3, "PASS" if st3 == "exit" else "FAIL"))
        ok &= st3 == "exit"

        # --- 8. Esc key does the same
        pg.evaluate("()=>{window.__reset(0);window.__freeze(6.0)}")
        pg.wait_for_timeout(120)
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(200)
        st4 = pg.evaluate("()=>window.__state()")
        print("Esc @t=6.0           mode=%s -> %s" % (st4, "PASS" if st4 == "exit" else "FAIL"))
        ok &= st4 == "exit"

        # --- 9. skip is inert once the gate is already reachable
        pg.evaluate("()=>{window.__reset(0);window.__freeze(16.5)}")
        pg.wait_for_timeout(120)
        rs = pg.evaluate("()=>window.__skip()")
        print("skip @t=16.5         accepted=%s -> %s"
              % (rs, "PASS" if rs is False else "FAIL"))
        ok &= rs is False

        # --- 10. audio wiring resolves, both clips are inlined, and the loop is
        #         conditional: it runs while we wait, and confirmEnter() clears it
        #         (the piece is 150.61 s uncut now, so looping is intended).
        au = pg.evaluate("()=>{const b=document.getElementById('sndBgm'),"
                         "s=document.getElementById('sndSfx');"
                         "return {bgm:b.getAttribute('src').slice(0,5),"
                         "sfx:s.getAttribute('src').slice(0,5),"
                         "loop:b.loop, dur:b.duration, vol:b.volume};}")
        looping = pg.evaluate("()=>{ if(typeof window.__confirm==='function'){"
                              "  window.__reset(15.0); window.__confirm(true); }"
                              "  return document.getElementById('sndBgm').loop; }")
        print("audio bgm=%s sfx=%s loop=%s dur=%.2f vol=%.2f afterConfirmLoop=%s -> %s"
              % (au["bgm"], au["sfx"], au["loop"], au.get("dur") or 0.0, au["vol"],
                 looping,
                 "PASS" if au["bgm"].startswith("data:") and au["sfx"].startswith("data:")
                 and au["loop"] is True and looping is False else "FAIL"))
        ok &= (au["bgm"].startswith("data:") and au["sfx"].startswith("data:")
               and au["loop"] is True and looping is False)
        b.close()

    print("\nRESULT:", "ALL PASS" if ok else "FAILURES ABOVE")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
