#!/usr/bin/env python3
"""Step 5 + 7: dialogue (+ optional cut remap), ducked background music, one light hook per subtitle sentence,
varied scene-transition sounds, then compress + limit + master to about -11 LUFS.

  python3 audio.py --work work/ --caps work/caps.json --config config.yaml [--dialogue work/a48.wav]
                   [--cutmap cutmap.json] [--music path/to/music.mp3] [--no-music]

Inputs (in --work unless given): a48.wav = source audio at 48 kHz (prepare.py audio).
cutmap.json (optional, when the source was re-cut from a master timeline): {"cuts":[t1,t2,..], "offs":[o0,o1,..]}
  segment k of the new timeline [cuts[k-1], cuts[k]) is taken from master time + offs[k].
Outputs: dia.wav, music_bed.wav, fx.wav, mix.wav, master.wav, hooks.json (hook times), transitions.json.

Music level: the bed sits ~8 dB under speech while people talk (audio.music_under_speech_db) and lifts by
audio.music_pause_lift_db in pauses. Hooks: exactly one per caption with "sent": true (descriptive silent-stretch
captions get none), placed so the sound peaks at subtitle start - 0.03 s. Transition sounds cycle through
audio.transition_sounds so no two consecutive cuts use the same sound.
"""
import argparse, json, os, subprocess, sys
import numpy as np
from scipy.signal import resample_poly
from scipy.ndimage import minimum_filter1d, uniform_filter1d
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_config, resolve, read_audio, write_audio, SR

import pyloudnorm as pyln
meter = pyln.Meter(SR)


def loop_to(m, need, xf_s):
    XF = int(xf_s * SR)
    m0 = m.copy()
    while len(m) < need:
        if len(m) <= XF or len(m0) <= XF:
            m = np.concatenate([m, m0]); continue
        t = np.linspace(0, np.pi / 2, XF)[:, None]
        m = np.concatenate([m[:-XF], m[-XF:] * np.cos(t) + m0[:XF] * np.sin(t), m0[XF:]])
    return m[:need]


def speech_activity(dia):
    e = np.sqrt(uniform_filter1d(dia.mean(1) ** 2, int(0.05 * SR))); edb = 20 * np.log10(e + 1e-9)
    thr = np.percentile(edb, 90) - 22
    act = (edb > thr).astype(float)
    # smooth: close short gaps, soften edges
    act = uniform_filter1d(act, int(0.25 * SR))
    act = uniform_filter1d(np.clip(act * 1.5, 0, 1), int(0.15 * SR))
    return np.clip(act, 0, 1)


