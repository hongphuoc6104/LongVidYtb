---
name: vp-flow-short-cinema
description: "Specialized skill for Google Flow-native 9:16 cinema Shorts: East Asian physiognomy locks, single-frame zero-split anchors, per-clip foreground character dialogue/battle cries, and 5-layer V15 audio mixing."
---

# VP Flow Short Cinema (`vp-flow-short-cinema`)

Dedicated specialist workflow for exploiting **Google Flow (`BELUGA` + `Omni 1.2 Flash` + `Veo 3.1 Lite`)** at maximum cinematic fidelity in vertical `9:16` Shorts (`1440x2560`, `30fps`, `V15.0 / V16.0 Goosebump Epic Cinema`).

## 1. Visual Authenticity: Ethnicity Lock, Single-Frame Anchors & Pure Cinema Cuts
1. **East Asian Physiognomy Lock (`character_bible.py`)**:
   - Set `"ethnicity_lock": "east_asian_viet_sinosphere"` on historical East Asian / Vietnamese campaigns so `apply_cast_continuity_to_spec()` and `format_isolated_flow_video_prompt(..., ethnicity_lock=...)` enforce `EAST_ASIAN_DAI_VIET_PHYSIOGNOMY_LOCK` on every frame and video clip (strictly zero Caucasian/European faces, brown/blonde hair, or Western plate armor).
2. **Single-Frame Full-Bleed `9:16` Anchors & Split-Screen Guard (`detect_horizontal_panel_split`)**:
   - Vertical `9:16` character anchors (`character_anchors/<id>.png`) MUST be rendered as **ONE single continuous unbroken waist-up portrait** (`zero split-screen / zero diptych / zero stacked panels`) so `REF_TYPE_IMAGE=1` never leaks horizontal divider bars into story frames.
   - Harvest **3 core anchors per episode** (`protagonist`, `antagonist`, and a recurring `troop_archetype`) on a shared Flow `pinned_profile` and merge `character_roster` inside `apply_cast_continuity_to_spec()`.
   - Run `scripts/validate_flow_short_cinema.py --spec ... --frames-dir ...` BEFORE Stage B video generation to reject any accidental 2-panel splits, banned gong SFX, or missing ethnicity locks at `0` credit cost.
3. **Pure Cinema Cuts (`render_single_pass.py`)**:
   - On Flow-native cinema Shorts, set `"default_sub_cut_ratio": 0.0` and `"cinema_clean_transitions": true` so V7 kinetic typography stays crisp while live moving shots play cleanly without artificial white-flash zoom chops.

## 2. Google Flow Native Foreground Speech, Battle Cries & Anti-Rush Narrator
Unlock multi-voice cinema inside the same Short using `flow_audio_mode`, `ScenePairSpec.no_talking_prompt_guard`, and measured narrator gravitas:
- **`B00` Instant `0.05s` Narrator Hook Lock (Shorts Feed Protection)**: Keep `B00` strictly as `flow_diegetic_bed` + `pre_foley_lead_sec: 0.0` so the narrator delivers the paradox hook at `t = 0.05s` (never delay the voiceover by 1.5–2.0s during the critical first-`1.5s` swipe window). Place all foreground Flow speech/shouts strictly on **`B01+`**.
- **`flow_dialogue` / `flow_conversation` (`B01+`)**: Route to **`omni_flash` (`macaron_cookie`)** with `sp.no_talking_prompt_guard = False`, `voice_dna_lock`, quoted Vietnamese `spoken_line`, and `pre_foley_lead_sec` (`1.6–2.3s`) + `in_scene_subtitle` so the character speaks with crisp lip-sync BEFORE the narrator (`VietNarrator_<channel_id>`) picks up the thought cleanly.
- **`flow_battle_cry`**: Route to **`omni_flash` (`macaron_cookie`)** with `sp.no_talking_prompt_guard = False`, prompting collective unison war-shouts (*"Xung phong!"*, *"Hò dô!"*), war drums, and battlefield action with zero hallucinatory music, thickened via `_apply_crowd_chorus_doubler()` (`battle_roar` `-2.8 dB`).
- **`flow_diegetic_bed` (narrator beats)**: Keep `sp.no_talking_prompt_guard = True` (`lips closed`) while still harvesting clean 48kHz environmental foley (`V6_FOLEY_PEAK_DB_BY_LEVEL`) into `_apply_foley_speech_formant_bloom()` and `apply_anti_gong_spectral_guard(max_crest=38.0)`.
- **Anti-Rush Narrator Gravitas (`voice_prosody.py`, `audio_epic.py`)**: Set `"max_beat_duration_sec": 8.5` + `"max_atempo_cap": 1.16` (never rush past `1.18x` during dramatic pivots), use `"solemn_oath"` for immortal historical oaths/declarations, and target **`18–20` beats (`105–130s`)**, `>= 5` `[pause:450–700ms]` breathing drops, and `>= 4` escalating `climax_beats` after `silence_vacuum`.

