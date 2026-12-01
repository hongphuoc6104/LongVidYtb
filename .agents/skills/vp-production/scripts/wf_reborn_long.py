"""Turnkey `/run-workflow` orchestrator: V11.5 Reborn Long-Form 10-Minute Documentary Pipeline.

End-to-end 5-phase production workflow for Reborn V11.5 Long 16:9 (`1920x1080@30fps`)
documentaries with Character Bible `reference_media_ids` consistency lock, Anti-AI
Motion-Police 6-shard inspection + surgical re-roll loop, 6-GPU parallel Colab T4
`h264_nvenc` rendering with unified Lab shot-to-act matching & Kodak 2383 35mm
de-plasticizer grade, parallel 6-Act final audit + tech probe, and optional YouTube
Studio CDP publishing.

Args (passed via `Args`):
    channel: target channel ID (default: `"su_ke_lai"`).
    topic: documentary topic / historical event (default: `""` -> auto-select unproduced topic).
    job: optional job ID slug (default: `""` -> derived from `channel` + `topic`).
    target_duration_sec: target episode length in seconds (default: `600` = 10 min, range `510..780`).
    colab_workers: parallel idle Colab T4 accounts for Stage 3 render (default: `6`, range `1..6`).
    color_grade: master 35mm grade preset: `"kodak_2383_anti_ai"` (default) or `"none"`.
    render: bool (default: `True`; set `False` to stop after Phase 3 certified assets).
    publish: bool (default: `False`; when `True` and all Phase 5 audits pass, runs `publish_youtube_cdp.py`).
    max_reroll_rounds: max Phase 3 surgical re-roll iterations (default: `3`, range `1..5`).
    chunk_size: max beats per Colab T4 `/dev/shm` chunk (default: `13`, range `6..16`).
    visibility: YouTube visibility when `publish=True`: `"PUBLIC"` (default), `"UNLISTED"`, or `"PRIVATE"`.
"""
# ruff: noqa: F704, F821

import json
import re
from pathlib import Path

ROOT = Path(WORKSPACES[0]) if WORKSPACES else Path.cwd()

DEFAULT_ARGS = {
    "channel": "su_ke_lai",
    "topic": "",
    "job": "",
    "target_duration_sec": 600,
    "colab_workers": 6,
    "color_grade": "kodak_2383_anti_ai",
    "render": True,
    "publish": False,
    "max_reroll_rounds": 3,
    "chunk_size": 13,
    "visibility": "PUBLIC",
}

VALID_COLOR_GRADES = ("kodak_2383_anti_ai", "none")
VALID_VISIBILITIES = ("PUBLIC", "UNLISTED", "PRIVATE")

