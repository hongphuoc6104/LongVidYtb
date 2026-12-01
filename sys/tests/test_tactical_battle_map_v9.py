"""Unit & E2E verification tests for Tactical Battle Map V9 (Slow Giant-Type 3-Act Engine)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
from fx_warehouse.tactical_battle_map_v9 import (
    DEFAULT_DURATION_SEC,
    ENGINE_VERSION,
    MAX_SIMULTANEOUS_LABELS,
    MAX_WORDS_PER_LABEL,
    MIN_DURATION_SEC,
    MIN_FONT_HEIGHT_RATIO,
    TACTICAL_MAP_V9_PRESETS,
    ZERO_BOX_TYPOGRAPHY_ENFORCED,
    ZERO_SMOKE_ENFORCED,
    build_custom_tactical_map_v9_spec,
    compute_v9_font_scale,
    compute_v9_safe_zones,
    get_tactical_map_v9_preset,
    list_tactical_map_v9_presets,
    render_tactical_battle_map_v9_frame,
    render_tactical_battle_map_v9_frames,
    render_tactical_battle_map_v9_mp4,
    render_tactical_battle_map_v9_split_beats,
    render_tactical_map_frame_with_telemetry,
    validate_v9_minimalist_map_spec,
)
from PIL import Image
from visual_pacing import check_see_say_beat_density

EXPECTED_V9_PRESETS = {
    "chi_lang_1427",
    "bach_dang_1288",
    "nhu_nguyet_1077",
    "rach_gam_1785",
    "ngoc_hoi_1789",
    "ung_chau_1075",
    "binh_than_1285",
    "bach_dang_938",
}


def _probe_mp4(path: Path) -> dict:
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=codec_name,pix_fmt,width,height,r_frame_rate,nb_frames",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(proc.stdout)


def test_v9_constants_and_giant_font_scale_contract() -> None:
    assert ENGINE_VERSION == "9.0.0"
    assert ZERO_SMOKE_ENFORCED is True
    assert ZERO_BOX_TYPOGRAPHY_ENFORCED is True
    assert MIN_FONT_HEIGHT_RATIO == pytest.approx(0.050)
    assert MIN_DURATION_SEC == pytest.approx(6.0)
    assert DEFAULT_DURATION_SEC == pytest.approx(9.0)
    assert MAX_WORDS_PER_LABEL == 3
    assert MAX_SIMULTANEOUS_LABELS == 2

    # 9:16 2K (1440x2560): 148px (5.78% H), 132px (5.16% H), floor 128px (5.00% H)
    s_2k = compute_v9_font_scale(1440, 2560)
    assert s_2k["tier1_px"] == 148
    assert s_2k["tier2_px"] == 132
    assert s_2k["hard_floor_px"] == 128

    # 9:16 FHD (1080x1920): 111px, 99px, floor 96px
    s_fhd_v = compute_v9_font_scale(1080, 1920)
    assert s_fhd_v["tier1_px"] == 111
    assert s_fhd_v["tier2_px"] == 99
    assert s_fhd_v["hard_floor_px"] == 96

    # 16:9 FHD (1920x1080): 90px (8.33% H), 68px (6.30% H), floor 54px
    s_16x9 = compute_v9_font_scale(1920, 1080)
    assert s_16x9["tier1_px"] == 90
    assert s_16x9["tier2_px"] == 68
    assert s_16x9["hard_floor_px"] == 54


@pytest.mark.parametrize("preset_id", sorted(EXPECTED_V9_PRESETS))
def test_all_8_v9_presets_pass_strict_minimalist_validator_dual_format(preset_id: str) -> None:
    presets = {p["preset_id"] for p in list_tactical_map_v9_presets()}
    assert EXPECTED_V9_PRESETS.issubset(presets)
    assert set(TACTICAL_MAP_V9_PRESETS.keys()) == EXPECTED_V9_PRESETS

    res_9x16 = validate_v9_minimalist_map_spec(preset_id, width=1440, height=2560)
    assert res_9x16["passed"] is True, f"{preset_id} 9:16 failed: {res_9x16['errors']}"
    assert res_9x16["metrics"]["min_font_px"] >= 128
    assert res_9x16["metrics"]["min_font_height_ratio"] >= 0.050
    assert res_9x16["metrics"]["max_words_per_label"] <= 3
    assert res_9x16["metrics"]["max_simultaneous_labels"] <= 2
    assert res_9x16["metrics"]["show_tide_bar"] is False
    assert res_9x16["metrics"]["show_force_ratio_bar"] is False

    res_16x9 = validate_v9_minimalist_map_spec(preset_id, width=1920, height=1080)
    assert res_16x9["passed"] is True, f"{preset_id} 16:9 failed: {res_16x9['errors']}"
    assert res_16x9["metrics"]["min_font_px"] >= 56
    assert res_16x9["metrics"]["min_font_height_ratio"] >= 0.050


def test_slow_3act_temporal_choreography_and_clean_label_separation() -> None:
    # Act 1 (t=0.12): Terrain Lock + Theater Stamp + Landmark Pin, 0 units, 0 arrows
    im_a1, tel_a1 = render_tactical_map_frame_with_telemetry("chi_lang_1427", 0.12, 1440, 2560)
    assert isinstance(im_a1, Image.Image) and im_a1.size == (1440, 2560)
    assert tel_a1["act_index"] == 1
    assert tel_a1["active_units_count"] == 0
    assert tel_a1["active_arrows_count"] == 0
    assert tel_a1["visible_label_count"] == 2
    assert [lb["text"] for lb in tel_a1["visible_labels"]] == ["CHI LĂNG 1427", "ẢI HIỂM ĐỊA"]
    assert tel_a1["visible_labels"][0]["font_px"] == 148
    assert tel_a1["visible_labels"][1]["font_px"] == 132

    # Transition breath between Act 1 and Act 2 (t=0.278): Act 1 text is 100% cleared!
    _, tel_gap12 = render_tactical_map_frame_with_telemetry("chi_lang_1427", 0.278, 1440, 2560)
    assert tel_gap12["visible_label_count"] == 0

    # Act 2 (t=0.44): 2 Bold Unit Blocks + 2 Giant Names, 0 arrows, non-overlapping bboxes
    _, tel_a2 = render_tactical_map_frame_with_telemetry("chi_lang_1427", 0.44, 1440, 2560)
    assert tel_a2["act_index"] == 2
    assert tel_a2["active_units_count"] == 2
    assert tel_a2["active_arrows_count"] == 0
    assert tel_a2["visible_label_count"] == 2
    assert [lb["text"] for lb in tel_a2["visible_labels"]] == ["LIỄU THĂNG", "TRẦN LỰU"]
    b0 = tel_a2["visible_labels"][0]["bbox_px"]
    b1 = tel_a2["visible_labels"][1]["bbox_px"]
    assert b0[3] < b1[1] or b1[3] < b0[1] or b0[2] < b1[0] or b1[2] < b0[0]

    # Transition breath between Act 2 and Act 3 (t=0.608): Unit labels 100% cleared before arrows!
    _, tel_gap23 = render_tactical_map_frame_with_telemetry("chi_lang_1427", 0.608, 1440, 2560)
    assert tel_gap23["visible_label_count"] == 0

    # Act 3 (t=0.85): 3 Slow Maneuver Arrows + Impact Verdict Stamp ("BẪY MÃ YÊN")
    _, tel_a3 = render_tactical_map_frame_with_telemetry("chi_lang_1427", 0.85, 1440, 2560)
    assert tel_a3["act_index"] == 3
    assert tel_a3["active_units_count"] == 2
    assert tel_a3["active_arrows_count"] == 3
    assert tel_a3["visible_label_count"] == 1
    assert tel_a3["visible_labels"][0]["text"] == "BẪY MÃ YÊN"
    assert tel_a3["visible_labels"][0]["font_px"] == 148


def test_safe_zones_subtitle_and_watermark_clearance_9x16_and_16x9() -> None:
    safe_9x16 = compute_v9_safe_zones(1440, 2560)
    assert (safe_9x16["y_min"], safe_9x16["y_max"]) == (150, 1700)
    sub_y0, sub_y1 = safe_9x16["subtitle_band_y"]
    assert sub_y0 == 1740 and sub_y1 == 2120

    for t_probe in (0.12, 0.44, 0.85):
        _, tel = render_tactical_map_frame_with_telemetry("ngoc_hoi_1789", t_probe, 1440, 2560)
        for lb in tel["visible_labels"]:
            bx0, by0, bx1, by1 = lb["bbox_px"]
            assert 150 <= by0 and by1 <= 1700, f"9:16 label {lb} breached [150..1700]"
            assert by1 < sub_y0, "Label collided with 9:16 ASS subtitle band"
            if lb["tier"] == 2:
                assert 64 <= bx0 and bx1 <= 1210

    safe_16x9 = compute_v9_safe_zones(1920, 1080)
    assert (safe_16x9["x_min"], safe_16x9["x_max"]) == (96, 1740)
    assert (safe_16x9["y_min"], safe_16x9["y_max"]) == (72, 830)
    for t_probe in (0.12, 0.44, 0.85):
        _, tel_l = render_tactical_map_frame_with_telemetry("ngoc_hoi_1789", t_probe, 1920, 1080)
        for lb in tel_l["visible_labels"]:
            bx0, by0, bx1, by1 = lb["bbox_px"]
            assert 96 <= bx0 and bx1 <= 1740
            assert 72 <= by0 and by1 <= 830


def test_east_sea_sovereignty_invariant_hoang_sa_truong_sa() -> None:
    wide_spec = build_custom_tactical_map_v9_spec(
        preset_id="bien_dong_hai_dao",
        theater_stamp="BIỂN ĐÔNG",
        impact_stamp="GIỮ HẢI ĐẠO",
        wide_sea_map=True,
        theme="obsidian_war_room",
    )
    val_ok = validate_v9_minimalist_map_spec(wide_spec, width=1440, height=2560)
    assert val_ok["passed"] is True, val_ok["errors"]

    # At t_norm=0.20 (Act 1B), both HOÀNG SA and TRƯỜNG SA render at >= 5.0% H with <= 2 labels
    _, tel_sov = render_tactical_map_frame_with_telemetry(wide_spec, 0.20, 1440, 2560)
    assert tel_sov["sovereignty_markers_active"] is True
    assert tel_sov["visible_label_count"] == 2
    texts = {lb["text"] for lb in tel_sov["visible_labels"]}
    assert texts == {"HOÀNG SA", "TRƯỜNG SA"}
    assert all(lb["font_px"] >= 128 for lb in tel_sov["visible_labels"])

    # Removing TRƯỜNG SA on wide_sea_map MUST fail sovereignty invariant gate
    broken_sea = dict(wide_spec)
    broken_sea["sovereignty_archipelagos"] = [{"id": "hoang_sa", "label": "HOÀNG SA", "uv": (0.76, 0.42)}]
    val_bad = validate_v9_minimalist_map_spec(broken_sea, width=1440, height=2560)
    assert val_bad["passed"] is False
    assert any("V9_MAP_SOVEREIGNTY_INVARIANT" in e for e in val_bad["errors"])


def test_validator_rejects_v8_clutter_fast_duration_small_font_and_boxes() -> None:
    bad_spec = get_tactical_map_v9_preset("chi_lang_1427")
    bad_spec["duration_sec"] = 4.8
    bad_spec["show_tide_bar"] = True
    bad_spec["show_force_ratio_bar"] = True
    bad_spec["allow_label_boxes"] = True
    bad_spec["dust_smoke_cloud"] = True
    bad_spec["explicit_font_px"] = 29
    bad_spec["act_1_terrain_lock"]["theater_stamp"] = "ĐẠI PHÁ ẢI CHI LĂNG MÃ YÊN"
    bad_spec["act_2_units"][0]["label"] = "LIỄU THĂNG\n1 VẠN KỴ"

    res = validate_v9_minimalist_map_spec(bad_spec, width=1440, height=2560)
    assert res["passed"] is False
    joined = " | ".join(res["errors"])
    assert "V9_MAP_DURATION_FLOOR" in joined
    assert "V9_MAP_ZERO_HUD_CHROME" in joined
    assert "V9_MAP_ZERO_BOX_VIOLATION" in joined
    assert "V9_MAP_ZERO_SMOKE_VIOLATION" in joined
    assert "V9_MAP_FONT_HEIGHT_FLOOR" in joined
    assert "V9_MAP_WORD_CAP" in joined
    assert "V9_MAP_MULTILINE_FORBIDDEN" in joined


def test_render_mp4_frames_and_seamless_2beat_split_for_short_pacing(tmp_path: Path) -> None:
    # 1. render_tactical_battle_map_v9_frames enforces >= 6.0s floor by default
    frames_seq = render_tactical_battle_map_v9_frames(
        "bach_dang_1288",
        duration_sec=6.0,
        fps=5,
        width=360,
        height=640,
    )
    assert len(frames_seq) == 30
    assert frames_seq[0].size == (360, 640)

    # 2. render_tactical_battle_map_v9_mp4 clamps <6.0s requests up to 6.0s (180f @ 30fps)
    mp4_single = tmp_path / "v9_single_clamped.mp4"
    render_tactical_battle_map_v9_mp4(
        "chi_lang_1427",
        mp4_single,
        duration_sec=4.2,
        fps=30,
        width=360,
        height=640,
    )
    info = _probe_mp4(mp4_single)
    st = info["streams"][0]
    assert st["codec_name"] == "h264"
    assert st["pix_fmt"] == "yuv420p"
    assert st["r_frame_rate"] == "30/1"
    assert int(st["nb_frames"]) == 180
    assert pytest.approx(float(info["format"]["duration"]), abs=0.08) == 6.0

    # 3. Seamless 2-beat split (2 x 4.5s = 9.0s, each <= 6.80s Short visual_pacing cap!)
    split_dir = tmp_path / "splits"
    splits = render_tactical_battle_map_v9_split_beats(
        "chi_lang_1427",
        split_dir,
        total_duration_sec=9.0,
        split_count=2,
        fps=30,
        width=360,
        height=640,
    )
    assert len(splits) == 2
    assert splits[0]["duration_sec"] == pytest.approx(4.5)
    assert splits[1]["duration_sec"] == pytest.approx(4.5)
    assert splits[0]["total_map_duration_sec"] == pytest.approx(9.0)
    assert splits[0]["mute_subtitles"] is True

    for sp in splits:
        p_info = _probe_mp4(sp["mp4_path"])
        assert int(p_info["streams"][0]["nb_frames"]) == 135
        assert sp["duration_sec"] <= 6.80

    # Verify the 2 split beats pass sys/visual_pacing.py Short timeline gate cleanly!
    short_scenes = [
        {
            "id": "S1",
            "start": 0.0,
            "end": 27.0,
            "images": [
                {"id": "B01", "at": 0.0},
                {"id": "B02", "at": 2.4},
                {"id": "B03", "at": 4.8},
                {"id": "B04", "at": 8.2},
                {"id": "B05", "at": 12.0},
                {"id": "B06_map_part1", "at": 15.5},
                {"id": "B07_map_part2", "at": 20.0},
                {"id": "B08_outro", "at": 24.5},
            ],
        }
    ]
    pacing_errors = check_see_say_beat_density(short_scenes, format_profile="short_9x16_flow_video")
    assert pacing_errors == []

    # Verify visual motion continuity across the split boundary (frame 134 vs frame 135)
    f_end_p1 = render_tactical_battle_map_v9_frame("chi_lang_1427", 134.0 / 269.0, 360, 640)
    f_start_p2 = render_tactical_battle_map_v9_frame("chi_lang_1427", 135.0 / 269.0, 360, 640)
    seam_mad = float(np.mean(np.abs(np.asarray(f_end_p1, dtype=np.float32) - np.asarray(f_start_p2, dtype=np.float32))))
    assert seam_mad < 4.5
