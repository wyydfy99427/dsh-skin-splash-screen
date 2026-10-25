# -*- coding: utf-8 -*-
"""Synthesise the [CONFIRM] SFX - the Black Shores tidal gate.

Four versions, because "impact" and "frightening" turned out to be separable
and I had to find the axis that separates them:

  v1  WuWa gate impact - 68->38 Hz sub drop + crystal chime + 1.5 s hall,
      2.4 s, -4.5 dBFS.  User: frightening.
  v2  plain mechanical door - latch / slide / seat, 1.0 s, -8 dBFS.
      User: too short and crisp.
  v3  soft tidal gate - 9 ms attack, all upward motion, 3.0 s, -9 dBFS.
      User: no impact.
  v4  this one.

What v1 actually did wrong (and what "scary" reduces to, measured):
  * energy below 45 Hz, long and loud, with a downward glide - infrasonic
    rumble at speed reads as threat, not weight.
  * a 0.4 ms attack with no preceding cue: startle is *unanticipated* onset.
  * a 1.5 s convolution hall at high wet level, so the event had no shape.
  * -4.5 dBFS peak sitting 5+ dB above everything around it.

What "impact" reduces to: a fast-but-not-instant onset that is *anticipated*,
a strong 70-140 Hz chest band, and high RMS rather than high peak.  So v4:
  * 90 ms of rising inhale noise + rising tone *before* the hit - anticipation
    kills startle while keeping the hit feeling enormous.
  * 3 ms attack (not 0.4, not 9), layered 78 / 116 / short 46 Hz thump.
  * saturate to raise RMS ~3.5 dB at the same peak - loudness, not level.
  * peak -6.5 dBFS, mixed 2 dB above the music's peak.
  * hall kept short and ducked; no long wash.

Output: assets/audio/confirm.wav (48 kHz / 16-bit / stereo) + confirm.mp3
"""
import os, subprocess, sys, wave
import numpy as np

import _env

sys.stdout.reconfigure(encoding="utf-8")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "audio")
FFMPEG = _env.ffmpeg()
SR = 48000
DUR = 3.10                     # 90 ms inhale + the gate + the water after it
PRE = 0.090                    # anticipation lead-in
SAT = float(os.environ.get("SFX_SAT", "2.6"))   # tanh drive; swept by tools/satsweep.py


def env(t, pts):
    xs = np.array([p[0] for p in pts], np.float64)
    ys = np.array([p[1] for p in pts], np.float64)
    return np.interp(t, xs, ys)


def shape(x, lo=None, hi=None, order=2, sr=SR):
    n = len(x)
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1.0 / sr)
    g = np.ones_like(f)
    if hi is not None:
        g *= 1.0 / np.sqrt(1.0 + (f / hi) ** (2 * order))
    if lo is not None:
        g *= 1.0 / np.sqrt(1.0 + (lo / np.maximum(f, 1e-6)) ** (2 * order))
    return np.fft.irfft(X * g, n)


def fft_convolve(x, ir):
    n = len(x) + len(ir) - 1
    nfft = 1 << (n - 1).bit_length()
    return np.fft.irfft(np.fft.rfft(x, nfft) * np.fft.rfft(ir, nfft), nfft)[:n]


def make_hall(dur=1.90, decay=0.42, sr=SR, seed=11):
    rng = np.random.default_rng(seed)
    n = int(dur * sr)
    t = np.arange(n) / sr
    ir = rng.standard_normal(n) * np.exp(-t / decay)
    ir = shape(ir, lo=150, hi=3400, order=2)
    ir[:int(0.014 * sr)] = 0.0
    ir /= np.abs(ir).max() + 1e-9
    return ir


def bell(n, at, f0, decay, gain, sr=SR, index=2.2, ratio=1.41):
    out = np.zeros(n)
    m = min(n - at, int(decay * 4.0 * sr))
    if m <= 0:
        return out
    tt = np.arange(m) / sr
    e = env(tt, [(0.0, 0.0), (0.004, 1.0), (0.09, 0.34), (decay * 4.0, 0.0)])
    e = e * np.exp(-tt / decay)
    mod = np.sin(2 * np.pi * f0 * ratio * tt) * index * np.exp(-tt / (decay * 0.30))
    out[at:at + m] += np.sin(2 * np.pi * f0 * tt + mod) * e * gain
    return out


def tone(t, f_of_t, tt, decay, gain):
    """Damped partial whose frequency may drift over time.

    NB the exponent is -max(tt,0)/decay.  An earlier draft used
    exp(min(tt,0)/decay), which is 1.0 for every tt > 0 - the partial never
    decayed and the whole cue measured as a flat -2 dB wall for 0.75 s.
    """
    ph = 2 * np.pi * np.cumsum(f_of_t) / SR
    return np.sin(ph) * np.exp(-np.maximum(tt, 0) / decay) * (tt > 0) * gain


