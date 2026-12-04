# Google Flow Short Cinema SOP: East Asian Lock, Multi-Voice Audio & 5-Layer Mixing (`V15.0`)

## 1. Eliminating Eurocentric Drift in Historical Shorts
1. **Why Europe/Roman faces appear in Asian historical batches**:
   - Generic Flow terms like `"epic commander"`, `"armored soldier"`, `"medieval siege"` default to European Hollywood priors in both BELUGA (`ogiZ0b`) and Veo/Omni unless overridden at **every layer** (anchor sheet, Stage A image prompt, AND Stage B video `motion_prompt`).
2. **Triple-Layer Lock**:
   - **Layer 1 (Anchor Roster)**: Anchor **3** distinct East Asian roles (`hero`, `antagonist`, `troop_archetype`) in single-frame unbroken `9:16` medium portraits (`aspect="9:16"`, explicit `"Strictly single unbroken vertical composition, zero split-screen"`).
   - **Layer 2 (`apply_cast_continuity_to_spec`)**: Merges `character_roster` into the episode matcher without dropping custom historical archetypes, preserves explicit beat `character_ids`, and appends `EAST_ASIAN_DAI_VIET_PHYSIOGNOMY_LOCK` on every human beat.
   - **Layer 3 (`run_flow_stage_b`)**: `format_isolated_flow_video_prompt(..., ethnicity_lock="east_asian_viet_sinosphere")` repeats the East Asian facial + jet-black topknot lock directly inside `eb1hJf`/`nprQif` video generation prompts.

## 2. Choreography for Foreground Flow Dialogue & Battle Cries (`pre_foley_lead_sec` on `B01+`)
1. **`B00` Instant `0.05s` Hook Lock**: Keep `B00` strictly as `flow_diegetic_bed` with `pre_foley_lead_sec == 0.0` so `VietNarrator_<channel_id>` hooks the viewer at `t = 0.05s` (`>= -12 dBFS` speech presence in the first `0.8s`). Delaying narration with a `2.0s` character lead on `B00` hurts first-`1.5s` Shorts Shelf Viewed-vs-Swiped-Away retention.
2. Place **`pre_foley_lead_sec`** (`1.4s–2.2s`) strictly on **`B01+`** `flow_dialogue`, `flow_conversation`, and `flow_battle_cry` beats:
   - `[0.0s .. pre_foley_lead_sec]`: Narrator (`VietNarrator_<channel_id>`) is silent (`voice_buf == 0`), so Google Flow speech/shout extracts at `hero_foreground` (`-2.5 dB`) / `battle_roar` (`-4.0 dB`) with zero ducking, accompanied by synchronized gold/amber `in_scene_subtitle` (`write_short_v7_kinetic_cinema_ass_2k`).
   - `[pre_foley_lead_sec .. end_sec]`: Narrator enters while `_apply_foley_speech_formant_bloom()` carves `550–3200Hz` by `-5.5 dB`, keeping acoustic continuity smooth without double-talking clash.
2. **Per-clip `ScenePairSpec.no_talking_prompt_guard`** (numbered 3 below):
   - Speech/shout beats automatically set `sp.no_talking_prompt_guard = False` while pure narrator beats keep `sp.no_talking_prompt_guard = True`.
   - In `smart_max_flow`, speech/shout beats route to `omni_flash` (`macaron_cookie` `1.0x`), while ambient narrator beats route economically to `veo_3_1_lite` (`10c` Seam Mode).

## 3. 5-Layer V16 Goosebump Soundstage, Zero-Gong Policy & Anti-Rush Narrator
- **4-Act Original Royalty-Free Orchestra (`orchestra_source: "v5_original_royalty_free"`)**: Combine 100% original in-house Colab T4 MusicGen stems (`sys/assets/audio/bgm_v5_cinema/v5_act1_dark_cello_tension.wav`, `v5_act23_tactical_war_percussion.wav`, `v5_act45_heroic_brass_taiko_climax.wav`) + beat-locked procedural war-drum/brass synthesis (`synthesize_heroic_epic_score`) filtered through `apply_anti_gong_spectral_guard()` — strictly banning external FreePD/CC0 music tracks (`act3_black_knight_march.wav`, `act4_epic_battle_climax.wav` / Rafael Krux) that trigger YouTube Content ID — with audible separation (`pause_level_db: -8.2` to `-5.8`, `+2.4..+3.6 dB` pause swells, `+3.8..+4.5 dB` Act-4 climax surge) carved smoothly around voice via `_apply_spectral_sidechain_duck()`.
- **Strict Zero-Gong & Organic SFX Policy**: Never prompt Flow for `"gong"`, `"bell"`, or `"chime"`, never use `v5_bronze_temple_gong.wav`, `braaam_horn_low.wav`, or `singing_bowl_zen.wav`, set `"disable_synth_cut_whooshes": true` to eliminate per-cut synth noise bursts, pass both diegetic foley and explicit `sfx_cues` through the **dual-band `520–8000Hz` `apply_anti_gong_spectral_guard()`** + `<= 4.8kHz` lowpass, and use organic `heavy_local/audio/cc0_epic_war/sfx/` stems (`wooden_thump.wav`, `distant_thunder.wav`, `arrows_flying.wav`, `bow_fire_arrow.wav`, `fire_roar.wav`, `wood_cracking.wav`, `battle_charge_crowd.wav`, `taiko_war_drum.wav`, `sub_bass_boom.wav`, `heartbeat_lub_dub.wav`).
- **Anti-Rush Narrator & 5-Act Climax Expansion**: Lock `"max_beat_duration_sec": 8.5` and `"max_atempo_cap": 1.16`, use `"solemn_oath"` for immortal historical quotes, write `18–20` beats (`105–145s`) with `>= 4` escalating `climax_beats` after `silence_vacuum` and `>= 5` breathing `[pause:450–700ms]` cues, and set `"default_sub_cut_ratio": 0.0` + `"cinema_clean_transitions": true`.

## 4. Turnkey V16 Scaffolding, Safe Stage B Recovery & Forensic Audit Targets
1. **1-Command Scaffold**: Generate a complete pre-validated 19-beat V16 spec via `./vp scaffold-short --channel <channel_id> --topic "<Topic>" --mode flow_cinema` or `scripts/scaffold_flow_short_cinema.py`.
2. **Stage B Rate-Limit Resilience (`Error 7`)**: If `PUBLIC_ERROR_UNUSUAL_ACTIVITY` slows multi-worker Flow video generation, rescue completed `> 200KB` clips into `sys/runs/<job_id>/clips/clip_XX.mp4`, remove stale `flow_video/chain_manifest.json`, and run `--img-workers 1 --vid-workers 1` pinned to clean `VP_FLOW_PROFILES`.
3. **Final Forensic Acceptance Thresholds (`final_short_2k.mp4`)**:
   - Container: `1440x2560 @ 30fps`, `h264 + aac 48kHz stereo`, all `N` beats animated (`kenburns_2k_beats == 0`).
   - Loudness & Dynamics: `-11.0 LUFS (±0.4)`, `<= -1.0 dBTP`, `orchestra_source == "v5_original_royalty_free"`, Act-4 RMS rise clearly above setup beats, and `520–6500Hz` spectral crest `< 45` (`0` metallic gong spikes, `0` Content ID claims).
   - Visual & Hygiene: `0` split-screens, `100%` target ethnicity, bottom-right channel logo `W-w-36:H-h-36`, `CHROME_ORPHANS: 0` + `./pipeline colab teardown`, and upload **`>= 2–3h` pre-scheduled** (`<= 2` Shorts/day, `>= 10h` apart) so `2K VP9` finishes before release.
