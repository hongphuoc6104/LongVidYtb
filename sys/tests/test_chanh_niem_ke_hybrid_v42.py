"""Permanent verification suite for Chánh Niệm Kể V4.2 Topic-Agnostic Hybrid Line.

Covers:
1. `test_zero_topic_hardcode_in_engine`: ensures `gis_map_baker.py`,
   `bipolar_map_paper_engine.py`, and `flow_hybrid_matting.py` contain zero
   Chernobyl episode hardcodes.
2. `test_vietnamese_font_glyph_gate`: verifies all primary fonts under
   `sys/assets/fonts/chanh_niem_ke/` cover all 134 Vietnamese accented
   characters and that `DejaVuSans-Bold.ttf` + `_split_runs_with_fallback()`
   cover `→ · × ✓ ✗ %` without tofu glyphs.
3. `test_gis_prebaked_plates_and_vn_sovereignty`: verifies all canonical `.npz`
   plates in `sys/assets/gis_cache/prebaked/`, 14 SVG map icons, and
   `vietnam_sovereignty_override.geojson` locking Hoàng Sa & Trường Sa to `VNM`.
4. `test_synthetic_new_topic_titanic_pipeline`: builds a completely unrelated
   synthetic `ep02_titanic` episode (North Atlantic/Europe map beat + Titanic
   hull & bulkhead cutaway paper beat), renders 1920x1080 and 1080x1920 frames
   via `render_beat_frame_pil()`, and asserts `audit_layout_boxes()` returns 0
   violations.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pytest

SYS_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = SYS_DIR.parent
if str(SYS_DIR) not in sys.path:
    sys.path.insert(0, str(SYS_DIR))

from fx_warehouse.bipolar_map_paper_engine import (  # noqa: E402
    REQUIRED_SYMBOLS,
    VIETNAMESE_REQUIRED_CHARS,
    BeatOverlayCache,
    LayoutMetrics,
    _split_runs_with_fallback,
    audit_layout_boxes,
    get_font,
    render_beat_frame_pil,
    render_beat_overlays_rgba,
    verify_font_vietnamese_coverage,
)


def test_zero_topic_hardcode_in_engine() -> None:
    """Ensure the 3 permanent V4.2 hybrid engine modules have 0% Chernobyl topic hardcodes."""
    engine_files = [
        SYS_DIR / "fx_warehouse" / "gis_map_baker.py",
        SYS_DIR / "fx_warehouse" / "bipolar_map_paper_engine.py",
        SYS_DIR / "fx_warehouse" / "flow_hybrid_matting.py",
    ]
    strict_forbidden_terms = (
        "pripyat",
        "dyatlov",
        "legasov",
        "rbmk",
        "az-5",
        "az5",
        "sarcophagus",
        "ignatenko",
        "scherbina",
        "gorbachev",
        "pravda",
        "bo-cacbua",
        "nắp bảo vệ elena",
        "tắt hệ thống làm mát",
    )

    for path in engine_files:
        assert path.is_file(), f"Missing engine module: {path}"
        text = path.read_text(encoding="utf-8")
        lowered = text.lower()
        for term in strict_forbidden_terms:
            assert term not in lowered, f"Hardcoded Chernobyl term {term!r} found in {path.name}"

        # Check `chernobyl` occurrences: must be 0 in bipolar_map_paper_engine & flow_hybrid_matting;
        # in gis_map_baker.py only the backward-compatible region preset `chernobyl_europe` is allowed.
        scrubbed = (
            lowered.replace("chernobyl_europe", "")
            if path.name == "gis_map_baker.py"
            else lowered
        )
        assert not re.search(r"chernobyl", scrubbed), (
            f"Hardcoded Chernobyl topic reference found in {path.name}"
        )


def test_vietnamese_font_glyph_gate() -> None:
    """Verify channel TTF fonts cover all 134 Vietnamese chars + `→ · × ✓ ✗ %` fallback."""
    font_dir = SYS_DIR / "assets" / "fonts" / "chanh_niem_ke"
    assert font_dir.is_dir(), f"Missing font dir: {font_dir}"

    expected_vn_ok_fonts = (
        "CourierPrime-VN-Bold.ttf",
        "BarlowCondensed-ExtraBold.ttf",
        "Oswald-Bold.ttf",
        "RobotoCondensed-Bold.ttf",
        "LiberationMono-Bold.ttf",
        "IBMPlexMono-Bold.ttf",
        "RobotoSlab-Bold.ttf",
        "RobotoMono-Bold.ttf",
        "DejaVuSans-Bold.ttf",
    )
    from fx_warehouse.bipolar_map_paper_engine import _resolve_font_path

    mono_resolved = _resolve_font_path("mono")
    assert mono_resolved is not None and Path(mono_resolved).name == "CourierPrime-VN-Bold.ttf"
    for fname in expected_vn_ok_fonts:
        fpath = font_dir / fname
        assert fpath.is_file(), f"Missing font file: {fpath}"
        rep = verify_font_vietnamese_coverage(fpath)
        assert rep["vietnamese_ok"] is True, f"{fname} missing VN chars: {rep['missing_vn']}"
        assert rep["missing_vn"] == []
        assert rep["coverage_vn"] == pytest.approx(1.0)

    # Symbol fallback font must cover 100% of `→ · × ✓ ✗ %`
    sym_rep = verify_font_vietnamese_coverage(font_dir / "DejaVuSans-Bold.ttf")
    assert sym_rep["missing_symbols"] == [], (
        f"DejaVuSans-Bold.ttf missing required symbols: {sym_rep['missing_symbols']}"
    )

    # Verify `_split_runs_with_fallback` splits symbols to mono/symbol fallback fonts cleanly
    primary_font = get_font(44, "display")
    sample_text = f"ÁP SUẤT TĂNG CAO → VỠ KẾT CẤU · × ✓ ✗ % {VIETNAMESE_REQUIRED_CHARS[:10]}"
    runs = _split_runs_with_fallback(sample_text, primary_font)
    assert "".join(seg for seg, _ in runs) == sample_text
    assert any(ch in REQUIRED_SYMBOLS for ch in sample_text)
    assert len(runs) > 1, "Expected symbol characters to split onto fallback font runs"


def test_gis_prebaked_plates_and_vn_sovereignty() -> None:
    """Verify prebaked `.npz` GIS plates, SVG map icons, and Hoàng Sa / Trường Sa override."""
    prebaked_dir = SYS_DIR / "assets" / "gis_cache" / "prebaked"
    expected_npz = (
        "europe.npz",
        "chernobyl_europe.npz",
        "east_asia_vietnam.npz",
        "world.npz",
    )
    required_keys = {
        "l_base",
        "land_mask",
        "country_id_map",
        "country_records_json",
        "border_lines_json",
        "country_borders_json",
        "meta_json",
    }

    for fname in expected_npz:
        npz_path = prebaked_dir / fname
        assert npz_path.is_file(), f"Missing prebaked GIS plate: {npz_path}"
        with np.load(npz_path, allow_pickle=False) as data:
            assert required_keys.issubset(set(data.files)), f"{fname} missing keys: {required_keys - set(data.files)}"
            h_p, w_p = data["l_base"].shape
            assert h_p >= 2160 and w_p >= 3840 and abs((w_p / h_p) - (16.0 / 9.0)) < 0.02, (
                f"{fname} unexpected shape {(h_p, w_p)}"
            )
            assert data["land_mask"].shape == (h_p, w_p)
            assert data["country_id_map"].shape == (h_p, w_p)
            records = json.loads(str(data["country_records_json"]))
            meta = json.loads(str(data["meta_json"]))
            assert len(records) > 0
            assert "merc_bounds" in meta
            if fname in ("east_asia_vietnam.npz", "world.npz"):
                isos = {str(r.get("iso_a3") or r.get("adm0_a3") or "").upper() for r in records}
                assert "VNM" in isos, f"VNM missing in {fname}"
                assert meta.get("has_vn_islands") is True, f"has_vn_islands not True in {fname}"

    override_path = SYS_DIR / "assets" / "gis_cache" / "geojson" / "vietnam_sovereignty_override.geojson"
    assert override_path.is_file(), f"Missing sovereignty override: {override_path}"
    geo = json.loads(override_path.read_text(encoding="utf-8"))
    features = geo.get("features") or []
    by_arch = {str(f.get("properties", {}).get("ARCHIPELAGO")): f for f in features}
    assert "HOANG_SA" in by_arch and "TRUONG_SA" in by_arch
    for arch in ("HOANG_SA", "TRUONG_SA"):
        props = by_arch[arch]["properties"]
        geom = by_arch[arch]["geometry"]
        assert props.get("ISO_A3") == "VNM"
        assert props.get("ADM0_A3") == "VNM"
        assert geom.get("type") in ("Polygon", "MultiPolygon")
        assert len(geom.get("coordinates") or []) > 0

    icons_dir = SYS_DIR / "assets" / "map_icons"
    expected_icons = (
        "artillery.svg",
        "biohazard.svg",
        "bomber.svg",
        "dam.svg",
        "explosion.svg",
        "factory.svg",
        "firefighter.svg",
        "helicopter.svg",
        "infantry.svg",
        "radiation.svg",
        "ship_sinking.svg",
        "tank.svg",
        "warning.svg",
        "warship.svg",
    )
    for icon_name in expected_icons:
        assert (icons_dir / icon_name).is_file(), f"Missing map icon: {icon_name}"


def test_synthetic_new_topic_titanic_pipeline() -> None:
    """Render synthetic `ep02_titanic` World A map + World B cutaway at 16:9 and 9:16 with 0 violations."""
    titanic_map_beat = {
        "id": "TITANIC_SC01_B01",
        "world": "map",
        "region": "world",
        "duration": 4.0,
        "territories": {"GBR": "blue", "USA": "amber"},
        "camera": {
            "mode": "regional_pan",
            "start_lonlat": [-10.0, 49.0],
            "target_lonlat": [-49.95, 41.73],
            "z0": 2.4,
            "z1": 2.8,
        },
        "date_pill": "14 - 15/04/1912",
        "title": "HÀNH TRÌNH BẮC ĐẠI TÂY DƯƠNG",
        "highlight_phrase": "BẮC ĐẠI TÂY DƯƠNG",
        "black_pill": "TỪ SOUTHAMPTON ĐẾN TỌA ĐỘ VA TẢNG BĂNG",
        "trajectories": [
            {
                "start_lonlat": [-1.40, 50.90],
                "end_lonlat": [-49.95, 41.73],
                "sprite": "ship_sinking",
                "color": "red",
            }
        ],
        "pins": [
            {"lonlat": [-1.40, 50.90], "label": "SOUTHAMPTON"},
            {"lonlat": [-49.95, 41.73], "label": "ĐIỂM VA CHẠM", "pulse": True},
        ],
    }

    titanic_cutaway_beat = {
        "id": "TITANIC_SC02_B01",
        "world": "paper",
        "layout_preset": "cutaway_annotated_stage",
        "duration": 4.0,
        "date_pill": "LỖI THIẾT KẾ THÂN TÀU",
        "title": "VÁCH NGĂN KÍN NƯỚC KHÔNG KÍN TRẦN",
        "highlight_phrase": "KHÔNG KÍN TRẦN",
        "black_pill": "NƯỚC TRÀN QUA ĐỈNH VÁCH → KÉO CHÌM 6 KHOANG ĐẦU",
        "red_pill": "VƯỢT NGƯỠNG 4 KHOANG CHỊU TẢI",
        "stamp": "CHÌM TRONG 160 PHÚT",
        "schematic": {
            "title": "MẶT CẮT KHOANG KÍN NƯỚC · RMS TITANIC",
            "nodes": [
                {"id": "k1", "label": "KHOANG 1", "x": 0.16, "y": 0.48, "color": "red"},
                {"id": "k2", "label": "KHOANG 2", "x": 0.34, "y": 0.48, "color": "red"},
                {"id": "k3", "label": "KHOANG 3", "x": 0.52, "y": 0.48, "color": "amber"},
                {"id": "k4", "label": "KHOANG 4", "x": 0.70, "y": 0.48, "color": "amber"},
                {"id": "k5", "label": "BOONG E", "x": 0.86, "y": 0.48, "color": "blue"},
            ],
            "flows": [
                {"from": "k1", "to": "k2", "color": "red"},
                {"from": "k2", "to": "k3", "color": "red"},
                {"from": "k3", "to": "k4", "color": "amber"},
                {"from": "k4", "to": "k5", "color": "blue"},
            ],
            "callouts": [
                {"label": "VẾT RẠN THÉP GIÒN\n(DÀI 90 MÉT)", "anchor": [0.22, 0.48], "side": "left", "color": "red"},
                {"label": "TRÀN ĐỈNH VÁCH → KHOANG KẾ", "anchor": [0.70, 0.48], "side": "right", "color": "blue"},
            ],
        },
    }

    for width, height in ((1920, 1080), (1080, 1920)):
        metrics = LayoutMetrics.for_resolution(width, height)
        for beat in (titanic_map_beat, titanic_cutaway_beat):
            img, boxes = render_beat_frame_pil(beat, t_beat=1.2, width=width, height=height)
            assert img.size == (width, height)
            assert img.mode == "RGB"
            assert len(boxes) >= 2
            violations = audit_layout_boxes(boxes, metrics)
            assert violations == [], f"Layout violations for {beat['id']} @ {width}x{height}: {violations}"

    # Verify BeatOverlayCache fast path on the synthetic Titanic cutaway beat
    cache = BeatOverlayCache(titanic_cutaway_beat, 1920, 1080)
    ov, cached_boxes = render_beat_overlays_rgba(titanic_cutaway_beat, t_beat=1.2, width=1920, height=1080, cache=cache)
    assert ov.size == (1920, 1080)
    assert audit_layout_boxes(cached_boxes, LayoutMetrics.for_resolution(1920, 1080)) == []


def test_v5_visual_tags_priority_and_copy_linter() -> None:
    """Verify V5 visual_tags priority, zero filler/mechanical arrow leaks, and lint_timeline_visual_copy."""
    from tools.produce_chanh_niem_ke_chronicle import (
        _distribute_scene_timings_to_beats,
        _enrich_progressive_scene_typography,
        compile_script_to_timeline_spec,
        lint_timeline_visual_copy,
    )

    synthetic_script = {
        "schema_version": "5.0-bipolar-chronicle",
        "manifest": {
            "regions": {
                "definitions": {
                    "europe": {
                        "lon_min": -14.0,
                        "lon_max": 54.0,
                        "lat_min": 34.0,
                        "lat_max": 70.5,
                        "default_center": [14.0, 50.5],
                    }
                }
            }
        },
        "scenes": [
            {
                "id": "SC01",
                "macro_scene_id": "MS01",
                "beats": [
                    {
                        "id": "SC01_B01",
                        "world": "paper",
                        "duration": 3.5,
                        "narration": "Tức là thế nên là đáng nói hơn là hệ thống đã kẹt cứng.",
                        "visual_tags": {
                            "date_pill": "THÁNG 4 · 1912",
                            "title": "VÁCH NGĂN KHÔNG KÍN TRẦN",
                            "highlight": "KHÔNG KÍN TRẦN",
                            "black_pill": "NƯỚC TRÀN QUA ĐỈNH -> CHÌM 6 KHOANG",
                            "stamp": "QUÁ TẢI",
                            "stamp_target": "viewport",
                            "desk_pan": {"dx_px": -320, "dy_px": -20},
                        },
                    },
                    {
                        "id": "SC01_B02",
                        "world": "paper",
                        "duration": 3.2,
                        "narration": "Thế nhưng mà ngoài kia khoan đã nói đơn giản là áp suất tăng vọt, vậy là cuối cùng vỡ ống.",
                    },
                ],
            }
        ],
    }

    beats = [b for sc in synthetic_script["scenes"] for b in sc["beats"]]
    tl = compile_script_to_timeline_spec(synthetic_script, beats, manifest=synthetic_script["manifest"], is_short=False)
    assert lint_timeline_visual_copy(tl) == []

    b1, b2 = tl["beats"]
    # Explicit visual_tags must win over narration transcript slicing
    assert b1["title"] == "VÁCH NGĂN KHÔNG KÍN TRẦN"
    assert b1["black_pill"] == "NƯỚC TRÀN QUA ĐỈNH → CHÌM 6 KHOANG"
    assert b1["stamp_target"] == "viewport"
    assert b1["desk_pan"] == {"dx_px": -320, "dy_px": -20}
    # Fallback beat must strip fillers and never prepend mechanical `'→ '`
    for fld in ("title", "black_pill", "white_strip", "red_pill"):
        val = str(b2.get(fld) or "")
        assert not val.startswith("→"), f"Mechanical arrow leaked into {fld}: {val!r}"
        for filler in ("THẾ NHƯNG MÀ", "NGOÀI KIA", "KHOAN ĐÃ", "NÓI ĐƠN GIẢN", "VẬY LÀ CUỐI CÙNG", "TỨC LÀ"):
            assert not val.startswith(filler), f"Filler {filler!r} leaked into {fld}: {val!r}"

    # Verify linter catches dirty copy & unitless bar charts
    dirty_tl = {
        "beats": [
            {
                "id": "BAD_01",
                "title": "TỨC LÀ NGUY CƠ NỔ LÒ",
                "black_pill": "TỨC LÀ NGUY CƠ NỔ LÒ",
                "red_pill": "→ ĐÃ NỔ -> TUNG",
                "white_strip": "chữ thường bị lọt",
                "bar_chart": {"title": "SO SÁNH TỶ LỆ", "bars": [{"label": "A", "value": 10}, {"label": "B", "value": 95}]},
            }
        ]
    }
    errs = lint_timeline_visual_copy(dirty_tl)
    assert any("filler leak" in e for e in errs)
    assert any("forbidden ASCII '->'" in e for e in errs)
    assert any("mechanical leading '→'" in e for e in errs)
    assert any("non-uppercase" in e for e in errs)
    assert any("duplicate/high-overlap" in e for e in errs)
    assert any("missing quantitative unit" in e for e in errs)

    # Verify unit-backed bar chart passes
    clean_chart_tl = {
        "beats": [
            {
                "id": "GOOD_01",
                "title": "ĐỘ PHÓNG XẠ ĐO ĐƯỢC",
                "black_pill": "MÁY ĐO KỊCH KIM",
                "bar_chart": {
                    "title": "SO SÁNH BỨC XẠ",
                    "unit": "R/H",
                    "decimals": 1,
                    "bars": [{"label": "BÁO CÁO", "value": 3.6}, {"label": "THỰC TẾ", "value": 15000.0}],
                },
            }
        ]
    }
    assert lint_timeline_visual_copy(clean_chart_tl) == []


def test_v5_scene_graph_continuity_hybrid_map_and_camera() -> None:
    """Verify header_lock across mixed beats, Polaroid/Cutout on Map, VN anchors, and camera pull_out/pan guards."""
    from tools.produce_chanh_niem_ke_chronicle import compile_script_to_timeline_spec

    mf = {
        "regions": {
            "definitions": {
                "europe": {
                    "lon_min": -14.0,
                    "lon_max": 54.0,
                    "lat_min": 34.0,
                    "lat_max": 70.5,
                    "default_center": [14.0, 50.5],
                    "min_zoom_long": [1.3, 1.4],
                },
                "east_asia_vietnam": {
                    "lon_min": 92.0,
                    "lon_max": 146.0,
                    "lat_min": 4.0,
                    "lat_max": 45.0,
                    "default_center": [110.0, 16.5],
                    "force_vn_islands": True,
                    "short_center": [110.6, 17.5],
                    "min_zoom_short": [1.42, 1.48],
                },
            }
        },
        "plates_map": {
            "items": {"hero_plate": {"image_path": "assets/plate_hero.png", "caption": "HIỆN TRƯỜNG"}}
        },
        "portraits_map": {"hero_cutout": "assets/portrait_hero.png"},
        "cutaways_map": {
            "presets": {"valve_3d": {"image_path": "assets/cutaway_valve.png", "title": "VAN XẢ ÁP"}}
        },
        "pin_coordinates": {"HÀ NỘI": [105.85, 21.03]},
    }

    beats = [
        # Mixed scene: B01 has schematic, B02 has text only -> header_lock must keep anchor="top" across both
        {
            "id": "SC02_B01",
            "scene_id": "SC02",
            "macro_scene_id": "MS02",
            "cluster_id": "CL_02",
            "world": "paper",
            "duration": 3.0,
            "visual_tags": {"date_pill": "1912", "title": "CƠ CHẾ VAN XẢ", "black_pill": "ÁP SUẤT QUÁ NGƯỠNG"},
            "paper_directive": {"element_type": "schematic_2d", "asset_ref": "valve_3d"},
        },
        {
            "id": "SC02_B02",
            "scene_id": "SC02",
            "macro_scene_id": "MS02",
            "cluster_id": "CL_02",
            "world": "paper",
            "duration": 3.0,
            "visual_tags": {"white_strip": "GÃY TRỤC TRUYỀN ĐỘNG", "year_rewind": [1986, 1970]},
        },
        # Hybrid Map-Collage beat on MS01 + pull_out camera guard
        {
            "id": "SC01_B02",
            "scene_id": "SC01",
            "macro_scene_id": "MS01",
            "world": "map",
            "duration": 4.0,
            "camera": {"type": "pull_out", "region": "europe", "zoom_start": 1.1, "zoom_end": 1.3},
            "visual_tags": {
                "title": "BỐI CẢNH CHÂU ÂU",
                "map_collage": {"kind": "polaroid", "plate": "hero_plate", "side": "left"},
            },
        },
        # Hybrid Cutout on MS17 + regional_pan
        {
            "id": "SC17_B01",
            "scene_id": "SC17",
            "macro_scene_id": "MS17",
            "world": "map",
            "duration": 4.0,
            "camera": {"type": "regional_pan", "region": "europe"},
            "paper_directive": {"element_type": "cutout_portrait", "asset_ref": "hero_cutout"},
            "visual_tags": {"title": "BÁO CÁO MẬT"},
        },
        # East Asia Vietnam beat -> force_vn_islands + must_frame_anchors
        {
            "id": "SC23_B01",
            "scene_id": "SC23",
            "macro_scene_id": "MS35",
            "world": "map",
            "duration": 3.5,
            "camera": {"type": "push_in", "region": "east_asia_vietnam"},
            "map_directive": {"canvas": "east_asia_vietnam", "pins": [{"label": "HÀ NỘI", "x_norm": 0.4, "y_norm": 0.5}]},
            "visual_tags": {"title": "QUY ĐỔI KHOẢNG CÁCH"},
        },
    ]

    tl = compile_script_to_timeline_spec({"manifest": mf}, beats, manifest=mf, is_short=True)
    b_sc02_1, b_sc02_2, b_map_pol, b_map_co, b_vn = tl["beats"]

    assert b_sc02_1["header_lock"]["anchor"] == "top"
    assert b_sc02_2["header_lock"]["anchor"] == "top"
    assert b_sc02_1["header_lock"]["title"] == b_sc02_2["header_lock"]["title"] == "CƠ CHẾ VAN XẢ"
    assert b_sc02_2["year_rewind"] == {"start": 1986, "end": 1970}
    assert b_sc02_1["cluster_id"] == "CL_02"

    # Hybrid Map-Collage preserved on world == "map"
    assert b_map_pol["world"] == "map" and b_map_pol["polaroid"]["image_path"] == "assets/plate_hero.png"
    assert b_map_co["world"] == "map" and b_map_co["cutout"]["image_path"] == "assets/portrait_hero.png"

    # Camera guards: never start_lonlat == target_lonlat, and pull_out always zoom_end < zoom_start
    for mb in (b_map_pol, b_map_co, b_vn):
        cam = mb["camera"]
        assert cam["start_lonlat"] != cam["target_lonlat"], f"{mb['id']} froze start_lonlat == target_lonlat"
    assert b_map_pol["camera"]["zoom_end"] < b_map_pol["camera"]["zoom_start"]

    # VN sovereignty framing anchors
    assert b_vn["force_vn_islands"] is True
    assert b_vn["must_frame_anchors"] == ["HOÀNG SA", "TRƯỜNG SA"]


def test_v5_circular_watermark_and_beat_pauses_and_morph_gate(tmp_path: Path) -> None:
    """Verify circular watermark alpha preservation, beat-level pauses, and Flow morph guard."""
    from PIL import Image, ImageDraw
    from tools.produce_chanh_niem_ke_chronicle import (
        _distribute_scene_timings_to_beats,
        _extract_scene_tts_units,
        _make_rounded_watermark_png,
        generate_flow_video_assets,
    )

    # 1. Circular watermark preserves transparent corners and scales alpha cleanly
    src_wm = tmp_path / "wm_circle.png"
    im = Image.new("RGBA", (150, 150), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([5, 5, 144, 144], fill=(14, 23, 38, 255))
    im.save(src_wm)

    long_wm = _make_rounded_watermark_png(src_wm, tmp_path / "wm_long.png", size=96, opacity=0.52)
    short_wm = _make_rounded_watermark_png(src_wm, tmp_path / "wm_short.png", size=84, opacity=0.45)
    for out_p, exp_op in ((long_wm, 0.52), (short_wm, 0.45)):
        arr = np.array(Image.open(out_p).convert("RGBA"))
        assert arr[0, 0, 3] == 0 and arr[0, -1, 3] == 0 and arr[-1, 0, 3] == 0 and arr[-1, -1, 3] == 0
        center_a = int(arr[arr.shape[0] // 2, arr.shape[1] // 2, 3])
        assert abs(center_a - round(255 * exp_op)) <= 2

    # 2. Beat-level pause_after_s survives TTS extraction & distribution; takeaway is not is_outro
    script_v5 = {
        "schema_version": "5.0-bipolar-chronicle",
        "scenes": [
            {
                "id": "SC08",
                "narrative_phase": "takeaway",
                "beats": [
                    {"id": "SC08_B01", "narration": "Câu đầu tiên.", "pause_after_s": 0.35},
                    {"id": "SC08_B02", "narration": "Mệnh đề nối,", "pause_after_s": 0.0},
                    {"id": "SC08_B03", "narration": "kết thúc chương.", "pause_after_s": 2.60},
                ],
            }
        ],
    }
    units = _extract_scene_tts_units(script_v5, is_short=False)
    assert len(units) == 2
    assert units[0]["pause_after_s"] == pytest.approx(0.35)
    assert units[1]["pause_after_s"] == pytest.approx(2.60)
    assert units[0]["is_outro"] is False

    timings = [
        {"t_start": 0.0, "speech_dur": 1.8, "pause_after_s": 0.35},
        {"t_start": 2.15, "speech_dur": 2.4, "pause_after_s": 2.60},
    ]
    dist = _distribute_scene_timings_to_beats(units, timings)
    assert [b["pause_after_s"] for b in dist] == [0.35, 0.0, 2.6]

    # 3. Flow morph guard rejects unmarked 2-scene morph
    assets_d = tmp_path / "assets"
    assets_d.mkdir()
    Image.new("RGB", (64, 64), (10, 10, 10)).save(assets_d / "a.png")
    Image.new("RGB", (64, 64), (20, 20, 20)).save(assets_d / "b.png")
    bad_manifest = {
        "flow_videos": [
            {
                "id": "vid_bad_morph",
                "filename": "vid_bad_morph.mp4",
                "start_image": "assets/a.png",
                "end_image": "assets/b.png",
                "motion_prompt": "morph",
            }
        ]
    }
    with pytest.raises(ValueError, match="state_pair_same_scene"):
        generate_flow_video_assets(bad_manifest, tmp_path)


def test_v5_asymmetric_portrait_safe_zone_and_vn_island_visibility() -> None:
    """Verify asymmetric 9:16 mobile safe zones and HOÀNG SA / TRƯỜNG SA visibility on portrait maps."""
    from fx_warehouse.bipolar_map_paper_engine import (
        PlacedBox,
        _world_norm_to_screen,
        lonlat_to_norm,
        plan_map_camera_curve,
    )
    from fx_warehouse.gis_map_baker import get_sovereignty_bbox

    m = LayoutMetrics.for_resolution(1080, 1920)
    assert (m.safe_left, m.safe_top, m.safe_bottom) == (48, 164, 440)
    assert (m.safe_right_header, m.safe_right_rail, m.header_split_y) == (128, 168, 560)

    # Header band allows x1 <= 952; rail band requires x1 <= 912 and y1 <= 1480
    ok_hdr = PlacedBox("tier1_title", 4, 48, 200, 940, 320)
    assert audit_layout_boxes([ok_hdr], m) == []

    bad_rail = PlacedBox("tier3_black_pill", 4, 48, 600, 950, 700)
    bad_bot = PlacedBox("tier4_red_pill", 4, 48, 1400, 880, 1500)
    assert len(audit_layout_boxes([bad_rail], m)) >= 1
    assert len(audit_layout_boxes([bad_bot], m)) >= 1

    sov_bbox = get_sovereignty_bbox()
    assert "hoang_sa_bbox" in sov_bbox and "truong_sa_bbox" in sov_bbox and len(sov_bbox.get("anchors") or []) >= 2

    vn_portrait_beat = {
        "id": "VN_PORTRAIT_TEST",
        "world": "map",
        "region": "east_asia_vietnam",
        "duration": 3.5,
        "force_vn_islands": True,
        "must_frame_anchors": ["HOÀNG SA", "TRƯỜNG SA"],
        "territories": {"VIETNAM": "vietnam"},
        "title": "ĐIỂM ĐẾN QUY ĐỔI",
        "black_pill": "HÀ NỘI ĐẾN NHA TRANG",
        "pins": [
            {"lonlat": [105.85, 21.03], "label": "HÀ NỘI"},
            {"lonlat": [109.19, 12.24], "label": "NHA TRANG"},
        ],
        "camera": {"mode": "regional_pan", "region": "east_asia_vietnam"},
    }
    curve, _ = plan_map_camera_curve(vn_portrait_beat, screen_w=1080, screen_h=1920)
    for t_norm in (0.0, 0.5, 1.0):
        cx, cy, zoom = curve.eval_at(t_norm, screen_w=1080, screen_h=1920)
        for arch_lon, arch_lat, name in ((112.9, 16.3, "HOÀNG SA"), (116.1, 9.7, "TRƯỜNG SA")):
            nx, ny = lonlat_to_norm(arch_lon, arch_lat, "east_asia_vietnam")
            sx, sy = _world_norm_to_screen(nx, ny, cx, cy, zoom, 1080, 1920)
            assert 24.0 <= sx <= 940.0, f"{name} sx={sx:.1f} out of portrait safe band at t={t_norm}"
            assert 160.0 <= sy <= 1500.0, f"{name} sy={sy:.1f} out of portrait safe band at t={t_norm}"


def test_v5_compiled_production_timelines_contract():
    """Verify compiled Long & Short V5 timelines satisfy copy linter, zero bare-paper beats, sharding invariants, and VN sovereignty."""
    from pathlib import Path
    from tools.produce_chanh_niem_ke_chronicle import _partition_timeline_shards, lint_timeline_visual_copy

    run_dir = Path(__file__).resolve().parents[1] / "runs" / "chanh_niem_ke_chronicle_demo"
    tl_long_path = run_dir / "timeline_long_v43.json"
    tl_short_path = run_dir / "timeline_short_v43.json"
    assert tl_long_path.exists() and tl_short_path.exists()

    tl_long = json.loads(tl_long_path.read_text(encoding="utf-8"))
    tl_short = json.loads(tl_short_path.read_text(encoding="utf-8"))
    assert len(tl_long.get("beats") or []) >= 180
    assert len(tl_short.get("beats") or []) >= 18
    assert lint_timeline_visual_copy(tl_long) == []
    assert lint_timeline_visual_copy(tl_short) == []

    body_keys = (
        "black_pill", "white_strip", "red_pill", "bullets", "bullet_list",
        "checklist", "checklists", "prop", "polaroid", "polaroids", "cutout",
        "cutaway", "asset", "video", "motion_fx", "m1_cinematic_3d_stage",
        "schematic", "bar_chart", "waffle_grid", "counter", "year_rewind",
        "year_rewind_card", "stamp", "vector_map", "statement_card",
    )
    for tl in (tl_long, tl_short):
        bare_paper = [b.get("id") for b in tl["beats"] if b.get("world") == "paper" and not any(b.get(k) for k in body_keys)]
        assert bare_paper == [], f"Found bare-paper beats without body visuals: {bare_paper}"
        vn_beats = [b for b in tl["beats"] if b.get("region") == "east_asia_vietnam"]
        assert len(vn_beats) >= 1
        for vb in vn_beats:
            assert vb.get("force_vn_islands") is True
            assert vb.get("must_frame_anchors") == ["HOÀNG SA", "TRƯỜNG SA"]

    shards = _partition_timeline_shards(tl_long, fps=30)
    assert len(shards) >= 4
    assert sum(len(s["beats"]) for s in shards) == len(tl_long["beats"])
    orig_frames = round(sum(float(b["duration"]) for b in tl_long["beats"]) * 30)
    shard_frames = sum(round(sum(float(b["duration"]) for b in s["beats"]) * 30) for s in shards)
    assert shard_frames == orig_frames

    # Regression guard: never accept or fabricate a unitless rolling counter (`0 -> 100`, unit="").
    bad_tl = {"beats": [{"id": "BAD_CTR", "world": "paper", "counter": {"start": 0, "end": 100, "unit": ""}}]}
    errs = lint_timeline_visual_copy(bad_tl)
    assert any("BAD_CTR.counter" in e for e in errs), f"Expected unitless counter error, got {errs}"


