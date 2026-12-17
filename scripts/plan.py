#!/usr/bin/env python3
"""Step 4b: build the framing plan (zoom / punch-in pieces) -> plan.json. Generalized from the Manachi edit.

Rules: a framing change at least every ~5 s; two-person shots punch in on the active speaker's face and
alternate; product shots get slow push/pull; close-ups get a mild push, split if longer than ~5.6 s;
ranges in framing.hold (owner-inserted titles) stay at 1.0x and untouched.

  python3 plan.py --faces work/faces.json --cuts work/cuts.json --caps work/caps.json \
      --duration 120 --config config.yaml --out work/plan.json

config framing.speakers: [[start_s, "A"], [start_s, "B"], [start_s, null], ...] who talks from start_s
  (null = nobody / unclear). framing.speaker_side: {"A": "L", "B": "R"} which side of the frame each speaker is on;
  use framing.speaker_side_ranges for parts where the people swap sides: [{"start":0,"end":25.4,"side":{"A":"R"}}].
Without speakers, two-person pieces alternate left/right punch-ins.
Pieces can be edited by hand afterwards; render.py reads plan.json as-is.
"""
import argparse, json, math, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_config, duration, die

PW, PH, W, H = 270.0, 480.0, 1080.0, 1920.0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--faces", required=True)
    ap.add_argument("--cuts", default=None, help="cuts.json (list of cut times) from analyze.py")
    ap.add_argument("--caps", default=None, help="caps.json (used to snap framing changes to subtitle starts)")
    ap.add_argument("--duration", type=float, default=None)
    ap.add_argument("--video", default=None, help="used to read duration if --duration is not given")
    ap.add_argument("--config", default=None)
    ap.add_argument("--out", default="plan.json")
    a = ap.parse_args()
    cfg = load_config(a.config); P = cfg["framing"]
    DUR = a.duration or (duration(a.video) if a.video else None)
    F = json.load(open(a.faces))
    if DUR is None:
        DUR = round(F[-1]["t"] + 1.0 / 10, 3)
    cuts = json.load(open(a.cuts)) if a.cuts else list(P.get("cuts", []))
    cuts = sorted(set([0.0] + [float(c) for c in cuts if 0 < float(c) < DUR] + [DUR]))
    caps = json.load(open(a.caps)) if a.caps else []
    starts = sorted(set(c["s"] for c in caps))
    HOLD = [tuple(x) for x in P.get("hold", [])]
    SPK = [(float(t), w) for t, w in P.get("speakers", [])]
    SIDE = dict(P.get("speaker_side", {}))
    SIDE_R = P.get("speaker_side_ranges", [])
    WMIN, WMAX, CUW = P["two_face_w_min"], P["two_face_w_max"], P["closeup_face_w"]

    def frames(s, e):
        return [f for f in F if s <= f["t"] < e]

    def classify(s, e):
        fr = frames(s + 0.2, e - 0.2) or frames(s, e)
        if not fr:
            return "prod"
        n2 = sum(1 for f in fr if sum(1 for b in f["f"] if WMIN < (b[2] - b[0]) / PW < WMAX) >= 2)
        big = sum(1 for f in fr if any((b[2] - b[0]) / PW > CUW for b in f["f"]))
        if n2 >= 0.6 * len(fr):
            return "two"
        if big >= 0.5 * len(fr):
            return "cu"
        return "prod"

    def faces_in(s, e):
        L, R = [], []
        for f in frames(s, e):
            bs = [b for b in f["f"] if WMIN < (b[2] - b[0]) / PW < WMAX]
            if len(bs) < 2:
                continue
            bs = sorted(bs, key=lambda b: b[0] + b[2])
            L.append(((bs[0][0] + bs[0][2]) / 2 / PW, (bs[0][1] + bs[0][3]) / 2 / PH))
            R.append(((bs[-1][0] + bs[-1][2]) / 2 / PW, (bs[-1][1] + bs[-1][3]) / 2 / PH))
        if len(L) < 3:
            return None
        return tuple(np.median(np.array(L), 0)), tuple(np.median(np.array(R), 0))

    def bigface(s, e):
        Pp = []
        for f in frames(s, e):
            bs = [b for b in f["f"] if (b[2] - b[0]) / PW > CUW - 0.04]
            if bs:
                b = max(bs, key=lambda b: b[4]); Pp.append(((b[0] + b[2]) / 2 / PW, (b[1] + b[3]) / 2 / PH))
        return tuple(np.median(np.array(Pp), 0)) if len(Pp) >= 3 else (0.5, 0.38)

    def who(t):
        w = None
        for a0, s in SPK:
            if t >= a0:
                w = s
        return w

    def side_of(k, t):
        m = dict(SIDE)
        for r in SIDE_R:
            if r["start"] <= t < r["end"]:
                m.update(r["side"])
        return m.get(k)

    def speaker(s, e):
        d = {}
        for c in caps:
            for w in c["words"]:
                if s <= w["t"] < e:
                    k = who(w["t"])
                    if k:
                        d[k] = d.get(k, 0) + max(0.1, w["e"] - w["t"])
        if not d:
            k = who((s + e) / 2)
            return (side_of(k, s), k) if k else (None, 0)
        k = max(d, key=d.get); tot = sum(d.values())
        if d[k] < 0.6 * tot:
            return None, round(d[k] / tot, 2)
        return side_of(k, s), k

    def split(s, e):
        L = e - s
        if L <= P["split_above_s"]:
            return [(s, e)]
        n = math.ceil(L / P["target_piece_s"]); b = [s + L * k / n for k in range(1, n)]
        out = []
        for x in b:
            near = [t - 0.04 for t in starts if abs(t - 0.04 - x) < 0.9 and t - 0.04 - s > 2.0 and e - (t - 0.04) > 2.0]
            out.append(min(near, key=lambda t: abs(t - x)) if near else x)
        pts = [s] + out + [e]
        return list(zip(pts[:-1], pts[1:]))

    plan, prev, flip, alt = [], None, 0, 0
    for s, e in zip(cuts[:-1], cuts[1:]):
        # owner-inserted title ranges: hold wide, no zoom
        hs = [h for h in HOLD if h[0] < e and h[1] > s]
        pieces = [(s, e, False)]
        if hs:
            pieces, cur = [], s
            for h0, h1 in sorted(hs):
                h0, h1 = max(h0, s), min(h1, e)
                if h0 > cur + 0.01:
                    pieces.append((cur, h0, False))
                pieces.append((h0, h1, True)); cur = h1
            if cur < e - 0.01:
                pieces.append((cur, e, False))
        for s0, e0, held in pieces:
            if held:
                plan.append(dict(s=s0, e=e0, kind="W", z0=1.0, z1=1.0, cx=540, cy=960, cls="hold", note="owner title hold"))
                prev = "W"; continue
            k = classify(s0, e0)
            if k == "two":
                for x, y in split(s0, e0):
                    fc = faces_in(x, y); sp, r = speaker(x, y)
                    if sp is None and fc is not None and not SPK:
                        sp = "L" if alt % 2 == 0 else "R"; alt += 1
                    if fc is None:
                        kind = "W"
                    elif sp and prev != sp:
                        kind = sp
                    elif sp and prev == sp:
                        kind = "M"
                    else:
                        kind = "W" if prev != "W" else "M"
                    if kind == "W":
                        z0, z1 = P["wide_zoom"] if flip % 2 == 0 else P["wide_zoom"][::-1]; cx, cy = 540, 960; flip += 1
                    elif kind == "M":
                        (lx, ly), (rx, ry) = fc; z0, z1 = P["medium_zoom"]; zz = sum(P["medium_zoom"]) / 2
                        cx = (lx + rx) / 2 * W; cy = (ly + ry) / 2 * H + 0.12 * H / zz
                    else:
                        fx, fy = fc[0] if kind == "L" else fc[1]; z0, z1 = P["face_zoom"]; zz = sum(P["face_zoom"]) / 2
                        cx = fx * W; cy = fy * H + 0.08 * H / zz
                    plan.append(dict(s=x, e=y, kind=kind, z0=z0, z1=z1, cx=cx, cy=cy, cls=k, sp=sp, r=r)); prev = kind
            elif k == "cu":
                fx, fy = bigface(s0, e0); cx = fx * W; cy = fy * H + 0.05 * H
                if e0 - s0 > P["split_above_s"]:
                    m = (s0 + e0) / 2
                    near = [t - 0.04 for t in starts if abs(t - 0.04 - m) < 1.0]
                    if near:
                        m = min(near, key=lambda t: abs(t - m))
                    plan.append(dict(s=s0, e=m, kind="CU", z0=1.0, z1=1.05, cx=cx, cy=cy, cls=k))
                    plan.append(dict(s=m, e=e0, kind="CU+", z0=1.18, z1=1.1, cx=cx, cy=cy, cls=k))
                else:
                    plan.append(dict(s=s0, e=e0, kind="CU", z0=1.0, z1=1.06, cx=cx, cy=cy, cls=k))
                prev = "CU"
            else:
                subs = split(s0, e0)
                for x, y in subs:
                    z0, z1 = P["product_zoom"] if flip % 2 == 0 else P["product_zoom"][::-1]; flip += 1
                    plan.append(dict(s=x, e=y, kind="P", z0=z0, z1=z1, cx=540, cy=960, cls=k))
                prev = "P"
    for p in plan:
        for key in ("s", "e", "cx", "cy", "z0", "z1"):
            p[key] = round(float(p[key]), 4)
    json.dump(plan, open(a.out, "w"), indent=0)
    mx = max(p["e"] - p["s"] for p in plan)
    print(len(plan), "pieces, longest %.2fs ->" % mx, a.out)
    for p in plan:
        flag = "  <-- longer than %.1fs" % P["max_piece_s"] if p["e"] - p["s"] > P["max_piece_s"] + 0.6 else ""
        print("%.2f-%.2f %4.1fs %-4s %-4s z%.2f-%.2f c(%.0f,%.0f) %s%s" % (p["s"], p["e"], p["e"] - p["s"], p["kind"], p["cls"],
              p["z0"], p["z1"], p["cx"], p["cy"], p.get("sp") or "", flag))


if __name__ == "__main__":
    main()
