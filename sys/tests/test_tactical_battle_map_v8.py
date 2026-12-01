"""Backward-compatibility & V9 auto-upgrade tests for `tactical_battle_map_v8.py`."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
from fx_warehouse.tactical_battle_map_v8 import (
    ENGINE_VERSION,
    SUPPORTED_THEMES,
    ZERO_SMOKE_ENFORCED,
    _compute_tide_state,
    _resolve_campaign_spec,
    bake_tactical_map_mp4,
    compute_map_camera_zoom_state,
    get_tactical_map_preset,
    list_tactical_map_presets,
    render_tactical_battle_map_v8_frame,
    render_tactical_battle_map_v8_mp4,
    render_tactical_battle_map_v8_split_beats,
    render_tactical_map_frame,
    render_tactical_map_frame_with_telemetry,
    validate_v9_minimalist_map_spec,
)
from PIL import Image

EXPECTED_CANONICAL_PRESETS = {
    "bach_dang_1288",
    "chi_lang_1427",
    "ngoc_hoi_dong_da_1789",
    "ung_chau_nhu_nguyet_1075_1077",
    "rach_gam_xoai_mut_1785",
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


def test_presets_catalog_v9_redirect_and_zero_smoke_contract() -> None:
    assert ENGINE_VERSION == "9.0.0"
    assert ZERO_SMOKE_ENFORCED is True

    presets = list_tactical_map_presets()
    assert len(presets) == 5
    assert {p["preset_id"] for p in presets} == EXPECTED_CANONICAL_PRESETS
    assert len(list_tactical_map_presets(include_extended=True)) == 8

    for rec in presets:
        assert rec["title_vi"]
        assert rec["date_stamp"]
        assert rec["default_theme"] in SUPPORTED_THEMES
        assert rec["has_tide_bar"] is False
        assert rec["default_duration_sec"] >= 6.0
        assert "S03_TACTICAL_MAP_BLITZ" in rec["supported_styles"]
        full = get_tactical_map_preset(rec["preset_id"])
        assert full["show_tide_bar"] is False
        assert full["show_force_ratio_bar"] is False
        assert validate_v9_minimalist_map_spec(full, width=1440, height=2560)["passed"] is True

    polluted = {
        "base_preset": "bach_dang_1288",
        "dust_smoke_cloud": True,
        "river_mist_map_dive": 0.8,
        "smoke_veil": "heavy",
    }
    cleaned = _resolve_campaign_spec(polluted)
    assert cleaned["zero_smoke_enforced"] is True
    assert cleaned["show_tide_bar"] is False
    assert cleaned["show_force_ratio_bar"] is False
    assert "dust_smoke_cloud" not in cleaned
    assert "river_mist_map_dive" not in cleaned
    assert "smoke_veil" not in cleaned


@pytest.mark.parametrize("preset_id", sorted(EXPECTED_CANONICAL_PRESETS))
def test_all_5_canonical_presets_render_v9_giant_type_both_9x16_and_16x9(preset_id: str) -> None:
    img_9x16, tel_9x16 = render_tactical_map_frame_with_telemetry(preset_id, 0.45, 720, 1280)
    assert isinstance(img_9x16, Image.Image) and img_9x16.mode == "RGB"
    assert img_9x16.size == (720, 1280)
    assert float(np.std(np.asarray(img_9x16, dtype=np.float32))) > 16.0
    assert tel_9x16["visible_label_count"] <= 2
    assert tel_9x16["min_font_height_ratio"] >= 0.050
    assert tel_9x16["has_side_gauge"] is False
    assert tel_9x16["has_bottom_bar"] is False

    img_16x9, tel_16x9 = render_tactical_map_frame_with_telemetry(preset_id, 0.45, 1920, 1080)
    assert isinstance(img_16x9, Image.Image) and img_16x9.mode == "RGB"
    assert img_16x9.size == (1920, 1080)
    assert float(np.std(np.asarray(img_16x9, dtype=np.float32))) > 16.0
    assert tel_16x9["visible_label_count"] <= 2
    assert tel_16x9["min_font_height_ratio"] >= 0.050


def test_full_flagship_1440x2560_and_theme_contrast() -> None:
    parchment = render_tactical_battle_map_v8_frame("bach_dang_1288", 0.65, 1440, 2560, theme="imperial_parchment")
    obsidian = render_tactical_battle_map_v8_frame("bach_dang_1288", 0.65, 1440, 2560, theme="obsidian_war_room")
    assert parchment.size == (1440, 2560)
    assert obsidian.size == (1440, 2560)

    mean_p = float(np.mean(np.asarray(parchment, dtype=np.float32)))
    mean_o = float(np.mean(np.asarray(obsidian, dtype=np.float32)))
    assert mean_p > mean_o + 45.0


def test_unit_motion_and_in_river_tidal_stake_progression_zero_sidebar() -> None:
    spec = get_tactical_map_preset("bach_dang_1288")
    tide_early = _compute_tide_state(spec, 0.10)
    tide_mid = _compute_tide_state(spec, 0.50)
    tide_late = _compute_tide_state(spec, 0.90)

    assert tide_early["enabled"] is False  # Zero sidebar gauge!
    assert tide_early["current_m"] > 0.8
    assert tide_mid["current_m"] < tide_early["current_m"]
    assert pytest.approx(tide_late["current_m"], abs=0.05) == -3.8
    assert tide_late["stake_exposure"] > tide_early["stake_exposure"] + 0.45

    f_01 = np.asarray(render_tactical_map_frame("bach_dang_1288", 0.12, 720, 1280), dtype=np.float32)
    f_05 = np.asarray(render_tactical_map_frame("bach_dang_1288", 0.48, 720, 1280), dtype=np.float32)
    f_09 = np.asarray(render_tactical_map_frame("bach_dang_1288", 0.86, 720, 1280), dtype=np.float32)

    assert float(np.mean(np.abs(f_05 - f_01))) > 1.5
    assert float(np.mean(np.abs(f_09 - f_05))) > 1.2
    assert float(np.mean(np.abs(f_09 - f_01))) > 2.0


def test_map_camera_zoom_match_no_premature_hud_dimming() -> None:
    s_before = compute_map_camera_zoom_state("chi_lang_1427", 0.50, duration_sec=9.0, map_camera_zoom_match=True)
    s_early_zm = compute_map_camera_zoom_state("chi_lang_1427", 0.95, duration_sec=9.0, map_camera_zoom_match=True)
    s_end = compute_map_camera_zoom_state("chi_lang_1427", 1.00, duration_sec=9.0, map_camera_zoom_match=True)

    assert s_before["in_zoom_match_window"] is False
    assert s_before["hud_opacity"] == 1.0
    assert s_early_zm["in_zoom_match_window"] is True
    assert s_early_zm["hud_opacity"] == 1.0  # No premature muddy dimming!
    assert pytest.approx(s_end["zoom"], abs=1e-3) == 2.40
    assert s_end["hud_opacity"] == 0.0

    no_zoom = np.asarray(
        render_tactical_map_frame("chi_lang_1427", 0.98, 720, 1280, map_camera_zoom_match=False),
        dtype=np.float32,
    )
    with_zoom = np.asarray(
        render_tactical_map_frame("chi_lang_1427", 0.98, 720, 1280, map_camera_zoom_match=True),
        dtype=np.float32,
    )
    assert float(np.mean(np.abs(with_zoom - no_zoom))) > 8.0


def test_legacy_v8_custom_spec_auto_upgrades_to_v9_giant_minimalism() -> None:
    legacy_custom_spec = {
        "title_vi": "PHỤC KÍCH CỬA BIỂN VÂN ĐỒN 1288",
        "date_stamp": "ĐÔNG 1288 • TRẦN KHÁNH DƯ ĐỐT THUYỀN LƯƠNG",
        "theme": "obsidian_war_room",
        "seed": 4242,
        "zoom_target_uv": (0.54, 0.52),
        "tide_bar": {"enabled": True, "mode": "tidal"},
        "rivers": [
            {"name": "Luồng Vân Đồn", "points": [(0.10, 0.25), (0.52, 0.50), (0.92, 0.78)], "widths": [0.09, 0.12, 0.14], "flow_dir": 1.0}
        ],
        "islands": [{"center": (0.42, 0.56), "rx": 0.07, "ry": 0.04, "angle_deg": 18.0}],
        "ridges": [{"points": [(0.25, 0.20), (0.65, 0.30)], "height": 0.65, "sigma": 0.08}],
        "stake_beds": [{"p0": (0.48, 0.56), "p1": (0.60, 0.44), "rows": 2, "count": 7}],
        "arrows": [
            {"faction": "enemy", "points": [(0.16, 0.28), (0.52, 0.50)], "t_start": 0.0, "t_end": 0.55},
            {"faction": "dai_viet", "points": [(0.45, 0.26), (0.54, 0.49)], "t_start": 0.35, "t_end": 0.80},
        ],
        "units": [
            {"faction": "enemy", "unit_type": "galley", "badge": "17 VẠN THẠCH LƯƠNG", "waypoints": [(0.18, 0.30), (0.52, 0.50)], "t_start": 0.0, "t_end": 0.65},
            {"faction": "dai_viet", "unit_type": "galley", "badge": "TRẦN KHÁNH DƯ", "waypoints": [(0.45, 0.26), (0.53, 0.48)], "t_start": 0.30, "t_end": 0.85},
        ],
        "engagements": [{"uv": (0.54, 0.50), "trigger_t": 0.45, "label": "THIÊU RỤI ĐOÀN LƯƠNG"}],
        "callouts": [{"uv": (0.54, 0.50), "label": "CỬA VÂN ĐỒN", "sub": "TUYẾN LƯƠNG TRƯƠNG VĂN HỔ", "offset": (0.14, -0.08)}],
    }
    im_short, tel_s = render_tactical_map_frame_with_telemetry(legacy_custom_spec, 0.45, 720, 1280)
    im_long, tel_l = render_tactical_map_frame_with_telemetry(legacy_custom_spec, 0.82, 1280, 720)
    assert im_short.size == (720, 1280)
    assert im_long.size == (1280, 720)
    assert tel_s["visible_label_count"] <= 2
    assert all(lb["words"] <= 3 for lb in tel_s["visible_labels"])
    assert tel_l["visible_label_count"] == 1
    assert tel_l["visible_labels"][0]["words"] <= 3


def test_bake_tactical_map_mp4_clamps_6s_floor_and_supports_seamless_split(tmp_path: Path) -> None:
    # Legacy caller passing 4.8s gets automatically upgraded to >= 6.0s slow pacing!
    mp4_short = tmp_path / "short_s03_bach_dang_v9.mp4"
    out_s = bake_tactical_map_mp4(
        "bach_dang_1288",
        mp4_short,
        duration_sec=4.8,
        fps=30,
        width=360,
        height=640,
        map_camera_zoom_match=True,
    )
    assert out_s == mp4_short and mp4_short.stat().st_size > 15_000
    info_s = _probe_mp4(mp4_short)
    st_s = info_s["streams"][0]
    assert st_s["codec_name"] == "h264"
    assert st_s["pix_fmt"] == "yuv420p"
    assert (int(st_s["width"]), int(st_s["height"])) == (360, 640)
    assert st_s["r_frame_rate"] == "30/1"
    assert int(st_s["nb_frames"]) == 180
    assert pytest.approx(float(info_s["format"]["duration"]), abs=0.08) == 6.0

    # Explicit 2-beat split via V8 facade
    splits = render_tactical_battle_map_v8_split_beats(
        "ngoc_hoi_dong_da_1789",
        tmp_path / "v8_splits",
        total_duration_sec=9.0,
        split_count=2,
        fps=30,
        width=640,
        height=360,
        theme="imperial_parchment",
    )
    assert len(splits) == 2
    assert sum(s["frame_count"] for s in splits) == 270

    # Explicit single split half allowed when is_seamless_split_half=True
    half_mp4 = tmp_path / "half.mp4"
    render_tactical_battle_map_v8_mp4(
        "chi_lang_1427",
        half_mp4,
        duration_sec=4.5,
        fps=30,
        width=360,
        height=640,
        is_seamless_split_half=True,
    )
    assert int(_probe_mp4(half_mp4)["streams"][0]["nb_frames"]) == 135