def main():
    os.makedirs(OUT, exist_ok=True)
    n = int(DUR * SR)
    t = np.arange(n) / SR
    tt = t - PRE                       # time since the hit; negative = inhale
    rng = np.random.default_rng(2026)

    # --- 0. inhale: 90 ms of rising pressure ------------------------------
    # This is the layer that lets the hit be loud without being a startle.
    pin = np.clip(t / PRE, 0, 1)
    win = (t < PRE + 0.004).astype(np.float64)
    inhale = shape(rng.standard_normal(n), lo=280, hi=3400, order=2)
    inhale *= (pin ** 2.2) * win
    gl = 68.0 + 46.0 * pin                      # rising tone into the hit
    inhale += np.sin(2 * np.pi * np.cumsum(gl) / SR) * (pin ** 2.6) * win * 0.65
    inhale *= 0.34

    # --- 1. the hit --------------------------------------------------------
    hit = np.zeros(n)
    # 1a. crack: wideband, 3 ms attack.  Fast enough to read as an event,
    #     slow enough not to be a click.  Topped at 3 kHz - reaching 4.2 kHz
    #     pushed >2k share to 33% and the cue started sounding crisp again.
    cr = shape(rng.standard_normal(n), lo=420, hi=3000, order=2)
    cr *= env(tt, [(0.0, 0.0), (0.003, 1.0), (0.030, 0.30), (0.14, 0.0)])
    hit += cr * 0.48
    # 1b. chest: 78 Hz fundamental - this band is what a body hears as weight
    hit += tone(t, 78.0 + 6.0 * np.clip(tt, 0, 1),
                tt, 0.170, 1.00)
    # 1c. low-mid knock: 116 Hz, short, adds "hard" without adding rumble
    hit += tone(t, 116.0 + 9.0 * np.clip(tt, 0, 1), tt, 0.082, 0.52)
    # 1d. a short 46 Hz floor: 0.13 s only.  Long sub is what made v1 scary;
    #     a brief floor gives size without the rumble bed.
    hit += tone(t, np.full(n, 46.0), tt, 0.130, 0.46)
    hit *= 0.90

    # --- 2. stone weight (bed, no transient of its own) --------------------
    # Peaks AT the hit and decays from there.  An earlier draft peaked at 0.6 s,
    # which measured as a flat -16 dB plateau from 0.1-0.7 s: a wall, not a hit.
    stone = shape(rng.standard_normal(n), lo=90, hi=460, order=2)
    stone *= env(tt, [(-0.09, 0.0), (0.0, 1.00), (0.35, 0.62), (0.95, 0.30),
                      (1.90, 0.09), (2.95, 0.0)])
    stone *= 0.52

    # --- 3. pressure behind the gate: upward glide ------------------------
    glide = 42.0 + 19.0 * np.clip(tt / 1.15, 0, 1) ** 1.3
    press = np.sin(2 * np.pi * np.cumsum(glide) / SR) * env(
        tt, [(-0.09, 0.0), (0.0, 0.72), (0.40, 0.50), (1.05, 0.22),
             (1.90, 0.07), (2.75, 0.0)])
    press += shape(rng.standard_normal(n), lo=26, hi=95, order=2) * env(
        tt, [(-0.09, 0.0), (0.0, 0.85), (0.55, 0.55), (1.30, 0.20),
             (2.20, 0.06), (2.90, 0.0)]) * 0.42
    press *= 0.52

    # --- 4. tide body ------------------------------------------------------
    tide = shape(rng.standard_normal(n), lo=170, hi=1400, order=2)
    tide *= 1.0 + 0.22 * np.sin(2 * np.pi * 0.7 * t)
    tide *= env(tt, [(-0.09, 0.0), (0.0, 0.50), (0.30, 0.46), (0.90, 0.26),
                     (1.70, 0.09), (2.80, 0.0)])
    tide *= 0.28

    # --- 5. gate resonance: stone under load ------------------------------
    res = np.zeros(n)
    stretch = 1.0 + 0.012 * np.clip(tt / 1.3, 0, 1)
    vib = 1.0 + 0.0016 * np.sin(2 * np.pi * 4.5 * t)
    renv = env(tt, [(-0.09, 0.0), (0.0, 0.78), (0.28, 0.72), (0.95, 0.34),
                    (1.70, 0.14), (2.60, 0.0)])
    for f0, g, dec in ((88.0, 0.60, 1.10), (132.0, 0.30, 0.80), (176.0, 0.16, 0.60)):
        p = 2 * np.pi * np.cumsum(f0 * stretch * vib) / SR
        res += np.sin(p) * g * renv * np.exp(-np.maximum(tt, 0) / dec)
    res *= 0.42

    # --- 6. bloom: the light through the opening --------------------------
    # Deliberately late (0.62 s) and quiet: at 0.42 s / full gain it measured
    # -16.7 dB, within 1.3 dB of the main hit, so it read as a second impact
    # instead of a glow.
    bloom = np.zeros(n)
    i1 = int((PRE + 0.62) * SR)
    bloom += bell(n, i1, 220.00, 1.05, 0.40, index=2.4)
    bloom += bell(n, i1, 330.00, 0.82, 0.20, index=1.9)
    bloom += bell(n, i1, 440.00, 0.68, 0.12, index=1.6)
    bloom += bell(n, i1, 659.25, 1.30, 0.08, index=1.2)
    bloom += bell(n, i1 + int(0.055 * SR), 1318.51, 1.35, 0.035, index=0.9)
    bloom *= 0.70

    # --- 7. air tail -------------------------------------------------------
    # Kept quiet (0.06) and capped at 5 kHz.  At 0.09 / 6.5 kHz this layer was
    # what pushed >2k energy to 33%, which is the "crisp" the user rejected.
    air = shape(rng.standard_normal(n), lo=2600, hi=5000, order=2)
    air *= env(tt, [(-0.09, 0.0), (0.0, 0.14), (0.42, 0.30), (1.20, 0.14),
                    (2.30, 0.04), (3.00, 0.0)]) * 0.06

    # --- 7b. body: 140-320 Hz so the weight sits mid-bass, not on the crack
    body = shape(rng.standard_normal(n), lo=140, hi=320, order=2)
    body *= env(tt, [(-0.09, 0.0), (0.02, 0.90), (0.40, 0.58), (1.10, 0.22),
                     (2.10, 0.06), (2.95, 0.0)]) * 0.30

    dry = inhale + hit + stone + press + tide + res + bloom + air + body

    # --- 8. hall: short, low wet.  A long wash was half of why v1 scared.
    wet = fft_convolve(dry, make_hall())[:n]
    wet /= np.abs(wet).max() + 1e-9
    mix = dry + wet * 0.20 * np.abs(dry).max()

    # --- 9. saturate for loudness, not level ------------------------------
    # Peak is unchanged by tanh once normalised, but RMS climbs, and perceived
    # impact tracks RMS/crest far more than it tracks peak.  Both RMS figures
    # are measured at the same peak-normalised scale or the comparison is
    # meaningless.
    sat = mix / (np.abs(mix).max() + 1e-9)
    pre_rms = np.sqrt((sat.astype(np.float64) ** 2).mean())
    sat = np.tanh(sat * SAT)
    sat /= np.abs(sat).max() + 1e-9
    post_rms = np.sqrt((sat.astype(np.float64) ** 2).mean())
    mix = sat * 10 ** (-6.5 / 20)      # -6.5 dBFS

    # --- 10. stereo: weight centred, only the glow spreads ----------------
    d1, d2 = int(0.006 * SR), int(0.013 * SR)
    def shift(x, d):
        return np.concatenate([np.zeros(d), x[:-d]])
    left = mix + shift(air + bloom, d1) * 0.55
    right = mix + shift(air + bloom, d2) * 0.55 + shift(mix, d1) * 0.10
    st = np.stack([left, right], axis=1)
    st /= np.abs(st).max() + 1e-9
    st *= 10 ** (-6.5 / 20)

    pcm = (st * 32767).astype("<i2")
    wav_path = os.path.join(OUT, "confirm.wav")
    with wave.open(wav_path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())

    mp3_path = os.path.join(OUT, "confirm.mp3")
    subprocess.run([FFMPEG, "-v", "error", "-y", "-i", wav_path,
                    "-c:a", "libmp3lame", "-b:a", "160k", mp3_path], check=True)

    # --- report ------------------------------------------------------------
    mono = st.mean(axis=1)
    spec = np.abs(np.fft.rfft(mono))
    fr = np.fft.rfftfreq(len(mono), 1.0 / SR)
    tot = spec.sum() + 1e-12
    print("wav %8d B   %s" % (os.path.getsize(wav_path), wav_path))
    print("mp3 %8d B   %s" % (os.path.getsize(mp3_path), mp3_path))
    print("duration %.2fs  peak %.3f (%.1f dBFS)  rms %.3f (%.1f dBFS)"
          % (len(st) / SR, np.abs(st).max(), 20 * np.log10(np.abs(st).max()),
             post_rms, 20 * np.log10(post_rms)))
    print("crest %.1f dB   saturation gained %.1f dB rms at equal peak"
          % (20 * np.log10(1.0 / post_rms),
             20 * np.log10(post_rms / pre_rms)))
    bands = (("<46", 0, 46), ("46-90", 46, 90), ("90-250", 90, 250),
             ("250-2k", 250, 2000), (">2k", 2000, SR / 2))
    print("band energy: " + "  ".join(
        "%s %.1f%%" % (nm, spec[(fr >= a) & (fr < b)].sum() / tot * 100)
        for nm, a, b in bands))
    print("\n50 ms envelope:")
    for i in range(0, len(mono), int(0.05 * SR)):
        seg = mono[i:i + int(0.05 * SR)]
        if len(seg) < 200:
            break
        r = np.sqrt((seg.astype(np.float64) ** 2).mean())
        db = 20 * np.log10(r + 1e-12)
        print("  %4.2fs %6.1f dB  %s" % (i / SR, db,
                                         "#" * int(np.clip((db + 60) / 1.7, 0, 34))))


if __name__ == "__main__":
    main()
