---
name: vp-flow-cdp
description: "Generate images and seamless multi-clip video chains via Flow CDP across a 39+ profile pool with adaptive tab sizing, credit ledger, and strict teardown."
---

# VP Flow CDP & Video Chain Skill (`vp-flow-cdp`)

Orchestrates Google Flow (`flow.google.com`) via CDP across a 39+ profile pool (`profile_1..39+`, ports `9222+` / `9270+`) for **BELUGA image generation** and **Omni 1.2 Flash (`macaron_cookie`) video chains**.

## 1. Six Mandatory Anti-IP-Ban & Speed Invariants
1. **GPU Headless Chrome (90% VRAM)**: Obey [gpu-headless-chrome.md](../../rules/gpu-headless-chrome.md) (`build_optimized_chrome_launch()`, `--headless=new --ozone-platform=x11 --force-gpu-mem-available-mb=1843`, zero SwiftShader CPU fallback).
2. **Staggered Chrome Launch**: `stagger_cross_process_action("chrome_launch", min_interval_sec=3.2, jitter_sec=0.6)`. Never launch browsers simultaneously.
3. **Global Jittered RPC Pacer (V4.2 Strategic Turbo)**: `stagger_cross_process_action("flow_rpc_submit", min_interval_sec=1.55, jitter_sec=0.35)` (~34–38 image/upload RPCs/min host-wide) plus `stagger_cross_process_action("flow_video_rpc_submit", min_interval_sec=4.2, jitter_sec=0.8)` (~13–14 `eb1hJf`/`nprQif` video RPCs/min host-wide) with `--vid-workers auto` = `3` and `--img-workers auto` = `4..6`.
4. **Full-Pool Account Rotation, Fresh `jHPbke` Projects & `maseQ` Re-Upload (`ERR-20261108-02` / `ERR-20261129-01`)**: Keep a healthy warm session running until `credits < 10` or Error 7/8; on Error 7/8 call `_refresh_recaptcha_session` once in place before rotating immediately through **all** remaining non-Studio signed-in accounts (`VP_FLOW_DISPERSION_POOL=1`, `VP_MAX_CONSECUTIVE_ERR7_PROFILES = max(18, len(eligible_profiles))`, re-probing `>12h` stale `credits.json` balances live via `query_credits()`). Always initialize an owned `0c` `jHPbke` project (`ensure_project_id(force_new=True)`) on new sessions, try both `macaron_cookie` (`18c`) and `veo_3_1_lite` (`10c` Seam Mode), keep context frames saved locally on disk for fresh `maseQ` re-upload whenever accounts switch, and quarantine `NO_AT_TOKEN` profiles to `unauthenticated_profiles.json`.
5. **Multi-Prompt `ogiZ0b` Batching**: Batch independent anchor prompts in groups of 2–4 via `generate_images_batch()`.
6. **55-Clips/Rolling-Hour Breather & Full-Pool Fallback Guard**: Google Flow enforces per-account and sliding-hour caps (~55–60 clips/hr across `eb1hJf`/`nprQif`). Cap each wave at **≤ 55 video clips per rolling 60 minutes** on a single host IP with a **10–15 minute quiet breather** between waves; if one account hits Error 7/8, keep rotating across all untested/stale accounts with fresh `project_id` + local `maseQ` re-upload and only trip `FLOW_HOST_IP_CIRCUIT_OPEN` after exhausting the full-pool threshold.

