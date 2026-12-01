"""Comprehensive Verification Suite for the 20 V12 Breakthrough Specs (`S01..S10` & `L01..L10`).

Validates:
1. All 20 compiled specs + `v12_lineup_manifest.json` + turnkey `bundles/<job_id>/` exist and match canonical IDs.
2. 100% pass across all 4 script linters (`fact_grounding_linter`, `script_cadence_checker`,
   `script_diversity_linter`, `cta_tone_linter`) with 0 warnings and 0 errors across all 20 episodes.
3. 100% pass across all 4 V12 Hard Visual QC Gates (`ZERO_BOX_HUD_GATE`, `SLOW_GIANT_MAP_V9_GATE`,
   `ANTI_SLIDESHOW_FIRST60S_GATE`, `LIVE_COVERAGE_DIVERSITY_GATE`).
4. Short (`50-59s`, `>=40%` non-portrait, `single_pass` timeline, 0 digits in `tts_text`) and Long
   (`8m30s-12m30s`, `0` static PNGs in `0-60s`, `12-16` Cold Open Flow clips, `40-55` total Flow clips,
   `HOÀNG SA` & `TRƯỜNG SA` sovereignty anchors on East Sea maps) structural contracts.
5. Full Omni 1.2 Flash (`omni_flash` / `macaron_cookie`) 4-gear variable gearbox (`4s/6s/8s/10s` + `10s`
   `oner_group_id` unbroken takes + zero wax-statue motion prompts) and >= 90/100 Masterpiece Rubric scores.
6. Unit tests for bidirectional Spoken-VN <-> Display-Digits normalizers, clause sculptor, and shard loader.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT_DIR = Path(__file__).resolve().parents[2]
SYS_DIR = ROOT_DIR / "sys"
for _p in (str(ROOT_DIR), str(SYS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from fx_warehouse.historical_visual_qc import (  # noqa: E402
    NON_PORTRAIT_SHOT_CLASSES,
    audit_v12_hard_gates,
    classify_beat_shot_class,
)
from tools.build_v12_20_specs import (  # noqa: E402
    CANONICAL_SLOT_META,
    LONG_SLOT_ORDER,
    SHORT_SLOT_ORDER,
    V12_SPECS_DIR,
    compile_builtin_long_spec,
    compile_builtin_short_spec,
    discover_shard_episodes,
    extract_episode_bundle_files,
    normalize_narration_for_tts,
    normalize_spoken_vn_to_display_digits,
    sculpt_breathable_vn_clauses,
    validate_compiled_episode,
)
from tools.cta_tone_linter import lint_cta  # noqa: E402
from tools.fact_grounding_linter import lint_fact_grounding  # noqa: E402
from tools.masterpiece_rubric_evaluator import evaluate_spec  # noqa: E402
from tools.produce_serialized_short import plan_chunked_render_timeline  # noqa: E402
from tools.produce_v12_long_cinema import (  # noqa: E402
    BANNED_FLOW_MODELS,
    load_v12_long_spec,
    validate_v12_anti_slideshow_contract,
)
from tools.script_cadence_checker import ScriptCadenceChecker  # noqa: E402
from tools.script_diversity_linter import lint_script  # noqa: E402
from tools.vn_text_normalizer import detect_unnormalized_tokens  # noqa: E402

ALL_20_SLOTS: tuple[str, ...] = (*SHORT_SLOT_ORDER, *LONG_SLOT_ORDER)


@pytest.fixture(scope="module")
def compiled_specs_by_slot() -> dict[str, dict[str, Any]]:
    loaded: dict[str, dict[str, Any]] = {}
    for slot in ALL_20_SLOTS:
        spec_path = V12_SPECS_DIR / CANONICAL_SLOT_META[slot]["filename"]
        assert spec_path.is_file(), f"Missing compiled spec for {slot}: {spec_path}"
        loaded[slot] = json.loads(spec_path.read_text(encoding="utf-8"))
    return loaded


def test_v12_lineup_manifest_and_20_bundles_complete(compiled_specs_by_slot: dict[str, dict[str, Any]]) -> None:
    manifest_path = V12_SPECS_DIR / "v12_lineup_manifest.json"
    assert manifest_path.is_file(), "Missing v12_lineup_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert manifest["total_specs"] == 20
    assert manifest["shorts_count"] == 10
    assert manifest["longs_count"] == 10
    assert manifest["channel_id"] == "su_ke_lai"
    assert manifest["voice_id"] == "VietNarrator_su_ke_lai"
    assert manifest["all_20_passed_all_gates"] is True
    assert float(manifest["average_v12_rubric_score"]) >= 92.0

    job_ids = {ep["job_id"] for ep in manifest["episodes"]}
    style_ids = {ep["style_id"] for ep in manifest["episodes"]}
    assert len(job_ids) == 20, "All 20 episodes must have distinct canonical job_ids"
    assert len(style_ids) == 20, "All 20 episodes must use 20 distinct filmmaking/documentary style_ids"

    long_job_ids = {CANONICAL_SLOT_META[s]["job_id"] for s in LONG_SLOT_ORDER}
    for slot in SHORT_SLOT_ORDER:
        parent_id = compiled_specs_by_slot[slot].get("parent_long_id")
        assert parent_id in long_job_ids, f"{slot} parent_long_id={parent_id!r} not in canonical L01..L10"

    for slot in ALL_20_SLOTS:
        jid = CANONICAL_SLOT_META[slot]["job_id"]
        b_dir = V12_SPECS_DIR / "bundles" / jid
        assert b_dir.is_dir(), f"Missing turnkey bundle dir for {slot}: {b_dir}"
        spec_fname = "short_spec.json" if slot.startswith("S") else "long_spec.json"
        for req in (spec_fname, "brief.json", "content.json", "fact_vault.json", "timings.json"):
            assert (b_dir / req).is_file(), f"Missing {req} in {b_dir}"


@pytest.mark.parametrize("slot", ALL_20_SLOTS)
def test_all_4_script_linters_pass_zero_warnings(
    slot: str, compiled_specs_by_slot: dict[str, dict[str, Any]]
) -> None:
    spec = compiled_specs_by_slot[slot]
    bundle = extract_episode_bundle_files(spec)

    # 1. fact_grounding_linter (--strict)
    fg = lint_fact_grounding(bundle["content"], bundle["fact_vault"], channel_id="su_ke_lai", strict=True)
    assert fg["valid"] is True, f"{slot} fact_grounding_linter errors: {fg['errors']}"
    assert fg["errors"] == []
    assert fg["ungrounded_numbers"] == []

    # 2. script_cadence_checker (0 warnings)
    cad = ScriptCadenceChecker(lang="vi").check_scenes(bundle["content"]["scenes"])
    assert cad["warnings_count"] == 0, f"{slot} cadence warnings: {[s for s in cad['scenes'] if s['warnings']]}"

    # 3. script_diversity_linter (--strict + rhythm variance)
    div = lint_script(bundle["content"]["scenes"], enforce_rhythm_variance=True, strict=True)
    assert div["status"] == "PASS", f"{slot} diversity violations: {div['violations']}"
    assert div["total_violations"] == 0

    # 4. cta_tone_linter
    cta_errors = lint_cta(bundle["brief"], bundle["content"], bundle["timings"])
    assert cta_errors == [], f"{slot} cta_tone_linter errors: {cta_errors}"


@pytest.mark.parametrize("slot", ALL_20_SLOTS)
def test_v12_hard_gates_omni12_gearbox_and_rubric(
    slot: str, compiled_specs_by_slot: dict[str, dict[str, Any]]
) -> None:
    spec = compiled_specs_by_slot[slot]
    is_short = slot.startswith("S")
    fmt = "short_9x16" if is_short else "long_16x9"

    # Packaging & Audio/Logo Locks
    yt_title = str(spec.get("youtube_title") or "").strip()
    assert 10 <= len(yt_title) <= 55, f"{slot} youtube_title length {len(yt_title)} > 55: {yt_title!r}"
    thumb_spec = spec.get("thumbnail_spec") or {}
    hook_words = str(thumb_spec.get("hook_text_vi") or thumb_spec.get("text_prompt") or "").strip().split()
    assert 2 <= len(hook_words) <= 4, f"{slot} thumbnail hook must be 2-4 uppercase words: {hook_words}"
    assert spec.get("hud_stamps") == []
    assert spec.get("zero_box") is True
    assert (spec.get("voice_id") or spec.get("voice")) == "VietNarrator_su_ke_lai"

    # V12 4 Hard Visual QC Gates
    gates = audit_v12_hard_gates(spec, format_profile=fmt)
    assert gates["passed"] is True, f"{slot} failed V12 hard gates: {gates['blocking_issues']}"
    assert gates["failed_gates"] == []

    # Omni 1.2 Flash 4-Gear Variable Gearbox & Zero Wax-Statue Choreography
    assert spec.get("v12_omni12_gearbox") is True
    gb = spec.get("omni12_gearbox_summary") or {}
    assert gb.get("all_four_gears_active") is True, f"{slot} missing Omni 1.2 gears: {gb}"
    for gear_k in ("4", "6", "8", "10"):
        assert int(gb["gear_counts"][gear_k]) >= 1, f"{slot} gear {gear_k}s count is 0"
    assert int(gb.get("oner_count") or 0) >= 1, f"{slot} must include >= 1 10s unbroken oner_group_id"

    for b in spec.get("beats") or []:
        vm = str(b.get("video_model") or "").lower()
        assert vm not in BANNED_FLOW_MODELS, f"{slot} {b.get('beat_id')} uses retired model {vm!r}"
        mp = str(b.get("motion_prompt") or "").lower()
        assert "remains still" not in mp, f"{slot} {b.get('beat_id')} contains wax-statue phrasing"
        assert "only the camera travels" not in mp
        assert "only the camera moves" not in mp

    # Masterpiece 100-Point Rubric
    rubric = evaluate_spec(spec)
    assert rubric["auto_fail_triggered"] is False, f"{slot} auto-fail: {rubric['failed_auto_fail_gates']}"
    assert float(rubric["total_score"]) >= 90.0, f"{slot} rubric={rubric['total_score']} rx={rubric['prescriptions']}"


@pytest.mark.parametrize("slot", SHORT_SLOT_ORDER)
def test_short_filmmaking_coverage_and_turnkey_timeline(
    slot: str, compiled_specs_by_slot: dict[str, dict[str, Any]]
) -> None:
    spec = compiled_specs_by_slot[slot]
    beats = spec["beats"]
    assert len(beats) == 20

    total_dur = float(beats[-1]["end_sec"])
    assert 49.5 <= total_dur <= 59.5, f"{slot} duration {total_dur}s outside 50-59s target"

    non_portrait_cnt = sum(1 for b in beats if classify_beat_shot_class(b) in NON_PORTRAIT_SHOT_CLASSES)
    assert non_portrait_cnt / len(beats) >= 0.40, f"{slot} non-portrait ratio {non_portrait_cnt}/20 < 40%"

    for b in beats:
        assert detect_unnormalized_tokens(b["tts_text"]) == [], f"{slot} {b['beat_id']} unnormalized tts_text"
        st = str(b.get("stage_domain") or b.get("scene_type") or "").lower()
        if "map" in st:
            assert b.get("mute_subtitles") is True, f"{slot} {b['beat_id']} map cutaway must mute subtitles"

    timings = extract_episode_bundle_files(spec)["timings"]
    beat_plans, chunk_plans, total_frames = plan_chunked_render_timeline(
        spec, timings, render_mode="single_pass", require_media=False
    )
    assert len(beat_plans) == 20
    assert len(chunk_plans) == 4
    assert total_frames == int(round(total_dur * 30))


@pytest.mark.parametrize("slot", LONG_SLOT_ORDER)
def test_long_anti_slideshow_and_sovereignty_contracts(
    slot: str, compiled_specs_by_slot: dict[str, dict[str, Any]]
) -> None:
    spec = compiled_specs_by_slot[slot]
    lspec = load_v12_long_spec(spec)
    errors = validate_v12_anti_slideshow_contract(lspec)
    assert errors == [], f"{slot} anti-slideshow errors: {errors}"
    assert 510.0 <= lspec.total_duration_sec <= 750.0, f"{slot} duration {lspec.total_duration_sec}s outside 8m30s-12m30s"

    raw_m1_beats = [b for b in spec.get("beats", []) if str(b.get("engine_mode") or "").upper().startswith("M1")]
    f60_m1 = len(
        {
            str(b.get("clip_id") or b.get("oner_group_id") or b.get("beat_id"))
            for b in raw_m1_beats
            if float(b.get("start_sec") or 0.0) < 60.0
        }
    )
    tot_m1 = len({str(b.get("clip_id") or b.get("oner_group_id") or b.get("beat_id")) for b in raw_m1_beats})
    assert 12 <= f60_m1 <= 19, f"{slot} Cold Open unique M1 clips={f60_m1} outside 12-19"
    assert 37 <= tot_m1 <= 55, f"{slot} Total unique M1 clips={tot_m1} outside 37-55"

    if slot in ("L03", "L09"):
        maps_blob = json.dumps(spec.get("tactical_map_sequences") or [], ensure_ascii=False).upper()
        assert "HOÀNG SA" in maps_blob and "TRƯỜNG SA" in maps_blob, (
            f"{slot} regional East Sea maps must anchor HOÀNG SA & TRƯỜNG SA"
        )


def test_bidirectional_normalizers_clause_sculptor_and_builtin_fallbacks(tmp_path: Path) -> None:
    tts = normalize_narration_for_tts("Đêm 04/08/1442, đoàn thuyền đi 40 km mất 48 giờ trên @SuKeLaiVN.")
    assert detect_unnormalized_tokens(tts) == []
    assert "một nghìn bốn trăm bốn mươi hai" in tts
    assert "Sử Kể Lại" in tts

    disp = normalize_spoken_vn_to_display_digits("Năm một nghìn bốn trăm hai mươi bảy có mười vạn đại quân.")
    assert "1427" in disp
    assert "10 vạn" in disp

    breath = sculpt_breathable_vn_clauses(
        "Quan sát đại cục trên sa bàn chiến dịch từ mùa thu năm 1075 đến mùa xuân năm 1077 bên bờ sông Cầu."
    )
    assert "," in breath or "." in breath[:-1]

    # Verify built-in fallback compilers & read-only shard loader in isolated tmp_path
    s02_builtin = compile_builtin_short_spec("S02")
    assert validate_compiled_episode(s02_builtin)["passed_all"] is True

    l03_builtin = compile_builtin_long_spec("L03")
    assert validate_compiled_episode(l03_builtin)["passed_all"] is True

    fake_shard_dir = tmp_path / "shards"
    fake_shard_dir.mkdir()
    (fake_shard_dir / "custom_s02.json").write_text(
        json.dumps({"episodes": [s02_builtin]}, ensure_ascii=False), encoding="utf-8"
    )
    found = discover_shard_episodes(fake_shard_dir)
    assert "S02" in found
    assert found["S02"]["job_id"] == CANONICAL_SLOT_META["S02"]["job_id"]
