#!/usr/bin/env python3
"""Step 3: build caps.json (word-timed subtitle lines) from a reviewed lines file + ASR word times.

lines.txt format (UTF-8), one subtitle line per row, corrected by listening:
    0.0|4.85|Chỉ còn vài ngày nữa thôi / là chúng ta sẽ đón / một cái ngày rất là *đặc_biệt,
    6.6|8.9|Sắp tới là đến ngày gì?
  - field 1: approx start (s) of the spoken sentence, field 2: approx end
  - '/' splits the sentence into subtitle lines (2-6 words each)
  - '*word' marks a keyword (drawn yellow); '*a_b' marks a multi-word keyword
  - a row whose text starts with '?' is unclear speech: it is skipped (no invented subtitles) and listed
  - a row whose text starts with '~' is descriptive text for a silent stretch (e.g. "~Cận cảnh món kimbap"),
    shown from field 1 to field 2, no hook sound

  python3 mkcaps.py --lines lines.txt --asr work/asr.json --out work/caps.json --config config.yaml
"""
import argparse, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_config, resolve, duration, die


def norm(s):
    return re.sub(r"[^\w]", "", s.lower())


def upper_first(s):
    for i, ch in enumerate(s):
        if ch.isalpha():
            return s[:i] + ch.upper() + s[i + 1:]
    return s


def load_cutmap(path):
    if not path:
        return None
    M = json.load(open(path))
    cuts, offs = M["cuts"], M["offs"]
    segs, st = [], 0.0
    for c, o in zip(list(cuts) + [1e9], offs):
        segs.append((st, c, o)); st = c
    return segs


def new_to_master(segs, t):
    if not segs:
        return t
    for s, e, o in segs:
        if s <= t < e:
            return t + o
    return t + segs[-1][2]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lines", required=True)
    ap.add_argument("--asr", required=True, help="asr.json from prepare.py transcribe")
    ap.add_argument("--out", default="caps.json")
    ap.add_argument("--config", default=None)
    ap.add_argument("--duration", type=float, default=None, help="video duration (s); default from --video")
    ap.add_argument("--video", default=None)
    ap.add_argument("--cutmap", default=None, help="optional {cuts:[..], offs:[..]} mapping new-timeline times to master-timeline times")
    ap.add_argument("--alias", default=None, help="optional JSON {word: [asr spellings]} for frequent ASR mistakes")
    a = ap.parse_args()
    cfg = load_config(a.config); C = cfg["captions"]
    DUR = a.duration or (duration(a.video) if a.video else None)
    alias = json.load(open(a.alias, encoding="utf8")) if a.alias else {}
    segs = load_cutmap(a.cutmap)

    pool = []
    for r in json.load(open(a.asr, encoding="utf8")):
        pool += [w for w in r.get("words", [])]
    pool.sort(key=lambda w: w["s"])

    rows, skipped = [], []
    for raw in open(a.lines, encoding="utf8").read().strip().split("\n"):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        parts = raw.split("|", 2)
        if len(parts) != 3:
            die("bad lines.txt row: %r" % raw)
        s, e, txt = float(parts[0]), float(parts[1]), parts[2].strip()
        if txt.startswith("?"):
            skipped.append((s, e, txt)); continue
        rows.append((s, e, txt))
    if DUR is None:
        DUR = max(e for _, e, _ in rows) + 1.0

    caps = []
    for li, (h, e_line, txt) in enumerate(rows):
        if txt.startswith("~"):
            caps.append(dict(words=[dict(text=w, key=False, t=round(h + 0.12 * k, 3), e=round(h + 0.12 * k + 0.12, 3))
                                    for k, w in enumerate(txt[1:].strip().split())],
                             s=round(h, 3), e=round(e_line, 3), orig=li, sm=round(new_to_master(segs, h), 3),
                             sent=False, desc=True))
            continue
        pieces = [p.strip() for p in txt.split("/") if p.strip()]
        line_words = []
        for pc in pieces:
            ws = []
            for tk in pc.split():
                key = tk.startswith("*"); tk = tk.lstrip("*")
                for sub in tk.split("_"):
                    ws.append(dict(text=sub, key=key))
            line_words.append(ws)
        flat = [w for ws in line_words for w in ws]
        last = h - 0.4
        times = []
        for w in flat:
            n = norm(w["text"]); cand = [n] + [norm(x) for x in alias.get(n, [])]
            m = None
            for p in pool:
                if p["s"] < last - 0.05 or p["s"] > e_line + 1.5:
                    continue
                pn = norm(p["w"])
                if pn in cand or any(pn.startswith(c) for c in cand if len(c) > 2):
                    m = p; break
            if m:
                times.append((m["s"], m["e"])); last = m["s"] + 0.01
            else:
                times.append(None)
        if times and times[0] is None:
            times[0] = (h, h + 0.2)
        for k in range(len(times)):
            if times[k] is None:
                nxt = next(((kk, times[kk]) for kk in range(k + 1, len(times)) if times[kk]), None)
                a0 = times[k - 1][0]
                b0 = nxt[1][0] if nxt else a0 + 0.22 * (len(times) - k + 1)
                span = (nxt[0] if nxt else len(times)) - (k - 1)
                t = a0 + (b0 - a0) / max(1, span)
                times[k] = (t, t + 0.2)
        for w, t in zip(flat, times):
            w["t"] = round(t[0], 3); w["e"] = round(t[1], 3)
        for k in range(1, len(flat)):
            flat[k]["t"] = max(flat[k]["t"], round(flat[k - 1]["t"] + 0.06, 3))
        k0 = 0
        for j, ws in enumerate(line_words):
            caps.append(dict(words=ws, s=ws[0]["t"], orig=li, sm=round(new_to_master(segs, ws[0]["t"]), 3), sent=(j == 0)))
            k0 += len(ws)

    caps.sort(key=lambda c: c["s"])
    for c in caps:
        if c["words"]:
            c["words"][0]["text"] = upper_first(c["words"][0]["text"])
    hold = [tuple(x) for x in C.get("hold", [])]
    for i, c in enumerate(caps):
        if c.get("desc"):
            continue
        last = c["words"][-1]
        nxt = caps[i + 1]["s"] if i + 1 < len(caps) else DUR
        c["e"] = round(min(nxt - C["gap_before_next_s"], max(last["e"] + C["hold_after_last_word_s"], last["t"] + 0.6), DUR), 3)
        for h0, h1 in hold:  # owner-inserted titles: end captions before them / start after them
            if c["s"] < h1 and c["e"] > h0:
                if c["s"] < h0:
                    c["e"] = round(h0, 3)
                else:
                    c["s"] = round(h1, 3)
                    for w in c["words"]:
                        w["t"] = max(w["t"], round(h1, 3))
    bands = C.get("bands", [])
    for c in caps:
        c["band"], c["base"] = C["default_band"], C["default_base"]
        for b in bands:
            if b["start"] <= c["s"] < b["end"]:
                c["band"], c["base"] = b["band"], b["base"]
    json.dump(caps, open(a.out, "w"), ensure_ascii=False, indent=0)
    print(len(caps), "captions,", sum(1 for c in caps if c["sent"]), "sentence starts ->", a.out)
    for s, e, t in skipped:
        print("SKIPPED unclear %.2f-%.2f: %s" % (s, e, t))
    for c in caps:
        print("%s %6.2f-%6.2f %-6s %4d %s" % ("*" if c["sent"] else " ", c["s"], c["e"], c["band"], c["base"],
              " ".join(("[" + w["text"] + "]") if w.get("key") else w["text"] for w in c["words"])))


if __name__ == "__main__":
    main()
