# -*- coding: utf-8 -*-
"""Can autoplay actually be forced off here?

Playwright launches Chromium with the policy already relaxed, so an ordinary
launch proves nothing.  This tries the strict policy explicitly and reports
whether play() really rejects -- and, if it does, whether the muted-start trick
(play muted, then unmute the element that is already running) still produces
sound without a gesture.
"""
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")

from playwright.sync_api import sync_playwright

import _env

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOOT = "file:///" + os.path.join(ROOT, "boot.html").replace("\\", "/")
CHROME = _env.chrome()

PROBE = """
(async () => {
  const r = {};
  const a = document.createElement('audio');
  a.src = document.getElementById('sndBgm').src;
  a.volume = 1;
  document.body.appendChild(a);
  try { await a.play(); r.unmuted = 'played'; }
  catch (e) { r.unmuted = 'rejected: ' + e.name; }
  a.pause();

  const b = document.createElement('audio');
  b.src = a.src;
  b.muted = true;
  document.body.appendChild(b);
  try { await b.play(); r.muted = 'played'; }
  catch (e) { r.muted = 'rejected: ' + e.name; }
  b.muted = false;
  await new Promise(r2 => setTimeout(r2, 600));
  r.afterUnmute = { paused: b.paused, muted: b.muted, t: b.currentTime };
  r.hasAudioTrack = b.webkitAudioDecodedByteCount !== undefined
      ? 'decoded=' + b.webkitAudioDecodedByteCount : 'unknown';
  b.pause();
  return r;
})()
"""

with sync_playwright() as play:
    for label, args in (
        ("strict policy", ["--autoplay-policy=document-user-activation-required"]),
        ("as launched by playwright", []),
    ):
        b = play.chromium.launch(executable_path=CHROME, args=args)
        pg = b.new_page(viewport={"width": 800, "height": 600})
        pg.goto(BOOT)
        pg.wait_for_function("() => typeof window.__state === 'function'", timeout=30000)
        pg.wait_for_timeout(800)
        out = pg.evaluate(PROBE)
        print(label)
        print("   unmuted play :", out["unmuted"])
        print("   muted   play :", out["muted"])
        print("   after unmute :", out["afterUnmute"], out["hasAudioTrack"])
        b.close()
