---
name: manachi-vertical-edit
description: Use when post-producing a Vietnamese 9:16 talking-head or behind-the-scenes video for the Manachi kimbap shop for TikTok/Reels - cut stumbles, word-by-word subtitles, hook sounds, punch-ins, music and a 1080p master.
---

# Manachi vertical edit (9:16, Vietnamese talking-head)

Turns a vertical source clip into a ready-to-post 1080x1920 video: cleaned speech, word-synced subtitles in the
owner's caption style, one light hook sound per subtitle sentence, framing changes about every 5 s, fitting
background music, mastered loudness. All scripts are in `scripts/`, settings in `config/example.yaml`,
style references in `style/`. Commands below assume a project folder with `source.*`, `work/`, `config.yaml`,
and `S=<skill folder>/scripts`.

## Owner rules (must follow)

1. **Subtitles look**: white text, keywords yellow (#F2B33D), soft rounded **Nunito Black, weight 900**, dark outline
   (#0B0C12) + soft shadow. **Capitalize the first letter of each subtitle.** Yellow is the main accent, never pink.
2. **Subtitle placement**: fully in a **top band** (above the heads / on the blank wall) or a **bottom band** (on the
   table, above the app UI). Never across faces, bodies, or the product, never mid-frame. Pick the band per range
   (`captions.bands`) after looking at frames.
3. **Subtitles never run ahead of speech**: each word starts drawing at its word start minus at most 0.03 s
   (`lead_s`, clamped to 0.03 in render.py). Check with `qa.py sync`.
   - Known bug: **Demucs writes vocal stems at 44.1 kHz**. If a stem is read or treated as 48 kHz, word times drift
     by 48000/44100 (~8.8 %) and subtitles slide against the voice. Fix: resample the stem with
     `scipy.signal.resample_poly(v, 160, 147)` (done in `prepare.py separate`, which also prints an alignment lag
     that must be ~0 ms), and extract audio with ffmpeg `-ar 48000`.
4. **Hook sounds**: exactly **one light whoosh at the start of each subtitle sentence**, never a click on every word
   ("cọc cọc" was rejected). **Scene-transition sounds must vary** (swish, ting, sparkle...), never the same sound on
   every cut.
5. **Framing**: change framing (zoom in/out, punch-in) **at least every ~5 s**; static shots feel too still. When two
   people talk, punch in on the **active speaker's face** and alternate between the two.
6. **Owner insertions**: titles, text or sounds the owner already put in the video stay **unchanged**. List their time
   ranges in `captions.hold` / `framing.hold` so captions move out of the way and no zoom touches them.
7. **Background music**: fits the content, moderate volume, about **8 dB under speech**, ducked while people talk.
   Default reference style: gentle bossa nova like **"Citrus Record Light" by FreeVibeVault** (nylon guitar, brushed
   drums, upright bass, ~92 BPM), CC BY 4.0, credit **"Music by FreeVibeVault via FreeVibeVault"**. The mp3 is **not**
   bundled (licence/size): download it from the track page listed in `style/music_style.md` and set `audio.music`.
8. **Behind-the-scenes (hậu trường) videos**: add **meme expressions** (speech bubbles, sweat drops, question marks,
   hearts...) on the funny beats and use **cheerful music that accents** the meme/action moments.
9. **Picture quality = source**: **no extra sharpening, no grading**, no downscaled or heavily compressed copies.
   **Never deliver 540p** (or 720p). Deliver **1080x1920, H.264 High, AAC 48 kHz, +faststart, under ~95 MB**, master
   about **-11 LUFS**, true peak **<= -1 dBTP**.
10. **Accuracy**: do **not invent subtitles for unclear speech**; mark those rows with `?` in lines.txt and leave them
    unsubtitled (or ask the owner). Subtitles must be complete for clear speech. Offer **descriptive text** for silent
    stretches (rows starting with `~`), because empty shots feel static.
11. Talk to the owner in Vietnamese; keep files named clearly; send the Drive link plus a direct download link when a
    chat attachment is too big for the phone.

## Recipe

### 0. Project setup
```bash
mkdir -p work final && cp <skill>/config/example.yaml config.yaml
python3 $S/prepare.py info --src source.mov      # resolution, fps, audio sample rate, duration
```
Note whether the clip is behind-the-scenes, whether the owner already inserted titles/sounds, and who speaks.

### 1. Get the source
Use the file the owner sent. For a public link: `python3 $S/prepare.py download --url <link> --out source.mp4`.
For a Drive file use the Drive connector / download tool available to you. Keep the original untouched.

### 2. Audio extraction, vocal separation, transcription
```bash
python3 $S/prepare.py audio      --src source.mov --work work      # a48.wav (48 kHz), a16.wav
python3 $S/prepare.py separate   --work work                      # Demucs -> vocals48.wav, voc16.wav (160/147 resample)
python3 $S/prepare.py transcribe --work work --prompt "Manachi kimbap ..."   # -> work/asr.json with word times
```
Listen to the audio and correct the transcript. Write `lines.txt` (format in `examples/lines_example.txt`):
one subtitle line per row after splitting sentences with `/`, `*keyword` for yellow words, `?` for unclear speech,
`~` for descriptive text on silent stretches. Remove stumbles / repeated takes from the text; if the owner wants
them cut from the picture too, cut the source first (or supply a `cutmap.json`) and re-run step 2.

### 3. Captions
```bash
python3 $S/mkcaps.py --lines lines.txt --asr work/asr.json --video source.mov --config config.yaml --out work/caps.json
```
Sets sentence starts (`sent`), capitalizes first letters, maps ASR word times, ends each caption before the next.
Then look at frames and set `captions.bands` (top/bottom, baseline px) so no caption covers faces or the product.

### 4. Framing plan
```bash
python3 $S/analyze.py --src source.mov --work work --yunet <yunet.onnx>     # cuts.json + faces.json
python3 $S/plan.py --faces work/faces.json --cuts work/cuts.json --caps work/caps.json \
    --video source.mov --config config.yaml --out work/plan.json
```
Optionally fill `framing.speakers` + `framing.speaker_side` so punch-ins follow the active speaker; otherwise
two-person shots alternate left/right. Review the printed plan: no piece longer than ~5 s, punch-ins centred on faces,
owner titles held at 1.0x. Edit `plan.json` by hand where needed (kinds: W wide, M medium, L/R face punch-in,
P product push/pull, CU/CU+ close-up).

### 5. Hooks, transition sounds, music, master
```bash
python3 $S/audio.py --work work --caps work/caps.json --config config.yaml --cuts work/cuts.json
```
Builds dialogue, music bed (~8 dB under speech, lifted in pauses, faded in/out), one whoosh per sentence start,
varied transition sounds on cuts, then compresses, limits and masters to -11 LUFS. Set `audio.music` in the config.
For behind-the-scenes clips choose a cheerful track and put accent sounds on meme/action beats via
`audio.transitions`.

### 6. Render
```bash
python3 $S/render.py --src source.mov --audio work/master.wav --caps work/caps.json --plan work/plan.json \
    --cuts work/cuts.json --config config.yaml --out work/full_hq.mp4
# quick checks: --still 12.5 qa/t12.png   or a preview range: --t0 10 --dur 5
```
No sharpening or grading is applied (GA = null). Behind-the-scenes meme stickers are composited as an extra pass
(not automated here); keep them in the top/bottom bands too.

### 7. Export
```bash
python3 $S/export.py --video work/full_hq.mp4 --audio work/master.wav --out final/<name>_1080p.mp4 --max-mb 95
```

### 8. QA
```bash
python3 $S/qa.py check   --video final/<name>_1080p.mp4
python3 $S/qa.py frames  --video final/<name>_1080p.mp4 --caps work/caps.json --out qa
python3 $S/qa.py sync    --video final/<name>_1080p.mp4 --caps work/caps.json --index 3 --out qa/sync3.png
python3 $S/qa.py compare --src source.mov --video final/<name>_1080p.mp4 --times 3,40,100 --out qa/cmp.png
```
Checklist: `check` PASS; captions only in top/bottom bands, never on faces/product; first letters capitalized;
keywords yellow; words appear with the voice, not before (sync strip: the frame just before word start - 0.03 s has no
new word); one whoosh per sentence, no per-word clicks; transition sounds vary; framing changes about every 5 s;
owner insertions intact; output looks like the source in sharpness and colour (compare sheet); listen that music
stays under the voice. For CC BY music, include the attribution in the post text.

### 9. Deliver
Send the 1080p file (Drive link + direct download link if the chat file is large). Never send a 540p preview as the
deliverable.

## Files
- `scripts/prepare.py` info / download / audio / separate / transcribe
- `scripts/mkcaps.py` lines.txt + asr.json -> caps.json
- `scripts/analyze.py` scene cuts + face boxes
- `scripts/plan.py` framing plan
- `scripts/audio.py` mix + hooks + transitions + master
- `scripts/render.py` framing + captions render
- `scripts/export.py` final 1080p encode under the size limit
- `scripts/qa.py` delivery checks, caption sheets, sync strip, source comparison
- `scripts/make_sfx.py` regenerates the synthesized SFX in `assets/sfx/`
- `style/` caption and music style notes, plus the earlier caption-style skill texts for reference
