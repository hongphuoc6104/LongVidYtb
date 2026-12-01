# Subtle Organic CTA & Channel-Soul Rotation Rule (SSOT)

Every Video Pilot episode (`short_9x16` and `long_16x9`) across `su_ke_lai`, `ban_do_quyen_luc`, and all future channels MUST carry a warm, charming, natural Vietnamese **Channel-Soul + Organic Engagement CTA** governed by `sys/content/subtle_cta_rotator.py` and `sys/tools/cta_tone_linter.py`.

## 1. Format Placement & Syllable Budgets

- **`short_9x16` (Final 12–15% Window)**:
  - Requires `parent_long_id`, one `bridge`, and one `close` inside the final scene (`>= 85%` of total duration, never inside the first 3s opening hook).
  - `bridge <= 22` whitespace syllables (natural, conversational handoff to the parent long video on `{channel_name}`).
  - `close <= 24` whitespace syllables.
  - `bridge + close <= 38` whitespace syllables (`MAX_SHORT_OUTRO_SYLLABLES = 38`).
  - `mid_cta` MUST be `None`.

- **`long_16x9` (Peak-Aha + Pre-Hook Close)**:
  - **Optional `mid_cta`** at **38–44%** of runtime (inside `cta_tone_linter.py`'s `35–45%` window), **14–22** whitespace syllables, woven naturally right after a Peak-Aha insight.
  - **Mandatory `close`** in the **final 18–24s** (`>= total_duration - 25s`), **16–24** whitespace syllables, placed **BEFORE** the lingering next-episode hook / closing reflection.
  - **NEVER** say `"video đến đây là hết"` or any robotic sign-off.

## 2. Hard Tone, Banned Phrases & TTS Hygiene

- Strictly obey `DEFAULT_BANNED_CTA_PHRASES` (`sys/tools/cta_tone_linter.py`):
  `đừng quên like`, `nhấn chuông`, `bấm chuông`, `like share`, `like và share`, `like, share`, `subscribe`, `đăng ký kênh`, `ấn theo dõi ngay`, `bấm theo dõi ngay`, `hãy like`, `nhớ like`, `để ủng hộ kênh` (diacritic- and case-insensitive), plus `"video đến đây là hết"`.
- Zero digits (`0-9`), zero `%`, zero `/`, and zero raw English acronyms in `tts_text`.
- Voice must feel like a thoughtful human friend/essayist — warm, unhurried, and true to the channel's soul (*Sử Kể Lại* vs *Bản Đồ Quyền Lực* vs `{channel_name}`).

## 3. Five Alternating Categories & `min_gap >= 36` Rotation

Rotate across **5 alternating categories** with **zero adjacent category repeats** and **`min_gap >= 36` consecutive videos** per `(channel_id, format_profile)` backed by gitignored `sys/runs/cta_rotation_ledger.json`:

1. `SAVE_BOOKMARK` — Gentle nudge to save/revisit the episode when quiet or when comparing later.
2. `SEND_TO_FRIEND` — Warm prompt to pass the video to one specific friend who enjoys this topic.
3. `WARM_APPRECIATION` — Sincere, understated gratitude for spending time together without begging.
4. `THOUGHTFUL_COMMENT` — Inviting one grounded perspective or quiet reflection in the comments.
5. `CHANNEL_COMPANION` — Subtle Channel-Soul signature welcoming the viewer to stay along for upcoming dossiers/stories.

## 4. Mandatory Verification

- Select via `select_cta(...)` in `sys/content/subtle_cta_rotator.py` (never hardcode repeated `"Hẹn gặp lại bạn ở tập điều tra kế tiếp..."` lines).
- Always run `sys/tools/cta_tone_linter.py` alongside `fact_grounding_linter.py`, `script_cadence_checker.py`, and `script_diversity_linter.py`.
- Keep `sys/runs/cta_rotation_ledger.json` and `sys/runs/cta_assignments_master_*.json` gitignored under `sys/runs/`.

## 5. Retrofit Slot-Swap Hygiene (Zero Duplicate / Delete Superseded Copy)

- Whenever an upgraded or edited video replaces an existing scheduled video, FIRST upload and schedule the replacement in the exact target date/hour slot and hard-reload verify `Đã lên lịch` (`SD + HD`, custom thumbnail, `.srt`, End Screen / Related Video, `draft=False`).
- Immediately **permanently delete** (`Xóa vĩnh viễn`) the superseded old video ID in YouTube Studio once the replacement is confirmed live/scheduled so zero duplicate or superseded copies remain.
- Audit `/videos/upload` and `/videos/short` after every swap to confirm **zero duplicate videos scheduled at the same date & hour**. Never delete already-`PUBLIC` or legacy `UNLISTED` videos with historical views unless explicitly approved.
