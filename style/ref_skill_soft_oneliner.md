---
name: caption-style-soft-oneliner
description: >-
  Dùng khi dựng phụ đề cho video dọc tiếng Việt theo style chữ chủ đã chọn: một
  dòng chữ tròn đậm trắng viền tối, từ khoá vàng, từng chữ trượt vào khớp giọng
  nói, cụm nhấn VIẾT HOA vàng bay vào; sub chỉ ở dải trên/dưới, không che sản
  phẩm.
---
# Style phụ đề "soft one-liner + yellow fly-in title"

Full spec, renderer and patch scripts live in `/workspace/projects/style_ref/` (`caption_style.md`, `render_v3.py`, `patch_*.py`, example `project.py`, reference `ref.mp4`). Read `caption_style.md` first; it is the source of truth.

## Look
- One caption line per phrase (2–5 words), lower-case (proper nouns keep caps), centred.
- Font Nunito Black (900), ~64 px at 1080 wide, white fill, ~5 px near-black outline (#0B0C12) + soft shadow, no box.
- Keywords (max ~2 per line) in the brand accent yellow (default #F2B33D).
- Emphasis title for key phrases: ALL CAPS, accent yellow, 6 px dark outline, faint yellow glow, ~72 px (84 for opening hook), placed under the caption line; its words are skipped from the caption so nothing is doubled.

## Motion
- Each word appears at its aligned word start − 30 ms, slides in from +36 px, fades 0→1 over 0.20 s ease-out cubic with slight horizontal motion blur. Line layout fixed for the phrase; exit is a hard cut.
- Title fly-in: scale 3.0→1.0, x +520→0 px, 0.34 s ease-out cubic, motion blur, fade-out 80 ms.

## Layout rules
- Captions only in a top band (caption y≈330, title y≈420) or bottom band (caption y≈1425, title y≈1508, above TikTok UI), chosen per shot so the band is free of product and faces. Never mid-frame over the product.
- Cards and CTA: cream background, dark-brown ink #2B1E12, yellow accent pills.

## Steps (editor-skill-2 pipeline)
1. Copy the pipeline lib into the project and replace `lib/render.py` with `/workspace/projects/style_ref/render_v3.py`; put Nunito (Google Fonts, OFL) in the project fonts dir. Don't edit the shared repo.
2. In `project.py` set `ACCENT`, per-shot `BANDS`, PAGES in lower case with `*keyword` marks, and title overlays (`kind='title'`).
3. Render stills at every shot, check bands are clear of product/faces, check consecutive frames of a word reveal and a title fly-in, zoom on Vietnamese diacritics; then full render and master to −11 LUFS.
