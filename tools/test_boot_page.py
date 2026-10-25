"""Serve the patched index.html the way the desktop shell does, then drive it.

`serveWebDocument` in main.js injects `__DSH_BOOT_READY__` into the index and
serves the dist/ tree verbatim, so this harness reproduces exactly that:
the patched index + the real dist assets behind a local http server.

Checks
  1. the cover exists and is opaque on first paint;
  2. the real app bundle loads underneath (root gains children);
  3. no confirm -> still covered, the app cannot be touched;
  4. clicking the protocol button removes the cover and reveals the app;
  5. a reload in the same tab skips the splash.

Run with C:\\Python314\\python.exe.
The dist tree comes from the installed app.asar via tools/asar.js.
"""

from __future__ import annotations

import http.server
import json
import os
import shutil
import socketserver
import subprocess
import sys
import threading

from playwright.sync_api import sync_playwright

import _env

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASAR = os.environ.get("DSH_APP_ASAR", "") or _env.live_asar()
SITE = os.path.join(ROOT, "render", "boot-page-test")
PATCHED = os.path.join(ROOT, "build", "dist_index.html")
CHROME = _env.chrome()
PORT = 8799
DIST_PREFIX = "dsh/node_modules/@deepseek-ai/dsh-web-frontend/dist/"


def stage_dist() -> None:
    """Copy the real dist tree out of the asar (cached between runs)."""
    if os.path.exists(os.path.join(SITE, "assets", "index-CN7NIWNw.js")):
        return
    os.makedirs(SITE, exist_ok=True)
    dump = os.path.join(ROOT, "tools", "asar.js")
    listing = subprocess.run(
        ["node", dump, ASAR, "unused", "list", DIST_PREFIX],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    paths = []
    for line in listing.splitlines():
        line = line.strip()
        if not line or line.startswith("total") or line.startswith("header"):
            continue
        parts = line.split(None, 1)
        if len(parts) == 2:
            paths.append(parts[1])
    for rel in paths:
        target = os.path.join(SITE, rel[len(DIST_PREFIX):])
        if os.path.exists(target):
            continue
        subprocess.run(
            ["node", dump, ASAR, target, "dump", rel],
            capture_output=True,
            check=True,
        )
    print(f"staged {len(paths)} dist files -> {SITE}")


def serve(directory: str) -> socketserver.TCPServer:
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=directory, **kwargs)

        def log_message(self, *args):  # noqa: A003
            pass

    socketserver.TCPServer.allow_reuse_address = True
    server = socketserver.TCPServer(("127.0.0.1", PORT), Quiet)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


BOOT_READY = (
    '<head><script>globalThis.__DSH_BOOT_READY__ = Promise.withResolvers()</script>'
)


