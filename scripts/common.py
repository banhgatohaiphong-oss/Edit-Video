"""Shared helpers for the manachi-vertical-edit scripts (config loading, probing, audio IO)."""
import json, os, subprocess, sys
import numpy as np

SR = 48000
SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULTS = {
    "video": {"width": 1080, "height": 1920, "fps": 30},
    "captions": {
        "font": "assets/fonts/Nunito-VariableFont_wght.ttf", "font_weight": 900,
        "size": 72, "min_size": 50, "max_width": 930,
        "white": [255, 255, 255], "yellow": [242, 179, 61], "outline": [11, 12, 18],
        "lead_s": 0.03, "slide_px": 36, "fade_s": 0.20,
        "hold_after_last_word_s": 0.5, "gap_before_next_s": 0.02,
        "default_band": "top", "default_base": 330,
        "bands": [], "hold": [],
        "sentence_pause_s": 0.45,
    },
    "framing": {
        "max_piece_s": 5.0, "split_above_s": 5.6, "target_piece_s": 4.8,
        "transition_s": 0.22,
        "two_face_w_min": 0.10, "two_face_w_max": 0.33, "closeup_face_w": 0.34,
        "face_zoom": [1.40, 1.45], "medium_zoom": [1.20, 1.25],
        "wide_zoom": [1.00, 1.06], "product_zoom": [1.00, 1.08],
        "cuts": [], "hold": [], "speakers": [], "speaker_side": {},
    },
    "audio": {
        "music": None, "music_under_speech_db": -8.0, "music_pause_lift_db": 3.5,
        "music_fade_in_s": 2.0, "music_fade_out_s": 3.0, "loop_crossfade_s": 3.0,
        "hook_sounds": [], "hook_under_speech_db": 13.0, "hook_min_gap_s": 1.0,
        "transition_sounds": [], "transitions": [], "transition_under_speech_db": 16.0,
        "target_lufs": -11.0, "limiter_ceiling_db": -2.6,
        "compress": "acompressor=threshold=-22dB:ratio=2.5:attack=8:release=160:knee=4",
    },
    "export": {"max_size_mb": 95.0, "audio_kbps": 192, "preset": "slow"},
}


def _merge(a, b):
    out = dict(a)
    for k, v in (b or {}).items():
        out[k] = _merge(a[k], v) if isinstance(v, dict) and isinstance(a.get(k), dict) else v
    return out


def load_config(path=None):
    """Load YAML or JSON config merged over DEFAULTS. Relative paths are relative to the config file."""
    cfg = json.loads(json.dumps(DEFAULTS))
    cfg_dir = os.getcwd()
    if path:
        cfg_dir = os.path.dirname(os.path.abspath(path))
        with open(path, encoding="utf8") as f:
            if path.endswith((".yaml", ".yml")):
                import yaml
                user = yaml.safe_load(f) or {}
            else:
                user = json.load(f)
        cfg = _merge(cfg, user)
    cfg["_dir"] = cfg_dir
    return cfg


def resolve(cfg, p):
    """Resolve a path: absolute stays, else relative to the config dir; 'skill:' prefix = skill folder."""
    if not p:
        return p
    if p.startswith("skill:"):
        return os.path.join(SKILL_DIR, p[6:])
    return p if os.path.isabs(p) else os.path.join(cfg["_dir"], p)


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate,sample_rate,profile,bit_rate",
                        "-of", "json", path], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def duration(path):
    return float(probe(path)["format"]["duration"])


def read_audio(path, sr=SR):
    """Read any audio/video file as float32 stereo at sr via ffmpeg (ffmpeg resamples correctly,
    which avoids the 44.1 kHz vs 48 kHz drift you get when Demucs stems are read as if they were 48 kHz)."""
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "2", "-ar", str(sr),
                        "-f", "f32le", "-"], capture_output=True, check=True)
    return np.frombuffer(p.stdout, np.float32).reshape(-1, 2).astype(np.float64)


def write_audio(path, x, sr=SR, subtype="FLOAT"):
    import soundfile as sf
    sf.write(path, x, sr, subtype=subtype)


def die(msg):
    print("ERROR:", msg, file=sys.stderr)
    sys.exit(2)
