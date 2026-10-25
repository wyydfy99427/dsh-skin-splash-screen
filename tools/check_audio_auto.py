# -*- coding: utf-8 -*-
"""Assert the score starts on its own -- no click, no key.

Serves the patched dist page exactly the way the desktop shell does (head
injection included) and then only watches: any pointer/key event would void the
result, so the page is never touched.
"""
import functools
import http.server
import os
import shutil
import socketserver
import sys
import threading

sys.stdout.reconfigure(encoding="utf-8")

from playwright.sync_api import sync_playwright

import _env

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "render", "boot-page-live")
PORT = 8793
CHROME = _env.chrome()

SRC = os.path.join(ROOT, "render", "boot-page-test")
if not os.path.isdir(SITE):
    shutil.copytree(SRC, SITE)
shutil.copyfile(os.path.join(ROOT, "build", "dist_index.html"),
                os.path.join(SITE, "index.html"))


class Quiet(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=SITE, **kw)

    def log_message(self, *a):
        pass


srv = socketserver.TCPServer(("127.0.0.1", PORT), Quiet)
threading.Thread(target=srv.serve_forever, daemon=True).start()

STATE = """() => {
  const f = document.querySelector('#dsh-shorekeeper-boot iframe');
  if (!f || !f.contentWindow || typeof f.contentWindow.__audioState !== 'function') return null;
  return f.contentWindow.__audioState();
}"""

fails = []


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("  " + detail if detail else ""))
    if not ok:
        fails.append(name)


with sync_playwright() as play:
    b = play.chromium.launch(executable_path=CHROME)
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    pg.add_init_script(
        "globalThis.__DSH_BOOT_READY__ = Promise.withResolvers();")
    pg.goto(f"http://127.0.0.1:{PORT}/index.html")

    pg.wait_for_selector("#dsh-shorekeeper-boot iframe", timeout=60000)
    frame = pg.frame_locator("#dsh-shorekeeper-boot iframe")
    frame.locator("#stage").wait_for(timeout=60000)

    # how long until sound actually starts, measured with no interaction at all
    started = None
    for i in range(60):
        st = pg.evaluate(STATE)
        if st and st["ready"] and not st["paused"] and st["t"] > 0.0:
            started = i * 0.1
            break
        pg.wait_for_timeout(100)

    st = pg.evaluate(STATE) or {}
    print("audio state:", st)
    check("score starts with no gesture", started is not None,
          f"after ~{started:.1f}s" if started is not None else "")
    check("element is not muted after start", st.get("muted") is False)
    check("element is playing", st.get("paused") is False)

    before = st.get("t", 0.0)
    pg.wait_for_timeout(1200)
    st2 = pg.evaluate(STATE) or {}
    check("currentTime advances", st2.get("t", 0) > before,
          f"{before:.2f}s -> {st2.get('t', 0):.2f}s")

    dur = st2.get("dur") or 0
    check("track is the trimmed full piece (~149.1s)", 148.0 < dur < 150.2,
          f"duration {dur:.2f}s")

    # the hint must stay hidden when the score really is playing
    hint = frame.locator("#audiounlock").evaluate("el => getComputedStyle(el).opacity")
    check("no click-to-unlock hint", float(hint) < 0.05, f"opacity {hint}")

    b.close()

srv.shutdown()
print()
print("RESULT:", "ALL PASS" if not fails else "FAILED: " + ", ".join(fails))
raise SystemExit(0 if not fails else 1)
