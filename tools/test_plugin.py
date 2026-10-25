"""Exercise the built plugin client.js in a real Chromium page, without DSH.

Serves a stub Harness page over http://127.0.0.1 (so sessionStorage works),
stubs `window.__ModuleLoader__` plus a minimal `ctx.slots`, loads the produced
client.js, and checks:

  1. the module registers `shorekeeper-boot` into `shell.overlay`;
  2. the overlay decodes the embedded document and paints a live iframe;
  3. the gate holds (confirm before GATE_T is refused);
  4. confirming reaches `exit`, completing posts `dsh-boot-complete`, and the
     overlay then unmounts itself and marks the launch as seen.

Run with C:\\Python314\\python.exe (has playwright).
"""

from __future__ import annotations

import functools
import http.server
import json
import os
import socketserver
import sys
import threading

from playwright.sync_api import sync_playwright

import _env

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = os.path.join(ROOT, "plugin", "dsh-shorekeeper-boot")
SITE = os.path.join(ROOT, "render", "plugin-test")
CHROME = _env.chrome()
PORT = 8791

HARNESS = r"""<!doctype html><meta charset="utf-8">
<title>harness stub</title>
<style>html,body{margin:0;height:100%;background:#111;color:#eee;font:14px system-ui}</style>
<script>
window.__registered = null;
window.__ModuleLoader__ = { load(spec) { window.__registered = spec; } };
window.__errors = [];
const orig = console.error;
console.error = (...a) => { window.__errors.push(a.map(String).join(' ')); orig(...a); };
window.addEventListener('error', (e) => window.__errors.push('error: ' + e.message));
</script>
<script src="./react.global.js"></script>
<script src="./react-dom.global.js"></script>
<script src="./client.js"></script>
<body>
<div id="app" style="padding:40px">APP UNDERNEATH &mdash; this must be visible only after the splash</div>
<div id="mount"></div>
<script>
(function boot() {
  const spec = window.__registered;
  if (!spec) { window.__errors.push('module never loaded'); return; }
  const mod = spec.factory((id) => {
    if (id === 'react') return window.React;
    throw new Error('unexpected require ' + id);
  });
  let registered = null;
  mod.apply({
    slots: {
      inject(name, fn) { window.__injected = name; fn(); },
      register(options, component) { registered = { options, component }; return () => {}; }
    }
  });
  window.__reg = registered;
  if (!registered) { window.__errors.push('nothing registered'); return; }
  window.ReactDOM.createRoot(document.getElementById('mount'))
    .render(window.React.createElement(registered.component));
})();
</script>
"""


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