## 3. Five-Layer V16 Goosebump Soundstage, Zero-Gong Policy & Kodak 2383 LUT3D
- **5 Audio Layers (`sys/short_engine/neural_soundstage_v5.py`)**:
  1. Narrator (`VietNarrator_<channel_id>` calibrated at `-14.0 LUFS`, `rubberband` formant stretch + `deesser`, capped `<= 1.16x`).
  2. Foreground Flow native character dialogue (`hero_foreground` `-2.2 dB` + 2.2kHz presence EQ) & chorus-doubled battle cries (`battle_roar` `-2.8 dB`).
  3. Frame-locked Veo/Omni environmental foley (`high/medium`, lowpassed `<= 7.8kHz`, guarded against hallucinated gongs `520–8000Hz`).
  4. **Original 4-Act Royalty-Free Orchestra (`orchestra_source: "v5_original_royalty_free"`)**: Blend in-house Colab T4 MusicGen stems (`sys/assets/audio/bgm_v5_cinema/`) + beat-locked procedural war-drum/brass scores through `520–8000Hz` anti-gong guard — strictly banning third-party FreePD/CC0 music tracks (e.g. Rafael Krux) that trigger YouTube Content ID — with audible separation (`pause_level_db` `-8.2` to `-5.8 dB`), pause swells into dialogue leads & pause gaps, and **`+3.8..+4.5 dB` Act-4 Climax explosion** across `climax_beats` + `proud_beats`, sidechain-carved around speech.
  5. **Strict Zero-Gong Organic Battlefield SFX (`disable_synth_cut_whooshes: true`)**: Ban `"gong"`, `"bell"`, `"chime"`, `braaam_horn_low.wav`, and synthetic cut whooshes; place organic battlefield stems (`cc0_epic_war/sfx/` + clean war drums/thunder/arrows/fire) passed through **`520Hz–8000Hz` `apply_anti_gong_spectral_guard()`** + warm lowpass (`<= 4.8kHz`) -> final master **`-11.0 LUFS / <= -1.0 dBTP`**.
- **Color Look**: Bundle `kodak_2383.cube` (`color_grade_mode: "kodak_2383_lut3d"`) via [kodak_2383_lut.py](../../../sys/fx_warehouse/kodak_2383_lut.py) (`deflicker` + `lut3d=interp=tetrahedral` + subtle 35mm grain).

