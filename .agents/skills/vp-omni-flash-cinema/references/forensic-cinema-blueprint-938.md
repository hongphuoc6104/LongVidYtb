# Forensic Cinema Blueprint: `gqrvfaRUOGY` (3.41M Views, 1FPS + 4-Layer Demucs)

Quantitative reference distilled from full 1FPS (`1,466` frames, `413` shots) + `htdemucs` 4-stem + Whisper dissection of `gqrvfaRUOGY` (*Bạch Đằng 938*, `24m26s`, `3,409,492` views), codified into `sys/fx_warehouse/reborn_long_cinema.py`.

## 1. Visual Pacing & Transition Architecture

| Metric | `gqrvfaRUOGY` Measured | Production Engine Target |
|---|---:|---|
| **Average Shot Length (ASL)** | **`3.55s`** (`3.25s` median, `16.9` cuts/min) | `3.55s–4.30s` ASL (`<= 4.80s`) |
| **Shot Duration Distribution** | `<2s`: `7.7%`, **`2–4s`: `60.5%`**, `4–6s`: `22.0%`, `6–8s`: `8.0%`, `8–10s`: `1.7%`, **`>=10s`: `0` shots (`0.0%`)** | **`0` shots `>= 10s`**, dominant `2–4s` kinetic backbone |
| **Transition Mix** | `70.2%` `hard_cut` (`290`), `23.7%` `cross_dissolve` (`98`, `0.50s`), `5.8%` `fade_black` (`24`), `0.2%` `fade_in` | **`70%` `hard_cut` / `24%` `cross_dissolve` (`0.50s`) / `6%` `fade_black`** |
| **Compress-then-Explode Curve** | `Seg 2` compressed (`5.31s–6.67s`) -> `Seg 4/5` climax (`3.53s`) | `compression` `7.0–9.0s` (`COMPRESSION_CUT_RANGE_SEC`) -> `0.85s` `silence_drop` -> `climax_explode` `3.5–4.6s` (`CLIMAX_EXPLODE_CUT_RANGE_SEC`, `>= 1.35x` contrast) |

## 2. 6-Group Camera Choreography (`validate_pov_macro_cinematography()`)

Eliminates flat talking-head AI monotony by rotating 6 shot classes (`VALID_SHOT_CLASSES`, max `3` consecutive identical classes):
1. **`1st_person_pov` (`>= 18%` of cinema beats)**: Subjective warrior/commander POV — gripping spear at bow, hand lifting torch in mist, steering decoy oar, raising shield behind bulwark.
2. **`macro_prop` (`>= 15%` of cinema beats, ZERO face)**: Anvil hammering iron stake tip, hemp rope binding timber, vermilion cinnabar seal on silk, bamboo dispatch slip, burning oil-arrow fuse.
3. **`frame_within_frame` (`>= 1` mandatory)**: Foreground occlusion through reed banks, mangrove roots, timber embrasures, watchtower slits, or blurred armor shoulders.
4. **`high_angle_drone`**: Elevated river estuary, logging trail, night torch grid, and naval fleet formations.
5. **`council_blocking`**: Tactical planning around physical parchment/silk maps or war-council tables.
6. **`over_the_shoulder` (OTS) / `wide_establishing`**: OTS reaction framing (used for spoken dialogue instead of flat frontal lip-sync close-ups) and geographic horizon anchors.

## 3. Lighting Regimes, #HEX 60-30-10 & Kodak 2383 + Reinhard Lab Harmony

- **Three Dominant Lighting Regimes**:
  1. **Night Torch & Forge (`#F49845` focal amber on `#151618` / `#121011` wet mudflat)**: `< 10%` (`~9.1%`) warm torch/fire focal accents reflected off dark wet mud and river water (`63.11:1` peak contrast).
  2. **Overcast Dawn Fog & River Estuaries (`#D1DBDF` / `#DAE1E2` / `#DEE4E5`)**: `30%` diffused silver-slate sky and mist highlights (`Overcast Softbox`) preventing harsh CGI speculars on metal armor and wooden hulls.
  3. **Deep Earth, Timber & Soot Shadows (`#131311`, `#151618`, `#3D3A34`)**: `60%` desaturated dark ground (`47.26:1` global `p95/p5` contrast, `mean_luma 88.4`, `mean_sat 58.5`).
