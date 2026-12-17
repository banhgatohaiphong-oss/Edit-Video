#!/usr/bin/env python3
"""Step 1-2: get the source, extract audio, separate vocals with Demucs, resample vocals correctly, transcribe.

  python3 prepare.py info      --src source.mov
  python3 prepare.py download  --url <link> --out source.mp4          (yt-dlp for public links)
  python3 prepare.py audio     --src source.mov --work work/
  python3 prepare.py separate  --work work/                          (Demucs htdemucs, two stems)
  python3 prepare.py transcribe --work work/ [--model large-v3] [--prompt "Manachi kimbap ..."]
"""
import argparse, json, os, subprocess, sys, glob
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import probe, die

SR = 48000


def cmd_info(a):
    print(json.dumps(probe(a.src), indent=1))


def cmd_download(a):
    subprocess.run(["yt-dlp", "-f", "bv*+ba/b", "--merge-output-format", "mp4", "-o", a.out, a.url], check=True)
    print("saved", a.out)


def cmd_audio(a):
    os.makedirs(a.work, exist_ok=True)
    for name, ar, ac in (("a48.wav", 48000, 2), ("a16.wav", 16000, 1)):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", a.src, "-vn", "-ac", str(ac), "-ar", str(ar),
                        "-c:a", "pcm_s16le" if ar == 16000 else "pcm_f32le", os.path.join(a.work, name)], check=True)
    info = probe(a.src)
    json.dump(info, open(os.path.join(a.work, "source_info.json"), "w"), indent=1)
    v = [s for s in info["streams"] if s["codec_type"] == "video"][0]
    au = [s for s in info["streams"] if s["codec_type"] == "audio"]
    print("video %sx%s %s fps codec %s | audio %s Hz | duration %.3fs" % (
        v.get("width"), v.get("height"), v.get("r_frame_rate"), v.get("codec_name"),
        au[0].get("sample_rate") if au else "-", float(info["format"]["duration"])))
    if (v.get("width"), v.get("height")) != (1080, 1920):
        print("NOTE: source is not 1080x1920; render.py scales/pads it to 1080x1920 (never deliver below 1080x1920).")


def cmd_separate(a):
    src = os.path.join(a.work, "a48.wav")
    if not os.path.exists(src):
        die("missing %s, run 'prepare.py audio' first" % src)
    subprocess.run(["demucs", "--two-stems", "vocals", "-n", a.model, "-o", os.path.join(a.work, "sep"), src], check=True)
    import soundfile as sf
    from scipy.signal import resample_poly
    voc = glob.glob(os.path.join(a.work, "sep", a.model, "a48", "vocals.wav"))[0]
    v, vsr = sf.read(voc, dtype="float32")
    ref, _ = sf.read(src, dtype="float32")
    N = len(ref)
    if v.ndim == 1:
        v = np.stack([v, v], 1)
    # Demucs writes 44.1 kHz stems. Reading them as 48 kHz (or naive resampling) makes word times drift
    # (~8.8% slow) so subtitles run ahead of / behind the speech. Resample with the exact ratio 48000/44100 = 160/147.
    if vsr == 44100:
        v = resample_poly(v, 160, 147, axis=0)
    elif vsr != SR:
        from math import gcd
        g = gcd(SR, vsr)
        v = resample_poly(v, SR // g, vsr // g, axis=0)
    v = np.pad(v[:N], ((0, max(0, N - len(v))), (0, 0)))[:N]
    sf.write(os.path.join(a.work, "vocals48.wav"), v, SR, subtype="FLOAT")
    mono = v.mean(1)
    m16 = resample_poly(mono, 1, 3)
    sf.write(os.path.join(a.work, "voc16.wav"), m16, 16000, subtype="PCM_16")
    # alignment check: lag between source mix and resampled vocals (should be ~0 samples)
    s0, s1 = int(0.1 * N), int(0.1 * N) + min(int(20 * SR), int(0.8 * N))
    x = ref[s0:s1].mean(1); y = mono[s0:s1]
    L = 4800
    best = max(range(-L, L, 4), key=lambda k: float(np.dot(x[L:-L], np.roll(y, k)[L:-L])))
    print("vocals stem %d Hz -> 48000 Hz; alignment lag %+d samples (%.1f ms)" % (vsr, best, best / SR * 1000))


def cmd_transcribe(a):
    import soundfile as sf
    from faster_whisper import WhisperModel
    wav = os.path.join(a.work, "voc16.wav")
    if not os.path.exists(wav):
        wav = os.path.join(a.work, "a16.wav")
        print("NOTE: voc16.wav not found, transcribing the full mix", wav)
    V, _ = sf.read(wav, dtype="float32")
    V = V / (np.percentile(np.abs(V), 99.9) + 1e-6) * 0.4
    m = WhisperModel(a.model, device=a.device, compute_type="int8", cpu_threads=a.threads)
    segs, _ = m.transcribe(V, language="vi", beam_size=5, vad_filter=True,
                           vad_parameters=dict(min_silence_duration_ms=300, speech_pad_ms=200),
                           condition_on_previous_text=False, word_timestamps=True,
                           initial_prompt=a.prompt, hallucination_silence_threshold=1.0)
    res = []
    out = os.path.join(a.work, "asr.json")
    for sg in segs:
        ws = [dict(w=w.word.strip(), s=round(w.start, 2), e=round(w.end, 2), p=round(w.probability, 2)) for w in sg.words]
        r = dict(s=round(sg.start, 2), e=round(sg.end, 2), text=sg.text.strip(), lp=round(sg.avg_logprob, 2),
                 nsp=round(sg.no_speech_prob, 2), words=ws)
        res.append(r)
        print("%7.2f %7.2f lp %.2f nsp %.2f  %s" % (r["s"], r["e"], r["lp"], r["nsp"], r["text"]), flush=True)
        json.dump(res, open(out, "w"), ensure_ascii=False, indent=0)
    print("wrote", out, "- review it by ear; mark unclear parts, do NOT subtitle words you cannot verify.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("info"); p.add_argument("--src", required=True)
    p = sp.add_parser("download"); p.add_argument("--url", required=True); p.add_argument("--out", default="source.mp4")
    p = sp.add_parser("audio"); p.add_argument("--src", required=True); p.add_argument("--work", default="work")
    p = sp.add_parser("separate"); p.add_argument("--work", default="work"); p.add_argument("--model", default="htdemucs")
    p = sp.add_parser("transcribe"); p.add_argument("--work", default="work"); p.add_argument("--model", default="large-v3")
    p.add_argument("--device", default="cpu"); p.add_argument("--threads", type=int, default=6)
    p.add_argument("--prompt", default=None, help="short Vietnamese context prompt with names/products")
    a = ap.parse_args()
    dict(info=cmd_info, download=cmd_download, audio=cmd_audio, separate=cmd_separate, transcribe=cmd_transcribe)[a.cmd](a)


if __name__ == "__main__":
    main()