def main() -> int:
    client = os.path.join(PLUGIN, "client.js")
    if not os.path.exists(client):
        print("client.js missing; run tools/build_plugin.py", file=sys.stderr)
        return 1

    os.makedirs(SITE, exist_ok=True)
    for name in ("client.js",):
        src = os.path.join(PLUGIN, name)
        with open(src, "rb") as handle, open(os.path.join(SITE, name), "wb") as out:
            out.write(handle.read())
    for name in ("react.global.js", "react-dom.global.js"):
        with open(os.path.join(PLUGIN, "src", name), "rb") as handle, open(os.path.join(SITE, name), "wb") as out:
            out.write(handle.read())
    with open(os.path.join(SITE, "index.html"), "w", encoding="utf-8") as handle:
        handle.write(HARNESS)

    server = serve(SITE)
    failures: list[str] = []
    try:
        with sync_playwright() as play:
            browser = play.chromium.launch(
                executable_path=CHROME,
                args=["--autoplay-policy=no-user-gesture-required"],
            )
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.goto(f"http://127.0.0.1:{PORT}/index.html")
            page.wait_for_timeout(2600)

            reg = page.evaluate(
                """() => ({
                    injected: window.__injected,
                    id: window.__reg?.options?.id,
                    name: window.__reg?.options?.name,
                    order: window.__reg?.options?.order,
                    overlay: !!document.querySelector('[data-dsh-shorekeeper-boot]'),
                    iframe: !!document.querySelector('[data-dsh-shorekeeper-boot] iframe'),
                    errors: window.__errors,
                })"""
            )
            print("register:", json.dumps(reg, ensure_ascii=False))
            if reg["id"] != "shorekeeper-boot" or reg["name"] != "shell.overlay":
                failures.append(f"registration wrong: {reg}")
            if not reg["iframe"]:
                failures.append("overlay/iframe never mounted")
            if reg["errors"]:
                failures.append(f"page errors: {reg['errors']}")

            frame = page.frames[1] if len(page.frames) > 1 else None
            if frame is None:
                failures.append("splash iframe not reachable")
            else:
                # The splash boots a 2.4 MB document; wait for its script to exist.
                for _ in range(60):
                    if frame.evaluate("() => typeof window.__state === 'function'"):
                        break
                    page.wait_for_timeout(200)
                else:
                    failures.append("splash script never became ready")
                inner = frame.evaluate(
                    """() => ({
                        title: document.title,
                        stage: !!document.getElementById('stage'),
                        state: window.__state(),
                        wordmark: document.getElementById('Aw')?.textContent ?? null,
                        bgm: (document.getElementById('sndBgm')?.src || '').slice(0, 16),
                        sfx: (document.getElementById('sndSfx')?.src || '').slice(0, 16),
                        proto: !!document.getElementById('proto'),
                    })"""
                )
                print("iframe:", json.dumps(inner, ensure_ascii=False))
                if not inner["stage"]:
                    failures.append("splash document has no #stage (decode/paint failed)")
                if inner["state"] != "play":
                    failures.append(f"splash did not start in play: {inner['state']}")
                if not inner["bgm"].startswith("data:audio/"):
                    failures.append(f"bgm not embedded: {inner['bgm']}")

                # --- gate must refuse an early confirm
                frame.evaluate("window.__reset(6.0); window.__freeze(6.0)")
                page.wait_for_timeout(200)
                early = frame.evaluate("() => [window.__state(), window.__confirm()]")
                print("early_confirm:", early)
                if early != ["play", False]:
                    failures.append(f"gate leaked: {early}")

                # --- gate must allow it once the protocol panel is live
                frame.evaluate("window.__reset(17.0); window.__freeze(17.0)")
                page.wait_for_timeout(200)
                boxes = frame.evaluate(
                    """() => {
                        const g = (id) => { const el = document.getElementById(id);
                            const r = el.getBoundingClientRect();
                            return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; };
                        return { enter: g('enter'), proto: g('proto'), skipwrap: g('skipwrap'),
                                 skipOpacity: getComputedStyle(document.getElementById('skipwrap')).opacity };
                    }"""
                )
                print("boxes:", json.dumps(boxes))
                if boxes["enter"][2] < 100:
                    failures.append(f"confirm button not laid out: {boxes['enter']}")

                # --- real mouse click on the confirm button
                r = boxes["enter"]
                page.mouse.move(r[0] + r[2] / 2, r[1] + r[3] / 2)
                page.wait_for_timeout(400)
                page.mouse.click(r[0] + r[2] / 2, r[1] + r[3] / 2)
                page.wait_for_timeout(300)
                clicked = frame.evaluate("() => window.__state()")
                print("after_click:", clicked)
                if clicked != "exit":
                    failures.append(f"click did not exit: {clicked}")

                # --- let the exit finish; the overlay unmounts itself, which
                #     detaches the iframe, so watch the PARENT side only.
                page.evaluate(
                    """() => {
                        window.__msgs = [];
                        window.addEventListener('message', (e) => {
                            if (e.data && typeof e.data === 'object' && e.data.type) {
                                window.__msgs.push(e.data.type);
                            }
                        });
                    }"""
                )
                status = "timeout"
                for _ in range(60):
                    page.wait_for_timeout(250)
                    if page.evaluate("() => !!window.__msgs.find((m) => m === 'dsh-boot-complete')"):
                        status = "complete-signalled"
                        break
                gone = False
                for _ in range(40):
                    gone = page.evaluate(
                        "() => !document.querySelector('[data-dsh-shorekeeper-boot]')"
                    )
                    if gone:
                        break
                    page.wait_for_timeout(250)
                msgs = page.evaluate("() => window.__msgs")
                flag = page.evaluate(
                    "() => window.sessionStorage.getItem('dsh-shorekeeper-boot:shown')"
                )
                print("msgs:", msgs, "overlay_gone:", gone, "session_flag:", flag)
                if status != "complete-signalled":
                    failures.append(f"no dsh-boot-complete from the splash: {msgs}")
                if not gone:
                    failures.append("overlay did not unmount after dsh-boot-complete")
                if flag != "1":
                    failures.append(f"session flag not set: {flag}")

                # --- the app underneath must now be visible and interactive
                app_visible = page.evaluate(
                    """() => {
                        const el = document.getElementById('app');
                        const r = el.getBoundingClientRect();
                        const mid = document.elementFromPoint(r.width/2, r.height/2 + 20);
                        return { hit: mid ? mid.id || mid.tagName : null };
                    }"""
                )
                print("underneath:", app_visible)
                if app_visible["hit"] not in ("app", "DIV", "BODY"):
                    failures.append(f"app not reachable after splash: {app_visible}")

                # --- a reload in the same tab must not replay the splash
                page.reload()
                page.wait_for_timeout(2200)
                replay = page.evaluate("() => !!document.querySelector('[data-dsh-shorekeeper-boot]')")
                print("replay_on_reload:", replay)
                if replay:
                    failures.append("splash replayed in the same session")

            page.screenshot(path=os.path.join(ROOT, "render", "plugin_home.png"))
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
