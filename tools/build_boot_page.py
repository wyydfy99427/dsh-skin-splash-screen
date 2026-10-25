"""Produce the patched `dsh-web-frontend/dist/index.html` used by the asar swap.

The splash layer is injected immediately after `<body>` and therefore runs
before the app's deferred module scripts, so the Harness never paints first.
It is an opaque full-screen cover: the app keeps booting underneath, but you
cannot see it or touch it until the protocol is confirmed.

Inputs : <root>/boot.html                  (fully inlined splash document)
         <root>/ref/dsh/dist_index_orig.html  (index.html as shipped)
Output : <root>/build/dist_index.html      (patched index.html, utf-8)

Run with the bundled python (stdlib only).
"""

from __future__ import annotations

import base64
import gzip
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPLASH = os.path.join(ROOT, "boot.html")
ORIGINAL = os.path.join(ROOT, "ref", "dsh", "dist_index_orig.html")
OUTPUT = os.path.join(ROOT, "build", "dist_index.html")

LAYER_ID = "dsh-shorekeeper-boot"
FLAG = "dsh-shorekeeper-boot:shown"

SNIPPET = """<body>
    <style>
      #__ID__{position:fixed;inset:0;background:#00020f;z-index:2147483647;
        opacity:1;transition:opacity 760ms cubic-bezier(.4,0,.2,1);}
      #__ID__.leaving{opacity:0;pointer-events:none;}
      #__ID__ iframe{display:block;width:100%;height:100%;border:0;background:#00020f;}
    </style>
    <div id="__ID__"></div>
    <script>
    (function () {
      var B64 = '__PAYLOAD__';
      // Tells the dsh-shorekeeper-boot plugin that this document already owns
      // the boot screen, so its shell.overlay copy stays off.
      window.__DSH_SHOREKEEPER_BOOT__ = true;
      var host = document.getElementById('__ID__');
      try {
        if (window.sessionStorage.getItem('__FLAG__') === '1') { host.remove(); return; }
      } catch (e) { /* storage blocked: show the splash */ }

      function done(err) {
        if (err) console.error('[shorekeeper-boot]', err);
        try { window.sessionStorage.setItem('__FLAG__', '1'); } catch (e) {}
        host.classList.add('leaving');
        setTimeout(function () { host.remove(); }, 780);
      }

      (async function () {
        var bytes = Uint8Array.from(atob(B64), function (c) { return c.charCodeAt(0); });
        var stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
        var html = await new Response(stream).text();
        var frame = document.createElement('iframe');
        frame.title = 'Shorekeeper boot';
        frame.setAttribute('allow', 'autoplay');
        frame.srcdoc = html;
        host.appendChild(frame);
      })().catch(done);

      window.addEventListener('message', function (event) {
        var data = event.data;
        if (data && typeof data === 'object' && data.type === 'dsh-boot-complete') done(null);
      });
    })();
    </script>
"""


def main() -> int:
    splash = open(SPLASH, "rb").read()
    payload = base64.b64encode(gzip.compress(splash, 9)).decode("ascii")

    original = open(ORIGINAL, "r", encoding="utf-8").read()
    if original.count("<body>") != 1:
        print("expected exactly one <body> in the original index.html", file=sys.stderr)
        return 1

    snippet = (
        SNIPPET.replace("__PAYLOAD__", payload)
        .replace("__FLAG__", FLAG)
        .replace("__ID__", LAYER_ID)
    )
    patched = original.replace("<body>", snippet, 1)

    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
    with open(OUTPUT, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(patched)

    size = len(patched.encode("utf-8"))
    print(f"splash   {len(splash):>10,} B")
    print(f"base64   {len(payload):>10,} B")
    print(f"index    {size:>10,} B (was {len(original.encode('utf-8')):,}) -> {OUTPUT}")

    # The cover must exist before the app can paint.  The app bundle is a
    # classic-deferred module script, so a plain inline script at the top of
    # <body> runs first; assert that shape rather than raw byte order.
    body_at = patched.index("<body>")
    layer_at = patched.index(f'<div id="{LAYER_ID}"></div>')
    ok = body_at < layer_at and 'type="module"' not in patched[body_at:layer_at]
    print(f"cover is a classic inline script at the top of <body>: {ok}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
