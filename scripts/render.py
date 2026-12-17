#!/usr/bin/env python3
"""Step 6: render framing plan + word-by-word captions onto the source, mux the mastered audio.

Picture: no sharpening, no grading, no colour filters (GA = null). Source is scaled to 1080x1920 only if it
is not already that size. Zoom uses Lanczos resampling only.

Captions: Nunito Black (900), white, keywords yellow, dark outline + soft shadow; each word slides in from
+36 px and fades in over 0.20 s starting at word_start - lead (<= 0.03 s), never earlier.

  python3 render.py --src source.mov --audio work/master.wav --caps work/caps.json --plan work/plan.json \
      --cuts work/cuts.json --config config.yaml --out work/full_hq.mp4 [--t0 0 --dur 0] [--still t out.png]
"""
import argparse, json, math, os, subprocess, sys
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont, ImageFilter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_config, resolve, probe


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", required=True)
    ap.add_argument("--audio", default=None, help="mastered audio (default: keep source audio)")
    ap.add_argument("--caps", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--cuts", default=None, help="cuts.json; framing changes on real cuts are not eased")
    ap.add_argument("--config", default=None)
    ap.add_argument("--out", required=True, help=".mp4 (H.264 + AAC) or .mov (H.264 + PCM 24-bit)")
    ap.add_argument("--t0", type=float, default=0.0, help="render only from this time (preview)")
    ap.add_argument("--dur", type=float, default=0.0, help="preview length (0 = to end)")
    ap.add_argument("--crf", type=int, default=14, help="intermediate quality (final size is set by export.py)")
    ap.add_argument("--still", nargs=2, metavar=("T", "PNG"), default=None, help="render one frame at T seconds to PNG and exit")
    a = ap.parse_args()
    cfg = load_config(a.config); C = cfg["captions"]; V = cfg["video"]; FR = cfg["framing"]
    W, H, FPS = V["width"], V["height"], V["fps"]
    FONT = resolve(cfg, C["font"])
    if not os.path.exists(FONT):
        FONT = resolve({"_dir": os.path.dirname(os.path.dirname(os.path.abspath(__file__)))}, C["font"])
    WHITE, YEL, OUTL = tuple(C["white"]), tuple(C["yellow"]), tuple(C["outline"])
    LEAD = min(float(C["lead_s"]), 0.03)
    GA = "null"  # owner rule: keep source picture quality, no extra sharpening / grading

    info = probe(a.src)
    vs = [s for s in info["streams"] if s["codec_type"] == "video"][0]
    sw, sh = int(vs["width"]), int(vs["height"])
    pre = GA
    if (sw, sh) != (W, H):
        pre = "scale=%d:%d:force_original_aspect_ratio=decrease:flags=lanczos,pad=%d:%d:(ow-iw)/2:(oh-ih)/2" % (W, H, W, H)
        if abs(sw / sh - W / H) < 0.01:
            pre = "scale=%d:%d:flags=lanczos" % (W, H)
    num, den = (vs.get("r_frame_rate") or "30/1").split("/")
    if abs(float(num) / float(den or 1) - FPS) > 0.01:
        pre = pre + ",fps=%d" % FPS

    caps = json.load(open(a.caps, encoding="utf8")); plan = json.load(open(a.plan))
    CUTS = json.load(open(a.cuts)) if a.cuts else list(FR.get("cuts", []))

    fcache = {}

    def font(sz):
        if sz not in fcache:
            f = ImageFont.truetype(FONT, sz)
            try:
                f.set_variation_by_axes([C["font_weight"]])
            except Exception:
                pass
            fcache[sz] = f
        return fcache[sz]

    def sprite(text, col, sz):
        f = font(sz); st = max(4, round(sz * 0.075)); pad = st + 14
        l, t, r, b = f.getbbox(text, stroke_width=st)
        w = r - l + 2 * pad; h = sz * 2 + 2 * pad; ox = pad - l; oy = pad
        shd = Image.new("L", (w, h), 0); ImageDraw.Draw(shd).text((ox, oy + 4), text, font=f, fill=255, stroke_width=st, stroke_fill=255)
        shd = shd.filter(ImageFilter.GaussianBlur(7)); shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0)); shadow.putalpha(shd.point(lambda v: int(v * 0.55)))
        ol = Image.new("RGBA", (w, h), (0, 0, 0, 0)); ImageDraw.Draw(ol).text((ox, oy), text, font=f, fill=OUTL + (255,), stroke_width=st, stroke_fill=OUTL + (255,))
        ol = ol.filter(ImageFilter.GaussianBlur(1.0))
        im = Image.alpha_composite(shadow, ol); ImageDraw.Draw(im).text((ox, oy), text, font=f, fill=col + (255,))
        asc, _ = f.getmetrics()
        return dict(a=np.array(im).astype(np.float32) / 255., w=w, h=h, bx=ox, by=oy + asc, adv=f.getlength(text))

    for c in caps:
        sz = c.get("size", C["size"])
        while True:
            sp = font(sz).getlength(" ")
            tot = sum(font(sz).getlength(w["text"]) for w in c["words"]) + sp * (len(c["words"]) - 1)
            if tot <= C["max_width"] or sz <= C["min_size"]:
                break
            sz -= 2
        x = W / 2 - tot / 2; base = c["base"]
        for w in c["words"]:
            s = sprite(w["text"], YEL if w.get("key") else WHITE, sz)
            w["sp"] = s; w["x"] = x; w["base"] = base; x += s["adv"] + sp

    def ease(p):
        p = min(max(p, 0), 1); return 1 - (1 - p) ** 3

    def sstep(p):
        p = min(max(p, 0), 1); return p * p * (3 - 2 * p)

    def blend(fr, s, x0, y0, alpha):
        arr = s["a"]; h, w = arr.shape[:2]; X = int(round(x0)); Y = int(round(y0))
        xa, ya = max(0, X), max(0, Y); xb, yb = min(W, X + w), min(H, Y + h)
        if xb <= xa or yb <= ya:
            return
        sub = arr[ya - Y:yb - Y, xa - X:xb - X]; al = sub[..., 3:4] * alpha
        roi = fr[ya:yb, xa:xb].astype(np.float32)
        fr[ya:yb, xa:xb] = (roi * (1 - al) + sub[..., 2::-1] * 255. * al).astype(np.uint8)

    def draw_caps(fr, t):
        for c in caps:
            if not (c["s"] - 0.05 <= t < c["e"]):
                continue
            for w in c["words"]:
                ws = w["t"] - LEAD
                if t < ws:
                    continue
                p = ease((t - ws) / C["fade_s"]); s = w["sp"]
                blend(fr, s, w["x"] - s["bx"] + C["slide_px"] * (1 - p), w["base"] - s["by"], p)

    def clampwin(z, cx, cy):
        Wc = W / z; Hc = H / z
        return z, min(max(cx, Wc / 2), W - Wc / 2), min(max(cy, Hc / 2), H - Hc / 2)

    def pstate(p, t):
        q = (t - p["s"]) / max(1e-6, p["e"] - p["s"]); z = p["z0"] + (p["z1"] - p["z0"]) * sstep(q)
        return clampwin(z, p["cx"], p["cy"])

    TR = FR["transition_s"]

    def view(t):
        for i, p in enumerate(plan):
            if p["s"] - 1e-6 <= t < p["e"] or (i == len(plan) - 1 and t >= p["s"]):
                st = pstate(p, t)
                if i > 0 and not any(abs(p["s"] - c) < 0.05 for c in CUTS) and t - p["s"] < TR:
                    p0 = plan[i - 1]; s0 = pstate(p0, p["s"]); k = sstep((t - p["s"]) / TR)
                    st = (math.exp(math.log(s0[0]) * (1 - k) + math.log(st[0]) * k), s0[1] * (1 - k) + st[1] * k, s0[2] * (1 - k) + st[2] * k)
                return st
        return (1.0, W / 2, H / 2)

    def warp(fr, z, cx, cy):
        if z <= 1.001:
            return fr.copy()
        Wc = W / z; Hc = H / z; M = np.float32([[z, 0, -z * (cx - Wc / 2)], [0, z, -z * (cy - Hc / 2)]])
        return cv2.warpAffine(fr, M, (W, H), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE)

    FS = W * H * 3

    def frames_in(t0, dur):
        cmd = ["ffmpeg", "-v", "error"] + (["-ss", str(t0)] if t0 else []) + (["-t", str(dur)] if dur else []) + \
              ["-i", a.src, "-an", "-vf", pre, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
        return subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=10 ** 8)

    if a.still:
        t = float(a.still[0])
        pi = frames_in(t, 0.5)
        buf = pi.stdout.read(FS); pi.kill()
        fr = np.frombuffer(buf, np.uint8).reshape(H, W, 3).copy()
        z, cx, cy = view(t); fr = warp(fr, z, cx, cy); draw_caps(fr, t)
        cv2.imwrite(a.still[1], fr); print("wrote", a.still[1]); return

    pi = frames_in(a.t0, a.dur)
    aud = a.audio or a.src
    cmd_out = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "%dx%d" % (W, H), "-r", str(FPS), "-i", "-"] + \
              (["-ss", str(a.t0)] if a.t0 else []) + (["-t", str(a.dur)] if a.dur else []) + \
              ["-i", aud, "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-profile:v", "high", "-preset", "medium", "-crf", str(a.crf),
               "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
               "-c:a", "pcm_s24le" if a.out.endswith(".mov") else "aac", "-b:a", "256k", "-ar", "48000", "-shortest", a.out]
    po = subprocess.Popen(cmd_out, stdin=subprocess.PIPE, bufsize=10 ** 8)
    n = 0
    while True:
        buf = pi.stdout.read(FS)
        if len(buf) < FS:
            break
        t = a.t0 + n / FPS
        fr = np.frombuffer(buf, np.uint8).reshape(H, W, 3).copy()
        z, cx, cy = view(t); fr = warp(fr, z, cx, cy)
        draw_caps(fr, t)
        po.stdin.write(fr.tobytes()); n += 1
        if n % 900 == 0:
            print("frame", n, flush=True)
    po.stdin.close(); po.wait(); pi.wait()
    print("done", n, "frames ->", a.out)


if __name__ == "__main__":
    main()
