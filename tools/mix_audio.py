# -*- coding: utf-8 -*-
"""Mix the 21 s BGM excerpt + the confirm SFX into the demo timeline.

Timeline (must match tools/render_demo.py):
    click at 17.85 s, exit ends 20.65 s, film ends 21.00 s.

BGM: 0..21 s of the source (its own intro is near-silent and swells by 10 s,
which already matches "wireframe draws -> colour blooms"), gain-staged and
faded out under the iris close so the tail does not fight the SFX.

Output: assets/audio/bgm_21s.wav  and  render/demo_audio.wav (mixed, final)
"""
import os, subprocess, sys, wave
import numpy as np

import _env

sys.stdout.reconfigure(encoding="utf-8")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FFMPEG = _env.ffmpeg()
SRC = os.environ.get("BGM_SRC", "")
if not SRC or not os.path.exists(SRC):
    raise SystemExit(
        "set BGM_SRC to the source music file, e.g.\n"
        "  set BGM_SRC=D:\\music\\theme.flac")
OUTDIR = os.path.join(ROOT, "assets", "audio")
SR = 48000
BGM_LEN = 21.0
CLICK = 17.85          # SFX hit
END = 21.0


def decode(path, start=0.0, dur=None):
    cmd = [FFMPEG, "-v", "error", "-ss", "%.4f" % start, "-i", path]
    if dur:
        cmd += ["-t", "%.4f" % dur]
    cmd += ["-ac", "2", "-ar", str(SR), "-f", "f32le", "-"]
    p = subprocess.run(cmd, capture_output=True)
    return np.frombuffer(p.stdout, dtype=np.float32).reshape(-1, 2).astype(np.float64)


