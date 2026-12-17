#!/usr/bin/env python3
"""Step 8: QA helpers for the delivered file.

  python3 qa.py check  --video final/video_1080p.mp4              # codec, size, loudness, true peak, faststart
  python3 qa.py frames --video final/video_1080p.mp4 --caps work/caps.json --out qa/   # one frame per caption start (+0.25 s) as sheets
  python3 qa.py sync   --video final/video_1080p.mp4 --caps work/caps.json --index 3 --out qa/sync3.png
        # strip of frames around one caption start: the word must not be visible before it is spoken
  python3 qa.py compare --src source.mov --video final/video_1080p.mp4 --times 3,40,100 --out qa/cmp.png
        # source vs output crops side by side to check sharpness/colour were not changed
"""
import argparse, json, os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import probe


def check(a):
    info = probe(a.video); ok = True
    vs = [s for s in info["streams"] if s["codec_type"] == "video"][0]
    au = [s for s in info["streams"] if s["codec_type"] == "audio"]
    size = os.path.getsize(a.video) / 1e6
    res = dict(video=vs["codec_name"], profile=vs.get("profile"), size_px="%sx%s" % (vs["width"], vs["height"]),
               audio=au[0]["codec_name"] if au else None, sample_rate=au[0].get("sample_rate") if au else None,
               file_mb=round(size, 1), duration=round(float(info["format"]["duration"]), 2))
    with open(a.video, "rb") as f:
        head = f.read(min(os.path.getsize(a.video), 2_000_000))
    res["faststart"] = b"moov" in head and (b"mdat" not in head or head.index(b"moov") < head.index(b"mdat"))
    p = subprocess.run(["ffmpeg", "-hide_banner", "-i", a.video, "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True)
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", p.stderr); tp = re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", p.stderr)
    res["lufs"] = float(m[-1]) if m else None
    res["true_peak_dbtp"] = float(tp[-1]) if tp and tp[-1] != "-inf" else None
    fails = []
    if vs["codec_name"] != "h264" or vs.get("profile") != "High": fails.append("video must be H.264 High")
    if (int(vs["width"]), int(vs["height"])) != (1080, 1920): fails.append("must be 1080x1920 (never deliver 540p/720p)")
    if not au or au[0]["codec_name"] != "aac": fails.append("audio must be AAC")
    if size > a.max_mb: fails.append("file larger than %.0f MB" % a.max_mb)
    if not res["faststart"]: fails.append("moov atom not at start (faststart)")
    if res["lufs"] is None or abs(res["lufs"] + 11) > 1.0: fails.append("loudness not about -11 LUFS")
    if res["true_peak_dbtp"] is not None and res["true_peak_dbtp"] > -1.0: fails.append("true peak above -1 dBTP")
    res["result"] = "PASS" if not fails else "FAIL"; res["fails"] = fails
    print(json.dumps(res, indent=1))
    sys.exit(0 if not fails else 1)


FPS = 30.0


def grab(video, t, out, vf=None):
    """Exact frame at time t (frame index select; input -ss seeking is not frame-accurate enough for sync checks)."""
    n = max(0, int(round(t * FPS)))
    chain = r"select=eq(n\,%d)" % n + ("," + vf if vf else "")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", video, "-vf", chain, "-frames:v", "1", out], check=True)


def frames(a):
    from PIL import Image, ImageDraw
    os.makedirs(a.out, exist_ok=True)
    caps = json.load(open(a.caps, encoding="utf8"))
    tiles = []
    for i, c in enumerate(caps):
        p = os.path.join(a.out, "_f%03d.png" % i)
        grab(a.video, c["s"] + 0.25, p, "scale=270:480")
        im = Image.open(p).convert("RGB"); d = ImageDraw.Draw(im)
        d.text((6, 6), "#%d %.2fs" % (i, c["s"]), fill=(255, 60, 60)); tiles.append(im); os.remove(p)
    cols = 6; rows_per = 4
    for s in range(0, len(tiles), cols * rows_per):
        part = tiles[s:s + cols * rows_per]; rows = (len(part) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * 270, rows * 480), "black")
        for k, im in enumerate(part):
            sheet.paste(im, ((k % cols) * 270, (k // cols) * 480))
        p = os.path.join(a.out, "caps_sheet_%02d.jpg" % (s // (cols * rows_per)))
        sheet.save(p, quality=88); print("wrote", p)
    print("check: captions in top/bottom band only, not over faces/product, first letter capitalised, keywords yellow")


def sync(a):
    from PIL import Image
    os.makedirs(a.out_dir, exist_ok=True)
    c = json.load(open(a.caps, encoding="utf8"))[a.index]
    ts = [c["s"] - 0.20, c["s"] - 0.10, c["s"] - 0.034, c["s"], c["s"] + 0.10, c["s"] + 0.25]
    ims = []
    for k, t in enumerate(ts):
        p = os.path.join(a.out_dir, "_s%d.png" % k); grab(a.video, t, p, "scale=360:640"); ims.append(Image.open(p).convert("RGB"))
    sheet = Image.new("RGB", (360 * len(ims), 640), "black")
    for k, im in enumerate(ims): sheet.paste(im, (k * 360, 0))
    sheet.save(a.out); print("wrote", a.out, "times", [round(t, 3) for t in ts], "(3rd frame is just before word start - 0.03 s: caption must not be there yet)")


def compare(a):
    from PIL import Image
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    times = [float(x) for x in a.times.split(",")]
    rows = []
    for k, t in enumerate(times):
        pair = []
        for j, v in enumerate((a.src, a.video)):
            p = os.path.join(os.path.dirname(os.path.abspath(a.out)), "_c%d%d.png" % (k, j))
            grab(v, t, p, "crop=540:540:270:600"); pair.append(Image.open(p).convert("RGB")); os.remove(p)
        rows.append(pair)
    sheet = Image.new("RGB", (1080, 540 * len(rows)), "black")
    for k, pair in enumerate(rows):
        sheet.paste(pair[0], (0, k * 540)); sheet.paste(pair[1], (540, k * 540))
    sheet.save(a.out); print("wrote", a.out, "(left = source, right = output; crops at 1:1 pixels)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("check"); p.add_argument("--video", required=True); p.add_argument("--max-mb", type=float, default=95.0)
    p = sp.add_parser("frames"); p.add_argument("--video", required=True); p.add_argument("--caps", required=True); p.add_argument("--out", default="qa")
    p = sp.add_parser("sync"); p.add_argument("--video", required=True); p.add_argument("--caps", required=True)
    p.add_argument("--index", type=int, default=0); p.add_argument("--out", default="qa/sync.png")
    p = sp.add_parser("compare"); p.add_argument("--src", required=True); p.add_argument("--video", required=True)
    p.add_argument("--times", default="3"); p.add_argument("--out", default="qa/compare.png")
    a = ap.parse_args()
    if getattr(a, "out", None) and a.cmd == "sync":
        a.out_dir = os.path.dirname(os.path.abspath(a.out))
    dict(check=check, frames=frames, sync=sync, compare=compare)[a.cmd](a)


if __name__ == "__main__":
    main()
