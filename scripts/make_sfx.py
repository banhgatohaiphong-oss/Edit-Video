#!/usr/bin/env python3
"""Generate the small royalty-free SFX set used by this skill (synthesized, no licence needed).

  python3 make_sfx.py --out assets/sfx

whoosh  : soft airy sweep - the ONE light hook at the start of each subtitle sentence
pop     : soft low pop, layered very quietly under the whoosh (optional)
swish   : short bright sweep - scene transition
ting    : short bell - scene transition
sparkle : light glitter - scene transition / cheerful behind-the-scenes accent
Never use click: the owner rejected a click on every word.
"""
import argparse, os
import numpy as np, soundfile as sf
from scipy import signal as ss

SR = 48000


def build():
    rng = np.random.default_rng(7)

    def env(n, a=0.005, d=None):
        t = np.arange(n) / SR; e = np.minimum(1, t / a)
        return e * (np.exp(-t / d) if d else 1)

    def norm(x, pk):
        return x / np.abs(x).max() * 10 ** (pk / 20)

    def sweep_noise(dur, f0, f1, q=2.0):
        n = int(dur * SR); x = rng.standard_normal(n); out = np.zeros(n); blk = 512; zi = None
        for i in range(0, n, blk):
            f = f0 * (f1 / f0) ** (i / n)
            b, a = ss.butter(2, [f / (1 + 1 / q) / (SR / 2), min(0.99, f * (1 + 1 / q) / (SR / 2))], "band")
            if zi is None:
                zi = ss.lfilter_zi(b, a) * 0
            out[i:i + blk], zi = ss.lfilter(b, a, x[i:i + blk], zi=zi)
        t = np.linspace(0, 1, n); return out * np.sin(np.pi * t) ** 1.5

    S = {}
    S["whoosh"] = norm(sweep_noise(0.5, 300, 2500, 1.5), -14)
    S["swish"] = norm(sweep_noise(0.28, 2500, 7000, 2.5) * np.linspace(0.3, 1, int(0.28 * SR)), -16)
    n = int(0.9 * SR); t = np.arange(n) / SR
    S["ting"] = norm((np.sin(2 * np.pi * 1975 * t) + 0.45 * np.sin(2 * np.pi * 3951 * t) + 0.2 * np.sin(2 * np.pi * 5925 * t)) * env(n, 0.002, 0.22), -18)
    n = int(0.12 * SR); t = np.arange(n) / SR; f = 650 * np.exp(-t * 25) + 140
    S["pop"] = norm(np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.001, 0.035), -13)
    n = int(0.8 * SR); x = np.zeros(n)
    for k in range(9):
        st = int(k * 0.07 * SR + rng.integers(0, 1500)); fr = rng.uniform(2600, 5200); m = int(0.25 * SR); tt = np.arange(m) / SR
        seg = np.sin(2 * np.pi * fr * tt) * np.exp(-tt / 0.05) * (0.9 ** k); x[st:st + m] += seg[:n - st]
    S["sparkle"] = norm(x, -19)
    return S


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="assets/sfx")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for k, v in build().items():
        p = os.path.join(a.out, "sfx_%s.wav" % k)
        sf.write(p, np.stack([v, v], 1), SR, subtype="PCM_16"); print("wrote", p)


if __name__ == "__main__":
    main()
