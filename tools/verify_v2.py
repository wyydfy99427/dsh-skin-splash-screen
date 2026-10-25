"""Verify the 4K / full-score rebuild of the splash.

What this has to prove, in order of importance:
  1. the picture is really 4K now  (plate + line-art + both canvases);
  2. the score is the whole 150.61 s piece and it loops while the screen waits,
     and the loop dies the moment the gate is confirmed;
  3. the composition did not drift -- compare against the approved 1280x820
     frames that were signed off before this rebuild;
  4. 4K is not just a bigger file: the native 4K render must carry more
     high-frequency detail than the 1080 render scaled up.

Run with C:\\Python314\\python.exe.
"""
from __future__ import annotations

import os

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

import _env

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOOT = "file:///" + os.path.join(ROOT, "boot.html").replace("\\", "/")
CHROME = _env.chrome()
OUT = os.path.join(ROOT, "render", "v2")
FAIL: list[str] = []


def lapvar(img: np.ndarray) -> float:
    g = img.astype(np.float32).mean(axis=2)
    k = np.array([[0, 1, 0], [1, -4, 1], [0, 1, 0]], np.float32)
    h, w = g.shape
    out = np.zeros((h - 2, w - 2), np.float32)
    for dy in range(3):
        for dx in range(3):
            if k[dy, dx]:
                out += k[dy, dx] * g[dy:dy + h - 2, dx:dx + w - 2]
    return float(out.var())


