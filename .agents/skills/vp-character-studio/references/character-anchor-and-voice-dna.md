# Character Anchor, `profile_media_ids` & Voice-DNA Lock Reference

SSOT modules: `sys/fx_warehouse/reborn_long_cinema.py`, `sys/tools/produce_reborn_long_pilot.py`, `sys/flow_cdp/flow_rpc.py`.

## 1. Stage A0 `CharacterAnchorSpec` & `16:9` BELUGA Turnaround Sheets

`CharacterAnchorSpec` defines every recurring protagonist, antagonist, and unit archetype:
- Required fields: `character_id` (lowercase snake/kebab `2..64` chars), `name_vi`, `face_and_age_dna`, `armor_and_wardrobe_lock`.
- Optional fields: `faction`, `dynasty_era`, `signature_props`, `color_palette_hex`, `anti_anachronism_bans`, `aliases`, `anchor_image_path`, `profile_media_ids`, `voice_dna_lock`.
- **Turnaround Composition (`build_character_anchor_prompt()`)**:
  - Aspect `16:9` on BELUGA: front-facing medium portrait (left) + waist-up three-quarter profile stance (right) over plain weathered slate backdrop, neutral overcast 35mm Kodak Vision3 500T lighting, `mouth closed`, zero celebrity likeness, zero plastic CGI skin, zero text/labels.

## 2. Per-Profile `profile_media_ids` & `REF_TYPE_IMAGE=1` Face/Armor Lock

- **46-Profile Pool Sidecars**: `harvest_character_anchors()` (`--stage anchors`) writes `character_anchors/<character_id>.png`, `character_anchors/<character_id>.json`, and `character_anchors/anchor_manifest.json` storing `profile_media_ids: {profile_id: media_id}`. When Flow rotates across the 46-profile pool, context frames stay on disk so `maseQ` re-uploads cleanly on the new account.
- **Same-Profile Pinning & 3-Ref Cap**:
  - In `_run_stage_visual()`, beats with `character_ids` intersect `profile_media_ids` keys (`common_profs`) to select a single `pinned_profile` holding all needed character anchors, disable `ogiZ0b` prompt batching (`enable_rpc_batching=False`), and pass `reference_media_ids[:3]`.
  - `flow_rpc.py` encodes each entry via `_image_input(mid, REF_TYPE_IMAGE)` where `REF_TYPE_IMAGE = 1`, capped at `max_refs_per_beat = 3` (`ANTI_AI_QA_RULES["character_continuity_rules"]`).
  - `inject_character_reference_prompt()` prepends `"Using the attached reference image(s), maintain the exact same face, age, costume, armor palette, and 35mm cinema realism..."` and appends plain-pennant / anti-plastic directives.

## 3. Google Flow Native Character Dialogue & Default Voice-DNA Lock

### Dual-Source Routing (`resolve_beat_dialogue_source()` & `build_flow_character_dialogue_prompt()`)
| `dialogue_source` | Trigger Condition | `no_talking_prompt_guard` | `keep_veo_audio` | `omit_omnivoice_tts` | Prompt & Synthesis Rule |
|---|---|---:|---:|---:|---|
| `flow_native` | `speaker_role` in `commander_field`, `scout_messenger`, `imperial_edict`, `enemy_subtitled` | `False` | `True` | `True` | Strips `_SILENT_SPEECH_GUARD_RX` (`no talking`, `mouth closed`, `zero speech`, `zero english speech`), injects `voice_dna_lock` + exact quoted `tts_text` + `"lips moving in exact natural sync with speech, realistic diegetic outdoor acoustics, zero background music"`. |
| `omnivoice_narrator` | `speaker_role == "narrator"` | `True` | `True` | `False` | Appends `"mouth closed, zero speech, no talking"` to keep on-screen faces silent while Colab OmniVoice (`VietNarrator_<channel_id>`) synthesizes external narration. |
| `silence` | `is_silence_drop == True` | `True` | `True` | `True` | Appends `"mouth closed, zero speech, no talking"`, skips OmniVoice synthesis. |

### 6-Attribute `voice_dna_lock` Preset Structure (`DEFAULT_FLOW_CHARACTER_VOICE_PRESETS`)
Every `voice_dna_lock` specifies 6 acoustic/prosodic attributes: `(1) gender, (2) age, (3) vocal register in Hz, (4) vocal timbre, (5) regional/historical cadence, (6) lip-sync/acoustic lock`:
- `commander_field`: `"male, 42-year-old, deep baritone 108Hz register, weathered chest-resonant vocal timbre, crisp Northern Vietnamese battlefield command cadence, lips moving in exact natural sync, realistic outdoor acoustics, zero background music"`
- `scout_messenger`: `"male, 24-year-old, urgent high tenor 165Hz register, breathless gritty urgent vocal timbre, rapid Red River Delta Northern Vietnamese courier cadence, lips moving in exact natural sync, realistic outdoor acoustics, zero background music"`
- `imperial_edict`: `"male, 54-year-old, solemn low baritone 98Hz register, gravelly resonant ceremonial vocal timbre, deliberate Thang Long Vietnamese royal court cadence, lips moving in exact natural sync, realistic outdoor acoustics, zero background music"`
- `enemy_subtitled`: `"male, 38-year-old, sharp mid-tenor 142Hz register, clipped metallic commanding vocal timbre, brisk Southern Lingnan historical officer cadence with Vietnamese regional cadence contrast, lips moving in exact natural sync, realistic outdoor acoustics, zero background music"`

