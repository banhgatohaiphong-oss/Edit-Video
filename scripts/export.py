#!/usr/bin/env python3
"""Step 7b: final delivery encode - 1080x1920 H.264 High, AAC 48 kHz, +faststart, two-pass, under --max-mb.

  python3 export.py --video work/full_hq.mp4 --audio work/master.wav --out final/video_1080p.mp4 [--max-mb 95]

Bitrate is computed from the duration so the file stays under the size limit. Never outputs below 1080x1920
(no 540p/720p delivery). No sharpening or colour filters are applied.
"""
import argparse, json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import duration, probe, die


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--video", required=True, help="rendered video (audio ignored)")
    ap.add_argument("--audio", default=None, help="mastered audio (default: audio of --video)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-mb", type=float, default=95.0)
    ap.add_argument("--audio-kbps", type=int, default=192)
    ap.add_argument("--preset", default="slow")
    ap.add_argument("--max-video-kbps", type=float, default=12000, help="cap for very short videos")
    a = ap.parse_args()
    v = [s for s in probe(a.video)["streams"] if s["codec_type"] == "video"][0]
    if (int(v["width"]), int(v["height"])) != (1080, 1920):
        die("rendered video is %sx%s, expected 1080x1920" % (v["width"], v["height"]))
    D = duration(a.video)
    total_kbps = a.max_mb * 0.95 * 8192 / D * 0.985  # 5% safety margin for container overhead
    vkb = min(a.max_video_kbps, total_kbps - a.audio_kbps)
    if vkb < 1500:
        print("WARNING: low video bitrate %.0f kbps for %.1fs; consider a shorter video" % (vkb, D))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    pl = os.path.join(os.path.dirname(os.path.abspath(a.out)), ".x264pass")
    common = ["-c:v", "libx264", "-preset", a.preset, "-profile:v", "high", "-b:v", "%dk" % vkb,
              "-maxrate", "%dk" % int(vkb * 2), "-bufsize", "%dk" % int(vkb * 3), "-pix_fmt", "yuv420p",
              "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", a.video, "-map", "0:v", "-an"] + common +
                   ["-pass", "1", "-passlogfile", pl, "-f", "mp4", os.devnull], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", a.video, "-i", a.audio or a.video, "-map", "0:v", "-map", "1:a"] + common +
                   ["-pass", "2", "-passlogfile", pl, "-c:a", "aac", "-b:a", "%dk" % a.audio_kbps, "-ar", "48000",
                    "-movflags", "+faststart", "-shortest", a.out], check=True)
    for f in os.listdir(os.path.dirname(pl)):
        if f.startswith(".x264pass"):
            os.remove(os.path.join(os.path.dirname(pl), f))
    size = os.path.getsize(a.out) / 1e6
    print(json.dumps(probe(a.out), indent=1))
    print("size %.1f MB (limit %.1f MB)%s" % (size, a.max_mb, "" if size <= a.max_mb else "  <-- TOO BIG"))
    if size > a.max_mb:
        sys.exit(1)


if __name__ == "__main__":
    main()
