"""Comprehensive AST, coverage, orthogonality & Zero-Box render tests for `history_styles_10x10.py`."""

from __future__ import annotations

import ast
import copy
import dataclasses
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pytest
from fx_warehouse import history_styles_10x10
from fx_warehouse.history_styles_10x10 import (
    ALL_STYLE_IDS,
    BANNED_SMOKE_TOKENS,
    HISTORY_STYLES_10X10,
    HISTORY_STYLES_SCHEMA_DICT,
    LONG_STYLE_IDS,
    SHORT_HISTORY_STYLES,
    SHORT_STYLE_IDS,
    VALID_LONG_V8_TRANSITIONS,
    VALID_SHORT_V7_TRANSITIONS,
    VALID_V12_ZERO_BOX_SHORT_HUD_KINDS,
    HistoryStyleEngineSpec,
    apply_short_style_to_spec,
    build_10x10_funnel_pairing_matrix,
    build_long_style_blueprint,
    get_history_style,
    list_history_styles,
    render_style_signature_hud_png,
    render_styles_10x10_master_showcase,
    resolve_history_style,
)
from fx_warehouse.v12_shot_coverage_planner import validate_v12_shot_coverage
from PIL import Image

EXPECTED_SHORT_IDS = (
    "S01_PRESTIGE_BATTLE_CINEMA",
    "S02_POV_TIME_TRAVEL_SURVIVAL",
    "S03_TACTICAL_MAP_BLITZ",
    "S04_FORENSIC_MYSTERY_DOSSIER",
    "S05_MYTH_VS_CHRONICLE_SPLIT",
    "S06_ANCIENT_TECH_WEAPON_LAB",
    "S07_COMMANDER_PSYCHOLOGY_DUEL",
    "S08_MICRO_HISTORY_ORDINARY_EYES",
    "S09_DOMINO_BUTTERFLY_WHAT_IF",
    "S10_EASTERN_INK_TO_35MM_LEGEND",
)

EXPECTED_V12_SHORT_GRAMMAR_IDS = (
    "S01_CLAUSTROPHOBIC_CRIME_SCENE_AUTOPSY",
    "S02_SLOW_GIANT_MAP_AMBUSH_ANATOMY",
    "S03_SHOT_REVERSE_PSYCHOLOGICAL_DUEL",
    "S04_FIRST_PERSON_SENSORY_POV",
    "S05_WEAPON_PHYSICS_CROSS_SECTION_LAB",
    "S06_SPLIT_ARCHIVE_MYTH_SHATTER",
    "S07_ONE_TAKE_GROUND_TRACKING_SURVIVAL",
    "S08_CHRONO_TICKING_COUNTDOWN_THRILLER",
    "S09_GODS_EYE_COMBINED_ARMS_SCALE",
    "S10_LACQUER_RELIEF_TO_LIVING_TABLEAU",
)

EXPECTED_LONG_IDS = (
    "L01_EPIC_CAMPAIGN_CHRONICLE",
    "L02_DARK_FORENSIC_INVESTIGATION",
    "L03_GRAND_STRATEGY_WAR_ROOM",
    "L04_FALL_AND_RISE_DYNASTY_IMMERSION",
    "L05_REALTIME_COUNTDOWN_CHRONICLE",
    "L06_EYEWITNESS_PRIMARY_LETTERS",
    "L07_BIOGRAPHY_OF_IRON_MINDS",
    "L08_24_HOURS_IN_ANCIENT_DAI_VIET",
    "L09_GEOPOLITICAL_CHESSBOARD",
    "L10_MILITARY_ENGINEERING_AUTOPSY",
)

ABOLISHED_BOXED_KINDS = frozenset({
    "v7_hook_headline",
    "v7_stat_versus",
    "prestige_dateline",
    "pov_survival_gauge",
    "forensic_evidence_stamp",
    "myth_vs_chronicle_split",
    "weapon_engineering_spec",
    "commander_duel_1v1",
    "counterfactual_branch_stamp",
    "eastern_lacquer_seal_banner",
    "ordinary_eyes_diary_stamp",
    "tactical_blitz_ratio_bar",
})

REQUIRED_SCHEMA_FIELDS = (
    "style_id",
    "v12_grammar_id",
    "format",
    "name_vi",
    "name_en",
    "world_twins",
    "target_duration_sec",
    "target_wpm",
    "target_events_per_min",
    "effective_editorial_cuts",
    "frame_link_chains",
    "visual_mix_pct",
    "prompt_prefix_block",
    "optical_film_lock",
    "bespoke_cutaway_engine_id",
    "commentary_persona_vi",
    "director_20beat_shot_script",
    "nonlinear_duration_curve_20",
    "camera_rotation_override",
    "transition_palette",
    "hud_preset_kinds",
    "soundstage_profile",
    "narrative_beat_roles",
    "anti_anachronism_rules",
)


