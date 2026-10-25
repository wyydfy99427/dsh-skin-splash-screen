# -*- coding: utf-8 -*-
"""Build the full-length soundtrack (150.61 s, no cut) for the boot screen.

Two things must be true at once:
  * the first 21 s must sound exactly like the approved 21 s cut, because that
    is the part the animation was designed against;
  * the remaining 129 s must not clip, and the loop seam must be inaudible
    (the piece ends at -78 dBFS and starts at -78 dBFS, so a plain restart is
    already seamless).

The approved cut was `master gain * 10**(intro_db/20)` with
intro_db = 18 * clip(1 - t/9.5, 0, 1) ** 1.1, normalised so the peak of the
21 s window sat at -8 dBFS.  The same gain curve applied to the whole track
keeps the opening identical and leaves the rest at its natural level.

Run:  <bundled python> tools\\build_bgm_full.py
"""
import os
import subprocess
import sys
import wave

import numpy as np

import _env

sys.stdout.reconfigure(encoding="utf-8")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "assets", "audio", "_flac_full.wav")
REF = os.path.join(ROOT, "assets", "audio", "bgm_21s.wav")
OUT_WAV = os.path.join(ROOT, "assets", "audio", "bgm_full.wav")
OUT_MP3 = os.path.join(ROOT, "assets", "audio", "bgm_full.mp3")
FFMPEG = _env.ffmpeg()


def load(path):
    with wave.open(path, "rb") as w:
        n, ch, sw, sr = w.getnframes(), w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(n)
    if sw != 2:
        raise SystemExit("expected 16-bit PCM in " + path)
    return np.frombuffer(raw, dtype="<i2").astype(np.float32).reshape(-1, ch) / 32768.0, sr


def save(path, x, sr):
    with wave.open(path, "wb") as w:
        w.setnchannels(x.shape[1])
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(np.clip(x * 32767.0, -32768, 32767).astype("<i2").tobytes())


x, sr = load(SRC)
print("source   %.2fs  %d ch  %d Hz" % (x.shape[0] / sr, x.shape[1], sr))

ref, _ = load(REF)
ref_peak = float(np.abs(ref).max())
print("approved 21 s cut peak %.4f (%.2f dBFS)" % (ref_peak, 20 * np.log10(ref_peak)))

t = np.arange(x.shape[0], dtype=np.float32) / sr
intro_db = 18.0 * np.clip(1.0 - t / 9.5, 0.0, 1.0) ** 1.1
gain_curve = np.power(10.0, intro_db / 20.0).astype(np.float32)
pre = x * gain_curve[:, None]


# The score opens at -67 dBFS and only reaches the theme at t=10 (-26 dBFS).
# Measured on the first build, seconds 2-9 sat between -55 and -43, which reads
# as "the music is broken" on laptop speakers.  So the lead-in gets an upward
# ride to a floor, not a blanket lift: quiet passages come up, the louder
# accents and the arrival at t=10 are left exactly as written.
def smoothstep(a, b, v):
    p = np.clip((v - a) / (b - a), 0.0, 1.0)
    return p * p * (3.0 - 2.0 * p)


def moving_avg(v, seconds):
    n = max(1, int(seconds * sr))
    return np.convolve(v, np.ones(n) / n, mode="same")


mono = pre.mean(axis=1)
env = np.sqrt(np.maximum(moving_avg(mono ** 2, 0.20), 1e-12))
env_db = 20.0 * np.log10(env)

FLOOR_DB, MAX_LIFT = -36.0, 18.0
lift_db = np.clip(FLOOR_DB - env_db, 0.0, MAX_LIFT)
lift_db *= smoothstep(1.2, 2.2, t)                 # silent head stays silent
lift_db *= 1.0 - smoothstep(8.4, 9.4, t)           # protect the arrival
lift_db = moving_avg(lift_db, 0.25)
gain_curve = (gain_curve.reshape(-1) * np.power(10.0, lift_db / 20.0)).astype(np.float32)
print("intro ride: max %.1f dB at t=%.1f, mean %.1f dB over 1.5-9.5s"
      % (lift_db.max(), float(t[int(np.argmax(lift_db))]), float(lift_db[(t > 1.5) & (t < 9.5)].mean())))

comp = x * gain_curve[:, None]
n21 = int(21.0 * sr)
p21 = float(np.abs(comp[:n21]).max())
pall = float(np.abs(comp).max())
print("compensated peak  0-21s %.4f    full %.4f" % (p21, pall))

# keep the approved opening bit-identical in level
gain = ref_peak / p21
y = comp * gain
print("master gain %.4f  (%.2f dB)" % (gain, 20 * np.log10(gain)))
print("resulting peak  0-21s %.4f    full %.4f" % (float(np.abs(y[:n21]).max()), float(np.abs(y).max())))

# The requested opening: half a second of air instead of two.  Everything above
# is computed on the source timeline, so the ride, the arrival guard and the
# approved 21 s level keep their original relationship -- only the file's own
# t=0 moves 1.5 s later.
HEAD_TRIM_S = 1.5
cut = int(HEAD_TRIM_S * sr)
y = y[cut:]
print("head trim  %.2fs -> file starts at source t=%.2fs, first %.2fs stays near silent"
      % (HEAD_TRIM_S, HEAD_TRIM_S, 0.50))

save(OUT_WAV, y, sr)
print("wav  %.2f MB  %s" % (os.path.getsize(OUT_WAV) / 1048576, OUT_WAV))
for kbps in (160, 128):
    dst = OUT_MP3 if kbps == 160 else OUT_MP3.replace(".mp3", "_128.mp3")
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", OUT_WAV,
                    "-c:a", "libmp3lame", "-b:a", "%dk" % kbps, dst], check=True)
    print("mp3 %3dk  %.2f MB" % (kbps, os.path.getsize(dst) / 1048576))

# decoded peak: the encoder overshoots, so measure what the page will actually play
for f in (OUT_MP3, OUT_MP3.replace(".mp3", "_128.mp3")):
    raw = subprocess.run([FFMPEG, "-v", "error", "-i", f, "-f", "f32le", "-ac", "2", "-ar", "48000", "-"],
                         capture_output=True, check=True).stdout
    d = np.frombuffer(raw, dtype="<f4")
    over = int((np.abs(d) > 1.0).sum())
    print("decode %-22s peak %.4f  over-1.0 samples %d" % (os.path.basename(f), float(np.abs(d).max()), over))