## 2. Model Lifecycle, Dual-Model Router & Credit Ledger (`sys/flow_cdp/credit_ledger.py`)
- **Deprecation Alert (2026)**: `Veo Extend` retired **Nov 5, 2026**; `Veo 3.1 Fast`, `Veo 3.1 Quality`, and `Omni 1.1` (`abra`) retire **Dec 5, 2026** (`is_video_model_deprecated()`). Default `VIDEO_MODEL` is **`macaron_cookie_i2v_fl_8s` (Omni 1.2 Flash)**.
- **Dual-Model Router (`sys/flow_video/scene_map_planner.py`, `motion_library.py`, `chain_planner.py`)**:
  - **Seam Mode (`veo_3_1_lite`, 10 credits flat for 4s/6s/8s @ 720p)**: Start-frame only (`end_frame_path=None`), 70–100w timecoded prompt (`[0-6.5s]` move + `[6.5-8s]` natural masked exit seam: `leaves_wipe`, `dark_opening`, `white_flash`, `dust_smoke_cloud`, `edge_pass`, `final_hold`), stitched with FFmpeg `0.15–0.20s` `xfade=fade` dissolve (`seam_dissolve_sec=0.18`). Mandatory when cast, location, or lighting changes (eliminates face morphing & cuts video credits ~60%).
  - **Frame-Link Mode (`omni_flash` `macaron_cookie`, 12–30c @ 720p)**: `start_end_frames` (`nprQif`), 40–70w prompt. Route ONLY when consecutive scenes share identical cast (or both character-free) AND matching lighting.
  - **`smart_max_flow` High-ROI Short Mode & 3-Ingredient Lock (`sys/short_engine/flow_stage.py`)**: Animates `100%` of Short beats as `flow_video` by routing Hook/`flow_native`/`frame_link`/Act 4 Climax to `omni_hero` (`macaron_cookie`) and remaining beats to `veo_lite_seam` (`veo_3_1_lite` `10c`), applying up to 3 `character_ids`/`ingredient_refs` (`REF_TYPE_IMAGE=1`) in Stage A and `format_isolated_flow_video_prompt()` separation (`SFX & Ambience: ... No background music.`) in Stage B.
  - **Viewing-Comfort Lock**: `nao_luoi`, `en_lazy_brain`, and `archetype_5_mindful_healing` channels lock to `soft_fade` (`0.24s`) + gentle motion (aggressive flashes/whips blocked).
- **RPCs**: `ogiZ0b` (image, 1c/0c free, batch 2–4), `nprQif` (`start_end_frames` video), `eb1hJf` (`start_frame` video), `maseQ` (upload frame, 0c), `nzlxg` (credits, 0c), `jwpduf` (poll operation `CAE`, 0c), `jHPbke` (create project, 0c).
- **Ledger (`~/.config/video-pilot/flow/credits.json`)**: `fcntl.flock` multiprocess store; `select_eligible_profiles()` prioritizes `last_used_at > 0` + highest remaining balance (LRU tie-breaker).
- **Credit Fallback Hierarchy**:
  - **P1 (`full_chain`)**: Default while ANY pool profile has credit (`veo_3_1_lite` Seam + `Omni 1.2 Flash` Frame-Link + Colab T4 `h264_nvenc`).
  - **P2 (`images_only`)**: Automatic fallback ONLY when 100% of pool profiles hit 0 credits (cooldown ≠ 0 credits).

## 3. Core CLI Commands
```bash
# Pool status & teardown:
./pipeline flow status
./pipeline flow stop

# Credit balance snapshot or live RPC refresh:
PYTHONPATH=sys python3 -m flow_cdp.accounts credits
PYTHONPATH=sys python3 -m flow_cdp.accounts credits --refresh --concurrency 3

# Onboard new 1,000-credit accounts (interactive login):
PYTHONPATH=sys python3 -m flow_cdp.accounts onboard --count 3 --start-port 9270
```

## 4. Progressive Disclosure References
- **Video Chain Engine (`daisy_chain` / `scene_pairs`, auto-duration, CLI)**: [video-chain-engine.md](references/video-chain-engine.md)
- **Submission Safety & Journal Integrity**: [submission-safety.md](references/submission-safety.md)
- **Omni 1.2 Flash Cinema Architecture & Forensic Blueprint**: [vp-omni-flash-cinema](../vp-omni-flash-cinema/SKILL.md)
- **Character Anchors (`profile_media_ids`) & Flow Native Voice-DNA**: [vp-character-studio](../vp-character-studio/SKILL.md)
