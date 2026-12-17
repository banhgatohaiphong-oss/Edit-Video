# manachi-vertical-edit

Reusable skill for post-producing Vietnamese 9:16 talking-head videos (Manachi kimbap shop) for TikTok/Reels.
Start with [SKILL.md](SKILL.md) (rules + recipe).

## Setup

- Linux, Python 3.10+, ffmpeg/ffprobe on PATH. CPU is enough; ~8 GB RAM recommended.
- `pip install -r requirements.txt` (faster-whisper, Demucs + torch, numpy, scipy, soundfile, pyloudnorm, OpenCV, Pillow, PyYAML; yt-dlp optional).
- Font: Nunito variable font (SIL OFL 1.1, licence in `assets/fonts/OFL-Nunito.txt`) is bundled in `assets/fonts/`.
- SFX: synthesized, bundled in `assets/sfx/` (regenerate with `python3 scripts/make_sfx.py --out assets/sfx`).
- Face model (optional but recommended): YuNet `face_detection_yunet_2023mar.onnx` from the OpenCV Zoo
  (https://github.com/opencv/opencv_zoo). Pass `--yunet <path>` to `analyze.py`; without it a Haar cascade is used.
- Music is **not bundled**. Supply your own licensed track and set `audio.music` in `config.yaml`. Default style
  reference: "Citrus Record Light" by FreeVibeVault (CC BY 4.0, credit "Music by FreeVibeVault via FreeVibeVault"),
  see `style/music_style.md`.

## Layout

```
SKILL.md            rules + step-by-step recipe
README.md           this file
scripts/            CLI scripts (each supports --help)
config/example.yaml project settings (copy to your project as config.yaml)
examples/           small sample lines.txt, caps.json, plan.json, hooks.json
style/              caption_style.md, music_style.md, earlier caption-style skill texts
assets/fonts/       Nunito (OFL)
assets/sfx/         whoosh, pop, swish, ting, sparkle (synthesized)
requirements.txt
```

## Usage (project folder)

```bash
S=/path/to/manachi-vertical-edit/scripts
cp /path/to/manachi-vertical-edit/config/example.yaml config.yaml
python3 $S/prepare.py audio      --src source.mov --work work
python3 $S/prepare.py separate   --work work
python3 $S/prepare.py transcribe --work work
# write lines.txt after reviewing the transcript
python3 $S/mkcaps.py  --lines lines.txt --asr work/asr.json --video source.mov --config config.yaml --out work/caps.json
python3 $S/analyze.py --src source.mov --work work --yunet yunet.onnx
python3 $S/plan.py    --faces work/faces.json --cuts work/cuts.json --caps work/caps.json --video source.mov --config config.yaml --out work/plan.json
python3 $S/audio.py   --work work --caps work/caps.json --config config.yaml --cuts work/cuts.json
python3 $S/render.py  --src source.mov --audio work/master.wav --caps work/caps.json --plan work/plan.json --cuts work/cuts.json --config config.yaml --out work/full_hq.mp4
python3 $S/export.py  --video work/full_hq.mp4 --audio work/master.wav --out final/video_1080p.mp4
python3 $S/qa.py check --video final/video_1080p.mp4
```

## Data formats

- `lines.txt`: `start|end|text`; `/` splits subtitle lines, `*word` = yellow keyword, `?` prefix = unclear (skipped),
  `~` prefix = descriptive text for a silent stretch.
- `caps.json`: list of `{words:[{text,key,t,e}], s, e, sent, band, base}`; `base` is the baseline y in px.
- `plan.json`: list of `{s, e, kind, z0, z1, cx, cy}`; zoom from z0 to z1 around centre (cx, cy) in 1080x1920 px.
- `cutmap.json` (optional): `{"cuts":[...], "offs":[...]}` when audio of a re-cut timeline maps back to a master timeline.

## Related

- [editor-skill-2](https://github.com/tuananhops/editor-skill-2) (third-party, tuananhops): an earlier vertical
  talking-head editing pipeline. It is a reference only; none of its code is copied here. Its YuNet model and
  forced-alignment helper (MMS) can be used optionally for face detection / finer word alignment.
- The SFX synthesis in `scripts/make_sfx.py` is a cleaned copy of a small generator written for earlier edits of
  these videos (whoosh/swish/ting/pop/sparkle); the click sound was dropped on purpose.
