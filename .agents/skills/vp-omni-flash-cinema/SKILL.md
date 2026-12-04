---
name: vp-omni-flash-cinema
description: "Use this skill when designing, routing, auditing, or rendering Omni 1.2 Flash (macaron_cookie) cinema videos, 1FPS forensic cinema timelines (gqrvfaRUOGY blueprint), 4-layer soundstages, or multi-T4 chunked NVENC encodes."
---

# VP Omni Flash Cinema (`vp-omni-flash-cinema`)

Codifies the production architecture for **`Omni 1.2 Flash` (`macaron_cookie`)** long-form and short-form AI docudramas, combining Google Flow `1.0x` variable-duration routing, the `gqrvfaRUOGY` (`3.41M`-view) 1FPS + 4-Layer Demucs forensic cinema blueprint, and Unlimited Multi-T4 Zero-Overhang Chunked NVENC rendering.

## 1. Model Primacy, Gearbox & Anti-IP-Ban Pool Operations
- **Primary Video Model**: `Omni 1.2 Flash` (`macaron_cookie_i2v_{4s|6s|8s|10s}` via `eb1hJf` Start-Frame & `macaron_cookie_i2v_fl_{4s|6s|8s|10s}` via `nprQif` Frame-Link, costing `12 / 18 / 24 / 30` credits at `720p`) ahead of `veo_3_1_lite` (`10c` Seam Mode). Retire `veo_3_1_fast`, `veo_3_1_quality`, and `omni_1_1` (`abra`) before `2026-12-05`.
- **`1.0x` Variable-Duration Gearbox**: `plan_omni_1_2_variable_duration_shot()` maps beat duration onto native `4s / 6s / 8s / 10s` clips (`<=4.0s -> 4s`, `4.0–5.8s -> 6s`, `5.8–7.8s -> 8s`, `>7.8s -> 10s`) so every shot plays at `1.0x` real-time cadence without unnatural speed-up or slow-mo stutter.
- **Routing (`nprQif` vs `eb1hJf`)**: Use `nprQif` Continuous 2-Frame Chains ONLY when consecutive beats share identical cast (or both are character-free) AND matching lighting. Route cast, location, or lighting jumps through `eb1hJf` Seam boundary cuts (`veo_3_1_lite` `10c` or `macaron_cookie_i2v_*`) to eliminate face morphing.
- **V4.2 Anti-IP-Ban (`46` Profiles / `24,325+` Pool Credits)**: Enforce `flow_video_rpc_submit` (`4.2s + 0.8s` jitter), `<= 3` concurrent video Chrome workers, `<= 55` video clips per rolling 60-minute wave, fresh `0c` `jHPbke` projects per session, and local context frames for `maseQ` re-upload across the `46`-profile pool (`VP_FLOW_DISPERSION_POOL=1`).

## 2. `gqrvfaRUOGY` Forensic Cinema Blueprint (`3.55s` ASL & 4-Layer Soundstage)
- **Pacing & Cuts**: Target **`3.55s` ASL** (`0` shots `>= 10s`, `60.5%` in `2–4s`) with **`70%` `hard_cut` / `24%` `cross_dissolve` (`0.50s`) / `6%` `fade_black`** transitions and Compress-then-Explode curves (`7.0–9.0s` setup -> `0.85s` silence drop -> `3.5–4.6s` climax cuts).
- **Camera & Lighting Regimes**: Rotate 6 shot classes (`1st_person_pov >= 18%`, `macro_prop >= 15%`, `frame_within_frame >= 1`, `high_angle_drone`, `council_blocking`, `over_the_shoulder` / `wide_establishing`) across `#F49845` torchlight (`<10%`), `#151618` night mudflat (`60%`), and `#D1DBDF` dawn fog (`30%`).
- **Color, `hybrid_85_15` & Hygiene**: Harmonize shots via Reinhard CIE Lab transfer (`match_frame_to_act_palette()`) + Kodak 2383 (`build_35mm_anti_ai_grade_filter()`). In `hybrid_85_15`, allocate `12–20%` (`15%` target) to `spatial_terrain_ops` (`75%` peripheral spotlight vignette) and `forensic_evidence_reveal` (Zero-Box `#FFF5D6`). Run 6-frame `motion-police` (`0%, 20%, 40%, 60%, 80%, 95%`), Flow sparkle unblending + `delogo`, `1.08–1.12x` overscan, and `W-w-36:H-h-36` logo pinning.
- **4-Layer Soundstage**: Layer 1 `0.96x` `138Hz` narrator (`omnivoice_narrator`), Layer 2 `0.0ms`-drift Flow native dialogue (`flow_native`), Layer 3 SoundBible physical SFX transients, Layer 4 CC0 orchestral BGM (`-9.8 dB` speech-to-instrumental separation, `+6.2 dB` pause-swell boost), mastered to **`-11.0 LUFS / <= -1.0 dBTP`**.