def limit(x, ceil_db):
    c = 10 ** (ceil_db / 20); u = resample_poly(x, 4, 1, axis=0); p = np.abs(u).max(1)
    need = np.minimum(1.0, c / np.maximum(p, 1e-12)); la = int(0.003 * 4 * SR); rel = int(0.08 * 4 * SR)
    g = minimum_filter1d(need, size=2 * la + 1); g = uniform_filter1d(g, size=rel)
    g = np.minimum(g, minimum_filter1d(need, size=rel // 2 + 1)); g = uniform_filter1d(g, size=la)
    gd = g[:len(x) * 4].reshape(-1, 4).min(1)
    return x * gd[:, None]


def rms_db(x):
    return 10 * np.log10(np.mean(x ** 2) + 1e-12)


def add(dst, snd, at_s, gain):
    i = int(round(at_s * SR))
    if i >= len(dst):
        return
    if i < 0:
        snd = snd[-i:]; i = 0
    L = min(len(snd), len(dst) - i)
    dst[i:i + L] += snd[:L] * gain


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", default="work")
    ap.add_argument("--caps", default=None, help="caps.json (default <work>/caps.json)")
    ap.add_argument("--config", default=None)
    ap.add_argument("--dialogue", default=None, help="dialogue audio (default <work>/a48.wav)")
    ap.add_argument("--cutmap", default=None)
    ap.add_argument("--music", default=None, help="overrides audio.music in the config")
    ap.add_argument("--no-music", action="store_true")
    ap.add_argument("--cuts", default=None, help="cuts.json for automatic transition sounds (if audio.transitions is empty)")
    ap.add_argument("--target-lufs", type=float, default=None)
    a = ap.parse_args()
    cfg = load_config(a.config); A = cfg["audio"]
    W = a.work; os.makedirs(W, exist_ok=True)
    caps = json.load(open(a.caps or os.path.join(W, "caps.json"), encoding="utf8"))

    src = read_audio(a.dialogue or os.path.join(W, "a48.wav")); N = len(src)
    if a.cutmap:
        M = json.load(open(a.cutmap)); cuts = M["cuts"]; offs = M["offs"]
        bounds = [0] + [int(round(c * SR)) for c in cuts] + [N]
        dia = np.zeros((N, 2)); X = int(0.006 * SR)
        for k in range(len(bounds) - 1):
            s, b = bounds[k], bounds[k + 1]; o = int(round(offs[k] * SR))
            seg = src[s + o:b + o]; L = len(seg); dia[s:s + L] = seg
            if k > 0:
                r = np.linspace(0, 1, X)[:, None]; dia[s:s + X] *= r; dia[s - X:s] *= r[::-1]
    else:
        dia = src.copy()
    act = speech_activity(dia)
    spk = act > 0.5
    Lv = meter.integrated_loudness(dia[spk] if spk.any() else dia)

    # ---- music bed
    mu = np.zeros((N, 2))
    music = None if a.no_music else (a.music or resolve(cfg, A.get("music")))
    if music:
        m0 = read_audio(music)
        mu = loop_to(m0, N, A["loop_crossfade_s"])
        fi = int(A["music_fade_in_s"] * SR); fo = int(A["music_fade_out_s"] * SR)
        if fi > 0: mu[:fi] *= np.linspace(0, 1, fi)[:, None]
        if fo > 0: mu[-fo:] *= np.linspace(1, 0, fo)[:, None]
        Lm = meter.integrated_loudness(m0)
        gdb = A["music_under_speech_db"] + A["music_pause_lift_db"] * (1 - act)
        mu *= 10 ** ((Lv - Lm + gdb) / 20)[:, None]
    else:
        print("NOTE: no music supplied (audio.music); mixing dialogue + SFX only")

    # ---- hooks: one light whoosh per subtitle sentence
    fx = np.zeros((N, 2)); hooks = []; last = -9.0
    hs = [resolve(cfg, p) for p in A.get("hook_sounds", [])]
    if not hs:
        d = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "sfx")
        hs = [os.path.join(d, "sfx_whoosh.wav")] + ([os.path.join(d, "sfx_pop.wav")] if A.get("hook_pop", True) else [])
        hs = [p for p in hs if os.path.exists(p)]
    if hs:
        wh = read_audio(hs[0]); pk = float(np.argmax(np.abs(wh).max(1))) / SR
        gw = 10 ** ((Lv - A["hook_under_speech_db"] - meter.integrated_loudness(np.tile(wh, (3, 1)))) / 20)
        pop = read_audio(hs[1]) if len(hs) > 1 else None
        gp = gw * np.abs(wh).max() / np.abs(pop).max() * 10 ** (-5 / 20) if pop is not None else 0
        for c in caps:
            if not c.get("sent") or c.get("desc"):
                continue
            if c["s"] - last < A["hook_min_gap_s"]:
                continue
            hooks.append(round(c["s"], 3)); last = c["s"]
            add(fx, wh, c["s"] - 0.03 - pk, gw)
            if pop is not None:
                add(fx, pop, c["s"] - 0.03, gp)
    json.dump(hooks, open(os.path.join(W, "hooks.json"), "w"))

    # ---- transition sounds: vary them
    trans = list(A.get("transitions", []))
    if not trans and a.cuts and A.get("transition_sounds"):
        names = list(A["transition_sounds"])
        trans = [dict(t=float(t), sound=names[i % len(names)]) for i, t in enumerate(json.load(open(a.cuts)))]
    tlog = []; prev = None
    for tr in trans:
        name = tr["sound"]
        if name == prev:
            print("WARNING: transition sound %r repeated at %.2fs - vary transition sounds" % (name, tr["t"]))
        prev = name
        p = resolve(cfg, name) if (os.sep in name or name.endswith(".wav")) else None
        if p is None or not os.path.exists(p):
            p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "sfx", "sfx_%s.wav" % name)
        snd = read_audio(p)
        g = 10 ** ((Lv - A["transition_under_speech_db"] - meter.integrated_loudness(np.tile(snd, (3, 1)))) / 20) * tr.get("gain", 1.0)
        lead = float(np.argmax(np.abs(snd).max(1))) / SR if name in ("whoosh", "swish") or "whoosh" in name or "swish" in name else 0.0
        add(fx, snd, tr["t"] - lead, g); tlog.append([round(tr["t"], 3), name])
    json.dump(tlog, open(os.path.join(W, "transitions.json"), "w"))

    mix = dia + mu + fx
    write_audio(os.path.join(W, "dia.wav"), dia); write_audio(os.path.join(W, "music_bed.wav"), mu)
    write_audio(os.path.join(W, "fx.wav"), fx); write_audio(os.path.join(W, "mix.wav"), mix)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", os.path.join(W, "mix.wav"), "-af", A["compress"],
                    "-c:a", "pcm_f32le", os.path.join(W, "comp.wav")], check=True)
    x = read_audio(os.path.join(W, "comp.wav"))
    target = a.target_lufs if a.target_lufs is not None else A["target_lufs"]
    gain = target - meter.integrated_loudness(x); L = None
    for _ in range(10):
        y = limit(x * 10 ** (gain / 20), A["limiter_ceiling_db"]); L = meter.integrated_loudness(y)
        if abs(L - target) < 0.1:
            break
        gain += target - L
    write_audio(os.path.join(W, "master.wav"), y, subtype="PCM_24")
    print("hooks", len(hooks), "transitions", len(tlog), "LUFS", round(L, 2), "sample peak dBFS", round(20 * np.log10(np.abs(y).max() + 1e-12), 2))
    if music and spk.any():
        print("music vs dialogue during speech dB", round(rms_db(mu[spk]) - rms_db(dia[spk]), 1),
              "| music in pauses vs speech dB", round(rms_db(mu[~spk]) - rms_db(dia[spk]), 1) if (~spk).any() else "n/a")


if __name__ == "__main__":
    main()
