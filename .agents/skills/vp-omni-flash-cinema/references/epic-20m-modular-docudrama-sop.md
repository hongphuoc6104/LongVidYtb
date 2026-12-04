# Topic-Agnostic 20–25m Multi-Wave Modular Epic Docudrama SOP (`su_ke_lai_v13_epic_20m_flagship`)

Reusable production architecture distilled from the 23m16s flagship campaign (*Bạch Đằng 938*) for ANY future 20–25m Vietnamese historical docudrama (*Bạch Đằng 1288*, *Như Nguyệt 1077*, *Đông Bộ Đầu 1258*, *Chi Lăng – Xương Giang 1427*, *Rạch Gầm – Xoài Mút 1785*, *Ngọc Hồi – Đống Đa 1789*). Inherits **V11.5/V12.7** character locks, Kodak 2383 35mm harmony, Dual-Source Voice (`flow_native` + `omnivoice_narrator`), and 6-group POV/Macro cinematography ([omni-1-2-flash-engineering.md](./omni-1-2-flash-engineering.md), [forensic-cinema-blueprint-938.md](./forensic-cinema-blueprint-938.md)).

## 1. Multi-Wave 9-Part Campaign Topology (`3 Waves × 3 Parts = 9 Parts`, `~230–260` Shots)

| Wave | Parts & Target Scope | Dramatic Function | Flow Budget (`<= 55` clips/60m wave) |
|---|---|---|---|
| **Wave 1** (`Parts 1–3`) | `~75–84` shots · Cold-Open Trailer + `CHƯƠNG I` | `P1_H01..H14` High-Voltage Heroic Trailer -> Betrayal / Invasion Trigger -> Enemy Imperial Hubris & Ignored Prudent Counsel -> Defender Mobilization & Internal Cleanup | `<= 50` new Omni 1.2 Flash clips (`~30` `10s` multi-beat oners + `8–12` `8s` `flow_native` dialogues) |
| **Wave 2** (`Parts 4–6`) | `~75–84` shots · `CHƯƠNG II` | Terrain/Tidal Reconnaissance -> Indigenous Folk Hero & Engineering Genius -> Secret Trap/Fortress Construction Under Time Pressure -> Enemy Fleet/Army Entering Chokepoint (`7.5s–8.9s` compression holds) | `<= 50` new Omni 1.2 Flash clips |
| **Wave 3** (`Parts 7–9`) | `~80–90` shots · `CHƯƠNG III` | `Anh dũng` Decoy/Vanguard Push -> `0.85s` Silence Drop & Trap Trigger -> `Chiến đấu nổi da gà` Close-Quarters Climax & Enemy Commander Defeat -> `Bi tráng` Fallen Token -> `Tự hào dân tộc` Sovereignty Finale & `(A)/(B)` Debate | `<= 50` new Omni 1.2 Flash clips |

## 2. High-Voltage Heroic Cold-Open Trailer (`0–65s`, `12–14` Rapid Cross-Wave Climax Shots)

- **Mandatory Opener (`P1_H01..H14`, strictly BEFORE `CHƯƠNG I` card)**: Never open a 20m+ epic with slow textbook exposition. Assemble `12–14` peak spectacle/dialogue shots sampled across Waves 1–3 (`CROSS_WAVE_TRAILER_CLIPS`) over `act4_climax` orchestral drums + brass:
  1. Massive enemy fleet/army looming in cold overcast scale.
  2. Enemy emperor/commander's arrogant boast (`flow_native`, `enemy_subtitled`).
  3. Defender commander's iron counter-oath (`flow_native`, `commander_field`).
  4. Rapid volley of arrows, fire-rafts, siege storms, and roaring unison war-cry (`crowd_doubler=True`).
  5. Heroic independence proclamation ending with **`0.65s` `fade_black`** directly into `P1_B01` (`CHƯƠNG I`).

## 3. Four Mandatory Emotional Peak Archetypes (Chronicle Lock + Anonymous Human Moments)

- **Strict Grounding Separation**: All named commanders, monarchs, dates, troop counts, geographic chokepoints, and historical outcomes MUST stay `100%` verified in `fact_vault.json` (`0` `report_only_claims` leakage). Depth and emotion come from representative **anonymous soldiers, boatmen, elders, and mothers** across 4 mandatory Wave 2–3 peaks:
  1. **`Bi tráng` (Human Cost & Unsung Sacrifice)**: Personal farewell tokens (`lá thẻ tre người ở lại`), coarse hemp mourning bands, veteran helmsman/shield-bearer gripping the tiller under arrow fire until the last breath.
  2. **`Anh dũng` (Vanguard / Decoy Courage)**: Light decoy skiffs, fire-raft crews, or vanguard detachments charging straight into an overwhelming armada/formation beneath dark arrow rain.
  3. **`Chiến đấu nổi da gà` (Goosebumps Close-Quarters Climax)**: `0.85s` vocal silence drop -> urgent war-drum heartbeat -> full-army unison battle cry (`crowd_doubler=True`) -> visceral `1st_person_pov` + `macro_prop` spear-clash, splintering oak hulls, and `#F49845` torch/firelight reflection.
  4. **`Tự hào dân tộc` (Sacred Sovereignty Finale)**: Calm dawn river memorial for fallen unknowns -> solemn throne/citadel independence proclamation -> closing 2-choice `(A)/(B)` historical judgment question (zero `"like/share/subscribe"`).

