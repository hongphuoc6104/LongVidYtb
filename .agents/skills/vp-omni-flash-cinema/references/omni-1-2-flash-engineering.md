# Omni 1.2 Flash (`macaron_cookie`) Engineering & Multi-T4 NVENC Reference

SSOT modules: `sys/flow_cdp/flow_rpc.py`, `sys/flow_cdp/cdp_direct_client.py`, `sys/flow_video/scene_map_planner.py`, `sys/flow_video/sparkle_unblend.py`, `sys/fx_warehouse/reborn_long_cinema.py`, and `sys/tools/produce_reborn_long_pilot.py`.

## 1. Model Lifecycle & `1.0x` Variable-Duration Gearbox

`VIDEO_MODEL = "macaron_cookie_i2v_fl_8s"` (`Omni 1.2 Flash`) is the primary video generation model across Video Pilot, ahead of `veo_3_1_lite` (`10c` Seam Mode). Retired/retiring models (`veo_extend` retired `2026-11-05`; `veo_3_1_fast`, `veo_3_1_i2v_s_fast`, `veo_3_1_i2v_s_fast_fl`, `veo_3_1_i2v_s_quality`, `veo_3_1_i2v_s_fl`, `omni_flash_i2v`, `abra_i2v` retiring `2026-12-05`) are flagged by `is_video_model_deprecated()`.

### Variable-Duration Gearbox (`OMNI_1_2_VARIABLE_DURATIONS = (4, 6, 8, 10)`)
Selected via `plan_omni_1_2_variable_duration_shot()` (`reborn_long_cinema.py`) and `plan_omni12_variable_gearbox()` (`scene_map_planner.py`) so every beat plays at **`1.0x` real-time cadence**:

| Effective Audio Window | Resolved Duration | Start-Frame Key (`eb1hJf`) | Frame-Link Key (`nprQif`) | Credits (`OMNI_1_2_CREDIT_COSTS`) | Shot Tier & Choreography |
|---|---|---|---|---:|---|
| `<= 4.0s` | `4s` | `macaron_cookie_i2v_4s` | `macaron_cookie_i2v_fl_4s` | `12c` | `short_kinetic_4s`: `[0-4s]` tight single-action kinetic cut |
| `4.0s – 5.8s` | `6s` | `macaron_cookie_i2v_6s` | `macaron_cookie_i2v_fl_6s` | `18c` | `medium_pov_6s`: `[0-3s]` POV action -> `[3-6s]` push into physical tension |
| `5.8s – 7.8s` | `8s` | `macaron_cookie_i2v_8s` | `macaron_cookie_i2v_fl_8s` | `24c` | `continuous_glide_8s`: `[0-4s]` tactical trajectory -> `[4-8s]` horizon glide |
| `> 7.8s` | `10s` | `macaron_cookie_i2v_10s` | `macaron_cookie_i2v_fl_10s` | `30c` | `epic_unbroken_long_take_10s`: `[0-3.2s]` -> `[3.2-7.0s]` -> `[7.0-10.0s]` |

## 2. Continuous 2-Frame Chains (`nprQif`) vs Seam Boundary Cuts (`eb1hJf`)

- **Continuous 2-Frame Chains (`nprQif`, `START_END_FRAMES`)**: Submits both `first_frame_media_id` and `last_frame_media_id` via `macaron_cookie_i2v_fl_{4s|6s|8s|10s}`. Route here **only** when consecutive beats share identical cast (or both are character-free) AND matching lighting (`_casts_compatible_for_frame_link()` + `same_light` in `route_pair_transition_mode()`).
- **Seam Boundary Cuts (`eb1hJf`, `START_FRAME`)**: Submits `first_frame_media_id` only (`end_frame_path=None`) via `macaron_cookie_i2v_{4s|6s|8s|10s}` or `veo_3_1_lite` (`10c` flat for `4s/6s/8s @ 720p`). Mandatory whenever cast, location, camera scale, or lighting jumps so `nprQif` never morphs or melts unrelated subjects.

## 3. V4.2 Anti-IP-Ban & 46-Profile Pool Operations

- **Pacing & Worker Caps**:
  - `stagger_cross_process_action("chrome_launch", min_interval_sec=3.2, jitter_sec=0.6)`
  - `stagger_cross_process_action("flow_rpc_submit", min_interval_sec=1.55, jitter_sec=0.35)` (images/uploads)
  - `stagger_cross_process_action("flow_video_rpc_submit", min_interval_sec=4.2, jitter_sec=0.8)` (~12–14 `eb1hJf`/`nprQif` submits/min host-wide)
  - Video Chrome workers capped at **`<= 3`** (`--vid-workers auto = 3`, `max_vid_workers = 3`); image workers `4..6`.
  - Rolling wave cap: **`<= 55` video clips per rolling 60 minutes** with a 10–15 minute breather between waves.