def test_ast_proof_zero_dark_boxes_and_zero_vs_plaques_in_source() -> None:
    """Active AST verification that `history_styles_10x10.py` invokes 0 box primitives and 0 VS cards."""
    src_path = Path(history_styles_10x10.__file__).resolve()
    tree = ast.parse(src_path.read_text(encoding="utf-8"), filename=str(src_path))

    forbidden_calls = [
        f"L{n.lineno}:{n.func.attr}"
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and n.func.attr in ("rectangle", "rounded_rectangle")
    ]
    assert forbidden_calls == []

    forbidden_consts = [
        f"L{n.lineno}:{n.value}"
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant)
        and isinstance(n.value, str)
        and (n.value.strip() in ABOLISHED_BOXED_KINDS or n.value.strip() == "VS")
    ]
    assert forbidden_consts == []


def test_registry_contains_exact_10_short_and_10_long_styles_plus_v12_aliases() -> None:
    assert SHORT_STYLE_IDS == EXPECTED_SHORT_IDS
    assert LONG_STYLE_IDS == EXPECTED_LONG_IDS
    assert len(ALL_STYLE_IDS) == 20
    assert len(HISTORY_STYLES_10X10) == 20
    assert len(HISTORY_STYLES_SCHEMA_DICT) == 20
    assert len(list_history_styles()) == 20
    assert len(list_history_styles("short_9x16")) == 10
    assert len(list_history_styles("long_16x9")) == 10

    resolved_from_v12 = {resolve_history_style(gid).style_id for gid in EXPECTED_V12_SHORT_GRAMMAR_IDS}
    assert resolved_from_v12 == set(EXPECTED_SHORT_IDS)


@pytest.mark.parametrize("style_id", EXPECTED_SHORT_IDS + EXPECTED_LONG_IDS)
def test_each_style_schema_and_v12_zero_box_invariants(style_id: str) -> None:
    spec = resolve_history_style(style_id)
    assert isinstance(spec, HistoryStyleEngineSpec)
    assert dataclasses.is_dataclass(spec)
    assert get_history_style(spec.short_code).style_id == style_id

    as_dict = spec.to_dict()
    for field in REQUIRED_SCHEMA_FIELDS:
        assert field in spec
        assert field in as_dict
        assert spec[field] is not None

    mix = spec.visual_mix_pct
    assert set(mix.keys()) == {"cinema_35mm", "gis_map", "forensic_card", "macro_tech"}
    assert sum(mix.values()) == 100
    assert all(v >= 0 for v in mix.values())

    assert len(spec.camera_rotation_override) >= 8
    assert len(spec.director_20beat_shot_script) == 20
    assert len(spec.nonlinear_duration_curve_20) == 20
    assert len(set(spec.nonlinear_duration_curve_20)) >= 4  # nonlinear, never flat!
    assert set(spec.hud_preset_kinds).isdisjoint(ABOLISHED_BOXED_KINDS)
    assert spec.signature_hud_kind not in ABOLISHED_BOXED_KINDS
    assert spec.soundstage_profile["voice"] == "VietNarrator_su_ke_lai"
    assert spec.soundstage_profile["lufs_target"] == -11.0
    assert spec.soundstage_profile["true_peak_dbtp"] == -1.0

    if spec.format == "short_9x16":
        assert spec.resolution == "1440x2560"
        assert 48.0 <= spec.target_duration_sec <= 60.0
        assert set(spec.transition_palette).issubset(set(VALID_SHORT_V7_TRANSITIONS))
        assert set(spec.hud_preset_kinds).issubset(set(VALID_V12_ZERO_BOX_SHORT_HUD_KINDS))
    else:
        assert spec.resolution == "1920x1080"
        assert 510.0 <= spec.target_duration_sec <= 780.0
        assert set(spec.transition_palette).issubset(set(VALID_LONG_V8_TRANSITIONS))
        assert len(spec.cold_open_15s_durations) >= 6
        assert all(d <= 2.8 for d in spec.cold_open_15s_durations)


