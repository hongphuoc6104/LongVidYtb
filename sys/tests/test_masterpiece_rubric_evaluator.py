"""Unit & Integration Tests for V12 100-Point Masterpiece Rubric Evaluator.

Validates:
  - Full 5-dimension 100-point V12 rubric (D1=30, D2=20, D3=20, D4=20, D5=10)
  - All 4 Hard V12 Auto-Fail Gates overriding total_score to 0/100 (AUTO_FAIL):
      * Gate A: ZERO_BOX_HUD_GATE (spec boxes/VS badges + rendered dark pill / red VS PNG)
      * Gate B: SLOW_GIANT_MAP_V9_GATE (tiny font, >3 words, >2 labels, side/bottom bars, <6s)
      * Gate C: ANTI_SLIDESHOW_FIRST60S_GATE (Long static PNG holds, 0-15s ASL >3.8s, real FFmpeg 15s frozen MP4)
      * Gate D: LIVE_COVERAGE_DIVERSITY_GATE (<30% non-portrait Short, <15% MACRO_PROP Long, >=3 portrait streak)
  - VN 7-Mode analytical commentary (M1..M7) & 4-linter compliance checks
  - Channel benchmark comparison across all 6 reference channels:
      Fern, Operations Room, Johnny Harris, Epic History TV, CLD Studio, Battlecry
  - Masterpiece PASS cases (Short & Long), file discovery, and audit serialization
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image, ImageDraw

SYS_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = SYS_DIR.parent
for _p in (str(ROOT_DIR), str(SYS_DIR), str(SYS_DIR / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from fx_warehouse.historical_visual_qc import (  # noqa: E402
    V12_GATE_ANTI_SLIDESHOW_60S,
    V12_GATE_LIVE_COVERAGE,
    V12_GATE_SLOW_GIANT_MAP,
    V12_GATE_ZERO_BOX_HUD,
)
from tools.masterpiece_rubric_evaluator import (  # noqa: E402
    AUTO_FAIL_GATE_IDS,
    CHANNEL_BENCHMARKS,
    GRADE_MASTERPIECE,
    GRADE_PRESTIGE,
    RUBRIC_DIMENSIONS,
    RUBRIC_VERSION,
    VN_COMMENTARY_MODES,
    _count_syllables,
    _detect_format,
    _extract_all_narration,
    classify_vn_commentary_modes,
    compare_against_channel_benchmarks,
    discover_all_specs,
    evaluate_spec,
    evaluate_spec_file,
    run_baseline_audit,
    run_four_linter_checks,
)

# ---------------------------------------------------------------------------
# Helpers & Masterpiece V12 Fixtures
# ---------------------------------------------------------------------------


def _ffmpeg_bin() -> str:
    for cand in ("ffmpeg", "/home/hongphuoc6104/.local/bin/ffmpeg", "/usr/bin/ffmpeg"):
        found = shutil.which(cand)
        if found:
            return found
    raise RuntimeError("ffmpeg not available")


def _make_clean_frame(width: int = 640, height: int = 360) -> Image.Image:
    rng = np.random.default_rng(17)
    yy = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]
    base = 35.0 + 145.0 * (1.0 - yy) * (0.4 + 0.6 * xx)
    stripes = (((np.floor(xx * 64) + np.floor(yy * 64)) % 2) * 35.0).astype(np.float32)
    luma = np.clip(base + stripes + rng.normal(0.0, 5.0, (height, width)), 10.0, 240.0)
    rgb = np.stack([luma * 1.04, luma * 0.96, luma * 0.85], axis=2).clip(0, 255).astype(np.uint8)
    return Image.fromarray(rgb, mode="RGB")


def _make_v12_masterpiece_short_spec(**overrides: Any) -> dict[str, Any]:
    """Construct a V12-compliant Short spec designed to pass all 4 gates and score >= 95/100."""
    base: dict[str, Any] = {
        "format_profile": "short_9x16",
        "job_id": "vn_su_ke_lai_v12_bach_dang_1288_short",
        "dynasty_era": "tran_1288",
        "resolution": "1440x2560",
        "overlay_mode": "pure_cinema",
        "parent_long_id": "vn_su_ke_lai_v12_bach_dang_1288_long",
        "youtube_title": "Bẫy Thủy Triều 1288 Đánh Chìm Hạm Đội Nguyên",
        "visual_style_lock": "35mm Kodak Vision3 500T film grain LUT",
        "primary_sources": ["Đại Việt Sử Ký Toàn Thư", "Nguyên Sử"],
        "verified_facts": [
            "1288: Trận Bạch Đằng diễn ra ngày 9/4/1288.",
            "Hơn 400 thuyền chiến Nguyên-Mông bị đánh chìm hoặc bắt giữ.",
            "Cọc gỗ lim dài hơn 3 mét cắm ngầm theo chu kỳ thủy triều.",
        ],
        "thumbnail_spec": {"text_prompt": "BẪY TRIỀU 1288"},
        "cta_plan": {
            "bridge": "Toàn bộ bẫy thủy triều 1288 được giải mã trong tập dài Sử Kể Lại.",
            "close": "Theo bạn, nước cờ nào định đoạt trận sông?",
        },
        "pinned_comment": "Theo bạn Ô Mã Nhi thua vì thủy triều hay vì chủ quan?",
        "tactical_map_sequences": [
            {
                "map_id": "MAP_BD_A",
                "split_group_id": "bd_1288_pair",
                "duration_sec": 3.4,
                "map_font_height_ratio": 0.056,
                "show_tide_bar": False,
                "show_force_ratio_bar": False,
                "labels": [{"label": "BẠCH ĐẰNG 1288", "t_appear": 0.0, "t_disappear": 1.0}],
            },
            {
                "map_id": "MAP_BD_B",
                "split_group_id": "bd_1288_pair",
                "duration_sec": 3.4,
                "map_font_height_ratio": 0.056,
                "show_tide_bar": False,
                "show_force_ratio_bar": False,
                "labels": [
                    {"label": "Ô MÃ NHI", "t_appear": 0.0, "t_disappear": 0.5},
                    {"label": "SẬP BẪY CỌC", "t_appear": 0.5, "t_disappear": 1.0},
                ],
            },
        ],
        "beats": [
            {
                "beat_id": "B00",
                "commentary_mode": "M4",
                "shot_class": "MACRO_PROP",
                "duration_sec": 3.0,
                "camera_move": "push_in",
                "transition_to_next": "hard_cut_j_cut",
                "tts_text": "Tại sao 400 thuyền chiến Nguyên-Mông lại lao thẳng vào bãi cọc ngầm?",
                "visual_prompt": (
                    "Extreme 100mm macro close-up of sharpened ironwood river stake slicing dark water, "
                    "no human face, Shot on 35mm Kodak Vision3 500T film, crisp optical clarity, no text."
                ),
            },
            {
                "beat_id": "B01",
                "commentary_mode": "M1",
                "shot_class": "GODS_EYE",
                "duration_sec": 3.8,
                "camera_move": "crane_up",
                "transition_to_next": "map_camera_zoom_match",
                "tts_text": (
                    "Cơ chế nằm ở thủy triều lên xuống hai lần mỗi ngày khiến thuyền đáy sâu "
                    "bị kẹt chặt khi nước rút hơn 3 mét."
                ),
                "visual_prompt": (
                    "Bird's-eye perpendicular overhead shot of wooden river galleys entering ironwood stake grid, "
                    "Shot on 35mm Kodak Vision3 500T film, crisp optical clarity, no text."
                ),
            },
            {
                "beat_id": "B02",
                "commentary_mode": "M3",
                "shot_class": "GROUND_MUD",
                "duration_sec": 2.8,
                "camera_move": "tracking_alongside",
                "transition_to_next": "seam_chain_bridge",
                "tts_text": (
                    "Lúc 3 giờ sáng, nước đen rít qua đầu cọc gỗ lim ẩm lạnh dưới lớp bùn sông."
                ),
                "visual_prompt": (
                    "Ground-level 24mm ultra-wide shot at ankle height in river mud with sharpened ironwood stakes "
                    "and lacquered lamellar warriors behind, Shot on 35mm Kodak Vision3 500T film, crisp optical clarity, no text."
                ),
            },
            {
                "beat_id": "B03",
                "commentary_mode": "M2",
                "shot_class": "OTS_DIRTY",
                "duration_sec": 4.2,
                "camera_move": "truck_lateral",
                "transition_to_next": "optical_anamorphic_dissolve",
                "tts_text": (
                    "Ô Mã Nhi thua không phải vì thiếu quân. Ông ta thất bại vì giáo lý thủy chiến "
                    "không tính đến bẫy địa hình cửa sông."
                ),
                "visual_prompt": (
                    "Over-the-shoulder shot past a Trần Dynasty armored lacquered lamellar shoulder watching "
                    "Yuan war junks drift downstream, Shot on 35mm Kodak Vision3 500T film, crisp optical clarity, no text."
                ),
            },
            {
                "beat_id": "B04",
                "commentary_mode": "M4",
                "shot_class": "MEDIUM_PORTRAIT",
                "duration_sec": 3.2,
                "camera_move": "orbit",
                "transition_to_next": "hard_cut",
                "tts_text": (
                    "Nhưng vì sao quân Trần dám nhử địch suốt 10 km đường sông? "
                    "Bởi vì thuyền nhẹ đáy bằng vượt cọc dễ dàng lúc triều cao."
                ),
                "visual_prompt": (
                    "Medium 50mm shot of Đại Việt commander in dark bronze lamellar cuirass signaling oarsmen "
                    "on river galley, Shot on 35mm Kodak Vision3 500T film, crisp optical clarity, no text."
                ),
            },
            {
                "beat_id": "B05",
                "commentary_mode": "M5",
                "shot_class": "ENV_SENSORY",
                "duration_sec": 3.5,
                "camera_move": "pull_back",
                "transition_to_next": "hard_cut_j_cut",
                "tts_text": (
                    "Tuyến mai phục dài 10 km ngày nay tương đương cả chiều dài một quận nội thành Hà Nội. "
                    "Đại Việt Sử Ký Toàn Thư chép rõ hàng trăm thuyền bốc cháy."
                ),
                "visual_prompt": (
                    "No human figures visible, river current swirling around submerged ironwood stakes at dawn, "
                    "Shot on 35mm Kodak Vision3 500T film, crisp optical clarity, no text."
                ),
            },
            {
                "beat_id": "B06",
                "commentary_mode": "M7",
                "shot_class": "EDITORIAL_STAGE_CUTAWAY",
                "duration_sec": 4.5,
                "camera_move": "push_in",
                "transition_to_next": "obsidian_act_fade",
                "tts_text": (
                    "Góc rộng từ trên cao: hạm đội đồ sộ trôi chậm vào khoảng tối giữa hai bờ sông đang đóng lại. "
                    "Bản chất sai lầm nằm ở sự ngạo mạn."
                ),
                "visual_prompt": (
                    "Obsidian spotlight editorial stage showing minimalist wooden river galley silhouette and ironwood stake geometry, "
                    "Shot on 35mm Kodak Vision3 500T film, crisp optical clarity, no text."
                ),
            },
            {
                "beat_id": "B07",
                "commentary_mode": "M6",
                "shot_class": "MACRO_PROP",
                "duration_sec": 5.0,
                "camera_move": "steady_hold",
                "transition_to_next": "final_hold",
                "tts_text": (
                    "Một con nước rút đã chấm dứt giấc mộng xâm lược — và chính trận 1288 cứu Đại Việt "
                    "khỏi cuộc chiến thứ tư."
                ),
                "visual_prompt": (
                    "Extreme 100mm macro close-up of charred ironwood stake tip emerging from receding river water, "
                    "no human face, Shot on 35mm Kodak Vision3 500T film, crisp optical clarity, no text."
                ),
            },
        ],
    }
    base.update(overrides)
    return base


def _make_v12_masterpiece_long_spec(**overrides: Any) -> dict[str, Any]:
    """Construct a V12-compliant Long 16:9 spec passing all 4 gates and scoring >= 95/100."""
    base: dict[str, Any] = {
        "format_profile": "long_16x9",
        "job_id": "vn_su_ke_lai_v12_chi_lang_1427_long",
        "dynasty_era": "le_so_1427",
        "resolution": "1920x1080",
        "overlay_mode": "zero_box",
        "youtube_title": "Ải Chi Lăng 1427: Bẫy Địa Hình Tiêu Diệt 10 Vạn Quân Minh",
        "visual_style_lock": "35mm Kodak Vision3 500T film grain LUT",
        "primary_sources": ["Đại Việt Sử Ký Toàn Thư", "Lam Sơn Thực Lục", "Minh Thực Lục"],
        "verified_facts": [
            "1427: Liễu Thăng dẫn khoảng 10 vạn viện binh tiến vào ải Chi Lăng.",
            "Trần Lựu giả bại nhiều lần nhử kỵ binh vào đầm lầy núi Mã Yên.",
            "Ngày 10/10/1427 Liễu Thăng tử trận tại núi Mã Yên.",
        ],
        "thumbnail_spec": {"hook_text_vi": "BẪY CHI LĂNG"},
        "cta_plan": {"close": "Theo bạn, Liễu Thăng thua vì địa hình hay vì chủ quan?"},
        "chronicle_quotes": [
            {
                "quote_id": "Q01",
                "source": "Đại Việt Sử Ký Toàn Thư",
                "quote_vi": "Liễu Thăng khinh địch tiến sâu vào núi Mã Yên, phục binh đổ ra chém chết.",
                "style": "do_paper_cinnabar_seal",
            }
        ],
        "tactical_map_sequences": [
            {
                "map_id": "MAP_V9_01",
                "duration_sec": 9.0,
                "map_font_height_ratio": 0.060,
                "show_tide_bar": False,
                "show_force_ratio_bar": False,
                "act_1_terrain_lock": {
                    "theater_stamp": "CHI LĂNG 1427",
                    "landmark_pin": {"label": "ẢI HIỂM ĐỊA"},
                },
                "act_2_units": [{"label": "LIỄU THĂNG"}, {"label": "TRẦN LỰU"}],
                "act_3_maneuver": {"impact_stamp": "BẪY MÃ YÊN"},
            }
        ],
        "cold_open": {
            "beats": [
                {
                    "beat_id": "CO_01",
                    "commentary_mode": "M4",
                    "shot_class": "MACRO_PROP",
                    "motion_engine": "flow_video",
                    "duration_sec": 3.0,
                    "camera_motion": "push_in",
                    "transition_to_next": "hard_cut_j_cut",
                    "narration": "Tại sao 10 vạn quân Minh lại gục ngã ngay cửa ải Chi Lăng?",
                    "image_prompt": (
                        "100mm macro close-up of Lam Sơn iron crossbow trigger mechanism clicking into bamboo groove, "
                        "no human face, Shot on 35mm Kodak Vision3 500T film, crisp optical clarity, no text."
                    ),
                },
                {
                    "beat_id": "CO_02",
                    "commentary_mode": "M1",
                    "shot_class": "GODS_EYE",
                    "motion_engine": "flow_video",
                    "duration_sec": 3.2,
                    "camera_motion": "crane_up",
                    "transition_to_next": "map_camera_zoom_match",
                    "narration": (
                        "Cơ chế nằm ở hẻm núi đá vôi dài 20 km khiến đội hình kỵ binh nặng không thể xoay trở."
                    ),
                    "image_prompt": (
                        "Bird's-eye perpendicular overhead shot of narrow limestone canyon gorge and muddy pass, "
                        "Shot on 35mm Kodak Vision3 500T film, crisp optical clarity, no text."
                    ),
                },
                {
                    "beat_id": "CO_03",
                    "commentary_mode": "M3",
                    "shot_class": "GROUND_MUD",
                    "motion_engine": "flow_video",
                    "duration_sec": 2.9,
                    "camera_motion": "tracking_alongside",
                    "transition_to_next": "seam_chain_bridge",
                    "narration": "Tiếng vó ngựa nện xuống lớp bùn lạnh đặc quánh quanh chân núi Mã Yên lúc bình minh.",
                    "image_prompt": (
                        "Ground-level 24mm ultra-wide shot at ankle height of mud splashing under cavalry hooves, "
                        "lacquered lamellar warriors in distance, Shot on 35mm Kodak Vision3 500T film, crisp optical clarity, no text."
                    ),
                },
                {
                    "beat_id": "CO_04",
                    "commentary_mode": "M2",
                    "shot_class": "OTS_DIRTY",
                    "motion_engine": "flow_video",
                    "duration_sec": 3.4,
                    "camera_motion": "truck_lateral",
                    "transition_to_next": "optical_anamorphic_dissolve",
                    "narration": (
                        "Liễu Thăng thua không phải vì thiếu quân số. Ông ta thất bại vì sự chủ quan chết người "
                        "khi tách kỵ binh khỏi bộ binh."
                    ),
                    "image_prompt": (
                        "Over-the-shoulder shot past a Lam Sơn scout in lacquered lamellar armor watching Ming column, "
                        "Shot on 35mm Kodak Vision3 500T film, crisp optical clarity, no text."
                    ),
                },
                {
                    "beat_id": "CO_05",
                    "commentary_mode": "M4",
                    "shot_class": "MACRO_PROP",
                    "motion_engine": "flow_video",
                    "duration_sec": 3.1,
                    "camera_motion": "push_in",
                    "transition_to_next": "obsidian_act_fade",
                    "narration": "Nhưng vì sao Trần Lựu cố tình rút lui suốt 5 lần liên tiếp?",
                    "image_prompt": (
                        "Extreme 100mm macro close-up of muddy hand gripping wooden battle drum mallet, no human face, "
                        "Shot on 35mm Kodak Vision3 500T film, crisp optical clarity, no text."
                    ),
                },
            ]
        },
        "chapters": [
            {
                "chapter_index": 1,
                "beats": [
                    {
                        "beat_id": "CH01_B01",
                        "commentary_mode": "M1",
                        "shot_class": "EDITORIAL_STAGE_CUTAWAY",
                        "motion_engine": "analytical_rig",
                        "duration_sec": 4.6,
                        "camera_motion": "pull_back",
                        "transition_to_next": "hard_cut_j_cut",
                        "narration": (
                            "Chiến thuật giả bại đánh đổi đất đai lấy cự ly hậu cần, khiến 1 vạn kỵ binh "
                            "bỏ xa đoàn lương thảo phía sau."
                        ),
                        "image_prompt": (
                            "Obsidian spotlight editorial stage illustrating 1427 gorge logistics separation, "
                            "Shot on 35mm Kodak Vision3 500T film, crisp optical clarity, no text."
                        ),
                    },
                    {
                        "beat_id": "CH01_B02",
                        "commentary_mode": "M5",
                        "shot_class": "ENV_SENSORY",
                        "motion_engine": "flow_video",
                        "duration_sec": 3.8,
                        "camera_motion": "orbit",
                        "transition_to_next": "seam_chain_bridge",
                        "narration": (
                            "Đoạn hành quân 20 km trong hẻm núi ngày nay tương đương nửa giờ đi xe quốc lộ, "
                            "nhưng kỵ binh nặng phải mất cả ngày dưới mưa."
                        ),
                        "image_prompt": (
                            "No human figures visible, monsoon rain streaming down dark limestone cliff face, "
                            "Shot on 35mm Kodak Vision3 500T film, crisp optical clarity, no text."
                        ),
                    },
                    {
                        "beat_id": "CH01_B03",
                        "commentary_mode": "M4",
                        "shot_class": "MEDIUM_PORTRAIT",
                        "motion_engine": "flow_video",
                        "duration_sec": 4.0,
                        "camera_motion": "push_in",
                        "transition_to_next": "hard_cut_j_cut",
                        "narration": "Nhưng liệu Liễu Thăng có cơ hội rút lui không? Không, vì lối ra phía sau đã bị chặn.",
                        "image_prompt": (
                            "Medium shot of Lam Sơn commander in indigo cross-collar tunic and iron lamellar armor, "
                            "Shot on 35mm Kodak Vision3 500T film, crisp optical clarity, no text."
                        ),
                    },
                    {
                        "beat_id": "CH01_B04",
                        "commentary_mode": "M2",
                        "shot_class": "MACRO_PROP",
                        "motion_engine": "flow_video",
                        "duration_sec": 4.4,
                        "camera_motion": "steady_hold",
                        "transition_to_next": "optical_anamorphic_dissolve",
                        "narration": (
                            "Thực chất đây là bản án chiến lược định sẵn: Đại Việt Sử Ký Toàn Thư ghi rõ "
                            "chỉ 1 ngày sau kỵ binh nhà Minh vỡ trận."
                        ),
                        "image_prompt": (
                            "Extreme 100mm macro close-up of weathered cinnabar seal pressing into Dó paper chronicle, "
                            "no human face, Shot on 35mm Kodak Vision3 500T film, crisp optical clarity, no text."
                        ),
                    },
                    {
                        "beat_id": "CH01_B05",
                        "commentary_mode": "M7",
                        "shot_class": "OTS_DIRTY",
                        "motion_engine": "flow_video",
                        "duration_sec": 5.2,
                        "camera_motion": "crane_up",
                        "transition_to_next": "obsidian_act_fade",
                        "narration": (
                            "Góc rộng từ trên cao: khung hình hẻm núi đá vôi khép chặt lấy đám kỵ binh đỏ rực. "
                            "Và chính thắng lợi 1427 mở ra kỷ nguyên độc lập lâu dài."
                        ),
                        "image_prompt": (
                            "Over-the-shoulder shot past bamboo shield watching canyon ambush close in crisp sunlight, "
                            "Shot on 35mm Kodak Vision3 500T film, crisp optical clarity, no text."
                        ),
                    },
                ],
            }
        ],
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# 1. Rubric Structure & Dimension Sum Tests
# ---------------------------------------------------------------------------


def test_v12_rubric_structure_totals_100_points() -> None:
    assert RUBRIC_VERSION == "12.0"
    assert sum(d["max"] for d in RUBRIC_DIMENSIONS.values()) == 100
    assert RUBRIC_DIMENSIONS["D1_analytical_depth"]["max"] == 30
    assert RUBRIC_DIMENSIONS["D2_transition_pacing"]["max"] == 20
    assert RUBRIC_DIMENSIONS["D3_vn_commentary_linters"]["max"] == 20
    assert RUBRIC_DIMENSIONS["D4_visual_coverage_quality"]["max"] == 20
    assert RUBRIC_DIMENSIONS["D5_historical_grounding"]["max"] == 10
    assert len(AUTO_FAIL_GATE_IDS) == 4
    assert len(VN_COMMENTARY_MODES) == 7
    assert GRADE_MASTERPIECE == 95.0
    assert GRADE_PRESTIGE == 88.0


def test_all_6_required_channel_benchmarks_exist() -> None:
    expected = {
        "Fern",
        "Operations Room",
        "Johnny Harris",
        "Epic History TV",
        "CLD Studio",
        "Battlecry",
    }
    assert expected == set(CHANNEL_BENCHMARKS.keys())
    for name, bench in CHANNEL_BENCHMARKS.items():
        assert sum(bench["scores"].values()) == bench["total"], f"Mismatch for {name}"


# ---------------------------------------------------------------------------
# 2. PASS Cases: V12 Masterpiece Short & Long
# ---------------------------------------------------------------------------


def test_v12_masterpiece_short_passes_all_gates_and_beats_benchmarks() -> None:
    spec = _make_v12_masterpiece_short_spec()
    res = evaluate_spec(spec)

    assert res["rubric_version"] == "12.0"
    assert res["format"] == "short"
    assert res["auto_fail_triggered"] is False
    assert res["failed_auto_fail_gates"] == []
    assert res["total_score"] >= 95.0, f"Prescriptions: {res['prescriptions']}"
    assert res["grade"] == "V12_MASTERPIECE"
    assert res["linter_compliance"]["all_passed"] is True
    assert res["vn_commentary_modes"]["distinct_modes_count"] >= 6

    # Must beat all 6 channel benchmarks!
    cb = res["channel_benchmarks"]
    assert set(cb["channels_beaten"]) == set(CHANNEL_BENCHMARKS.keys())
    assert cb["v12_masterpiece_gap"] == 0.0


def test_v12_masterpiece_long_passes_all_gates_including_moving_mp4(tmp_path: Path) -> None:
    ffmpeg = _ffmpeg_bin()
    moving_mp4 = tmp_path / "moving_15s.mp4"
    proc = subprocess.run(
        [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi",
            "-i", "gradients=size=640x360:rate=15:duration=15:c0=0x1a2028:c1=0xb88c4a:speed=0.06",
            "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast",
            str(moving_mp4),
        ],
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0

    spec = _make_v12_masterpiece_long_spec()
    res = evaluate_spec(spec, video_path=moving_mp4)

    assert res["format"] == "long"
    assert res["auto_fail_triggered"] is False
    assert res["failed_auto_fail_gates"] == []
    assert res["total_score"] >= 95.0, f"Prescriptions: {res['prescriptions']}"
    assert res["grade"] == "V12_MASTERPIECE"
    assert res["auto_fail_gates"][V12_GATE_ANTI_SLIDESHOW_60S]["passed"] is True


# ---------------------------------------------------------------------------
# 3. FAIL Cases: Each of the 4 V12 Auto-Fail Gates Forces 0/100 AUTO_FAIL
# ---------------------------------------------------------------------------


def test_auto_fail_gate_a_boxed_hud_and_red_vs_forces_zero_score(tmp_path: Path) -> None:
    # Even a 100-point script gets 0/100 AUTO_FAIL if a dark pill or red VS plaque is present!
    spec = _make_v12_masterpiece_short_spec(
        hud_stamps=[{"kind": "v7_stat_versus", "vs_badge": True, "text": "400 THUYỀN VS CỌC LIM"}]
    )
    res_spec = evaluate_spec(spec)
    assert res_spec["auto_fail_triggered"] is True
    assert V12_GATE_ZERO_BOX_HUD in res_spec["failed_auto_fail_gates"]
    assert res_spec["total_score"] == 0.0
    assert res_spec["grade"] == "AUTO_FAIL"
    assert res_spec["raw_pre_gate_score"] > 70.0

    # Also test synthetic rendered frame with dark pill + red VS badge on an otherwise clean spec!
    im = _make_clean_frame(1080, 1920)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([80, 300, 1000, 480], radius=16, fill=(10, 14, 22), outline=(232, 190, 88), width=4)
    for bx in range(140, 920, 44):
        d.rectangle([bx, 355, bx + 22, 415], fill=(248, 240, 220))
    frame_png = tmp_path / "dark_pill_frame.png"
    im.save(frame_png)

    res_frame = evaluate_spec(_make_v12_masterpiece_short_spec(), frame_paths=[frame_png])
    assert res_frame["auto_fail_triggered"] is True
    assert V12_GATE_ZERO_BOX_HUD in res_frame["failed_auto_fail_gates"]
    assert res_frame["total_score"] == 0.0
    assert res_frame["grade"] == "AUTO_FAIL"


def test_auto_fail_gate_b_tiny_cluttered_fast_map_forces_zero_score() -> None:
    spec = _make_v12_masterpiece_long_spec(
        tactical_map_sequences=[
            {
                "map_id": "TINY_MAP",
                "duration_sec": 4.2,
                "font_px": 22,
                "show_tide_bar": True,
                "show_force_ratio_bar": True,
                "callouts": [
                    {"label": "QUÂN MINH TIẾN VÀO ẢI CHI LĂNG", "t_appear": 0.0, "t_disappear": 1.0},
                    {"label": "NÚI MÃ YÊN", "t_appear": 0.0, "t_disappear": 1.0},
                    {"label": "TRẦN LỰU", "t_appear": 0.0, "t_disappear": 1.0},
                ],
            }
        ]
    )
    res = evaluate_spec(spec)
    assert res["auto_fail_triggered"] is True
    assert V12_GATE_SLOW_GIANT_MAP in res["failed_auto_fail_gates"]
    assert res["total_score"] == 0.0
    assert res["grade"] == "AUTO_FAIL"


def test_auto_fail_gate_c_frozen_15s_long_mp4_forces_zero_score(tmp_path: Path) -> None:
    ffmpeg = _ffmpeg_bin()
    still_png = tmp_path / "still.png"
    _make_clean_frame(640, 360).save(still_png)
    frozen_mp4 = tmp_path / "frozen_15s.mp4"
    proc = subprocess.run(
        [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-loop", "1", "-i", str(still_png),
            "-t", "15", "-r", "15", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast",
            str(frozen_mp4),
        ],
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0

    res = evaluate_spec(_make_v12_masterpiece_long_spec(), video_path=frozen_mp4)
    assert res["auto_fail_triggered"] is True
    assert V12_GATE_ANTI_SLIDESHOW_60S in res["failed_auto_fail_gates"]
    assert res["total_score"] == 0.0
    assert res["grade"] == "AUTO_FAIL"


def test_auto_fail_gate_d_portrait_streak_forces_zero_score() -> None:
    spec = _make_v12_masterpiece_short_spec()
    for b in spec["beats"][:4]:
        b["shot_class"] = "MEDIUM_PORTRAIT"
    res = evaluate_spec(spec)
    assert res["auto_fail_triggered"] is True
    assert V12_GATE_LIVE_COVERAGE in res["failed_auto_fail_gates"]
    assert res["total_score"] == 0.0
    assert res["grade"] == "AUTO_FAIL"


# ---------------------------------------------------------------------------
# 4. 7-Mode Commentary, 4-Linter Penalties & Channel Comparisons
# ---------------------------------------------------------------------------


def test_linter_penalties_catch_cliches_banned_cta_and_smoke_transitions() -> None:
    spec = _make_v12_masterpiece_short_spec()
    spec["beats"][0]["tts_text"] = (
        "[pause:800ms] Chào mừng các bạn, bí mật nằm ở chỗ hãy nhớ like và subscribe kênh nhé!"
    )
    spec["beats"][1]["transition_to_next"] = "river_mist_map_dive"
    res = evaluate_spec(spec)

    assert res["auto_fail_triggered"] is False  # Visual gates still clean
    assert res["linter_compliance"]["all_passed"] is False
    assert res["linter_compliance"]["script_cadence_checker"]["opening_pause_found"] is True
    assert res["linter_compliance"]["script_diversity_linter"]["passed"] is False
    assert res["linter_compliance"]["cta_tone_linter"]["passed"] is False
    assert res["dimension_scores"]["D2_transition_pacing"]["sub_scores"]["transitions"] == 0.0
    assert res["total_score"] < 80.0


def test_classify_vn_commentary_modes_and_benchmark_deltas() -> None:
    spec = _make_v12_masterpiece_short_spec()
    beats = _extract_all_narration(spec, "short")
    modes = classify_vn_commentary_modes(beats)
    assert modes["distinct_modes_count"] >= 6
    assert modes["m1_ratio"] >= 0.10

    linters = run_four_linter_checks(spec, beats, "short")
    assert linters["all_passed"] is True

    dummy_dims = {k: {"score": float(v["max"]) * 0.85} for k, v in RUBRIC_DIMENSIONS.items()}
    comp = compare_against_channel_benchmarks(dummy_dims, 85.0, 85.0)
    assert "Battlecry" in comp["channels_beaten"]
    assert "Operations Room" in comp["channels_beaten"]
    assert "CLD Studio" in comp["channels_ahead"]


# ---------------------------------------------------------------------------
# 5. File Evaluation, Discovery, Audit & Helper Tests
# ---------------------------------------------------------------------------


def test_evaluate_spec_file_and_baseline_audit(tmp_path: Path) -> None:
    run_dir = tmp_path / "vn_su_ke_lai_v12_demo_short"
    run_dir.mkdir()
    spec = _make_v12_masterpiece_short_spec()
    spec_file = run_dir / "short_spec.json"
    spec_file.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")

    res = evaluate_spec_file(spec_file)
    assert res["grade"] == "V12_MASTERPIECE"
    assert res["total_score"] >= 95.0

    with pytest.raises(FileNotFoundError):
        evaluate_spec_file(tmp_path / "missing_spec.json")

    found = discover_all_specs(tmp_path)
    assert found == [spec_file]

    audit_out = tmp_path / "v12_audit.json"
    summary = run_baseline_audit(runs_dir=tmp_path, output_path=audit_out)
    assert audit_out.is_file()
    assert summary["engine_version"] == "V12_MASTERPIECE_RUBRIC_EVALUATOR"
    assert summary["total_specs_evaluated"] == 1
    assert summary["auto_fail_count"] == 0


def test_helpers_syllables_and_format_detection() -> None:
    assert _count_syllables("Đất nước vỡ làm mười hai mảnh") == 7
    assert _count_syllables("[pause:900ms] Nhưng sự thật") == 3
    assert _count_syllables("") == 0
    assert _detect_format({"format_profile": "short_9x16"}) == "short"
    assert _detect_format({"format_profile": "long_16x9"}) == "long"
    assert _detect_format({"chapters": [{"beats": []}]}) == "long"


def test_fact_grounding_linter_valid_key_honored_with_sibling_fact_vault(tmp_path: Path) -> None:
    """`lint_fact_grounding` returns `{'valid': True, 'errors': []}`; D5 must honor `valid=True`."""
    s01_spec = Path(__file__).resolve().parent.parent / "runs" / "vn_su_ke_lai_v12_s01_le_chi_vien_autopsy_short" / "short_spec.json"
    if s01_spec.is_file():
        res = evaluate_spec_file(s01_spec)
        assert res["linter_compliance"]["fact_grounding_linter"]["passed"] is True
        assert res["dimension_scores"]["D5_historical_grounding"]["score"] >= 8.0