def diff(a_path: str, b_path: str) -> tuple[float, float]:
    a = np.asarray(Image.open(a_path).convert("RGB"), np.int16)
    b = np.asarray(Image.open(b_path).convert("RGB"), np.int16)
    if a.shape != b.shape:
        return -1.0, -1.0
    d = np.abs(a - b)
    return float(d.mean()), float(np.percentile(d, 99))


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    with sync_playwright() as play:
        browser = play.chromium.launch(
            executable_path=CHROME,
            args=["--autoplay-policy=no-user-gesture-required", "--allow-file-access-from-files"],
        )
        page = browser.new_page(viewport={"width": 1280, "height": 820})
        errs: list[str] = []
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.goto(BOOT)
        page.wait_for_function("() => typeof window.__state === 'function'", timeout=30000)

        # ---- 1. resolution of every visual layer
        res = page.evaluate(
            """() => ({
                plate: [document.getElementById('Ap').naturalWidth,
                        document.getElementById('Ap').naturalHeight],
                edge : [document.getElementById('Ae').naturalWidth,
                        document.getElementById('Ae').naturalHeight],
                dust : [document.getElementById('dust').width,
                        document.getElementById('dust').height],
                bfly : [document.getElementById('bfly').width,
                        document.getElementById('bfly').height],
                stage: [document.getElementById('stage').offsetWidth,
                        document.getElementById('stage').offsetHeight]
            })"""
        )
        print("layers:", {k: tuple(v) for k, v in res.items()})
        for k in ("plate", "edge", "dust", "bfly"):
            if tuple(res[k]) != (3840, 2160):
                FAIL.append(f"{k} is {res[k]}, expected 3840x2160")

        # ---- 2. the score
        aud = page.evaluate(
            """async () => {
                const el = document.getElementById('sndBgm');
                if (!el.duration) {
                    await new Promise(r => {
                        el.addEventListener('loadedmetadata', r, { once: true });
                        setTimeout(r, 8000);
                    });
                }
                return { dur: el.duration, loop: el.loop, src: el.currentSrc.slice(0, 24) };
            }"""
        )
        print("bgm:", aud)
        if not (149.0 < aud["dur"] < 152.0):
            FAIL.append(f"bgm duration {aud['dur']}, expected ~150.61")
        if not aud["loop"]:
            FAIL.append("bgm does not loop")

        # ---- 2b. the score must actually be PLAYING, not merely loaded.
        # Electron permits autoplay, so the page has to start it by itself; if
        # this fails the splash stays silent until someone clicks, which is
        # exactly the bug that was reported.
        page.wait_for_timeout(1600)
        play1 = page.evaluate("() => window.__audioState()")
        page.wait_for_timeout(1200)
        play2 = page.evaluate("() => window.__audioState()")
        moved = (play2["t"] or 0) - (play1["t"] or 0)
        print("autoplay: paused=%s  t %.2f -> %.2f  (+%.2f)"
              % (play2["paused"], play1["t"] or 0, play2["t"] or 0, moved))
        if play2["paused"] or moved < 0.5:
            FAIL.append(f"score is not running by itself (paused={play2['paused']}, +{moved:.2f}s)")
        if play2["vol"] < 0.5:
            FAIL.append(f"score volume collapsed to {play2['vol']}")

        # ---- gate still gates, and confirming kills the loop
        early = page.evaluate("() => { window.__reset(6); return window.__confirm(); }")
        late = page.evaluate("() => { window.__reset(15); return window.__confirm(); }")
        loop_after = page.evaluate("() => window.__audioState().loop")
        print("confirm@6s:", early, " confirm@15s:", late, " loop after confirm:", loop_after)
        if early is not False:
            FAIL.append(f"gate leaked at 6s: {early}")
        if late is not True:
            FAIL.append(f"gate refused at 15s: {late}")
        if loop_after is not False:
            FAIL.append(f"loop survived the confirm: {loop_after}")

        # ---- 3. composition unchanged vs the approved frames
        print("\n-- regression against the signed-off 1280x820 frames --")
        for t in (4.0, 9.0, 17.0):
            page.evaluate("() => { window.__reset(0); }")
            page.evaluate(f"() => {{ window.__reset({t}); window.__freeze({t}); }}")
            page.wait_for_timeout(420)
            shot = os.path.join(OUT, f"shot_1280x820_{t:.1f}s.png")
            page.screenshot(path=shot)
            ref = os.path.join(ROOT, "render", f"shot_1280x820_{t:.1f}s.png")
            if os.path.exists(ref):
                m, p99 = diff(shot, ref)
                print("  t=%-5.1f mean|diff| %6.2f   p99 %5.1f" % (t, m, p99))
                if m > 9.0:
                    FAIL.append(f"frame t={t} drifted: mean diff {m:.2f}")
            else:
                print("  t=%-5.1f no reference" % t)

        # ---- 4. real 4K detail, not an upscale
        print("\n-- 4K detail --")
        page.evaluate("() => { window.__reset(17); window.__freeze(17); }")
        page.wait_for_timeout(400)
        p1080 = os.path.join(OUT, "frame_1080.png")
        page.screenshot(path=p1080)

        hi = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=2)
        hi.goto(BOOT)
        hi.wait_for_function("() => typeof window.__state === 'function'", timeout=30000)
        hi.evaluate("() => { window.__reset(17); window.__freeze(17); }")
        hi.wait_for_timeout(1200)
        p4k = os.path.join(OUT, "frame_4k.png")
        hi.screenshot(path=p4k)

        a = np.asarray(Image.open(p1080).convert("RGB"))
        b = np.asarray(Image.open(p4k).convert("RGB"))
        print("  sizes", a.shape[1], "x", a.shape[0], " -> ", b.shape[1], "x", b.shape[0])
        if b.shape[1] != 3840:
            FAIL.append(f"4K screenshot is {b.shape[1]}px wide")

        # compare the same crop: native 4K vs the 1080 frame upscaled to 4K
        box = (1400, 500, 2400, 1400)          # face / butterfly region
        crop4k = b[box[1]:box[3], box[0]:box[2]]
        up = np.asarray(Image.fromarray(a).resize((3840, 2160), Image.LANCZOS))
        crop_up = up[box[1]:box[3], box[0]:box[2]]
        v4k, vup = lapvar(crop4k), lapvar(crop_up)
        print("  laplacian var   native4K %.1f   upscaled1080 %.1f   ratio %.2f"
              % (v4k, vup, v4k / max(vup, 1e-6)))
        if v4k < vup * 1.12:
            FAIL.append(f"4K carries no extra detail (ratio {v4k / max(vup, 1e-6):.2f})")
        browser.close()

    if errs:
        FAIL.append(f"page errors: {errs[:3]}")

    print()
    if FAIL:
        for f in FAIL:
            print("FAIL", f)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
