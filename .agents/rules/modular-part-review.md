---
trigger: always_on
description: Modular multi-part review and surgical single-part re-render contract for long-form videos (>= 3 minutes).
---

# Modular Part Review & Surgical Re-Render (`parts/`)

1. **Act-Aligned Review Parts (`video/<job_id>/parts/`)**:
   - Any long-form video (`>= 3m`, `long_16x9`, or multi-act AI film) MUST be rendered as standalone, self-contained reviewable MP4 parts (`part_01_<slug>.mp4 .. part_0N_<slug>.mp4`) aligned on zero-overhang Act boundaries (`overhang_frames == 0`: `hard_cut` or `fade_black`).
   - Each `part_0k_<slug>.mp4` carries its own synced NVENC video (`h264_nvenc -bf 0 -g 30`) and matching `-11.0 LUFS / <= -1.0 dBTP` AAC audio slice so the user can inspect each part independently.
   - Maintain `video/<job_id>/parts/part_lock_manifest.json` tracking `part_num`, `slug`, `path`, `shot_ids`, `duration_sec`, `frames`, `sha256`, and `locked` boolean.

2. **Lossless Full Assembly**:
   - Stitch the full episode (`video/<job_id>/<output>.mp4`) via lossless `ffmpeg -f concat -safe 0 -c:v copy -c:a copy` across `part_01..part_0N` with zero full re-encode.

3. **Surgical Single-Part Repair (`--only-parts`)**:
   - When approved parts (e.g. Parts `1, 2, 4`) are good and only one part (e.g. Part `3`) needs fixes, lock approved parts (`locked: true` / `--lock-parts`), edit/re-roll/re-render **ONLY** `--only-parts 3`, verify byte-identical `sha256` hashes on all locked parts, and re-concatenate the full master MP4 in `< 5s`.