def write_wav(path, a):
    a = np.clip(a, -1, 1)
    pcm = (a * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(a.shape[1])
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def main():
    os.makedirs(OUTDIR, exist_ok=True)
    bgm = decode(SRC, 0.0, BGM_LEN)
    n = int(BGM_LEN * SR)
    if len(bgm) < n:
        bgm = np.pad(bgm, ((0, n - len(bgm)), (0, 0)))

    # --- BGM gain staging -------------------------------------------------
    # The source intro is near-silent (-75 dB at 0 s) and only reaches -17 dB
    # around 10 s.  Over our 21 s window its peak sits near -13 dBFS; pull it
    # down so the SFX transient sits clearly above it, then lift the quiet
    # intro in the dB domain so the first seconds are audible but still hushed
    # (a linear +3 dB did nothing — the intro needed +14 dB to register).
    peak = np.abs(bgm).max()
    bgm = bgm / (peak + 1e-12) * 10 ** (-5.0 / 20)      # peak -5 dBFS

    t = np.arange(n) / SR
    intro_db = 18.0 * np.clip(1.0 - t / 9.5, 0, 1) ** 1.1    # +18 dB -> 0 dB by 9.5 s
    bgm *= (10 ** (intro_db / 20))[:, None]

    # fade the tail out from the iris close to the last frame
    fade = np.ones(n)
    f0, f1 = int(19.4 * SR), int(20.95 * SR)
    fade[f0:f1] = np.linspace(1.0, 0.0, f1 - f0) ** 1.4
    fade[f1:] = 0.0
    bgm *= fade[:, None]

    bgm /= np.abs(bgm).max() + 1e-12
    bgm *= 10 ** (-8.0 / 20)
    write_wav(os.path.join(OUTDIR, "bgm_21s.wav"), bgm)

    # --- SFX ---------------------------------------------------------------
    # The user's two complaints pull opposite ways: v1 was "frightening", v3 was
    # "too quiet, no impact".  Raising the SFX peak alone cannot fix that - it
    # drags the master normaliser down and quiets the whole track (measured:
    # mix RMS fell 3.9 dB when the SFX peak went from -6.0 to -3.5 dBFS).
    # Impact is a RATIO, so the real move is to duck the music under the effect.
    # SFX stays at a sane absolute level; a -5.5 dB music dip doubles its
    # relative presence for free.
    sfx = decode(os.path.join(OUTDIR, "confirm.wav"))
    sfx = sfx / (np.abs(sfx).max() + 1e-12) * 10 ** (-6.0 / 20)
    at = int(CLICK * SR)
    seg = min(len(sfx), n - at)

    # duck: full depth for the first 0.55 s (the hit), then ease back over the
    # tail so the piano returns with the light rather than snapping back.
    duck = np.zeros(n)
    d = np.arange(n) - at
    dc = np.clip(d, 0, None) / SR
    duck = np.where(
        d < 0, 0.0,
        np.where(dc < 0.55, 1.0,
                 np.clip(1.0 - (dc - 0.55) / 1.15, 0, 1) ** 1.5))
    duck_gain = 10 ** (-5.5 * duck / 20.0)
    bgm_ducked = bgm * duck_gain[:, None]
    mix = bgm_ducked.copy()
    mix[at:at + seg] += sfx[:seg]

    # --- master -----------------------------------------------------------
    # -4.2 dBFS, not -1.2: AAC at 192 kbit/s overshoots on the dense click
    # transient, and a -1.2 dB master decoded back at 1.39 (>0 dBFS, clipped).
    # Measured peak after AAC per master level: -1.2 -> 1.392, -3.0 -> 1.242,
    # -3.8 -> 1.002, -4.0 -> 0.897.  -4.2 leaves real headroom for the codec.
    mix = np.tanh(mix * 1.02)
    master = 10 ** (-4.2 / 20) / (np.abs(mix).max() + 1e-12)
    mix *= master
    out = os.path.join(ROOT, "render", "demo_audio.wav")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    write_wav(out, mix)

    # Stems for honest verification: the applied master gain is folded into
    # each stem, so a straight RMS comparison between them is meaningful.
    # Comparing separately normalised files measures the normalisation, not
    # the mix - that mistake made a silent region read as -29 dB of "SFX".
    # Both stems span the whole timeline: a full-length sfx stem shorter than
    # the mix would truncate any aligned comparison.
    write_wav(os.path.join(ROOT, "render", "stem_bgm.wav"),
              np.tanh(bgm_ducked * 1.02) * master)
    sfx_full = np.zeros_like(bgm)
    sfx_full[at:at + seg] = sfx[:seg]
    write_wav(os.path.join(ROOT, "render", "stem_sfx.wav"),
              np.tanh(sfx_full * 1.02) * master)

    # --- mp3 copies for the in-page player (wav would bloat boot.html) -----
    bgm_mp3 = os.path.join(OUTDIR, "bgm_21s.mp3")
    sfx_mp3 = os.path.join(OUTDIR, "confirm_pad.mp3")
    for src, dst, bitrate in ((os.path.join(OUTDIR, "bgm_21s.wav"), bgm_mp3, "192k"),
                              (os.path.join(OUTDIR, "confirm.wav"), sfx_mp3, "160k")):
        subprocess.run([FFMPEG, "-v", "error", "-y", "-i", src,
                        "-c:a", "libmp3lame", "-b:a", bitrate, dst], check=True)
    print("\nmp3 bgm %d B  sfx %d B" % (os.path.getsize(bgm_mp3), os.path.getsize(sfx_mp3)))

    # --- report -----------------------------------------------------------
    for name, sig in (("bgm", bgm), ("sfx@click", sfx), ("mix", mix)):
        m = sig.mean(axis=1)
        print("%-10s peak %6.1f dBFS  rms %6.1f dBFS" % (
            name, 20 * np.log10(np.abs(sig).max() + 1e-12),
            20 * np.log10(np.sqrt((m ** 2).mean()) + 1e-12)))
    # section loudness of the finished mix
    print("\nmix RMS by second:")
    for s in range(0, 21):
        seg = mix[s * SR:(s + 1) * SR].mean(axis=1)
        db = 20 * np.log10(np.sqrt((seg ** 2).mean()) + 1e-12)
        bar = "#" * int(np.clip((db + 60) / 2.5, 0, 30))
        print("  %2ds %6.1f dB %s" % (s, db, bar))
    print("\nwrote", out, os.path.getsize(out), "B")


if __name__ == "__main__":
    main()