## 4. `10s` Multi-Beat Oner `Slice A / Slice B` Non-Adjacent Intercutting

- Split each `10s` (`macaron_cookie` `eb1hJf`/`nprQif`) oner into **two clean half-takes**: **`Slice A` (`0.12..4.96s`)** and **`Slice B` (`5.08..9.96s`)**.
- **Anti-Stale Adjacency Rule**: Always intercut **at least 1 distinct `clip_id`** between `Slice A` and `Slice B` of the same source file (`P1_C01 [Slice A] -> P1_C02 -> P1_C01 [Slice B]`). Two consecutive shots MUST NEVER sample the same `clip_id`.

## 5. Ultra-Clean 2-Line `CHAPTER_PLATES` & First-Appearance `CHAR_INTROS`

- **`CHAPTER_PLATES` (`3.4s–3.8s`, centered)**: **STRICTLY 2 lines only**:
  - Line 1 kicker: `CHƯƠNG I..III` (`42px` `#EED294`).
  - Line 2 core title: **`3–4` UPPERCASE words max** (`96px` `#FFF5D6`, `4px` dark stroke + soft shadow blur). **100% Ban** on small 3rd-line subtext bullets, long summaries, or rectangular cards.
- **`CHAR_INTROS` (`6–10` recurring historical figures)**: Trigger **exactly once** on the first clear face/portrait frame of each key figure (`0.35s..4.55s`) inside verified negative space (`left x=96` or `right x=1824`, `top_y=135` or `810`, clear of subtitles and `W-w-36:H-h-36` logo):
  - Line 1: `UPPERCASE CHARACTER NAME` (`54px` `#FFF5D6`).
  - Line 2: `Title · Lineage / Relationship` **`<= 6` words** (`32px` `#E8C27A`, e.g., `"Chủ tướng · Con rể..."`, `"Chủ tướng · Con Vua..."`, `"Trọng thần can gián"`, `"Hào trưởng dân chài"`) beside a `4px` vertical gold accent bar over a Gaussian-blurred dark cushion (`radius=18`).

## 6. Vietnamese Coda-Preserving OmniVoice, Anti-Gong Gate & Modular `parts/` Repair

- **Speech Integrity**: Keep trailing Vietnamese consonants intact via extended silence trim (`soft_coda` `+240ms` @ `0.0018`, `trail_ms=165`), fail Whisper ASR if final word stem drops (`_strip_acc(asr_w[-1]) != _strip_acc(exp_w[-1])`), gate `2.2k–8kHz` metallic ring (Anti-Gong Gate), and normalize every Part audio stem to **`-11.0 LUFS / <= -1.0 dBTP` @ `48000Hz` stereo**.
- **Zero-Overhang 9-Part Render & Surgical `--only-parts`**: Export standalone `parts/part_01..09_<slug>.mp4` (`overhang_frames == 0` at every Part boundary) + `part_lock_manifest.json` (`sha256` + `locked`). When polishing trailer/intros/chapters/color, lock verified Parts, re-render ONLY flagged Parts on Colab T4 `h264_nvenc`, assert byte-identical `sha256` on locked Parts, and stitch losslessly (`ffmpeg -f concat -safe 0 -c:v copy -c:a copy`) in `< 5s`.

## 7. 4-Variant Pattern-Interrupt Flow-Native `16:9` Thumbnails (`< 2 MB`)

- Generate 4 `BELUGA` (`0c`) `1280x720` PNG posters `< 2,000,000` bytes pinned with matching `reference_media_ids` in **high-contrast golden daylight / battle fire vs cool steel/turquoise water** (**strictly NO murky grey gloom**):
  1. Victorious commander raising blade (`2–3` words).
  2. Water-level trap/weapon destruction close-up (`3–4` words).
  3. **Split-Contrast Commander Rivalry (Default CTR Winner)**: Hero General vs Enemy Commander face-off above battle vista (`3–4` words).
  4. Sweeping charge / armada horizon scale (`2–3` words).
- Pair top 3 thumbnails with **3 curiosity-question titles (`<= 55` chars, ending in `?`, `0` shared tokens with poster text)** inside YouTube Studio's native 3-way `Thử nghiệm A/B` (`Tiêu đề và hình thu nhỏ`).