def main() -> int:
    stage_dist()
    shutil.copyfile(PATCHED, os.path.join(SITE, "index.html"))

    # Reproduce the shell's own head injection so the app's boot gate behaves.
    index_path = os.path.join(SITE, "index.html")
    raw = open(index_path, "r", encoding="utf-8").read()
    if "__DSH_BOOT_READY__" not in raw:
        raw = raw.replace("<head>", BOOT_READY, 1)
        open(index_path, "w", encoding="utf-8").write(raw)

    server = serve(SITE)
    failures: list[str] = []
    try:
        with sync_playwright() as play:
            browser = play.chromium.launch(
                executable_path=CHROME,
                args=["--autoplay-policy=no-user-gesture-required"],
            )
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

            page.goto(f"http://127.0.0.1:{PORT}/index.html")

            # --- 1. the cover is up before anything else is visible
            page.wait_for_selector("#dsh-shorekeeper-boot", timeout=5000)
            cover_ms = page.evaluate("() => Math.round(performance.now())")
            print("cover up after ~%d ms (7 MB payload)" % cover_ms)
            cover = page.evaluate(
                """() => {
                    const el = document.getElementById('dsh-shorekeeper-boot');
                    const cs = getComputedStyle(el);
                    const r = el.getBoundingClientRect();
                    return { opacity: cs.opacity, z: cs.zIndex, bg: cs.backgroundColor,
                             w: Math.round(r.width), h: Math.round(r.height) };
                }"""
            )
            print("cover:", json.dumps(cover))
            if cover["opacity"] != "1" or cover["w"] < 1000:
                failures.append(f"cover not opaque/full: {cover}")

            # --- 2. the real app boots underneath
            app = {}
            for _ in range(80):
                page.wait_for_timeout(250)
                app = page.evaluate(
                    """() => {
                        const root = document.getElementById('root');
                        return { children: root ? root.childElementCount : -1,
                                 failed: !!document.querySelector('[data-dsh-boot-failed]') };
                    }"""
                )
                if app["children"] > 0:
                    break
            print("app underneath:", app)
            if app["children"] <= 0:
                failures.append(f"app never rendered under the cover: {app}")

            # --- 3. the cover still owns the pointer until confirmed
            hit = page.evaluate(
                "() => { const e = document.elementFromPoint(600, 400); return e ? (e.tagName + '#' + (e.id||'')) : null; }"
            )
            print("hit test:", hit)
            if not hit or not hit.startswith("IFRAME"):
                failures.append(f"cover does not own the pointer: {hit}")

            # --- 4. confirm inside the splash
            frame = page.frames[1] if len(page.frames) > 1 else None
            if frame is None:
                failures.append("splash frame missing")
            else:
                for _ in range(60):
                    if frame.evaluate("() => typeof window.__state === 'function'"):
                        break
                    page.wait_for_timeout(200)

                # the score has to be running on its own inside the srcdoc frame:
                # a silently-loaded track was the reported bug
                page.wait_for_timeout(1500)
                a1 = frame.evaluate("() => window.__audioState()")
                page.wait_for_timeout(1200)
                a2 = frame.evaluate("() => window.__audioState()")
                adv = (a2["t"] or 0) - (a1["t"] or 0)
                print("score in splash: dur %.2f  paused=%s  loop=%s  advanced %+.2fs"
                      % (a2["dur"] or 0, a2["paused"], a2["loop"], adv))
                if a2["paused"] or adv < 0.5:
                    failures.append(f"score silent in the srcdoc splash (+{adv:.2f}s)")

                frame.evaluate("() => { window.__reset(17.0); window.__freeze(17.0); }")
                page.wait_for_timeout(300)
                txt = frame.evaluate("() => document.getElementById('cn2').textContent")
                print("cjk text inside the splash:", txt)
                if txt.strip() != "欢迎回来，漂泊者。":
                    failures.append(f"CJK text corrupted in the embedded splash: {txt!r}")
                box = frame.evaluate(
                    """() => { const r = document.getElementById('enter').getBoundingClientRect();
                        return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; }"""
                )
                print("confirm box:", box)
                page.mouse.move(box[0] + box[2] / 2, box[1] + box[3] / 2)
                page.wait_for_timeout(300)
                page.mouse.click(box[0] + box[2] / 2, box[1] + box[3] / 2)
                state = frame.evaluate("() => window.__state()")
                print("state after click:", state)
                if state != "exit":
                    failures.append(f"confirm did not exit: {state}")

            gone = False
            for _ in range(60):
                page.wait_for_timeout(250)
                if page.evaluate("() => !document.getElementById('dsh-shorekeeper-boot')"):
                    gone = True
                    break
            flag = page.evaluate("() => window.sessionStorage.getItem('dsh-shorekeeper-boot:shown')")
            print("cover removed:", gone, "flag:", flag)
            if not gone:
                failures.append("cover never retired")
            if flag != "1":
                failures.append(f"session flag missing: {flag}")

            # --- 5. the app is now the thing under the cursor
            after = page.evaluate(
                "() => { const e = document.elementFromPoint(600, 400); return e ? (e.tagName + '#' + (e.id||'')) : null; }"
            )
            print("hit after:", after)
            if after and after.startswith("IFRAME"):
                failures.append(f"app still covered: {after}")

            page.screenshot(path=os.path.join(ROOT, "render", "boot_page_after.png"))

            # --- 6. same-tab reload must not replay
            page.reload()
            page.wait_for_timeout(2500)
            replay = page.evaluate("() => !!document.getElementById('dsh-shorekeeper-boot')")
            print("replay on reload:", replay)
            if replay:
                failures.append("splash replayed after reload")

            if errors:
                failures.append(f"page errors: {errors[:3]}")
            browser.close()
    finally:
        server.shutdown()

    print()
    if failures:
        for item in failures:
            print("FAIL", item)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
