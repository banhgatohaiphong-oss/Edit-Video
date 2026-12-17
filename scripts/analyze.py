#!/usr/bin/env python3
"""Step 4a: detect scene cuts and faces, write work/cuts.json and work/faces.json for plan.py.

  python3 analyze.py --src source.mov --work work/ [--yunet path/to/yunet.onnx] [--fps 10] [--scene 0.30]

faces.json: [{"t": s, "f": [[x1, y1, x2, y2, area], ...]}] in 270x480 proxy pixels (same format plan.py reads).
If no YuNet model is given, OpenCV's Haar frontal-face cascade is used (less reliable for two people).
"""
import argparse, json, os, re, subprocess, sys
import numpy as np, cv2

PW, PH = 270, 480


def detect_cuts(src, thr):
    p = subprocess.run(["ffmpeg", "-v", "info", "-i", src, "-vf", "scale=270:480,select='gt(scene,%s)',showinfo" % thr,
                        "-an", "-f", "null", "-"], capture_output=True, text=True)
    ts = [round(float(m), 3) for m in re.findall(r"pts_time:([\d.]+)", p.stderr)]
    return ts


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", required=True)
    ap.add_argument("--work", default="work")
    ap.add_argument("--yunet", default=os.environ.get("YUNET_MODEL"), help="YuNet onnx model (e.g. from OpenCV Zoo)")
    ap.add_argument("--fps", type=float, default=10.0, help="face sampling rate")
    ap.add_argument("--scene", type=float, default=0.30, help="ffmpeg scene-change threshold")
    ap.add_argument("--score", type=float, default=0.6, help="YuNet score threshold")
    a = ap.parse_args()
    os.makedirs(a.work, exist_ok=True)
    cuts = detect_cuts(a.src, a.scene)
    json.dump(cuts, open(os.path.join(a.work, "cuts.json"), "w"))
    print(len(cuts), "cuts:", cuts)

    det = haar = None
    if a.yunet and os.path.exists(a.yunet):
        det = cv2.FaceDetectorYN.create(a.yunet, "", (PW, PH), a.score)
    else:
        print("NOTE: no YuNet model; using Haar cascade")
        haar = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    cap = cv2.VideoCapture(a.src)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    step = max(1, int(round(fps / a.fps)))
    out, i = [], 0
    while True:
        if not cap.grab():
            break
        if i % step == 0:
            ok, fr = cap.retrieve()
            if not ok:
                break
            g = cv2.resize(fr, (PW, PH), interpolation=cv2.INTER_AREA)
            boxes = []
            if det is not None:
                _, fs = det.detect(g)
                if fs is not None:
                    for r in fs:
                        x, y, w, h = [float(v) for v in r[:4]]
                        boxes.append([int(x), int(y), int(x + w), int(y + h), int(w * h)])
            else:
                gray = cv2.cvtColor(g, cv2.COLOR_BGR2GRAY)
                for (x, y, w, h) in haar.detectMultiScale(gray, 1.1, 5, minSize=(20, 20)):
                    boxes.append([int(x), int(y), int(x + w), int(y + h), int(w * h)])
            out.append(dict(t=round(i / fps, 3), f=boxes, m=[]))
        i += 1
    json.dump(out, open(os.path.join(a.work, "faces.json"), "w"))
    two = sum(1 for f in out if len(f["f"]) >= 2)
    print(len(out), "sampled frames,", two, "with >=2 faces ->", os.path.join(a.work, "faces.json"))


if __name__ == "__main__":
    main()