## 4. End-to-End 5-Stage Turnkey Production Pipeline & Validator
1. **Stage 0 — Turnkey V16 Scaffold (`scaffold_flow_short_cinema.py` or `./vp scaffold-short --mode flow_cinema`)**:
   ```bash
   ./vp scaffold-short --channel <channel_id> --topic "<Topic <=55 chars>" --mode flow_cinema
   # OR directly with full 5-stage validation:
   PYTHONPATH=sys sys/.venv/bin/python .agents/skills/vp-flow-short-cinema/scripts/scaffold_flow_short_cinema.py \
     --channel <channel_id> --topic "<Topic <=55 chars>"
   ```
   Enrich the 19 beats with primary historical/factual details (`fact_vault.json`, 7 foreground `flow_dialogue`/`flow_battle_cry` beats, 15 organic SFX, `solemn_oath` quotes) while keeping `0` gong tokens and `atempo <= 1.16`.
2. **Stage 1 — Colab T4 OmniVoice Audio (`stage=audio`)**:
   ```bash
   ./vp short --spec sys/runs/<job_id>/short_spec.json --format-profile serialized_detail_short \
     --visual-mode smart_max_flow --stage audio --out-mp4 video/<job_id>/final_short_2k.mp4
   ```
3. **Stage 2A + Gate — Single-Frame `9:16` Anchors, `BELUGA` Frames & Zero-Cost Validator**:
   Generate the 3 core `character_roster` single-frame `9:16` anchors (`0` split-screens) + 19 `frames/beat_XX.png` (`--stage flow` or Stage A), then verify **before** Stage B credits:
   ```bash
   PYTHONPATH=sys sys/.venv/bin/python .agents/skills/vp-flow-short-cinema/scripts/validate_flow_short_cinema.py \
     --spec sys/runs/<job_id>/short_spec.json --frames-dir sys/runs/<job_id>/frames
   ```
4. **Stage 2B — Flow Moving Clips (`--vid-workers 1..2`)**:
   Run `--stage flow --img-workers 1 --vid-workers 1` (using `VP_FLOW_DISPERSION_POOL=1` or clean `VP_FLOW_PROFILES` to avoid `Error 7` IP throttling) until `19/19` `clips/clip_00..18.mp4` (`> 200KB`) land, then `./pipeline flow stop`.
5. **Stage 3 — 4-T4 Single-Pass Render, Forensic Audio/Visual Verification & Teardown**:
   ```bash
   ./vp short --spec sys/runs/<job_id>/short_spec.json --format-profile serialized_detail_short \
     --visual-mode smart_max_flow --stage render --colab-render-workers 4 \
     --out-mp4 video/<job_id>/final_short_2k.mp4
   ./pipeline colab teardown && ./pipeline flow stop
   ```
   Confirm `1440x2560 @ 30fps`, `-11.0 LUFS (±0.4) / <= -1.0 dBTP`, `orchestra_source="v5_original_royalty_free"` (zero Content ID music), `atempo_used <= 1.16`, `B00` voice entry at `<= 0.10s`, `520–6500Hz` crest factor `< 45` (zero gong spikes), bottom-right logo (`W-w-36:H-h-36`), `100%` authentic East Asian faces, and `0` split-screens via contact sheet inspection.
6. **Stage 6 — Anti-Flop Pre-Scheduled Shorts Ignition**:
   - **Never hot-publish immediately while `[SD]` or `Checks` are still pending**: upload at least **`2–3h` before release** as **`SCHEDULED`** into peak channel slots (`07:00` morning or `19:00` evening local time) so `2K VP9` transcoding and YouTube audience indexing finish before the Shorts Shelf Seed wave fires.
   - **Daily Cap (`<= 2` Shorts/day spaced `>= 10h`)**: avoid crowding a third Short onto the same 24h window where morning Shorts are already consuming the channel's Seed budget.

- **Deep Specification & Prompt Recipes**: [flow-native-audio-and-ethnicity-sop.md](./references/flow-native-audio-and-ethnicity-sop.md)
- **Companion Skills**: [vp-production](../vp-production/SKILL.md) · [vp-character-studio](../vp-character-studio/SKILL.md) · [vp-flow-cdp](../vp-flow-cdp/SKILL.md) · [vp-colab-bridge](../vp-colab-bridge/SKILL.md)