def test_all_10_short_styles_have_distinct_shot_distributions_cut_rhythms_and_personas() -> None:
    """Prove 10/10 Short styles are genuinely orthogonal in shot classes, rhythm, cutaway & voice."""
    shot_distributions: set[tuple[tuple[str, int], ...]] = set()
    duration_curves: set[tuple[float, ...]] = set()
    cut_counts: set[int] = set()
    cutaway_engines: set[str] = set()
    personas: set[str] = set()
    optical_locks: set[str] = set()
    omnivoice_speeds: set[float] = set()

    for sid in EXPECTED_SHORT_IDS:
        spec = SHORT_HISTORY_STYLES[sid]
        compiled = apply_short_style_to_spec({"youtube_title": "Chiến Dịch Đại Việt"}, sid)
        beats = compiled["beats"]
        assert len(beats) == 20

        dist_sig = tuple(sorted(Counter(b["shot_class"] for b in beats).items()))
        dur_sig = tuple(round(float(b["duration_sec"]), 2) for b in beats)

        shot_distributions.add(dist_sig)
        duration_curves.add(dur_sig)
        cut_counts.add(spec.effective_editorial_cuts)
        cutaway_engines.add(spec.bespoke_cutaway_engine_id)
        personas.add(spec.commentary_persona_vi)
        optical_locks.add(spec.optical_film_lock)
        omnivoice_speeds.add(round(float(spec.soundstage_profile["recommended_speed"]), 2))

        cov = validate_v12_shot_coverage(compiled, format_profile="short_9x16")
        assert cov["passed"] is True, f"{sid} failed coverage: {cov['violations']}"
        assert cov["non_portrait_ratio"] >= 0.45

    assert len(shot_distributions) == 10
    assert len(duration_curves) == 10
    assert len(cut_counts) == 10
    assert len(cutaway_engines) == 10
    assert len(personas) == 10
    assert len(optical_locks) == 10
    assert len(omnivoice_speeds) == 10


def test_resolve_unknown_style_raises_key_error() -> None:
    with pytest.raises(KeyError):
        resolve_history_style("S99_NONEXISTENT")


def test_10x10_funnel_pairing_matrix_covers_all_100_pairs() -> None:
    matrix = build_10x10_funnel_pairing_matrix()
    assert len(matrix) == 10
    total_pairs = 0
    for s_id, pairings in matrix.items():
        assert s_id in SHORT_HISTORY_STYLES
        assert len(pairings) == 10
        scores = [p["affinity_score"] for p in pairings]
        assert scores == sorted(scores, reverse=True)
        assert pairings[0]["is_primary_counterpart"] is True
        total_pairs += len(pairings)
    assert total_pairs == 100


@pytest.mark.parametrize("style_id", EXPECTED_SHORT_IDS)
def test_apply_short_style_to_spec_purges_boxed_huds_and_enforces_coverage(style_id: str) -> None:
    raw_input = {
        "youtube_title": "Tập 1: Bẫy Triều Bạch Đằng Năm 1288 Và Đòn Đốt Lương Vân Đồn",
        "thumbnail_text": "BẪY TRIỀU BẠCH ĐẰNG QUYẾT TỬ",
        "voice": "vi-VN-NamMinhNeural",
        "video_model": "veo_3_1_fast",
        "hud_stamps": [
            {"beat_id": "B00", "kind": "v7_hook_headline", "headline": "OLD DARK BOX"},
            {"beat_id": "B05", "kind": "v7_stat_versus", "headline": "A VS B"},
        ],
        "beats": [
            {
                "beat_id": f"B{i:02d}",
                "narration": f"Nhịp {i} phân tích chiến dịch Bạch Đằng 1288.",
                "location": "river mist estuary" if i == 0 else "cửa biển Bạch Đằng",
                "hero_subject": "[Cast Lock — Trần Quốc Tuấn: commander portrait] bên cọc gỗ lim bịt sắt",
            }
            for i in range(10)
        ],
    }
    snapshot_before = copy.deepcopy(raw_input)

    compiled = apply_short_style_to_spec(raw_input, style_id)
    assert json.loads(json.dumps(raw_input)) == snapshot_before

    assert compiled["history_style_id"] == style_id
    assert compiled["aspect_ratio"] == "9:16"
    assert compiled["resolution"] == "1440x2560"
    assert compiled["voice"] == "VietNarrator_su_ke_lai"
    assert compiled["video_model"] == "veo_3_1_lite"
    assert compiled["watermark_pos"] == "W-w-36:H-h-36"
    assert compiled["dark_hud_box_allowed"] is False
    assert len(compiled["youtube_title"]) <= 55
    assert not compiled["youtube_title"].lower().startswith("tập 1")

    # Legacy boxed HUD stamps were purged and replaced with Zero-Box <=3-word stamps
    assert len(compiled["hud_stamps"]) >= 2
    for st in compiled["hud_stamps"]:
        assert st["kind"] not in ABOLISHED_BOXED_KINDS
        assert st["zero_box"] is True
        assert st["dark_hud_box_allowed"] is False
        assert len(st["headline"].split()) <= 3
        assert "VS" not in st["headline"].upper().split()

    beats = compiled["beats"]
    assert len(beats) == 10
    for idx, b in enumerate(beats):
        assert b["allowed_text"] is None
        assert b["v7_transition"] in VALID_SHORT_V7_TRANSITIONS
        assert "river mist" not in b["prompt"].lower()
        assert b["exit_seam"] != "dust_smoke_cloud"
        if idx > 0:
            assert b["exit_seam"] != beats[idx - 1]["exit_seam"]
        if b["shot_class"] == "MACRO_PROP":
            assert "no human face" in b["prompt"].lower()
            assert "trần quốc tuấn" not in b["prompt"].lower()
        if b["shot_class"] == "ENV_SENSORY":
            assert "no human figures" in b["prompt"].lower()

    if style_id == "S02_POV_TIME_TRAVEL_SURVIVAL":
        assert beats[0]["pov_subjective"] is True
        assert "24mm" in beats[0]["lens_mm"]
    elif style_id == "S03_TACTICAL_MAP_BLITZ":
        map_beats = [b for b in beats if b.get("scene_type") == "gis_map"]
        assert len(map_beats) >= 3
        assert all(b["map_engine"] == "tactical_battle_map_v9" for b in map_beats)
        assert all(b["mute_subtitles"] is True for b in map_beats)
    elif style_id == "S07_COMMANDER_PSYCHOLOGY_DUEL":
        assert beats[0]["commander_duel_side"] == "A_DAI_VIET"
        assert beats[1]["commander_duel_side"] == "B_OPPONENT"

    cov = validate_v12_shot_coverage(compiled, format_profile="short_9x16")
    assert cov["passed"] is True, f"{style_id} coverage violations: {cov['violations']}"