- **Pool Rotation, Fresh `jHPbke` & `maseQ` Sidecars (`46` Profiles, `24,325+` Credits)**:
  - Enable `VP_FLOW_DISPERSION_POOL=1` across all authenticated non-Studio Flow profiles (`profile_1..46+`, `24,325+` pooled credits in active fleet ledger `~/.config/video-pilot/flow/credits.json`).
  - Always create a fresh `0c` `jHPbke` project (`ensure_project_id(force_new=True)`) on new sessions.
  - Keep context frames saved locally on disk with JSON sidecars so any rotated profile can re-upload via `maseQ` (`0c`) without reusing stale cross-account `media_id` handles.

## 4. Sparkle Cleanup, `1.08–1.12x` Overscan & 6-Frame `motion-police`

1. **Exact Inverse-Alpha Sparkle Unblending (`sys/flow_video/sparkle_unblend.py`)**:
   - `BELUGA` `1376x768` (`16:9`) / `768x1376` (`9:16`): `[h-132:h-64, w-132:w-64]` (`68x68` star) cleaned via `clean_beluga_sparkle_pil()` / `clean_beluga_sparkle_file()`.
   - `Omni Flash` `1280x720` (`16:9`) / `720x1280` (`9:16`): `[h-148:h-92, w-148:w-92]` (`56x56` star) cleaned via `clean_omni_video_sparkle_mp4()` (`cv2.matchTemplate` / inverse-alpha recovery) + idempotent `.json` sidecar (`sparkle_unblended=True`).
2. **Render-Stage Hygiene (`validate_sparkle_cleanup_contract()`)**:
   - `spec.delogo = True` (`ANTI_AI_QA_RULES["flow_sparkle_cleanup"]`).
   - Overscan crop: `min_mp4_overscan = 1.08` (`1.12x` applied on moving Flow clips in `REMOTE_REBORN_CHUNK_NVENC_SCRIPT`), `min_png_overscan = 1.015` (`1.03x` on BELUGA frames).
   - Channel watermark pinned at `W-w-36:H-h-36`.
3. **6-Frame `motion-police` Audit**:
   - Inspect frames at **`0%, 20%, 40%, 60%, 80%, 95%`** of every moving clip before Colab T4 render.
   - Reject deformed hands, floating oars, 180° instant hull flips, modern flags, or tail melt; either trigger surgical re-roll (`max_reroll_rounds=3`) or attach a `clean_window_sec` trim cap (`motion_audit*.json`) so NVENC trims strictly inside clean frames.

## 5. Unlimited Multi-T4 Zero-Overhang Chunked NVENC (`Stage 3`)

- **Act-Aligned Chunking (`partition_segments_into_chunks()`)**: Splits 85–120+ beat timelines into chunks of `<= max_chunk_beats` (default `13..16`), keeping each Colab FFmpeg filtergraph lean to prevent T4 RAM OOM.
- **Zero-Overhang Boundary Rule**: Every internal chunk boundary sets `last_s["overhang_frames"] = 0` (`encode_frames = base_frames`, `xfade_transition = "none"`), guaranteeing `sum(c["chunk_frames"]) == round(total_audio_dur * fps)` to the exact frame so local `ffmpeg -f concat -safe 0 -c:v copy -c:a copy` muxes with zero A/V drift.
- **Per-Chunk Mini-Bundles & LPT Dispatch**: `build_chunk_mini_bundles()` packs only that chunk's clips/plates into `< 35MB` `ZIP_STORED` bundles (`MAX_COLAB_UPLOAD_PART_BYTES`); `resolve_colab_render_workers(requested, available_unique_accounts)` in `reborn_long_cinema.py` scales freely to `max(1, available_unique_accounts)` with zero `<= 6` hard cap; `assign_chunks_to_workers()` balances heaviest-first chunks across all idle Colab T4 accounts (`_dispatch_reborn_chunks_parallel()`); remote `/dev/shm` `h264_nvenc` (`-preset p4 -rc vbr -cq 16 -b:v 12M -bf 0 -g 30`) executes with guaranteed `pm.stop_pool(..., unassign_server=True)` (`colab stop`) in `finally:`.
