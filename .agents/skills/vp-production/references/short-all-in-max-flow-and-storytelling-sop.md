# All-In High-ROI Max-Flow YouTube Shorts & Anti-Monotone Storytelling SOP (`V14.0`)

Focuses production ROI on low-cost, high-velocity **YouTube Shorts** that drive cold-browse discovery and feed parent Long episodes via `Related Video` pills, combining international filmmaking, color science, expressive TTS, and broadcast audio practices.

## 1. High-ROI Economic Mode: `--visual-mode smart_max_flow`
- **`100%` Moving Cinema at ~45% Lower Flow Credit Burn (`~180–230` credits/Short)**:
  - Unlike `hybrid_2k` (which drops mechanism/payoff beats onto static Ken Burns slides), `smart_max_flow` animates **`100%` of beats (`flow_video`)** with `0` static holds while splitting spend by dramatic weight (`classify_hybrid_beats(..., visual_mode="smart_max_flow")`):
    - **Hero Tier (`omni_hero` — `Omni 1.2 Flash` `macaron_cookie` `4s/6s/8s/10s` `1.0x`)**: Beat 0 Hook (`B00`), `flow_native` in-scene character speech, `frame_link` action match-cuts, `oner_group_id` sequences, and Act 4 Climax.
    - **Transition/Context Tier (`veo_lite_seam` — `Veo 3.1 Lite` `10c` Seam Mode)**: Connecting context/maneuver beats with clean natural exit seams (`edge_pass`, `dark_opening`, `leaves_wipe`, `white_flash`).
- **Short 3-Ingredient Consistency Lock (`REF_TYPE_IMAGE = 1`)**: Pass up to 3 `character_ids` / `ingredient_refs` from `character_anchors/<id>.json` (`profile_media_ids`) into `run_flow_stage_a()` on matching `pinned_profile` so faces, armor, weapons, and props never drift across `15–22` vertical beats.
- **Prompt Isolation (`format_isolated_flow_video_prompt()`)**: Separate camera/lighting directives from explicit `SFX & Ambience:` and `"spoken line"` blocks + `"No background music"` so Google Flow never hallucinates mushy score stems onto dialogue beats.

## 2. Anti-Monotone Storytelling & Script Gate (`sys/short_engine/storytelling_gate.py`)
Grounded in **Dan Carlin**, **LEMMiNO**, **Trey Parker (*But/Therefore*)**, **Gary Provost (*Sentence Music*)**, and top **Bilibili** historical explainers:
1. **No Textbook Chronicle Openers**: Ban *"Vào năm..."* / *"Trong lịch sử..."* at `B00`; open *in media res* on lethal stakes or a shocking human paradox (`<= 16–18` syllables, zero `[pause:...]`).
2. **Sawtooth Sentence Music (`stddev_words >= 2.6` + short punch `<= 7` words)**: Alternate dense `22–28` word tension buildup sentences with razor-sharp `2–6` word reversals (e.g., *"Ông đã lầm."*), preserving ellipses `...` and dashes `—` as breathing commas in TTS.
3. **Causal *But / Therefore* Spine**: Forbid consecutive *"Sau đó / Tiếp theo / Và rồi"* timeline lists; bend every twist via *"Nhưng"*, *"Thế nhưng"*, *"Chính vì vậy"*, *"Trớ trêu"*.
4. **Prosody Diversity (`>= 3` `delivery_mode`s)**: Resolve `punchy_hook` / `climax_surge` properly (`climax_heroic`), use `campfire_intrigue` / `tense_whisper` for suspense, and apply **`dramatic_brake` (`0.96x`, `gap_after_sec=0.48s`)** to let punchlines land.

## 3. Expressive Speech, Spectral Mixing & Kodak 2383 3D LUT Color
- **Expressive OmniVoice Conditioning (`audio_epic.py`)**: Enable `class_temperature=0.28` + `guidance_scale=2.4`, route mood-specific `mood_references` from `profile.json` when available, keep trailing Vietnamese nasal/stop consonants intact via `soft_coda` `+240ms` @ `0.0018` (`trail_ms=140, fade_ms=28`), and stretch time using **`rubberband` (formant preserved) + `deesser`** instead of raw time-domain `atempo`.
- **In-Scene Flow Dialogue & Anti-Gong Spectral Mixing**: Open high-impact `B00` or Act 4 command beats with `dialogue_source="flow_native"` extracted directly from Flow clips via `extract_flow_native_beat_speech()`, duck `300–3600Hz` mid-band music behind speech via `_apply_spectral_sidechain_duck()`, and guard `2.2k–8kHz` ringing via `apply_anti_gong_spectral_guard()`.
- **Real 35mm Print Look (`sys/fx_warehouse/kodak_2383_lut.py`)**: Enable `color_grade_mode: "kodak_2383_lut3d"` on `short_spec.json` to bundle `kodak_2383.cube` (`lut3d=interp=tetrahedral` + `deflicker` + `noise=alls=4:allf=t+u`) and optionally pre-harmonize Act shots via `harmonize_shot_cdf_lab()`.
