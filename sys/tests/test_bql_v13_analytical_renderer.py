"""Unit & Pixel-Safety Tests for `ban_do_quyen_luc` V13 Geopolitical Map + Analytical Rig Engine."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
from fx_warehouse.bql_v13_analytical_engine import (
    ENGINE_VERSION,
    OCEAN_DEEP_RGB,
    SAFE_MARGIN_MIN_PX,
    audit_frame_layout_safety,
    render_analytical_rig_frame,
    render_gis_theater_frame,
    render_living_doc_frame,
    render_short_zero_box_caption_rgba,
    render_v13_clip_mp4,
    validate_v13_visual_mix,
)
from PIL import Image, ImageDraw
from scipy.ndimage import binary_dilation
from short_engine.render_single_pass import has_dark_box_background


def test_gis_theater_map_2k_long_and_short_zero_clipping_and_animation() -> None:
    """Verify M2_GIS_THEATER_MAP renders dark atlas, highlighted countries, animated routes & >=96px safe margins."""
    assert ENGINE_VERSION == "13.0.0"
    long_spec = {
        "v13_mode": "M2_GIS_THEATER_MAP",
        "width": 2560,
        "height": 1440,
        "bbox": (48.0, 61.0, 22.5, 30.5),
        "zoom_start": 1.03,
        "zoom_end": 1.14,
        "territories": {"IRN": "crimson", "OMN": "amber", "QAT": "cyan"},
        "kicker": "BẢN ĐỒ QUYỀN LỰC • EO BIỂN HORMUZ",
        "title": "KHE HẸP 3,2 KM KHÓA 20% DẦU TOÀN CẦU",
        "source": "NGUỒN: NATURAL EARTH GIS • US EIA 2024",
        "routes": [{"points": [(50.5, 28.2), (55.0, 26.3), (56.35, 26.55), (59.2, 24.4)], "role": "cyan", "width": 7.0}],
        "calipers": [{"p1": (56.15, 27.0), "p2": (56.38, 26.2), "label": "LUỒNG TÀU 3,2 KM", "role": "amber"}],
        "pins": [
            {"lonlat": (53.8, 28.8), "title": "IRAN (BỜ BẮC)", "subtitle": "Kiểm soát eo biển & đảo Qeshm", "role": "crimson"},
            {"lonlat": (56.36, 25.12), "title": "ỐNG FUJAIRAH", "subtitle": "Công suất 1,5 triệu thùng/ngày", "role": "amber"},
        ],
    }
    f0, boxes0 = render_gis_theater_frame(long_spec, frame_idx=0, total_frames=60)
    f1, boxes1 = render_gis_theater_frame(long_spec, frame_idx=59, total_frames=60)
    assert f0.shape == (1440, 2560, 3)
    assert float(np.mean(np.abs(f1.astype(np.float32) - f0.astype(np.float32)))) > 2.5

    # Verify deep dark ocean palette (#0A1420 neighborhood) exists in water regions
    ocean_dist = np.linalg.norm(f0.astype(np.float32) - np.array(OCEAN_DEEP_RGB, dtype=np.float32), axis=-1)
    assert int(np.sum(ocean_dist < 22.0)) > 50_000

    s0 = audit_frame_layout_safety(boxes0, 2560, 1440)
    s1 = audit_frame_layout_safety(boxes1, 2560, 1440)
    assert s0["ok"] and s1["ok"], f"Safety violation: {s0} / {s1}"
    assert s1["min_margin_px"] >= SAFE_MARGIN_MIN_PX

    # Portrait 1440x2560 GIS + East Sea Vietnam sovereignty lock + Zero-Box Short caption
    short_spec = {
        "v13_mode": "M2_GIS_THEATER_MAP",
        "width": 1440,
        "height": 2560,
        "bbox": (102.0, 122.0, 6.0, 23.0),
        "force_vn_sovereignty": True,
        "territories": {"VNM": "amber", "PHL": "cyan"},
        "kicker": "HẠ TẦNG CÁP QUANG BIỂN",
        "title": "TUYẾN CÁP QUANG BIỂN ĐÔNG",
        "routes": [{"points": [(103.9, 1.3), (109.2, 10.5), (108.22, 16.06)], "role": "cyan", "width": 6.0}],
        "pins": [{"lonlat": (108.22, 16.06), "title": "TRẠM ĐÀ NẴNG", "subtitle": "Cửa ngõ kết nối quốc tế", "role": "amber"}],
        "short_caption": "99% lưu lượng internet quốc tế đi ngầm dưới đáy biển chứ không qua vệ tinh.",
    }
    sf, sboxes = render_gis_theater_frame(short_spec, frame_idx=35, total_frames=60)
    assert sf.shape == (2560, 1440, 3)
    sov_ids = {b["id"] for b in sboxes}
    assert "sov_hs" in sov_ids and "sov_ts" in sov_ids
    ss = audit_frame_layout_safety(sboxes, 1440, 2560)
    assert ss["ok"], f"Short GIS safety failed: {ss}"


def test_analytical_evidence_rigs_all_subtypes_unclipped_vietnamese() -> None:
    """Verify M3 primary_source, bar_chart, and causal_chain rigs pass >=96px safety on 2K Long & Short."""
    primary_spec = {
        "v13_mode": "M3_ANALYTICAL_EVIDENCE_RIG",
        "subtype": "primary_source",
        "width": 2560,
        "height": 1440,
        "kicker": "HỒ SƠ ĐỊA CHẤT • USGS 2024",
        "title": "ĐỘC QUYỀN THẠCH ANH SPRUCE PINE (Ấ Ổ Ứ Ự Đ)",
        "agency": "U.S. GEOLOGICAL SURVEY (USGS) • HIGH-PURITY QUARTZ",
        "doc_title": "CHUẨN TINH KHIẾT BÁN DẪN 99,999% (5N)",
        "quote": "Cát thạch anh siêu sạch tại Bắc Carolina chịu nhiệt 1.425 độ C để kéo phôi silicon 300mm cho mọi nhà máy đúc chip AI.",
        "takeaways": [
            {"metric": "90% THỊ PHẦN", "detail": "Độc quyền lớp phủ trong nồi nung đơn tinh thể", "role": "amber"},
            {"metric": "1 LẦN SỬ DỤNG", "detail": "Nồi thạch anh vỡ ngay sau mỗi mẻ nung phôi", "role": "crimson"},
        ],
    }
    rgb_p, boxes_p = render_analytical_rig_frame(primary_spec, 45, 60)
    assert rgb_p.shape == (1440, 2560, 3)
    sp = audit_frame_layout_safety(boxes_p, 2560, 1440)
    assert sp["ok"] and sp["min_margin_px"] >= 96

    bar_short = {
        "v13_mode": "M3_ANALYTICAL_EVIDENCE_RIG",
        "subtype": "bar_chart",
        "width": 1440,
        "height": 2560,
        "kicker": "DỮ LIỆU NĂNG LƯỢNG • US EIA",
        "title": "CÔNG SUẤT ỐNG VÒNG HORMUZ",
        "bars": [
            {"label": "EO BIỂN HORMUZ", "value": 21.0, "value_text": "21,0M", "role": "crimson"},
            {"label": "ỐNG VÒNG DƯ THỪA", "value": 3.8, "value_text": "3,8M", "role": "cyan"},
        ],
        "verdict": "THIẾU HỤT 17,2 TRIỆU THÙNG/NGÀY (-81%)",
        "short_caption": "Đường ống trên bộ chỉ cứu được chưa tới 20% lượng dầu bị kẹt.",
    }
    rgb_b, boxes_b = render_analytical_rig_frame(bar_short, 45, 60)
    assert rgb_b.shape == (2560, 1440, 3)
    sb = audit_frame_layout_safety(boxes_b, 1440, 2560)
    assert sb["ok"] and sb["min_margin_px"] >= 96

    chain_spec = {
        "v13_mode": "M3_ANALYTICAL_EVIDENCE_RIG",
        "subtype": "causal_chain",
        "width": 2560,
        "height": 1440,
        "title": "NGUYÊN NHÂN -> CƠ CHẾ -> HỆ QUẢ",
        "stages": [
            {"tag": "01 • NGUYÊN NHÂN", "metric": "3,2 KM", "headline": "LUỒNG TÀU HẸP", "detail": "Siêu tàu dầu không thể đi ra ngoài rãnh sâu.", "role": "amber"},
            {"tag": "02 • CƠ CHẾ", "metric": "PHÍ X10", "headline": "RÚT BẢO HIỂM", "detail": "Lloyd's nâng phí chiến tranh gấp mười lần.", "role": "cyan"},
            {"tag": "03 • HỆ QUẢ", "metric": "82% Á CHÂU", "headline": "SỐC GIÁ XĂNG", "detail": "Nhật Bản, Hàn Quốc và Nghi Sơn chịu áp lực tức thì.", "role": "crimson"},
        ],
    }
    rgb_c, boxes_c = render_analytical_rig_frame(chain_spec, 45, 60)
    sc = audit_frame_layout_safety(boxes_c, 2560, 1440)
    assert sc["ok"] and sc["min_margin_px"] >= 96


def test_short_zero_box_caption_eliminates_center_dark_rectangle() -> None:
    """Prove Short caption has 0 dark box background, transparent middle, and safe lower-third placement."""
    ov, boxes = render_short_zero_box_caption_rgba(
        "Mỗi ngày có 21 triệu thùng dầu và 20% khí LNG chui qua khe rộng 3,2 km.",
        width=1440,
        height=2560,
    )
    rgba = np.asarray(ov, dtype=np.float32)
    alpha = rgba[:, :, 3]
    # 1. Center band y in [900..1680] must be 100% untouched (zero middle-of-screen box like C2_S01!)
    assert float(np.max(alpha[900:1680, :])) == 0.0
    # 2. Crop to active caption region and prove `has_dark_box_background` is False
    ys, xs = np.where(alpha > 4.0)
    crop = ov.crop((max(0, int(xs.min()) - 20), max(0, int(ys.min()) - 20), min(1440, int(xs.max()) + 20), min(2560, int(ys.max()) + 20)))
    assert has_dark_box_background(crop) is False

    # Contrast against legacy C2_S01 dark pill defect
    legacy = Image.new("RGBA", (1168, 180), (0, 0, 0, 0))
    ImageDraw.Draw(legacy).rounded_rectangle([0, 0, 1167, 179], radius=24, fill=(8, 13, 24, 210))
    assert has_dark_box_background(legacy) is True

    # 3. Every visible pixel lies within stroke+Gaussian shadow halo of bright white/gold glyphs
    c_arr = np.asarray(crop, dtype=np.float32)
    luma = 0.2126 * c_arr[:, :, 0] + 0.7152 * c_arr[:, :, 1] + 0.0722 * c_arr[:, :, 2]
    bright = (c_arr[:, :, 3] > 96.0) & (luma >= 145.0)
    halo = binary_dilation(bright, structure=np.ones((3, 3), dtype=bool), iterations=28)
    assert float(np.max(c_arr[:, :, 3][~halo])) <= 10.0

    safety = audit_frame_layout_safety(boxes, 1440, 2560)
    assert safety["ok"]


def test_visual_mix_and_prop_diversity_gate_blocks_oil_tank_repetition() -> None:
    """Verify V13 mix gate requires >=35% M2 GIS, >=25% M3 Rig, and blocks repeated oil-tank spam."""
    good_beats = (
        [{"v13_mode": "M2_GIS_THEATER_MAP", "prop_signature": f"map_{i}"} for i in range(8)]
        + [{"v13_mode": "M3_ANALYTICAL_EVIDENCE_RIG", "prop_signature": f"rig_{i}"} for i in range(6)]
        + [{"v13_mode": "M1_LIVING_CINEMA", "prop_signature": f"scene_{i}"} for i in range(6)]
    )
    res_ok = validate_v13_visual_mix(good_beats)
    assert res_ok["ok"] is True
    assert res_ok["m2_ratio"] == pytest.approx(0.40)
    assert res_ok["m3_ratio"] == pytest.approx(0.30)

    bad_tank_beats = [
        {**b, "prop_signature": "white_cylindrical_oil_tanks" if i < 6 else b["prop_signature"]}
        for i, b in enumerate(good_beats)
    ]
    res_bad = validate_v13_visual_mix(bad_tank_beats)
    assert res_bad["ok"] is False
    assert "white_cylindrical_oil_tanks" in res_bad["repeated_props"]


def test_render_v13_clip_mp4_encodes_valid_h264_stream(tmp_path: Path) -> None:
    """Verify governed MP4 clip encoder produces a valid ffprobe-verified H.264 file."""
    spec = {
        "v13_mode": "M1_LIVING_CINEMA",
        "width": 1440,
        "height": 2560,
        "short_caption": "Kiểm định luồng nén video chuẩn H.264 không hộp chữ.",
    }
    rgb, boxes = render_living_doc_frame(spec, 5, 12)
    assert rgb.shape == (2560, 1440, 3)
    assert audit_frame_layout_safety(boxes, 1440, 2560)["ok"]

    out_mp4 = tmp_path / "smoke_m1.mp4"
    meta = render_v13_clip_mp4(spec, out_mp4, duration_sec=0.5, fps=30)
    assert out_mp4.is_file() and out_mp4.stat().st_size > 5_000
    assert meta["safety"]["ok"] is True

    pr = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,codec_name", "-of", "json", str(out_mp4)],
            text=True,
        )
    )
    assert pr["streams"][0]["width"] == 1440
    assert pr["streams"][0]["height"] == 2560
    assert pr["streams"][0]["codec_name"] == "h264"