## 3. Multi-T4 Zero-Overhang Chunked NVENC, 20–25m 9-Part Epics & Audit Workflow
- **Chunked Render & Modular Parts**: `partition_segments_into_chunks()` groups beats into Act-aligned `<= 16`-beat chunks, zeroes boundary `overhang_frames = 0` for frame-exact local `ffmpeg -f concat -c:v copy`, dispatches `<35MB` `ZIP_STORED` mini-bundles across parallel Colab T4 `/dev/shm` workers, and guarantees `colab stop`. Follow [modular-part-review.md](../../rules/modular-part-review.md) to export standalone `parts/part_01..0N.mp4` + `part_lock_manifest.json` so flagged sections repair via `--only-parts` without re-rendering approved parts.
- **20–25m Multi-Wave 9-Part Epic Architecture (`3 Waves × 3 Parts`)**: For flagship `20m–25m` (`~230–260` shots) historical docudramas on any campaign topic, apply [epic-20m-modular-docudrama-sop.md](./references/epic-20m-modular-docudrama-sop.md): `0–65s` high-voltage cross-wave Cold-Open Trailer (`crowd_doubler`), 4 emotional peaks (`Bi tráng`, `Anh dũng`, `Chiến đấu nổi da gà`, `Tự hào dân tộc`), `10s` oner `Slice A/B` non-adjacent intercutting (`<= 50` clips/wave), 2-line `CHAPTER_PLATES`, first-appearance `CHAR_INTROS`, Vietnamese coda-preserving OmniVoice, and 4 daylight/fire contrast `16:9` thumbnails `< 2MB`.
- **Audit CLI**: Validate any spec before Flow harvest or T4 render with [audit_omni_cinema_pack.py](./scripts/audit_omni_cinema_pack.py):
  ```bash
  PYTHONPATH=sys sys/.venv/bin/python .agents/skills/vp-omni-flash-cinema/scripts/audit_omni_cinema_pack.py --spec sys/runs/<job_id>/full_spec.json --strict
  ```

## 4. References & Companion Skills
- **Topic-Agnostic 20–25m 9-Part Epic Docudrama SOP**: [epic-20m-modular-docudrama-sop.md](./references/epic-20m-modular-docudrama-sop.md)
- **Omni 1.2 Flash Engineering, RPCs & Multi-T4 NVENC**: [omni-1-2-flash-engineering.md](./references/omni-1-2-flash-engineering.md)
- **`gqrvfaRUOGY` 1FPS + 4-Layer Demucs Forensic Blueprint**: [forensic-cinema-blueprint-938.md](./references/forensic-cinema-blueprint-938.md)
- **Character Anchors & Voice-DNA Lock**: [vp-character-studio](../vp-character-studio/SKILL.md) · **Flow CDP Pool**: [vp-flow-cdp](../vp-flow-cdp/SKILL.md) · **Colab T4 Bridge**: [vp-colab-bridge](../vp-colab-bridge/SKILL.md)