# ---------------------------------------------------------------------------
# Structured Agent Output Schemas
# ---------------------------------------------------------------------------
ACT_RANGE_SCHEMA = {
    "type": "object",
    "properties": {
        "act_index": {"type": "integer"},
        "act_title": {"type": "string"},
        "start_beat_id": {"type": "string"},
        "end_beat_id": {"type": "string"},
        "beat_ids": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["act_index", "act_title", "start_beat_id", "end_beat_id", "beat_ids"],
}

SPEC_PHASE_SCHEMA = {
    "type": "object",
    "properties": {
        "channel_id": {"type": "string"},
        "job_id": {"type": "string"},
        "spec_path": {"type": "string"},
        "fact_vault_path": {"type": "string"},
        "out_dir": {"type": "string"},
        "youtube_title": {"type": "string"},
        "beat_count": {"type": "integer"},
        "fact_count": {"type": "integer"},
        "unverified_claims": {"type": "integer"},
        "character_ids": {"type": "array", "items": {"type": "string"}},
        "acts": {"type": "array", "items": ACT_RANGE_SCHEMA},
        "linters_passed": {"type": "boolean"},
        "anti_ai_contract_passed": {"type": "boolean"},
        "summary": {"type": "string"},
    },
    "required": [
        "channel_id",
        "job_id",
        "spec_path",
        "fact_vault_path",
        "out_dir",
        "youtube_title",
        "beat_count",
        "fact_count",
        "unverified_claims",
        "character_ids",
        "acts",
        "linters_passed",
        "anti_ai_contract_passed",
        "summary",
    ],
}

AUDIO_PHASE_SCHEMA = {
    "type": "object",
    "properties": {
        "master_wav_path": {"type": "string"},
        "timings_path": {"type": "string"},
        "subtitles_path": {"type": "string"},
        "duration_sec": {"type": "number"},
        "integrated_lufs": {"type": "number"},
        "true_peak_dbtp": {"type": "number"},
        "syllables_per_sec": {"type": "number"},
        "silence_drop_count": {"type": "integer"},
        "colab_stopped": {"type": "boolean"},
        "passed": {"type": "boolean"},
        "notes": {"type": "string"},
    },
    "required": [
        "master_wav_path",
        "timings_path",
        "subtitles_path",
        "duration_sec",
        "integrated_lufs",
        "true_peak_dbtp",
        "syllables_per_sec",
        "silence_drop_count",
        "colab_stopped",
        "passed",
        "notes",
    ],
}

VISUAL_HARVEST_SCHEMA = {
    "type": "object",
    "properties": {
        "anchor_manifest_path": {"type": "string"},
        "character_anchor_count": {"type": "integer"},
        "scene_frame_count": {"type": "integer"},
        "moving_clip_count": {"type": "integer"},
        "tactical_overlay_count": {"type": "integer"},
        "forensic_plate_count": {"type": "integer"},
        "thumbnail_path": {"type": "string"},
        "thumbnail_bytes": {"type": "integer"},
        "flow_teardown_clean": {"type": "boolean"},
        "passed": {"type": "boolean"},
        "notes": {"type": "string"},
    },
    "required": [
        "anchor_manifest_path",
        "character_anchor_count",
        "scene_frame_count",
        "moving_clip_count",
        "tactical_overlay_count",
        "forensic_plate_count",
        "thumbnail_path",
        "thumbnail_bytes",
        "flow_teardown_clean",
        "passed",
        "notes",
    ],
}

FAILED_BEAT_SCHEMA = {
    "type": "object",
    "properties": {
        "beat_id": {"type": "string"},
        "act_index": {"type": "integer"},
        "defect_category": {"type": "string"},
        "reason": {"type": "string"},
        "fix_directive": {"type": "string"},
    },
    "required": ["beat_id", "act_index", "defect_category", "reason", "fix_directive"],
}

ACT_QA_SCHEMA = {
    "type": "object",
    "properties": {
        "act_index": {"type": "integer"},
        "audit_json_path": {"type": "string"},
        "clips_checked": {"type": "integer"},
        "color_continuity_passed": {"type": "boolean"},
        "passed": {"type": "boolean"},
        "failed_beats": {"type": "array", "items": FAILED_BEAT_SCHEMA},
        "notes": {"type": "string"},
    },
    "required": [
        "act_index",
        "audit_json_path",
        "clips_checked",
        "color_continuity_passed",
        "passed",
        "failed_beats",
        "notes",
    ],
}

REROLL_SCHEMA = {
    "type": "object",
    "properties": {
        "round_index": {"type": "integer"},
        "rerolled_beat_ids": {"type": "array", "items": {"type": "string"}},
        "flow_teardown_clean": {"type": "boolean"},
        "notes": {"type": "string"},
    },
    "required": ["round_index", "rerolled_beat_ids", "flow_teardown_clean", "notes"],
}

RENDER_PHASE_SCHEMA = {
    "type": "object",
    "properties": {
        "mp4_path": {"type": "string"},
        "render_report_path": {"type": "string"},
        "colab_workers_used": {"type": "integer"},
        "color_grade": {"type": "string"},
        "duration_sec": {"type": "number"},
        "size_bytes": {"type": "integer"},
        "colab_stopped": {"type": "boolean"},
        "rendered": {"type": "boolean"},
        "notes": {"type": "string"},
    },
    "required": [
        "mp4_path",
        "render_report_path",
        "colab_workers_used",
        "color_grade",
        "duration_sec",
        "size_bytes",
        "colab_stopped",
        "rendered",
        "notes",
    ],
}

FINAL_AUDIT_SCHEMA = {
    "type": "object",
    "properties": {
        "audit_id": {"type": "string"},
        "passed": {"type": "boolean"},
        "findings": {"type": "array", "items": {"type": "string"}},
        "report_path": {"type": "string"},
    },
    "required": ["audit_id", "passed", "findings", "report_path"],
}

PUBLISH_SCHEMA = {
    "type": "object",
    "properties": {
        "published": {"type": "boolean"},
        "video_id": {"type": "string"},
        "watch_url": {"type": "string"},
        "oembed_status": {"type": "integer"},
        "has_custom_thumbnail": {"type": "boolean"},
        "subtitles_attached": {"type": "boolean"},
        "pinned_comment_verified": {"type": "boolean"},
        "receipt_path": {"type": "string"},
        "notes": {"type": "string"},
    },
    "required": [
        "published",
        "video_id",
        "watch_url",
        "oembed_status",
        "has_custom_thumbnail",
        "subtitles_attached",
        "pinned_comment_verified",
        "receipt_path",
        "notes",
    ],
}


# ---------------------------------------------------------------------------
# Config Resolution & Prompt Builders
# ---------------------------------------------------------------------------
def _slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", str(text or "").strip().lower()).strip("_")
    return cleaned[:40]


def _resolve_channel(raw_channel: object) -> str:
    ch = str(raw_channel or "").strip().lower().replace("-", "_")
    if ch and ch != "auto":
        return ch
    lc_path = ROOT / "sys" / "channels" / "fleet_lifecycle.json"
    if lc_path.is_file():
        lc = json.loads(lc_path.read_text(encoding="utf-8"))
        for cid, entry in (lc.get("channels") or {}).items():
            if isinstance(entry, dict) and entry.get("state") == "ACTIVE":
                return cid
    return str(DEFAULT_ARGS["channel"])


def _resolve_config(raw_args: dict) -> dict:
    raw = dict(raw_args or {})
    channel = _resolve_channel(raw.get("channel", DEFAULT_ARGS["channel"]))
    topic = str(raw.get("topic") or "").strip()
    job = str(raw.get("job") or raw.get("job_id") or "").strip()

    try:
        target_dur = int(raw.get("target_duration_sec", DEFAULT_ARGS["target_duration_sec"]))
    except (TypeError, ValueError):
        target_dur = int(DEFAULT_ARGS["target_duration_sec"])
    target_dur = max(510, min(target_dur, 780))

    try:
        colab_workers = int(raw.get("colab_workers", DEFAULT_ARGS["colab_workers"]))
    except (TypeError, ValueError):
        colab_workers = int(DEFAULT_ARGS["colab_workers"])
    colab_workers = max(1, min(colab_workers, 6))

    color_grade = str(raw.get("color_grade") or DEFAULT_ARGS["color_grade"]).strip()
    if color_grade not in VALID_COLOR_GRADES:
        raise ValueError(
            f"Invalid color_grade={color_grade!r}; expected one of {VALID_COLOR_GRADES}"
        )

    render_enabled = bool(raw.get("render", DEFAULT_ARGS["render"]))
    publish_enabled = bool(raw.get("publish", DEFAULT_ARGS["publish"]))

    try:
        max_reroll = int(raw.get("max_reroll_rounds", DEFAULT_ARGS["max_reroll_rounds"]))
    except (TypeError, ValueError):
        max_reroll = int(DEFAULT_ARGS["max_reroll_rounds"])
    max_reroll = max(1, min(max_reroll, 5))

    try:
        chunk_size = int(raw.get("chunk_size", DEFAULT_ARGS["chunk_size"]))
    except (TypeError, ValueError):
        chunk_size = int(DEFAULT_ARGS["chunk_size"])
    chunk_size = max(6, min(chunk_size, 16))

    visibility = str(raw.get("visibility") or DEFAULT_ARGS["visibility"]).strip().upper()
    if visibility not in VALID_VISIBILITIES:
        visibility = "PUBLIC"

    lang_prefix = "en" if channel.startswith("en_") else "vn"
    if not job and topic:
        topic_slug = _slugify(topic) or "episode"
        job = f"{lang_prefix}_{channel}_{topic_slug}_reborn_full"

    return {
        "channel": channel,
        "topic": topic,
        "job": job,
        "target_duration_sec": target_dur,
        "colab_workers": colab_workers,
        "color_grade": color_grade,
        "render": render_enabled,
        "publish": publish_enabled,
        "max_reroll_rounds": max_reroll,
        "chunk_size": chunk_size,
        "visibility": visibility,
    }


def _normalize_acts(acts_raw: list[dict]) -> list[dict]:
    if acts_raw and len(acts_raw) == 6:
        return sorted(acts_raw, key=lambda a: int(a.get("act_index") or 0))
    if acts_raw:
        return sorted(acts_raw, key=lambda a: int(a.get("act_index") or 0))
    return [
        {
            "act_index": idx,
            "act_title": f"Act {idx}",
            "start_beat_id": "",
            "end_beat_id": "",
            "beat_ids": [],
        }
        for idx in range(1, 7)
    ]


def _build_phase1_spec_prompt(cfg: dict) -> str:
    ch = cfg["channel"]
    topic_directive = (
        f'Required documentary topic: "{cfg["topic"]}"'
        if cfg["topic"]
        else (
            "No topic passed — audit `video/` and `sys/runs/` to pick the highest-potential "
            "unproduced historical/analytical documentary topic matching this channel's playbook "
            "with ZERO overlap against already-produced episodes."
        )
    )
    job_directive = (
        f"Use exact `job_id`: `{cfg['job']}` (run dir `sys/runs/{cfg['job']}/`, output dir `video/{cfg['job']}/`)."
        if cfg["job"]
        else (
            f"Derive a clean slug `job_id` formatted as `{'en' if ch.startswith('en_') else 'vn'}_{ch}_<topic_slug>_reborn_full` "
            "(run dir `sys/runs/<job_id>/`, output dir `video/<job_id>/`)."
        )
    )
    return (
        f"Phase 1 — V11.5 Fact Vault + Character Bible + 6-Act Reborn Long Spec for `{ch}`\n\n"
        "1. Read `PLAYBOOK.md`, `.agents/skills/vp-content-studio/SKILL.md`, `.agents/skills/vp-visual-fx/SKILL.md`, "
        f"and `sys/channels/{ch}/playbook/{{overview.md,content.md,visual.md,pacing.md}}` (or `./vp playbook {ch} --pillar all`).\n"
        f"2. {topic_directive}\n"
        f"3. {job_directive}\n"
        "4. **Primary-Chronicle Fact Vault (`fact_vault.json`)**:\n"
        "   - Ground `>= 24` verified primary-chronicle facts into `sys/runs/<job_id>/fact_vault.json`.\n"
        "   - Strictly `0` unverified claims (`report_only_claims` quarantined out of spoken narration).\n"
        "5. **Canonical Character Bible (`character_roster` in `full_spec.json`)**:\n"
        "   - Populate top-level `\"character_roster\"` as a list of objects with exact V11.5 fields: "
        "`character_id`, `name_vi`, `faction`, `dynasty_era`, `face_and_age_dna`, `armor_and_wardrobe_lock`, "
        "`signature_props`, `color_palette_hex`, `anti_anachronism_bans`.\n"
        "   - Lock consistent face, age, costume, and armor palette for every recurring commander and troop archetype.\n"
        "   - Explicitly ban modern national flags (e.g. modern red flag with yellow star) on ancient boats/armies "
        "— specify period-accurate plain bronze/indigo/hemp pennants only, zero celebrity likeness, zero plastic CGI.\n"
        "   - Attach `\"character_ids\": [...]` to every beat depicting those characters or troop archetypes.\n"
        f"6. **6-Act `full_spec.json` (`80–92` beats, target `{cfg['target_duration_sec']}s`)**:\n"
        f"   - Mirror the exact validated V11.5 JSON structure of `sys/runs/vn_su_ke_lai_bach_dang_938_reborn_full/full_spec.json`.\n"
        f"   - Set top-level `\"color_grade\": \"{cfg['color_grade']}\"` and `\"engine\": \"reborn_long_cinema\"`.\n"
        "   - Design `6` narrative Acts (`act_1`..`act_6` inside `chapters` `1..6`), `80–92` beats total, `2.5–3.2s` Cold-Open diegetic SFX lead-in "
        "(no TTS at `0.0s`), and `5` deep silence/SFX drop beats.\n"
        "   - Use ONLY `visual_mode` in `{\"moving_cinema\", \"forensic_evidence_reveal\"}` (strictly ZERO `spatial_terrain_ops` OpenCV block maps!).\n"
        "   - Route moving cinema beats (`~80%` of episode) to native Omni 1.2 Flash (`macaron_cookie`) durations (`4s`/`6s`/`8s`/`10s`) at `1.0x` real-time speed.\n"
        "   - Tactical overlays: attach `hud_callout` (`label`, `sublabel`, `anchor_xy`, `text_xy`, `align`, `accent_color`, `y_safe_max: 0.70`) "
        "on `14–18` aerial/terrain `moving_cinema` beats for transparent `1920x1080` RGBA HUDs strictly inside seekbar-safe band `0.12*H <= y <= 0.72*H` (zero OpenCV block maps).\n"
        "   - Forensic reveals (`~18%` of episode): `visual_mode: \"forensic_evidence_reveal\"` Zero-Box optical spotlight plates (`0` rectangle boxes, `0` left stripes).\n"
        "   - Packaging: standalone Cold-Browse `youtube_title <= 55` chars (no `P1`/`Part 1` prefix), Flow-native thumbnail prompt "
        "with `2–4` UPPERCASE words drawn directly in (`< 2MB`, zero PIL/HTML text overlay), natural 2-choice debate pinned comment, "
        "and ZERO \"like/share/subscribe\". Also write `video/<job_id>/metadata_youtube.md` with 6 exact chapter placeholders.\n"
        "7. **Mandatory Validation Gates (ALL must pass before returning)**:\n"
        "   - Run all 4 script linters: `sys/tools/fact_grounding_linter.py`, `sys/tools/script_cadence_checker.py`, "
        "`sys/tools/script_diversity_linter.py`, `sys/tools/cta_tone_linter.py`.\n"
        "   - Run `validate_beat_anti_ai_contract` from `fx_warehouse.reborn_long_cinema` AND "
        "`./vp long-reborn --spec sys/runs/<job_id>/full_spec.json --out-dir video/<job_id> --stage validate --strict-anti-ai`.\n"
        "   - Return exact `job_id`, `spec_path`, `fact_vault_path`, `out_dir`, 6-Act beat ranges (`acts`), "
        "`linters_passed: true`, and `anti_ai_contract_passed: true`."
    )


def _build_phase2_audio_prompt(cfg: dict, spec_res: dict) -> str:
    ch = spec_res["channel_id"]
    job_id = spec_res["job_id"]
    return (
        f"Phase 2A — 1.30x Fluent OmniVoice & 5-Stem Cinema Audio Master for `{job_id}`\n\n"
        "Obey `.agents/skills/vp-colab-bridge/SKILL.md` and `PLAYBOOK.md` (`[ERR-20261108-03]` & `[ERR-20261125-03]`).\n"
        f"1. Read `{spec_res['spec_path']}` and `sys/channels/{ch}/playbook/pacing.md`.\n"
        f"2. Synthesize narration using canonical voice `VietNarrator_{ch}` (`sys/assets/voices/ch_{ch}/profile.json`) "
        "on Colab T4 OmniVoice (NEVER `vi-VN-NamMinhNeural` or Edge-TTS).\n"
        "3. Enforce V11.5 fluent voice pacing lock: `omni_speed=1.12` + `atempo=1.15` (allowed band `1.14..1.16`, "
        "targeting `4.2–4.5 syl/s` active cadence; strictly FORBID `atempo < 1.08`).\n"
        "4. Build the 5-stem cinema mix (`narration`, `diegetic_sfx`, `silence_bed`, `bgm_tension`, `room_tone`) "
        "with `2.5–3.2s` Cold-Open diegetic SFX lead-in, `-0.24s` J-cut pre-laps, and all `5` deep silence/SFX drops.\n"
        f"5. Execute via `./vp long-reborn --spec {spec_res['spec_path']} --out-dir {spec_res['out_dir']} --stage audio` "
        "(arm `schedule(DurationSeconds=45, TimerCondition='any')` for >30s Colab jobs; stop failover after 2 `COLAB_EXEC_UNCONFIRMED`).\n"
        f"6. Verify real WAV `{spec_res['out_dir']}/audio/master_audio_48k.wav` (`48000Hz` stereo, `-11.0 ± 0.7 LUFS`, `<= -1.0 dBTP`), "
        "`audio_timings.json`, and `subtitles.srt`, and confirm mandatory `colab stop` teardown."
    )


def _build_harvester_standing_prompt(cfg: dict, spec_res: dict) -> str:
    return (
        f"You are the persistent V11.5 Flow CDP Visual Harvester for `{spec_res['job_id']}` (`{spec_res['channel_id']}`).\n"
        "Standing rules for ALL turns (initial harvest AND Phase 3 surgical re-rolls):\n"
        "- Strictly obey `.agents/skills/vp-flow-cdp/SKILL.md`, `.agents/skills/vp-visual-fx/SKILL.md`, "
        "and `.agents/rules/gpu-headless-chrome.md`.\n"
        "- Acquire `GlobalFlowProductionLock` around every Flow CDP session; respect staggered Chrome launches "
        "and host-wide RPC jitter pacing (`[ERR-20261108-02]`).\n"
        "- Always reuse per-profile `reference_media_ids` from `character_anchors/anchor_manifest.json` on the same "
        "pinned Flow profile when generating character beats (`inject_character_reference_prompt`).\n"
        "- Never emit modern national flags (red flag with yellow star) on historical vessels/armies, never produce "
        "waxy/plastic CGI skin or symmetrical clone-stamp crowds, and never leave your own job's Flow Chrome ports open "
        "(use `stop_all_profiles(force_all=False)` — NEVER touch foreign Chrome ports owned by other PIDs per `[ERR-20261124-01]`; "
        "inspect `./pipeline flow status` to verify none of your job's spawned profiles remain open at the end of EVERY turn)."
    )


def _build_phase2_visual_prompt(cfg: dict, spec_res: dict) -> str:
    return (
        f"Phase 2B — Stage A0 Character Anchors + Stage A/B Character-Locked Flow Harvest for `{spec_res['job_id']}`\n\n"
        f"Spec: `{spec_res['spec_path']}` | Output Dir: `{spec_res['out_dir']}`\n"
        "Execute all 4 visual production steps cleanly under `GlobalFlowProductionLock`:\n"
        f"1. **Stage A0 (`--stage anchors` / `harvest_character_anchors`)**: Generate canonical `16:9` character reference "
        "sheets for every entry in `character_roster` (`character_anchors/<character_id>.png`), caching per-profile "
        "`reference_media_ids` in `character_anchors/anchor_manifest.json`.\n"
        "2. **Stage A (Character-Locked `16:9` BELUGA Scene Frames)**: Generate Clear-Air 35mm Kodak Vision3 500T "
        "scene anchor frames injecting matching `reference_media_ids` + `inject_character_reference_prompt()` for "
        "every beat with `character_ids` (zero modern red/yellow star flags, zero plastic CGI, zero text on story frames).\n"
        "3. **Stage B (Omni 1.2 Flash Moving Clips + HUDs + Forensic Plates + Thumbnail)**:\n"
        "   - Harvest native `4s/6s/8s/10s` Omni 1.2 Flash (`macaron_cookie`) I2V + Frame-Link clips (`flow_clips/*.mp4`, "
        "`flow_clips/omni_manifest.json`) via `VP_FLOW_DISPERSION_POOL=1 ./vp long-reborn --spec ... --out-dir ... --stage visual` "
        "(round-robin LRU dispersion across all Pro/Ultra profiles for ~1.4 clips/min zero-proxy throughput).\n"
        "   - Bake transparent `1920x1080` seekbar-safe RGBA tactical HUDs (`tactical_overlays/*.png`, `0.12*H <= y <= 0.72*H`, "
        "bottom 100px `max_alpha == 0`).\n"
        "   - Bake Zero-Box forensic dual-plates (`forensic/*_backdrop.jpg` + `*_spotlight_text.png`, `0` rectangle boxes).\n"
        "   - Harvest Cold-Browse Flow-native `thumbnail_16x9.png` (`2–4` uppercase words drawn in, `< 2MB`, zero PIL/HTML text).\n"
        "4. Tear down all Flow Chrome workers (`./pipeline flow status` -> `listening_count == 0`) and return asset counts."
    )


def _build_act_qa_prompt(cfg: dict, spec_res: dict, act: dict, round_index: int) -> str:
    act_idx = int(act["act_index"])
    beat_span = (
        f"{act['start_beat_id']}..{act['end_beat_id']} ({len(act.get('beat_ids') or [])} beats)"
        if act.get("start_beat_id")
        else f"all beats belonging to Act {act_idx}"
    )
    audit_path = f"sys/runs/{spec_res['job_id']}/motion_audit_act_{act_idx}.json"
    return (
        f"Phase 3 (Round {round_index}) — Anti-AI & Motion-Police QA Gate for Act {act_idx}: `{act['act_title']}`\n\n"
        f"Spec: `{spec_res['spec_path']}` | Out Dir: `{spec_res['out_dir']}` | Scope: {beat_span}\n"
        "1. Extract 6-frame contact strips (`0%, 20%, 40%, 60%, 80%, 95%`) for EVERY moving `.mp4` clip in Act "
        f"{act_idx} and visually inspect them alongside `character_anchors/*.png`, `tactical_overlays/*.png`, and `forensic/*`.\n"
        "2. Strictly grade every beat against ALL 5 V11.5 Anti-AI QA Rules (`ANTI_AI_QA_RULES`):\n"
        "   (a) **Anti-Plastic / Anti-Clone**: ZERO plastic/waxy CGI skin, ZERO miniature tilt-shift blur, ZERO symmetrical clone-stamp crowds.\n"
        "   (b) **Anti-Anachronism Flags**: ZERO modern red/yellow star flag hallucinations on historical vessels or armies "
        "(plain period-accurate bronze/indigo/hemp pennants only).\n"
        "   (c) **Character Bible Continuity**: Strict face, age, costume, and armor match against `character_anchors/<character_id>.png` across acts.\n"
        "   (d) **Motion & Physics Police**: ZERO floating oars, dry-deck waterfalls, 180-deg hull flips, opposite-wind sails, or weird hand/weapon gestures.\n"
        "   (e) **Lab Color Continuity**: Run `audit_color_continuity` across consecutive shots in Act "
        f"{act_idx} so no jarring warm/cool/neon luminance or chroma jump slips through.\n"
        f"3. Write `{audit_path}` containing per-beat verdicts and `clean_window_sec` trims where a clean prefix suffices.\n"
        "4. Mark any severe/untrimmable beat in `failed_beats` with concrete `defect_category`, `reason`, and `fix_directive`. "
        "Set `passed: true` ONLY when `failed_beats` is empty and `color_continuity_passed` is true."
    )


def _build_reroll_prompt(spec_res: dict, failed_beats: list[dict], round_index: int) -> str:
    lines = [
        f"  - `{fb['beat_id']}` (Act {fb['act_index']} | {fb['defect_category']}): {fb['reason']} -> FIX: {fb['fix_directive']}"
        for fb in failed_beats
    ]
    beats_block = "\n".join(lines)
    return (
        f"Phase 3 Surgical Re-Roll Round {round_index} for `{spec_res['job_id']}`\n\n"
        f"Re-roll ONLY these {len(failed_beats)} failed beat(s) under `GlobalFlowProductionLock`:\n"
        f"{beats_block}\n\n"
        "Requirements:\n"
        "1. Preserve canonical `character_anchors/anchor_manifest.json` `reference_media_ids` on the pinned Flow profile "
        "so character face/costume continuity stays 100% locked.\n"
        "2. Apply targeted prompt corrections eliminating the reported defect (explicitly banning modern red/yellow star flags, "
        "plastic CGI sheen, clone-stamp crowds, floating oars, hull flips, or wild palette shifts).\n"
        f"3. Overwrite the fixed asset(s) inside `{spec_res['out_dir']}` (updating `omni_manifest.json` if clip duration changed).\n"
        "4. Tear down Flow Chrome cleanly (`./pipeline flow status` -> `listening_count == 0`) and return the re-rolled `beat_id` list."
    )


def _build_phase4_render_prompt(cfg: dict, spec_res: dict, audit_paths: list[str]) -> str:
    clean_flags = " ".join(f"--clean-windows-json {p}" for p in sorted(set(audit_paths)) if p)
    return (
        f"Phase 4 — {cfg['colab_workers']}-GPU Parallel Colab T4 NVENC Render with Master 35mm Color Harmony\n\n"
        "Obey `.agents/skills/vp-colab-bridge/SKILL.md` and `AGENTS.md` §2/§4.\n"
        "1. Run the parallel Colab T4 `h264_nvenc` render with unified Lab shot-to-act matching (`match_frame_to_act_palette`) "
        "and Kodak 2383 35mm de-plasticizer LUT + fine temporal film grain (`build_35mm_anti_ai_grade_filter`):\n"
        "```bash\n"
        "PYTHONPATH=sys sys/.venv/bin/python -m tools.produce_reborn_long_pilot \\\n"
        f"  --spec {spec_res['spec_path']} \\\n"
        f"  --out-dir {spec_res['out_dir']} \\\n"
        "  --stage render \\\n"
        "  --max-beats 120 \\\n"
        f"  --chunk-size {cfg['chunk_size']} \\\n"
        f"  --colab-render-workers {cfg['colab_workers']} \\\n"
        f"  --color-grade {cfg['color_grade']} \\\n"
        f"  {clean_flags}\n"
        "```\n"
        "2. Arm `schedule(DurationSeconds=45, TimerCondition='any')` while running (never shell `sleep`); "
        "stop failover after `2` consecutive `COLAB_EXEC_UNCONFIRMED` errors.\n"
        "3. Confirm lossless local FFmpeg stream-copy `concat` + calibrated 48kHz stereo AAC mux (`0` local CPU video encode), "
        "bottom-right logo pinned `W-w-36:H-h-36`, and mandatory `colab stop` + pool unassign across all worker accounts.\n"
        "4. Verify `./pipeline colab pool-status` shows `0` lingering active sessions and return `mp4_path` & `render_report.json`."
    )


def _build_phase5_audit_prompt(cfg: dict, spec_res: dict, render_res: dict, item: dict) -> str:
    if item["kind"] == "tech_probe":
        probe_path = f"sys/runs/{spec_res['job_id']}/tech_probe.json"
        return (
            f"Phase 5 — Technical Probe & Teardown Verification for `{spec_res['job_id']}`\n\n"
            f"Rendered MP4: `{render_res['mp4_path']}` | Out Dir: `{spec_res['out_dir']}`\n"
            "1. Run `ffprobe` confirming `1920x1080@30fps`, `h264`, valid duration matching `master_audio_48k.wav`, `48000Hz` stereo AAC.\n"
            "2. Run FFmpeg `ebur128` confirming integrated loudness `-11.0 ± 0.7 LUFS` and true peak `<= -1.0 dBTP`.\n"
            "3. Verify `0` frozen slides across moving-cinema beat windows (`MAE +0.5s vs +1.5s > 0`), `< 2MB` `thumbnail_16x9.png`, "
            "and `0` orphan Chrome/Colab sessions (`./pipeline flow status`, `./pipeline colab pool-status`).\n"
            f"4. Write `{probe_path}` and return `passed: true` ONLY when every technical gate passes."
        )

    act = item["act"]
    act_idx = int(act["act_index"])
    report_path = f"sys/runs/{spec_res['job_id']}/qa_final_act_{act_idx}.json"
    return (
        f"Phase 5 — Final Rendered Frame Audit for Act {act_idx}: `{act['act_title']}`\n\n"
        f"Rendered MP4: `{render_res['mp4_path']}` | Spec: `{spec_res['spec_path']}`\n"
        f"1. Extract real rendered frames across Act {act_idx} timestamps directly from `{render_res['mp4_path']}`.\n"
        "2. Visually verify: unified Kodak 2383 35mm color harmony (no neon/plastic CGI, no jarring Lab shifts), "
        "strict character face/costume continuity, zero modern red/yellow star flag hallucinations, seekbar-safe RGBA HUDs "
        "(`0.12*H <= y <= 0.72*H`), Zero-Box forensic plates, crisp bottom-right `W-w-36:H-h-36` channel logo (`0` AI sparkle / blur halo), "
        "and zero frozen slides or artifacts.\n"
        f"3. Write `{report_path}` and return `passed: true` ONLY after inspecting real extracted frames."
    )


def _build_phase5_publish_prompt(cfg: dict, spec_res: dict, render_res: dict) -> str:
    ch = spec_res["channel_id"]
    job_id = spec_res["job_id"]
    out_dir = spec_res["out_dir"]
    receipt_path = f"sys/runs/{job_id}/publish_receipt.json"
    return (
        f"Phase 5 — Conditional YouTube Studio CDP Publish for `{ch}` (`{job_id}`)\n\n"
        "Obey `.agents/rules/gpu-headless-chrome.md` and `PLAYBOOK.md` (`[ERR-20261112-01]`).\n"
        f"1. Prepare clean single-option publish metadata from `{out_dir}/metadata_youtube.md` "
        f"(title `{spec_res['youtube_title']}` <= 55 chars, 6 exact chapters, primary sources, 2-choice pinned debate comment, zero 'like/share/subscribe').\n"
        "2. Publish via `sys/tools/publish_youtube_cdp.py`:\n"
        "```bash\n"
        "PYTHONPATH=sys sys/.venv/bin/python sys/tools/publish_youtube_cdp.py \\\n"
        f"  --channel {ch} \\\n"
        f"  --video {render_res['mp4_path']} \\\n"
        f"  --thumbnail {out_dir}/thumbnail_16x9.png --strict-thumbnail \\\n"
        f"  --subtitles {out_dir}/audio/subtitles.srt \\\n"
        f"  --metadata {out_dir}/metadata_youtube.md \\\n"
        f"  --visibility {cfg['visibility']}\n"
        "```\n"
        "   If needed retroactively after publish, invoke `--attach-subtitles` and `--post-pinned-comment`.\n"
        "   Arm `schedule(DurationSeconds=45, TimerCondition='any')` during large MP4 upload.\n"
        "3. Mandatory Post-Publish Verification (`[ERR-20261112-01]`):\n"
        "   - Confirm `https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v=<video_id>&format=json` returns HTTP `200`.\n"
        "   - Confirm `draft_banner_detected == False`, `has_custom_thumbnail == True` (`naturalWidth > 0`, no `(?)` icon) after Studio reload.\n"
        "   - Confirm `.srt` subtitles are attached and `#pinned-comment-badge` is visible on the watch page.\n"
        f"4. Write `{receipt_path}`, close ONLY the Studio CDP Chrome port used for `{ch}`, and return the verified receipt."
    )


# ---------------------------------------------------------------------------
# Main 5-Phase Turnkey Workflow Execution
# ---------------------------------------------------------------------------
cfg = _resolve_config(args or {})

phase("1. Fact Vault + Character Bible + 6-Act Spec")
log(
    f"Starting Reborn V11.5 Long Documentary workflow: channel={cfg['channel']}, "
    f"target={cfg['target_duration_sec']}s, colab_workers={cfg['colab_workers']}, "
    f"color_grade={cfg['color_grade']}, render={cfg['render']}, publish={cfg['publish']}"
)
spec_res = await agent(
    _build_phase1_spec_prompt(cfg),
    schema=SPEC_PHASE_SCHEMA,
    role=f"Spec & Character Bible {cfg['channel']}",
)
log(
    f"Phase 1 ready: job_id={spec_res['job_id']} | beats={spec_res['beat_count']} | "
    f"facts={spec_res['fact_count']} (unverified={spec_res['unverified_claims']}) | "
    f"characters={spec_res['character_ids']} | title={spec_res['youtube_title']!r}"
)

if (
    not spec_res.get("linters_passed")
    or not spec_res.get("anti_ai_contract_passed")
    or int(spec_res.get("fact_count") or 0) < 24
    or int(spec_res.get("unverified_claims") or 0) > 0
):
    raise RuntimeError(
        f"Phase 1 spec gate failed for {spec_res.get('job_id')}: "
        f"linters_passed={spec_res.get('linters_passed')}, "
        f"anti_ai_contract_passed={spec_res.get('anti_ai_contract_passed')}, "
        f"fact_count={spec_res.get('fact_count')}, "
        f"unverified_claims={spec_res.get('unverified_claims')}"
    )

acts = _normalize_acts(list(spec_res.get("acts") or []))

phase("2. Parallel 1.30x 5-Stem Audio + Character-Locked Flow Harvest")
log(f"Running 1.30x 5-stem OmniVoice audio and Stage A0/A/B Flow harvest in parallel for `{spec_res['job_id']}`...")

harvester = agent(
    _build_harvester_standing_prompt(cfg, spec_res),
    role=f"Flow Harvester {spec_res['job_id']}",
)


async def _run_phase2_track(track: str) -> dict:
    if track == "audio":
        return await agent(
            _build_phase2_audio_prompt(cfg, spec_res),
            schema=AUDIO_PHASE_SCHEMA,
            role=f"Audio 1.30x 5-Stem {spec_res['channel_id']}",
        )
    return await harvester(
        _build_phase2_visual_prompt(cfg, spec_res),
        schema=VISUAL_HARVEST_SCHEMA,
    )


audio_res, visual_res = await parallel(["audio", "visual"], _run_phase2_track)
log(
    f"Phase 2 complete: audio={audio_res['duration_sec']}s ({audio_res['integrated_lufs']} LUFS, "
    f"{audio_res['syllables_per_sec']} syl/s, drops={audio_res['silence_drop_count']}) | "
    f"visual anchors={visual_res['character_anchor_count']}, clips={visual_res['moving_clip_count']}, "
    f"overlays={visual_res['tactical_overlay_count']}, forensic={visual_res['forensic_plate_count']}"
)
if not audio_res.get("passed") or not visual_res.get("passed"):
    del harvester
    raise RuntimeError(
        f"Phase 2 failed: audio_passed={audio_res.get('passed')}, visual_passed={visual_res.get('passed')}"
    )

phase("3. Parallel 6-Shard Anti-AI & Motion-Police Gate + Surgical Re-Roll Loop")
log(f"Dispatching {len(acts)} parallel Act QA shards for Anti-AI, character continuity & Lab color inspection...")

qa_by_act: dict[int, dict] = {}
reroll_history: list[dict] = []
qa_round = 1

initial_qa_results = await parallel(
    acts,
    lambda act: agent(
        _build_act_qa_prompt(cfg, spec_res, act, qa_round),
        schema=ACT_QA_SCHEMA,
        role=f"Anti-AI QA Act {act['act_index']}",
    ),
)
for res in initial_qa_results:
    qa_by_act[int(res["act_index"])] = res
    log(
        f"  - [Act {res['act_index']}] passed={res['passed']} clips={res['clips_checked']} "
        f"color_ok={res['color_continuity_passed']} failed={len(res.get('failed_beats') or [])}"
    )


def _collect_failed_beats(act_map: dict[int, dict]) -> list[dict]:
    failures: list[dict] = []
    for idx in sorted(act_map):
        failures.extend(act_map[idx].get("failed_beats") or [])
    return failures


failed_beats = _collect_failed_beats(qa_by_act)
reroll_round = 0
while failed_beats and reroll_round < cfg["max_reroll_rounds"]:
    reroll_round += 1
    qa_round += 1
    failed_ids = [fb["beat_id"] for fb in failed_beats]
    log(
        f"Surgical re-roll round {reroll_round}/{cfg['max_reroll_rounds']} "
        f"for {len(failed_beats)} failed beat(s): {failed_ids}"
    )
    reroll_res = await harvester(
        _build_reroll_prompt(spec_res, failed_beats, reroll_round),
        schema=REROLL_SCHEMA,
    )
    reroll_history.append(reroll_res)

    affected_indices = {int(fb["act_index"]) for fb in failed_beats}
    affected_acts = [a for a in acts if int(a["act_index"]) in affected_indices] or acts
    recheck_results = await parallel(
        affected_acts,
        lambda act, _qr=qa_round, _rr=reroll_round: agent(
            _build_act_qa_prompt(cfg, spec_res, act, _qr),
            schema=ACT_QA_SCHEMA,
            role=f"Anti-AI Recheck Act {act['act_index']} R{_rr}",
        ),
    )
    for res in recheck_results:
        qa_by_act[int(res["act_index"])] = res
        log(
            f"  - [Recheck Act {res['act_index']}] passed={res['passed']} "
            f"color_ok={res['color_continuity_passed']} failed={len(res.get('failed_beats') or [])}"
        )
    failed_beats = _collect_failed_beats(qa_by_act)

del harvester

if failed_beats or not all(v.get("passed") for v in qa_by_act.values()):
    raise RuntimeError(
        f"Phase 3 Anti-AI & Motion-Police gate still has {len(failed_beats)} unresolved failed beat(s) "
        f"after {reroll_round} surgical re-roll round(s): {[fb['beat_id'] for fb in failed_beats]}"
    )

audit_json_paths = [
    str(qa_by_act[idx].get("audit_json_path") or "").strip()
    for idx in sorted(qa_by_act)
    if qa_by_act[idx].get("audit_json_path")
]
log(f"Phase 3 CERTIFIED CLEAN (0 failed beats after {reroll_round} re-roll round(s)).")

render_res = None
final_audits: list[dict] = []
publish_res = None

if cfg["render"]:
    phase("4. 6-GPU Parallel Colab T4 NVENC Render with Master 35mm Color Harmony")
    log(
        f"Launching {cfg['colab_workers']}-GPU Colab T4 NVENC render "
        f"(color_grade={cfg['color_grade']}, chunk_size={cfg['chunk_size']})..."
    )
    render_res = await agent(
        _build_phase4_render_prompt(cfg, spec_res, audit_json_paths),
        schema=RENDER_PHASE_SCHEMA,
        role=f"{cfg['colab_workers']}-GPU T4 Render {spec_res['job_id']}",
    )
    log(
        f"Phase 4 render result: rendered={render_res['rendered']} mp4={render_res['mp4_path']} "
        f"workers={render_res['colab_workers_used']} grade={render_res['color_grade']} "
        f"colab_stopped={render_res['colab_stopped']}"
    )
    if not render_res.get("rendered"):
        raise RuntimeError(f"Phase 4 Colab T4 render failed: {render_res.get('notes')}")

    phase("5. Parallel 6-Act Final Audit + Tech Probe + Optional YouTube Publish")
    audit_items = [{"kind": "act", "act": a} for a in acts] + [{"kind": "tech_probe"}]
    log(f"Running {len(acts)} rendered Act frame audits + Tech Probe in parallel...")
    final_audits = await parallel(
        audit_items,
        lambda item: agent(
            _build_phase5_audit_prompt(cfg, spec_res, render_res, item),
            schema=FINAL_AUDIT_SCHEMA,
            role=(
                "Tech Probe & Teardown"
                if item["kind"] == "tech_probe"
                else f"Final Audit Act {item['act']['act_index']}"
            ),
        ),
    )
    all_final_passed = all(a.get("passed") for a in final_audits)
    for fa in final_audits:
        log(f"  - [{fa['audit_id']}] passed={fa['passed']} findings={fa['findings']}")

    if cfg["publish"]:
        if not all_final_passed:
            raise RuntimeError("Refusing YouTube publish because one or more Phase 5 final audits failed.")
        log(f"All Phase 5 audits passed — publishing `{spec_res['job_id']}` to YouTube Studio ({cfg['visibility']})...")
        publish_res = await agent(
            _build_phase5_publish_prompt(cfg, spec_res, render_res),
            schema=PUBLISH_SCHEMA,
            role=f"YouTube Publish {spec_res['channel_id']}",
        )
        log(
            f"Publish result: published={publish_res['published']} url={publish_res['watch_url']} "
            f"oembed={publish_res['oembed_status']} thumb={publish_res['has_custom_thumbnail']}"
        )
    else:
        log(f"Phase 5 complete (all_final_passed={all_final_passed}, publish=False; skipping Studio upload).")
else:
    phase("4. Render & Final Audit Skipped (render=False)")
    log("render=False — stopping cleanly with certified Phase 1–3 spec, audio, anchors, and clean moving clips.")

print(
    json.dumps(
        {
            "config": cfg,
            "spec": spec_res,
            "audio": audio_res,
            "visual_harvest": visual_res,
            "anti_ai_qa": {
                "acts": [qa_by_act[idx] for idx in sorted(qa_by_act)],
                "reroll_rounds": reroll_round,
                "reroll_history": reroll_history,
            },
            "render": render_res,
            "final_audits": final_audits,
            "publish": publish_res,
        },
        ensure_ascii=False,
        indent=2,
    )
)
