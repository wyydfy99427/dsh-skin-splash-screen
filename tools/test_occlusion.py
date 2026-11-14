"""Prove that the asar cover layer really occludes the things the update exposed.

Replay of what the rc.5 desktop shell puts on screen while the cover is up:

  * the Windows menu drawn by ``preload-app.cjs`` -- a shadow-DOM host at
    ``position:fixed; top:0; left:48px; z-index:1100``;
  * the wallpaper-engine / whale-widget mascots -- plain ``position:fixed``
    nodes in the ``20..40`` range.

The plugin's own ``shell.overlay`` entry lives inside the app root, and that
root is itself a ``z-index:1000`` fixed layer; a descendant can never paint
above a sibling of an ancestor's stacking context, so the plugin layer alone
can never cover the menu. Only the ``z-index:2147483647`` cover the asar patch
installs can. This measures that with ``elementFromPoint`` hit tests instead of
trusting the CSS, and stages the dist straight from the live archive so it
always matches the installed build.
"""
from __future__ import annotations

import http.server
import json
import os
import re
import socketserver
import subprocess
import sys
import threading

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "render", "occlusion-test")
PATCHED = os.path.join(ROOT, "build", "dist_index.html")
PORT = 8795
DIST_PREFIX = "dsh/node_modules/@deepseek-ai/dsh-web-frontend/dist/"

sys.path.insert(0, os.path.join(ROOT, "tools"))
import _env  # noqa: E402

ASAR = os.environ.get("DSH_APP_ASAR", "") or _env.live_asar()
CHROME = _env.chrome()

# Take the id from the builder instead of hardcoding it: if the two drift, this
# test looks for a node that is never created and reports "not covered" on a
# perfectly good build.
def _layer_id() -> str:
    src = open(os.path.join(ROOT, "tools", "build_boot_page.py"), encoding="utf-8").read()
    m = re.search(r'^LAYER_ID\s*=\s*"([^"]+)"', src, re.M)
    if not m:
        raise SystemExit("could not read LAYER_ID from tools/build_boot_page.py")
    return m.group(1)


LAYER_ID = _layer_id()

# Stand-in for the preload-built menu host and one mascot. Colours are opaque on
# purpose: a transparent probe would be un-hittable and the test would lie.
PROBE_JS = """
() => {
  const menu = document.createElement('div');
  menu.id = 'probe-menu';
  menu.dataset.windowsMenu = '';
  menu.style.cssText = 'position:fixed;top:0;left:48px;height:40px;width:130px;'
                     + 'z-index:1100;display:flex;align-items:center;gap:2px;'
                     + 'background:#101418';
  for (const label of ['\u5e94\u7528', '\u7f16\u8f91']) {
    const b = document.createElement('button');
    b.textContent = label;
    b.style.cssText = 'height:28px;padding:0 10px;border:0;background:transparent;'
                    + 'color:#cfd3d6;font-size:14px';
    menu.appendChild(b);
  }
  document.documentElement.appendChild(menu);

  const mascot = document.createElement('div');
  mascot.id = 'probe-mascot';
  mascot.style.cssText = 'position:fixed;right:16px;bottom:16px;width:64px;height:64px;'
                       + 'border-radius:50%;background:#2b6cb0;z-index:40';
  document.body.appendChild(mascot);

  const mb = menu.getBoundingClientRect();
  const xb = mascot.getBoundingClientRect();
  return {
    points: {
      menu_a: [mb.left + 18, mb.top + mb.height / 2],
      menu_b: [mb.right - 18, mb.top + mb.height / 2],
      mascot: [xb.left + xb.width / 2, xb.top + xb.height / 2],
      top_left: [4, 4],
    },
    menu: [mb.left, mb.top, mb.width, mb.height],
    mascot: [xb.left, xb.top, xb.width, xb.height],
  };
}
"""

HIT_JS = """
(points) => {
  const out = {};
  for (const [name, [x, y]] of Object.entries(points)) {
    const el = document.elementFromPoint(x, y);
    if (!el) { out[name] = 'none'; continue; }
    const cover = document.getElementById('__ID__');
    if (cover && (el === cover || cover.contains(el))) { out[name] = 'cover'; continue; }
    if (el.id === 'probe-menu' || el.closest('#probe-menu')) { out[name] = 'menu'; continue; }
    if (el.id === 'probe-mascot') { out[name] = 'mascot'; continue; }
    out[name] = el.tagName + '#' + (el.id || '');
  }
  return out;
}
""".replace("__ID__", LAYER_ID)


def dump(rel: str, target: str) -> None:
    os.makedirs(os.path.dirname(target), exist_ok=True)
    subprocess.run(
        ["node", os.path.join(ROOT, "tools", "asar.js"), ASAR, target, "dump", rel],
        capture_output=True,
        check=True,
    )


