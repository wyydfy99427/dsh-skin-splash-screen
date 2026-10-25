# -*- coding: utf-8 -*-
"""Sweep SFX_SAT: how much audible weight can we get for free.

The user's two complaints pull in opposite directions - "too quiet, no impact"
vs "too loud, frightening".  Peak level alone cannot separate them: raising
it makes the whole cue louder (and drags the master normaliser down, quieting
the music).  Saturation raises RMS at a FIXED peak, so it buys impact without
raising level - up to the point where the cue turns into a wall.

Reported per drive value: RMS at equal peak, crest factor, and the plateau
test (RMS at 0.10 s minus RMS at 0.60 s - a real hit must fall).
"""
import os, subprocess, sys
import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.environ.get("PYTHON", sys.executable)
SR = 48000


def rms_db(x):
    return 20 * np.log10(np.sqrt((np.asarray(x, np.float64) ** 2).mean()) + 1e-12)


def win_db(x, a, b):
    return rms_db(x[int(a * SR):int(b * SR)])


print(" drive   peakdBFS   rmsdBFS   crest   hit(0.06-0.18)  0.60-0.72  fall")
print(" " + "-" * 74)
for sat in ("1.0", "1.7", "2.4", "3.2", "4.2"):
    env = dict(os.environ, SFX_SAT=sat)
    subprocess.run([PY, os.path.join(ROOT, "tools", "make_sfx.py")],
                   env=env, check=True, capture_output=True)
    wav = os.path.join(ROOT, "assets", "audio", "confirm.wav")
    import wave
    with wave.open(wav, "rb") as w:
        n = w.getnframes()
        data = np.frombuffer(w.readframes(n), dtype="<i2").astype(np.float64).reshape(-1, 2) / 32767.0
    mono = data.mean(axis=1)
    peak = np.abs(data).max()
    rms = rms_db(mono)
    crest = 20 * np.log10(peak) - rms
    hit = win_db(mono, 0.06, 0.18)
    late = win_db(mono, 0.60, 0.72)
    print(" %5s  %8.2f  %8.2f  %5.1f  %14.2f  %9.2f  %5.2f"
          % (sat, 20 * np.log10(peak), rms, crest, hit, late, hit - late))
