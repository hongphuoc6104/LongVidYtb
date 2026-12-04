---
name: vp-character-studio
description: "Use this skill when building character bibles (CharacterAnchorSpec), Stage A0 16:9 BELUGA turnaround anchors, per-profile reference_media_ids locks, Google Flow native character dialogue with Voice-DNA locks, or anti-anachronism guards."
---

# VP Character Studio (`vp-character-studio`)

Governs multi-act character visual locking (`Stage A0`), **Google Flow Native Character Dialogue & Default Voice-DNA Lock**, and historical vessel/flag/armor anti-anachronism contracts across Video Pilot cinema pipelines (`sys/fx_warehouse/reborn_long_cinema.py`, `sys/flow_cdp/flow_rpc.py`, `sys/tools/produce_reborn_long_pilot.py`).

## 1. Stage A0 Character Anchors & Per-Profile `reference_media_ids` Lock
- **Canonical Bible (`CharacterAnchorSpec`)**: Define every recurring commander, antagonist, and troop archetype in `character_roster` (`character_id`, `name_vi`, `faction`, `dynasty_era`, `face_and_age_dna`, `armor_and_wardrobe_lock`, `signature_props`, `color_palette_hex`, `anti_anachronism_bans`, `profile_media_ids`, `voice_dna_lock`).
- **`16:9` BELUGA Turnaround Sheets (`--stage anchors`)**: `build_character_anchor_prompt()` renders a `16:9` 35mm cinema sheet (front-facing medium portrait on left, waist-up 3/4 profile stance on right, `mouth closed` for silent anchors on plain weathered slate backdrop).
- **46-Profile Sidecar & `REF_TYPE_IMAGE=1` Lock**: `harvest_character_anchors()` caches `profile_media_ids` in `character_anchors/<character_id>.json` and `anchor_manifest.json` (plus `maseQ` re-upload when profiles rotate across the 46-profile pool). Every beat injects up to **3** matching `reference_media_ids` (`REF_TYPE_IMAGE = 1` in `flow_rpc.py`) from a shared `pinned_profile` via `inject_character_reference_prompt()`.

## 2. Google Flow Native Character Dialogue & Default Voice-DNA Lock
- **Dual-Source Voice Contract (`resolve_beat_dialogue_source()`)**:
  - **`flow_native`** (all non-narrator docudrama roles: `commander_field`, `scout_messenger`, `imperial_edict`, `enemy_subtitled`): Google Flow generates synchronized in-scene speech (`no_talking_prompt_guard=False`, `keep_veo_audio=True`, `omit_omnivoice_tts=True`), conditioned by Stage A0 `reference_media_ids` visual anchors and a 6-attribute **`voice_dna_lock`** (`DEFAULT_FLOW_CHARACTER_VOICE_PRESETS` fallback) injected via `build_flow_character_dialogue_prompt()`.
  - **`omnivoice_narrator`** (external `narrator` ONLY): Colab T4 OmniVoice (`VietNarrator_<channel_id>`) synthesizes narration (`no_talking_prompt_guard=True` enforcing `"mouth closed, zero speech, no talking"`, `keep_veo_audio=True`, `omit_omnivoice_tts=False`).
  - **`silence`** (`is_silence_drop=True`): `no_talking_prompt_guard=True`, `omit_omnivoice_tts=True`.
- **QA, EQ & Level Locks**: Verify `flow_native` clips via Whisper ASR lip-sync gate (spoken line fidelity, zero English gibberish), apply `SPEAKER_ROLE_AUDIO_PRESETS` FFmpeg EQ (`build_speaker_role_audio_filter()`), normalize active speech baseline to **`-14.0 LUFS`** before `micro_gain_db` / role gain offsets (`-11.0 LUFS` master), and render zero-box bottom-center `subtitle_vi` on `enemy_subtitled` beats.

## 3. Historical Anti-Anachronism, `CHAR_INTROS` & Thumbnail Separation Rules
- **Vessels & Flags**: Require 10th-century East Asian **`lâu thuyền`** (battened bamboo-sail war-junks) and plain unmarked weathered hemp/indigo/bronze pennants (`ANTI_AI_QA_RULES`). Strictly ban Western multi-masted galleons with cannon gunports, modern red-yellow-star flags (`cờ đỏ sao vàng`), modern military aircraft/ships, `VTTV` TV logos, and AI corner HUD timestamps (`MAR 1979`, `REC`).
- **First-Appearance Character Intro Lower-Thirds (`CHAR_INTROS`)**: On each key figure's first clear portrait frame, show a 1-time Zero-Box 2-line callout (`0.35s..4.55s`) in verified negative space: Line 1 `UPPERCASE NAME` (`54px` `#FFF5D6`) + Line 2 `Title · Lineage <= 6 words` (`32px` `#E8C27A`) beside a `4px` gold bar on a Gaussian shadow cushion (`radius=18`). Keep chapter cards (`CHAPTER_PLATES`) strictly 2 centered lines (`3–4` words).
- **Thumbnail & Cast Lock**: Lock separate hero vs antagonist `CharacterAnchorSpec` entries (e.g., crimson cloak + lamellar vs golden-brown cloak + silver-grey brigandine) so thumbnails never swap protagonist and enemy faces.

## 4. CLI Validation & Progressive References
- **Bible & Dialogue Validator**: Run [validate_character_bible.py](./scripts/validate_character_bible.py):
  ```bash
  PYTHONPATH=sys sys/.venv/bin/python .agents/skills/vp-character-studio/scripts/validate_character_bible.py --spec sys/runs/<job_id>/full_spec.json --era-year 938 --strict
  ```
- **Deep Reference**: [character-anchor-and-voice-dna.md](./references/character-anchor-and-voice-dna.md)
- **Companion Skills**: [vp-omni-flash-cinema](../vp-omni-flash-cinema/SKILL.md) · [vp-flow-cdp](../vp-flow-cdp/SKILL.md)