def test_apply_short_style_scaffolds_20_beats_and_rejects_long_id() -> None:
    compiled = apply_short_style_to_spec({"youtube_title": "Chiến Dịch Chi Lăng 1427"}, "S01")
    assert len(compiled["beats"]) == 20
    assert compiled["coverage_audit"]["passed"] is True

    with pytest.raises(ValueError):
        apply_short_style_to_spec({}, "L01_EPIC_CAMPAIGN_CHRONICLE")


@pytest.mark.parametrize("style_id", EXPECTED_LONG_IDS)
def test_build_long_style_blueprint_anti_slideshow_first60s_and_err_compliance(style_id: str) -> None:
    bp = build_long_style_blueprint(
        style_id=style_id,
        topic_title="P1: Toàn Cảnh Chiến Dịch Bạch Đằng Năm 1288 Và Nghệ Thuật Dĩ Đoản Chế Trường",
        chapters=6,
    )

    assert bp["history_style_id"] == style_id
    assert bp["err_compliance"] == "ERR-20261122-01"
    assert bp["format"] == "long_16x9"
    assert bp["resolution"] == "1920x1080"
    assert bp["voice"] == "VietNarrator_su_ke_lai"
    assert bp["watermark_config"]["position"] == "W-w-36:H-h-36"
    assert bp["nvenc_render_lock"]["video_codec"] == "h264_nvenc"
    assert bp["zero_box_typography_lock"]["zero_vs_plaques"] is True
    assert len(bp["youtube_title"]) <= 55
    assert not bp["youtube_title"].lower().startswith("p1")

    # 1. Mandatory 0-60s Anti-Slideshow Living Cold Open (NO [6.0, 6.0, 6.0] static holds!)
    co = bp["cold_open"]
    assert co["window_sec"] == [0.0, 60.0]
    assert co["duration_sec"] == pytest.approx(60.0)
    assert co["static_png_count"] == 0
    assert len(co["phases"]) == 3
    assert all(d <= 2.8 for d in co["phases"][0]["beat_durations_sec"])
    assert co["phases"][1]["boundary_transition_out"] == "map_camera_zoom_match"

    co_beats = [b for b in bp["beats"] if float(b["start_sec"]) < 60.0]
    assert len(co_beats) >= 18
    for cb in co_beats:
        assert cb["static_png_allowed"] is False
        if float(cb["start_sec"]) < 15.0:
            assert cb["duration_sec"] <= 2.8
            assert cb["asset_mode"] == "living_flow_video"
        elif cb["shot_class"] != "EDITORIAL_STAGE_CUTAWAY":
            assert cb["duration_sec"] <= 3.5
        else:
            assert 8.0 <= cb["duration_sec"] <= 10.5

    # 2. Chapters & Rule C (3.80s hold, >= 3.10s full opacity, Zero-Box)
    assert len(bp["chapters"]) == 6
    for idx_c, ch in enumerate(bp["chapters"], start=1):
        card = ch["chapter_card"]
        assert card["chapter_number"] == idx_c
        assert card["duration_sec"] == pytest.approx(3.80)
        assert card["frames_30fps"] == 114
        assert card["full_opacity_hold_sec"] >= 3.10
        assert card["zero_box"] is True

    # 3. Rule A & Rule B: 2-Frame Continuous Chains & Zero Smoke
    assert len(bp["continuous_chains"]) >= 6 * 3 + 3
    for chain in bp["continuous_chains"]:
        assert 4 <= chain["beat_count"] <= 9
        assert chain["internal_bridge"] == "seam_chain_bridge"
        assert chain["internal_bridge_sec"] == pytest.approx(0.28)
        assert chain["boundary_transition_out"] in VALID_LONG_V8_TRANSITIONS
        assert chain["zero_smoke"] is True

    for beat in bp["beats"]:
        assert beat["allowed_text"] is None
        assert beat["short_clip_reuse_max_sec"] <= 5.15
        assert beat["transition_out"] in VALID_LONG_V8_TRANSITIONS
        assert beat["zero_smoke"] is True
        for bad_tok in BANNED_SMOKE_TOKENS:
            assert bad_tok not in beat["prompt"].lower()
            assert bad_tok != beat["transition_out"]

    # 4. V12 Shot Coverage Gate (>=15% MACRO_PROP, >=30% non-portrait, 0 portrait runs >=3, 0 face leaks)
    cov = validate_v12_shot_coverage(bp, format_profile="long_16x9")
    assert cov["passed"] is True, f"{style_id} Long coverage violations: {cov['violations']}"
    assert cov["macro_prop_ratio"] >= 0.15

    # 5. Rule C In-Scene Overlays & Clean CTA
    assert len(bp["in_scene_overlays"]) >= 6
    for ov in bp["in_scene_overlays"]:
        assert 4.20 <= ov["window_duration_sec"] <= 5.50
        assert 85.0 <= ov["full_opacity_pct"] <= 90.0
        assert ov["zero_box"] is True