- **Reinhard CIE Lab + Kodak 2383 Pipeline (`--color-grade kodak_2383_anti_ai`)**:
  - Stage 2a anchors harmonize via `compute_act_reference_lab()` + `match_frame_to_act_palette()` toward `CANONICAL_ACT_PALETTES` (`night_torch_ambush`, `imperial_court_tension`, `twilight_steel_prep`, `high_tide_river_ops`, `storm_clash_climax`, `dawn_citadel_triumph`).
  - Stage 3 applies `build_35mm_anti_ai_grade_filter()`: `unsharp=3:3:-0.18:3:3:-0.08` (strip plastic CGI edges), `selectivecolor` (tame neon cyan/lime/yellow), `hue=s=0.91`, `colorbalance` (cool slate shadows + warm bronze mids + amber highs), `curves` (`0/0.02 ... 1/0.96` lifted toe), and `noise=alls=4:allf=t+u` (35mm grain).

## 4. `pure_ai_film` vs `hybrid_85_15` Visual Layering

| Layer | `pure_ai_film` | `hybrid_85_15` |
|---|---|---|
| **Cinema Spine** | `100%` diegetic (`moving_cinema` + optional `macro_parallax_still`) | `80%–88%` (`85%` target) docudrama AI cinema |
| **Tactical Cartography** | Diegetic parchment map props only (`spatial_terrain_ops` banned) | `spatial_terrain_ops` WGS84 shaded-relief war-map with **`75%` peripheral dark spotlight vignette** (`HYBRID_PERIPHERAL_VIGNETTE_DARKNESS = 0.75`) + `0.55s` `map_camera_zoom_match` |
| **Chronicle Proofs** | None (`forensic_evidence_reveal` banned) | `forensic_evidence_reveal` **Zero-Box `#FFF5D6`** primary-chronicle spotlight (`CHRONICLE_TEXT_COLOR_HEX = "#FFF5D6"`, `0` rectangular boxes, `0` left stripes) |

## 5. 4-Layer Soundstage & Demucs Targets

| Layer | `gqrvfaRUOGY` Benchmark | Engine Lock |
|---|---|---|
| **Layer 1 — Narrator** | `137.9 Hz` median F0 (`120–1000Hz` = `80.8%`), `3.06 wps`, `75.9%` active speech (`48` pauses `>=2s`) | `VietNarrator_<channel_id>` external `omnivoice_narrator` only (`0.96x` cadence for `138Hz` docudrama baritone or channel lock), `highpass=f=80`, pause gaps `0.55–1.10s` |
| **Layer 2 — In-Scene Dialogue** | `239` segments (`190.5 Hz` median F0), interleaved mid-action + subtitled enemy calls | `0.0ms`-drift `flow_native` synchronized speech (`no_talking_prompt_guard=False`, `keep_veo_audio=True`), `SPEAKER_ROLE_AUDIO_PRESETS` EQ, `subtitle_vi` zero-box bottom-center translation |
| **Layer 3 — Physical Foley SFX** | `122–281` `drums` hits per 4m seg (`-22.1` to `-28.4 dBFS`), `LRA 19.4 LU` | Real SoundBible / CC0 physical SFX (`wood_chop`, `anvil_hammer`, `wooden_thump`, `water_splash`, `hull_creak`, `braaam_horn_low`, `fire_roar`, `swords_clashing`), zero numpy synth buzz |
| **Layer 4 — Orchestral BGM** | `9.79 dB` speech-to-inst separation, `LRA 15.2 LU`, `+2.15 dB` avg pause swell | CC0 orchestral (`cc0_epic_war`), **`-9.8 dB`** separation under active speech, **`+6.2 dB`** (`+5.5 to +7.0 dB`) pause-swell boost on silent gaps `>= 0.55s` |
| **Master Mix** | `-12.7 LUFS` (`+0.9 dBTP` slight clip) | **`-11.0 LUFS / <= -1.0 dBTP` @ `48000Hz` stereo** (`0` clipping) |