def stage() -> None:
    """Extract the installed dist, then write the patched index over it.

    Extraction is keyed on the asset names the *patched* index references, so a
    DSH update (which renames every bundle) restages instead of testing stale JS.
    """
    index = os.path.join(SITE, "index.html")
    patched = open(PATCHED, "rb").read()
    refs = sorted(set(re.findall(rb'\./assets/[^"]+', patched)))
    stale = [
        r for r in refs
        if not os.path.exists(os.path.join(SITE, r[2:].decode("utf-8")))
    ]
    if stale or not os.path.exists(index):
        if stale:
            print(f"restaging: {len(stale)} referenced asset(s) absent, e.g. {stale[0].decode()}")
        listing = subprocess.run(
            ["node", os.path.join(ROOT, "tools", "asar.js"), ASAR, "unused", "list", DIST_PREFIX],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        paths = []
        for line in listing.splitlines():
            parts = line.strip().split(None, 1)
            if len(parts) == 2 and parts[1].startswith(DIST_PREFIX):
                paths.append(parts[1])
        for rel in paths:
            target = os.path.join(SITE, rel[len(DIST_PREFIX):])
            if not os.path.exists(target):
                dump(rel, target)
        print(f"staged {len(paths)} dist files -> {SITE}")

    # Always refresh index.html: this is the whole point of the test.
    with open(index, "wb") as dst:
        dst.write(patched)

    html = open(index, encoding="utf-8").read()
    app_js = re.search(r'src="\./assets/(index-[^"]+\.js)"', html)
    vendor_js = re.search(r'href="\./assets/(vendor-[^"]+\.js)"', html)
    for name in (app_js, vendor_js):
        if name and not os.path.exists(os.path.join(SITE, "assets", name.group(1))):
            raise SystemExit(
                f"MISSING asset {name.group(1)} even after restaging; "
                f"delete {SITE} and rerun"
            )
    print(f"index under test: {os.path.getsize(index):,} B  app={app_js.group(1) if app_js else '?'}")


def serve() -> socketserver.TCPServer:
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=SITE, **kwargs)

        def log_message(self, *args):  # noqa: A003
            pass

    socketserver.TCPServer.allow_reuse_address = True
    server = socketserver.TCPServer(("127.0.0.1", PORT), Quiet)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def main() -> int:
    stage()
    server = serve()
    failures: list[str] = []

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=CHROME,
            args=["--autoplay-policy=no-user-gesture-required"],
        )
        page = browser.new_page(viewport={"width": 1280, "height": 820})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        page.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
        page.wait_for_timeout(1500)

        probe = page.evaluate(PROBE_JS)
        print("probe menu:", probe["menu"])
        print("probe mascot:", probe["mascot"])

        # --- 1. booting: every probe must resolve to the cover
        during = page.evaluate(HIT_JS, probe["points"])
        print("during boot:", during)
        for name, got in during.items():
            if got != "cover":
                failures.append(f"{name} visible during boot: {got}")

        # --- 2. the app has to stay reachable underneath
        app = {}
        for _ in range(80):
            page.wait_for_timeout(250)
            app = page.evaluate(
                """() => { const r = document.getElementById('root');
                           return { children: r ? r.childElementCount : -1,
                                    failed: !!document.querySelector('[data-dsh-boot-failed]') }; }"""
            )
            if app["children"] > 0:
                break
        print("app underneath:", app)
        if app["children"] <= 0:
            failures.append(f"app never rendered under the cover: {app}")

        # --- 3. confirm through the splash, then let the exit play out
        frame = page.frames[1] if len(page.frames) > 1 else None
        if frame is None:
            failures.append("splash frame missing")
        else:
            for _ in range(80):
                if frame.evaluate("() => typeof window.__state === 'function'"):
                    break
                page.wait_for_timeout(200)
            # The gate opens at 14.5s; jump there instead of waiting it out.
            frame.evaluate("() => { window.__reset(17.0); window.__freeze(17.0); }")
            page.wait_for_timeout(400)
            box = frame.evaluate(
                """() => { const r = document.getElementById('enter').getBoundingClientRect();
                           return [r.x + r.width / 2, r.y + r.height / 2]; }"""
            )
            # Click through the cover's iframe the way a user would.
            cover_box = page.evaluate(
                """(id) => { const r = document.getElementById(id)
                                  .getBoundingClientRect();
                           return [r.left, r.top]; }""",
                LAYER_ID,
            )
            page.mouse.move(cover_box[0] + box[0], cover_box[1] + box[1])
            page.wait_for_timeout(200)
            page.mouse.click(cover_box[0] + box[0], cover_box[1] + box[1])
            page.wait_for_timeout(500)
            state = frame.evaluate("() => window.__state()")
            print("state after confirm click:", state)
            if state != "exit":
                failures.append(f"confirm did not exit: {state}")
            # exit is 2.8s; the cover then fades for 760ms before unmounting
            page.wait_for_timeout(4200)

        after = page.evaluate(HIT_JS, probe["points"])
        gone = page.evaluate("(id) => !document.getElementById(id)", LAYER_ID)
        print("after confirm:", after, "cover removed:", gone)

        if not gone:
            failures.append("cover still mounted after confirm")
        if after.get("menu_a") != "menu":
            failures.append(f"menu not hittable after confirm: {after.get('menu_a')}")
        if after.get("mascot") != "mascot":
            failures.append(f"mascot not hittable after confirm: {after.get('mascot')}")

        if errors:
            failures.append(f"page errors: {errors[:3]}")

        browser.close()

    server.shutdown()

    print()
    if failures:
        for f in failures:
            print("FAIL", f)
        print("occlusion FAIL")
        return 1
    print("occlusion PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