def test_build_long_style_blueprint_rejects_short_id() -> None:
    with pytest.raises(ValueError):
        build_long_style_blueprint("S02_POV_TIME_TRAVEL_SURVIVAL", "Vân Đồn 1288")


@pytest.mark.parametrize("style_id", EXPECTED_SHORT_IDS + EXPECTED_LONG_IDS)
def test_all_20_styles_render_zero_box_transparent_rgba_hud(style_id: str) -> None:
    spec = resolve_history_style(style_id)
    w, h = (720, 1280) if spec.format == "short_9x16" else (960, 540)
    hud = render_style_signature_hud_png(
        style_id,
        {"headline": "ĐẠI PHÁ 1288 VS TOÀN QUÂN"},
        width=w,
        height=h,
    )
    assert isinstance(hud, Image.Image)
    assert hud.mode == "RGBA"
    assert hud.size == (w, h)

    arr = np.asarray(hud)
    alpha = arr[:, :, 3]
    non_transparent_ratio = float(np.count_nonzero(alpha > 12)) / float(w * h)
    high_opacity_ratio = float(np.count_nonzero(alpha > 150)) / float(w * h)

    assert non_transparent_ratio > 0.005  # visible giant typography + soft shadow
    assert high_opacity_ratio < 0.09  # >= 91% unobstructed cinema frame (zero dark slab!)
    assert int(alpha[0, 0]) == 0 and int(alpha[h - 1, w - 1]) == 0

    cropped = render_style_signature_hud_png(style_id, width=w, height=h, crop_to_content=True)
    assert cropped.width < w and cropped.height < h
    # Even at the corners of the tight cropped patch, there is no solid rectangular border!
    c_alpha = np.asarray(cropped)[:, :, 3]
    assert int(c_alpha[0, 0]) < 40


def test_master_showcase_renders_clean_png(tmp_path: Path) -> None:
    out_png = tmp_path / "styles_10x10_v12_showcase.png"
    res = render_styles_10x10_master_showcase(out_png)
    assert res.is_file()
    assert res.stat().st_size > 80_000
    with Image.open(res) as im:
        assert im.size == (2640, 2120)
        assert im.mode == "RGB"
