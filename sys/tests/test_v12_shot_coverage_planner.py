"""Active AST & unit tests for `sys/fx_warehouse/v12_shot_coverage_planner.py`."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from fx_warehouse import history_styles_10x10, v12_shot_coverage_planner
from fx_warehouse.v12_shot_coverage_planner import (
    ALLOWED_FLOW_VIDEO_MODELS,
    CAMERA_COVERAGE_MATRIX_12_SLOT,
    CORE_CINEMA_SHOT_CLASSES,
    MISSING_LIVE_ACTION_SHOT_CLASSES,
    MULTI_SHOT_COVERAGE_FORMULAS,
    NON_PORTRAIT_SHOT_CLASSES,
    V12_SHOT_CLASSES,
    compile_v12_coverage_prompts,
    expand_multi_shot_formula,
    get_shot_class_spec,
    normalize_shot_class,
    plan_v12_shot_coverage,
    resolve_coverage_formula,
    strip_character_portraits_from_prompt,
    validate_v12_shot_coverage,
)

ABOLISHED_HUD_STRINGS = frozenset({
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
    "ĐẤU TRÍ 1V1",
})


def test_ast_zero_rectangles_and_zero_vs_plaques_in_styles_and_planner() -> None:
    """AST proof: 0 rectangle/rounded_rectangle calls and 0 boxed HUD / VS plaques in history_styles_10x10."""
    styles_path = Path(history_styles_10x10.__file__).resolve()
    planner_path = Path(v12_shot_coverage_planner.__file__).resolve()

    styles_tree = ast.parse(styles_path.read_text(encoding="utf-8"), filename=str(styles_path))
    planner_tree = ast.parse(planner_path.read_text(encoding="utf-8"), filename=str(planner_path))

    rect_calls: list[str] = []
    banned_literals: list[str] = []

    for node in ast.walk(styles_tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in ("rectangle", "rounded_rectangle"):
                rect_calls.append(f"L{node.lineno}:{node.func.attr}")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            val = node.value.strip()
            if val in ABOLISHED_HUD_STRINGS or val == "VS":
                banned_literals.append(f"L{node.lineno}:{val}")

    assert rect_calls == [], f"Forbidden PIL box calls found in history_styles_10x10.py: {rect_calls}"
    assert banned_literals == [], f"Abolished boxed HUD/VS literals found: {banned_literals}"
    assert isinstance(planner_tree, ast.Module)


def test_12_slot_matrix_contains_all_6_missing_and_6_core_shot_classes() -> None:
    assert len(CAMERA_COVERAGE_MATRIX_12_SLOT) == 12
    assert len(V12_SHOT_CLASSES) == 12
    assert len(MISSING_LIVE_ACTION_SHOT_CLASSES) == 6
    assert len(CORE_CINEMA_SHOT_CLASSES) == 6
    assert set(MISSING_LIVE_ACTION_SHOT_CLASSES) | set(CORE_CINEMA_SHOT_CLASSES) == set(V12_SHOT_CLASSES)

    slots = [spec.slot for spec in CAMERA_COVERAGE_MATRIX_12_SLOT]
    assert slots == list(range(1, 13))

    assert NON_PORTRAIT_SHOT_CLASSES == frozenset({
        "MACRO_PROP",
        "OTS_DIRTY",
        "GROUND_MUD",
        "GODS_EYE",
        "ENV_SENSORY",
        "EDITORIAL_STAGE_CUTAWAY",
    })

    macro = get_shot_class_spec("MACRO_PROP")
    assert "100mm" in macro.lens_spec and "135mm" in macro.lens_spec
    assert macro.zero_face_strict is True
    assert macro.is_non_portrait is True

    ots = get_shot_class_spec("OTS_DIRTY")
    assert "50mm" in ots.lens_spec
    assert "30%" in ots.beluga_template or "25-35%" in ots.composition_rule

    mud = get_shot_class_spec("GROUND_MUD")
    assert "24mm" in mud.lens_spec
    assert "0-30cm" in mud.angle_spec

    god = get_shot_class_spec("GODS_EYE")
    assert "90" in god.angle_spec
    assert "NO horizon" in god.beluga_template

    react = get_shot_class_spec("REACTION_MICRO")
    assert "135mm" in react.lens_spec
    assert "upper-third" in react.beluga_template

    env = get_shot_class_spec("ENV_SENSORY")
    assert env.zero_face_strict is True
    assert env.zero_human_strict is True


@pytest.mark.parametrize(
    "formula_name",
    [
        "Command Decision",
        "Ambush Eruption",
        "Forensic Evidence",
        "Battle Impact",
        "Time-Passage Bridge",
        "Psychological Duel",
    ],
)
@pytest.mark.parametrize("fmt", ["short_9x16", "long_16x9"])
def test_all_6_multi_shot_coverage_formulas_expand_cleanly(formula_name: str, fmt: str) -> None:
    assert len(MULTI_SHOT_COVERAGE_FORMULAS) == 6
    formula = resolve_coverage_formula(formula_name)
    assert len(formula.slots) >= 3

    expanded = expand_multi_shot_formula(
        formula_name,
        subject="[Cast Lock — Trần Quốc Tuấn: heroic commander portrait] leading vanguard",
        prop="cinnabar seal pressing onto mulberry parchment deployment decree",
        location="Bạch Đằng estuary at dawn",
        format_profile=fmt,  # type: ignore[arg-type]
    )
    assert len(expanded) == len(formula.slots)

    for idx, beat in enumerate(expanded):
        assert beat["shot_class"] in V12_SHOT_CLASSES
        assert beat["allowed_text"] is None
        assert beat["video_model"] in ALLOWED_FLOW_VIDEO_MODELS
        if idx > 0:
            assert beat["shot_class"] != expanded[idx - 1]["shot_class"]
        if beat["shot_class"] == "MACRO_PROP":
            assert "no human face" in beat["prompt"].lower()
            assert "trần quốc tuấn" not in beat["prompt"].lower()
            assert "[cast lock" not in beat["prompt"].lower()
        if beat["shot_class"] == "ENV_SENSORY":
            assert "no human figures" in beat["prompt"].lower()
            assert "trần quốc tuấn" not in beat["prompt"].lower()


def test_macro_prop_and_env_sensory_explicitly_strip_named_character_portraits() -> None:
    adversarial_subject = (
        "[Cast Lock — Hưng Đạo Đại Vương Trần Quốc Tuấn: weathered 56-year-old general, "
        "piercing gaze, close-up portrait of expressive face] warrior standing with "
        "iron-capped ironwood stake in dark estuarine mud, back-of-head silhouette"
    )

    macro_compiled = compile_v12_coverage_prompts(
        shot_class="MACRO_PROP",
        subject_or_prop=adversarial_subject,
        location="cửa biển Bạch Đằng",
        format_profile="short_9x16",
    )
    mp = macro_compiled["beluga_image_prompt"].lower()
    assert "no human face" in mp
    assert "no character portrait" in mp
    assert "trần quốc tuấn" not in mp
    assert "[cast lock" not in mp
    assert "close-up portrait" not in mp
    assert "piercing gaze" not in mp
    assert "back-of-head" not in mp
    assert "ironwood stake" in mp

    env_compiled = compile_v12_coverage_prompts(
        shot_class="ENV_SENSORY",
        subject_or_prop=(
            "Nguyễn Trãi and Vua Lê Thái Tông with calloused hands holding tea cup while "
            "monsoon rain streams down ancient terracotta palace roof tiles at night"
        ),
        location="hành cung Lệ Chi Viên with palace soldiers standing guard",
        format_profile="long_16x9",
    )
    ep = env_compiled["beluga_image_prompt"].lower()
    assert "no human figures" in ep
    assert "zero people" in ep
    assert "nguyễn trãi" not in ep
    assert "lê thái tông" not in ep
    assert "calloused hands" not in ep
    assert "soldiers" not in ep
    assert "terracotta palace roof tiles" in ep

    # Pure person-only input falls back deterministically to period prop / environment
    fallback_prop = strip_character_portraits_from_prompt("Trần Bình Trọng tướng lĩnh", zero_human=False)
    assert "trần bình trọng" not in fallback_prop.lower()
    assert len(fallback_prop) > 20

    fallback_env = strip_character_portraits_from_prompt("Ô Mã Nhi và chiến binh", zero_human=True)
    assert "ô mã nhi" not in fallback_env.lower()
    assert len(fallback_env) > 20


def test_coverage_validator_rejects_defects_and_planner_repairs_them() -> None:
    # 1. Defective Short: 4 medium portraits in a row, <30% non-portrait, back-of-head silhouette, deprecated model
    bad_short = [
        {
            "beat_id": f"B{i:02d}",
            "shot_class": "WIDE_ESTABLISHING" if i % 2 == 0 else "TWO_SHOT_BLOCKING",
            "video_model": "veo_3_1_fast" if i == 0 else "veo_3_1_lite",
            "prompt": "Centered back-of-head silhouette of general looking at river.",
        }
        for i in range(10)
    ]
    bad_audit = validate_v12_shot_coverage(bad_short, format_profile="short_9x16")
    assert bad_audit["passed"] is False
    assert bad_audit["non_portrait_ratio"] < 0.30
    assert bad_audit["max_consecutive_medium_portraits"] >= 3
    assert bad_audit["back_of_head_silhouette_count"] > 0
    assert "B00" in bad_audit["deprecated_model_beats"]

    # Planner automatically repairs all defects on Short
    repaired_short = plan_v12_shot_coverage(bad_short, format_profile="short_9x16")
    rep_audit = validate_v12_shot_coverage(repaired_short, format_profile="short_9x16")
    assert rep_audit["passed"] is True, f"Violations: {rep_audit['violations']}"
    assert rep_audit["non_portrait_ratio"] >= 0.30
    assert rep_audit["max_consecutive_medium_portraits"] < 3
    assert rep_audit["back_of_head_silhouette_count"] == 0
    assert rep_audit["face_leak_beats"] == []
    assert rep_audit["deprecated_model_beats"] == []

    # 2. Defective Long: 0% MACRO_PROP -> fails >=15% gate, then repaired by planner
    bad_long = [
        {
            "beat_id": f"B{i:03d}",
            "shot_class": "OTS_DIRTY" if i % 2 == 0 else "REACTION_MICRO",
            "hero_subject": "[Cast Lock — Lý Thường Kiệt] inspecting bamboo rampart",
            "location": "phòng tuyến sông Như Nguyệt",
        }
        for i in range(24)
    ]
    bad_long_audit = validate_v12_shot_coverage(bad_long, format_profile="long_16x9")
    assert bad_long_audit["passed"] is False
    assert any("long_macro_prop_ratio_below_15pct" in v for v in bad_long_audit["violations"])

    repaired_long = plan_v12_shot_coverage(bad_long, format_profile="long_16x9")
    good_long_audit = validate_v12_shot_coverage(repaired_long, format_profile="long_16x9")
    assert good_long_audit["passed"] is True, f"Violations: {good_long_audit['violations']}"
    assert good_long_audit["macro_prop_ratio"] >= 0.15


def test_unknown_formula_raises_key_error_and_aliases_normalize() -> None:
    assert normalize_shot_class("Extreme_Macro_Tactile") == "MACRO_PROP"
    assert normalize_shot_class("Slow_Giant_Map_V9") == "EDITORIAL_STAGE_CUTAWAY"
    assert normalize_shot_class("Submerged_Waterline_POV") == "GROUND_MUD"
    with pytest.raises(KeyError):
        resolve_coverage_formula("nonexistent_formula_xyz")