### `SPEAKER_ROLE_AUDIO_PRESETS`, `-14.0 LUFS` & Whisper ASR Lip-Sync Gate
- **Speech Normalization**: Calibrate active speech segments to **`-14.0 LUFS`** (`BASELINE_LUFS`) before applying per-role `gain_offset_db` / `micro_gain_db` and mastering the 5-stem mix to `-11.0 LUFS / <= -1.0 dBTP`.
- **Whisper ASR Lip-Sync Gate**: Run Whisper ASR verification on `flow_native` clips to confirm the delivered line matches `tts_text` with zero stray English hallucination before muxing; pair `enemy_subtitled` beats with bottom-center white black-stroked zero-box `subtitle_vi` (`_render_enemy_subtitle_overlay_png()`).
- **FFmpeg Role EQ (`build_speaker_role_audio_filter()`)**:
  - `narrator`: `highpass=f=80,equalizer=f=180:t=q:w=1.1:g=1.2,equalizer=f=3200:t=q:w=1.0:g=2.2,equalizer=f=6500:t=q:w=1.2:g=1.5,lowpass=f=15000` (`0.0 dB`)
  - `commander_field`: `highpass=f=110,equalizer=f=240:t=q:w=1.0:g=2.0,equalizer=f=2400:t=q:w=1.1:g=2.5,acompressor=threshold=-16dB:ratio=3:attack=8:release=120,lowpass=f=11000` (`+0.4 dB`)
  - `scout_messenger`: `highpass=f=260,equalizer=f=1800:t=q:w=1.0:g=3.2,acompressor=threshold=-18dB:ratio=4:attack=5:release=80,lowpass=f=4800` (`+0.2 dB`)
  - `imperial_edict`: `highpass=f=90,equalizer=f=220:t=q:w=1.0:g=2.4,aecho=0.8:0.75:45|90:0.28|0.16,lowpass=f=12000` (`-0.2 dB`)
  - `enemy_subtitled`: `highpass=f=240,equalizer=f=1500:t=q:w=1.0:g=1.8,aecho=0.8:0.8:32:0.18,volume=0.88,lowpass=f=5200` (`-0.8 dB`)

## 4. Historical Vessel, Flag, Armor & HUD Anti-Anachronism Rules

Enforced by `ANTI_AI_QA_RULES` & `validate_beat_anti_ai_contract()`:
- **East Asian Historical Vessels**: Require 10th-century East Asian **`lâu thuyền`** (battened bamboo-sail war-junks, flat-bottomed river galleys); block European multi-masted galleons with cannon gunports, modern speedboats, or concrete shrines.
- **Flags & Pennants**: Require plain weathered hemp, dark-indigo, or faded bronze pennants with zero text/stars; block `cờ đỏ sao vàng` / red flags with yellow stars in pre-1940 eras.
- **Zero Camera HUDs & Swapped Thumbnails**: Block `MAR 1979`, `REC`, `camcorder HUD`, `VTTV` TV logos, and hero/antagonist swaps (e.g., never attach protagonist's name to antagonist's gold-cloak/silver-brigandine thumbnail).

## 5. First-Appearance Character Intro Lower-Thirds (`CHAR_INTROS`) & Minimalist 2-Line `CHAPTER_PLATES`

Standardized across long-form historical docudramas (`1920x1080@30fps`) so viewers immediately recognize key historical figures and relationships without reading dense on-screen essays:

- **First-Appearance `CHAR_INTROS` (`0.35s..4.55s`, displayed strictly once per key figure)**:
  - **Line 1 (`NAME`)**: `UPPERCASE` character name at `54px`, `#FFF5D6`, `3px` stroke `(10, 12, 16, 240)`.
  - **Line 2 (`ROLE · LINEAGE`, `<= 6` words)**: Concise title and kinship/lineage at `32px`, `#E8C27A`, `2px` stroke (e.g., `"Chủ tướng · Con rể Dương Đình Nghệ"`, `"Chủ tướng · Con Vua Nam Hán"`, `"Trọng thần can gián"`, `"Hào trưởng dân chài"`).
  - **Negative-Space Anchors & Zero-Box Cushion**: Place inside verified unobstructed negative space (`left`: `anchor_x = 96`, `right`: `anchor_x = 1824`; `top_y = 135` upper band or `top_y = 810` lower band, clear of bottom-center subtitles and bottom-right `W-w-36:H-h-36` logo) beside a `4px` vertical gold accent bar (`#E8C27A`) over a Gaussian-blurred dark shadow cushion (`radius = 18`, zero crisp box border).
- **Minimalist 2-Line `CHAPTER_PLATES` (`3.40s–3.80s`, centered)**:
  - **Line 1 Kicker**: `CHƯƠNG I..III` (`42px`, `#EED294`, centered `y=432`).
  - **Line 2 Core Title**: **`3–4` UPPERCASE words** (`96px`, `#FFF5D6`, `4px` dark stroke + `radius=3` Gaussian shadow blur, centered `y=496`).
  - **Hard Ban**: Zero 3rd subtitle/summary lines, zero small explanatory bullets, and zero rectangular text cards.
