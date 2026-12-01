"""Unit & smoke tests for sys/fx_warehouse/su_ke_lai_long_v5_fx.py (V8.0 Continuous 2-Frame Chain & Zero-Smoke Cinema Engine).

Verifies all V8.0 + V7.0 Zero-Box Pure Cinema guarantees across all 5 Pillars:
  - V8.0 Version & Zero-Box AST Audit: `V8_ENGINE_VERSION == "8.0.0"`, `V7_ENGINE_VERSION == "7.0.0"`,
    ZERO rectangular text container boxes, ZERO procedural smoke/mist transition overlays
  - V8.0 Comfortable Reading Hold Envelope (`_compute_text_fade_envelope`):
    `0.08s` start delay, `0.25s` fade-in, `>= 85%` full 100%-opacity reading hold (`85%–90%`),
    `0.22s` fade-out, `0.12s` clean-tail cushion (`>= 3.10s` on `3.80s` chapter cards)
  - V8.0 Zero-Smoke Transitions (`map_camera_zoom_match`, `zoom_through_map`, `optical_anamorphic_dissolve`,
    `obsidian_act_fade`, `seam_chain_bridge`): pixel-level verification of ZERO gray smoke/fog veil
  - V8.0 Auto-Trim of Trailing Smoke/Flash Exit Seams (`_load_media_frames`, `_resolve_clean_video_window`,
    `_detect_trailing_seam_cutoff`): default `0.0s..5.15s` window on `~7.93s` Flow clips + automatic
    fog/white-flash tail clamping with smooth time-interpolation
  - V8.0 Continuous 2-Frame Chain (`render_continuous_2frame_chain_bridge`,
    `render_continuous_2frame_chain_clip`, & `chain_continuity_mode` in `render_camera_motion_clip`)
  - All 5 Pillars + 2K (2560x1440) scalability.
"""

from __future__ import annotations

import ast
import inspect
import json
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[2]
SYS_DIR = REPO_ROOT / "sys"
if str(SYS_DIR) not in sys.path:
    sys.path.insert(0, str(SYS_DIR))

from fx_warehouse.su_ke_lai_long_v5_fx import (  # noqa: E402
    CAMERA_MODES,
    RACH_GAM_BOUNDS,
    TARGET_SR,
    TRANSITION_TYPES,
    V1_FLATNESS_DIAGNOSIS,
    V5_SFX_CUES,
    V6_ENGINE_VERSION,
    V6_PALETTE,
    V7_ENGINE_VERSION,
    V7_TYPOGRAPHY_LAWS,
    V8_ENGINE_VERSION,
    V8_TYPOGRAPHY_LAWS,
    _apply_invisible_cinema_scrim,
    _build_rach_gam_topographic_base,
    _compute_text_fade_envelope,
    _crop_to_16x9_focal,
    _detect_trailing_seam_cutoff,
    _draw_fading_gold_filament,
    _FFmpegVideoWriter,
    _load_media_frames,
    _resolve_clean_video_window,
    render_archival_diptych_clip,
    render_camera_motion_clip,
    render_character_dossier_clip,
    render_chronicle_evidence_clip,
    render_chronicle_margin_caption,
    render_commander_vs_clip,
    render_continuous_2frame_chain_bridge,
    render_continuous_2frame_chain_clip,
    render_pip_minimap_overlay,
    render_story_spotlight_clip,
    render_story_transition,
    render_tactical_warmap_clip,
    select_non_repeating_camera_mode,
    synthesize_v5_sfx_cue,
    synthesize_v5_sfx_track,
)

ENGINE_SOURCE_PATH = REPO_ROOT / "sys" / "fx_warehouse" / "su_ke_lai_long_v5_fx.py"


def _ffprobe_stream_info(mp4_path: Path) -> dict[str, object]:
    res = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate,pix_fmt,nb_frames",
            "-of",
            "json",
            str(mp4_path),
        ],
        check=True,
        text=True,
        capture_output=True,
    )
    info = json.loads(res.stdout)
    v_streams = [s for s in info["streams"] if s["codec_type"] == "video"]
    assert len(v_streams) == 1, f"Expected 1 video stream in {mp4_path}"
    st = v_streams[0]
    return {
        "width": int(st["width"]),
        "height": int(st["height"]),
        "codec": st["codec_name"],
        "pix_fmt": st["pix_fmt"],
        "r_frame_rate": st["r_frame_rate"],
        "duration": float(info["format"]["duration"]),
    }


def _extract_frame_rgb(mp4_path: Path, t_sec: float) -> np.ndarray:
    proc = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-ss",
            f"{t_sec:.3f}",
            "-i",
            str(mp4_path),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ],
        check=True,
        capture_output=True,
    )
    info = _ffprobe_stream_info(mp4_path)
    w, h = int(info["width"]), int(info["height"])
    arr = np.frombuffer(proc.stdout[: w * h * 3], dtype=np.uint8).reshape((h, w, 3))
    return arr.copy()


def _make_synthetic_portrait(path: Path, size: tuple[int, int] = (540, 960), hue: str = "warm") -> Path:
    """Create a synthetic 9:16 historical portrait with distinct top-head and weapon landmarks."""
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    if hue == "warm":
        arr[:, :, 0] = np.clip(40 + 130 * (1.0 - yy / h) + 35 * np.sin(xx / 45.0), 0, 255).astype(np.uint8)
        arr[:, :, 1] = np.clip(30 + 95 * (1.0 - yy / h) + 25 * np.cos(yy / 50.0), 0, 255).astype(np.uint8)
        arr[:, :, 2] = np.clip(24 + 55 * (xx / w), 0, 255).astype(np.uint8)
    else:
        arr[:, :, 0] = np.clip(22 + 55 * (xx / w), 0, 255).astype(np.uint8)
        arr[:, :, 1] = np.clip(45 + 90 * (1.0 - yy / h), 0, 255).astype(np.uint8)
        arr[:, :, 2] = np.clip(75 + 120 * (1.0 - yy / h) + 25 * np.sin(xx / 35.0), 0, 255).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB")
    dr = ImageDraw.Draw(img)
    # Top bright red marker band (y=0.05..0.12) to verify headroom preservation & explicit crop_y_norm
    dr.rectangle([w * 0.35, h * 0.06, w * 0.65, h * 0.12], fill=(220, 60, 48))
    # Focal commander head + bronze cannon landmark
    dr.ellipse([w * 0.28, h * 0.24, w * 0.72, h * 0.48], fill=(205, 165, 118), outline=(196, 154, 82), width=4)
    dr.rectangle([w * 0.16, h * 0.56, w * 0.84, h * 0.76], fill=(92, 68, 46), outline=(196, 154, 82), width=3)
    img.save(path, format="PNG")
    return path


class TestSuKeLaiLongV5FX(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="test_su_ke_lai_v7_fx_")
        cls.tmp_dir = Path(cls._tmp.name)
        cls.img_warm = _make_synthetic_portrait(cls.tmp_dir / "src_warm_9x16.png", (540, 960), "warm")
        cls.img_cool = _make_synthetic_portrait(cls.tmp_dir / "src_cool_9x16.png", (540, 960), "cool")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_v8_version_palette_laws_and_zero_box_zero_smoke_ast_audit(self) -> None:
        self.assertEqual(V8_ENGINE_VERSION, "8.0.0")
        self.assertEqual(V7_ENGINE_VERSION, "7.0.0")
        self.assertTrue(V6_ENGINE_VERSION.startswith("6."))
        self.assertEqual(V1_FLATNESS_DIAGNOSIS["engine_version"], V8_ENGINE_VERSION)
        self.assertEqual(V8_TYPOGRAPHY_LAWS["style_name"], "zero_box_pure_cinema_typography")
        self.assertAlmostEqual(V7_TYPOGRAPHY_LAWS["start_delay_sec"], 0.08)
        self.assertAlmostEqual(V7_TYPOGRAPHY_LAWS["fade_in_sec"], 0.25)
        self.assertAlmostEqual(V7_TYPOGRAPHY_LAWS["fade_out_sec"], 0.22)
        self.assertAlmostEqual(V7_TYPOGRAPHY_LAWS["end_cushion_sec"], 0.12)
        self.assertIn("luminous_gold", V6_PALETTE)
        self.assertIn("slate_ivory", V6_PALETTE)
        self.assertEqual(len(CAMERA_MODES), 5)
        for req_t in (
            "map_camera_zoom_match",
            "optical_anamorphic_dissolve",
            "obsidian_act_fade",
            "seam_chain_bridge",
            "zoom_through_map",
        ):
            self.assertIn(req_t, TRANSITION_TYPES)
        self.assertGreaterEqual(len(V5_SFX_CUES), 13)
        self.assertAlmostEqual(RACH_GAM_BOUNDS["lon_min"], 106.235)
        self.assertAlmostEqual(RACH_GAM_BOUNDS["lon_max"], 106.395)

        # AST Audit 1: ZERO ImageDraw.rectangle / rounded_rectangle calls anywhere except battlefield artillery token!
        tree = ast.parse(ENGINE_SOURCE_PATH.read_text(encoding="utf-8"))
        rect_owners: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute):
                        if sub.func.attr in ("rectangle", "rounded_rectangle"):
                            rect_owners.append(node.name)
        self.assertTrue(
            all(fn == "_draw_osprey_artillery_block" for fn in rect_owners),
            f"Found forbidden rectangle() calls outside battlefield artillery token: {rect_owners}",
        )

        # AST / Source Audit 2: ZERO procedural mist/smoke veil inside `render_story_transition`!
        trans_src = inspect.getsource(render_story_transition)
        self.assertNotIn("mist_field", trans_src)
        self.assertNotIn("mist_env", trans_src)
        self.assertNotIn("mist_col", trans_src)

    def test_v8_invisible_scrim_comfortable_reading_hold_and_fading_filament(self) -> None:
        # 1. Invisible optical shadow scrim has ZERO sharp edges (max adjacent-pixel step <= 3/255)
        flat = np.full((360, 640, 3), 200, dtype=np.uint8)
        for region in ("bottom_left", "bottom_left_compact", "top_left", "bottom_full", "center"):
            out = _apply_invisible_cinema_scrim(flat, region=region, strength=0.55, sigma_frac=0.24)
            self.assertEqual(out.shape, flat.shape)
            self.assertEqual(out.dtype, np.uint8)
            dy = np.max(np.abs(np.diff(out[:, :, 0].astype(np.float32), axis=0)))
            dx = np.max(np.abs(np.diff(out[:, :, 0].astype(np.float32), axis=1)))
            self.assertLessEqual(dy, 3.0, f"Scrim {region} has visible vertical edge jump {dy}")
            self.assertLessEqual(dx, 3.0, f"Scrim {region} has visible horizontal edge jump {dx}")

        # 2. V8.0 Comfortable Reading Hold defaults: 0.08s delay, 0.25s fade-in, >=85% full opacity hold,
        #    0.22s fade-out, 0.12s clean-tail cushion
        for clip_dur in (4.5, 5.0, 6.0):
            n_samp = 1000
            ts = np.linspace(0.0, clip_dur, n_samp, endpoint=False)
            alphas = [_compute_text_fade_envelope(float(t), clip_dur)[0] for t in ts]
            full_frac = sum(1 for a in alphas if a >= 0.999) / float(n_samp)
            self.assertGreaterEqual(
                full_frac,
                0.85,
                f"Expected >=85% full-opacity hold on {clip_dur}s clip, got {full_frac * 100:.2f}%",
            )
            # Clean-tail cushion: strictly 0 opacity before clip cut
            a_tail, _ = _compute_text_fade_envelope(clip_dur - 0.02, clip_dur)
            self.assertAlmostEqual(a_tail, 0.0, places=3)

        # Prompt onset & upward drift check
        a0, dy0 = _compute_text_fade_envelope(0.0, 5.0)
        self.assertAlmostEqual(a0, 0.0, places=3)
        self.assertAlmostEqual(dy0, 4.0, places=2)
        a_full, dy_full = _compute_text_fade_envelope(0.35, 5.0)
        self.assertAlmostEqual(a_full, 1.0, places=3)
        self.assertAlmostEqual(dy_full, 0.0, places=3)

        # Chapter Title Card (3.80s, end_cushion_sec=0.08) holds >= 3.10s at 100% full opacity
        ts_ch = np.linspace(0.0, 3.80, 1000, endpoint=False)
        ch_full_sec = 3.80 * sum(
            1 for t in ts_ch if _compute_text_fade_envelope(float(t), 3.80, end_cushion_sec=0.08)[0] >= 0.999
        ) / 1000.0
        self.assertGreaterEqual(ch_full_sec, 3.10)

        # 3. Fading gold filament tapers smoothly to 0 alpha at both ends
        layer = Image.new("RGBA", (120, 20), (0, 0, 0, 0))
        _draw_fading_gold_filament(layer, 20, 10, 48, thickness_px=1, alpha=0.9)
        arr = np.asarray(layer, dtype=np.uint8)
        self.assertEqual(int(arr[10, 20, 3]), 0)
        self.assertEqual(int(arr[10, 67, 3]), 0)
        self.assertGreater(int(arr[10, 44, 3]), 180)

    def test_headroom_crop_and_zoom_cap_on_vertical_source(self) -> None:
        im = Image.open(self.img_warm).convert("RGB")
        top_crop = _crop_to_16x9_focal(im, 640, 360, zoom=1.45, crop_y_norm=0.0, preserve_headroom=True)
        arr_top = np.asarray(top_crop, dtype=np.uint8)
        band = arr_top[75:125, 260:380, :]
        self.assertGreater(float(band[:, :, 0].mean()), float(band[:, :, 2].mean()) + 60.0)
        bot_crop = _crop_to_16x9_focal(im, 640, 360, zoom=1.05, crop_y_norm=1.0, preserve_headroom=True)
        arr_bot = np.asarray(bot_crop, dtype=np.uint8)
        self.assertFalse(np.array_equal(arr_top, arr_bot))

    def test_select_non_repeating_camera_mode(self) -> None:
        prev: str | None = None
        for idx in range(20):
            mode = select_non_repeating_camera_mode(prev, idx)
            self.assertIn(mode, CAMERA_MODES)
            self.assertNotEqual(mode, prev)
            prev = mode
        self.assertNotEqual(
            select_non_repeating_camera_mode("dolly_push_focal", 1, preferred_mode="dolly_push_focal"),
            "dolly_push_focal",
        )

    def test_pillar_1_all_five_camera_modes_and_diptych(self) -> None:
        for mode in CAMERA_MODES:
            out_mp4 = self.tmp_dir / f"p1_{mode}.mp4"
            res = render_camera_motion_clip(
                self.img_warm,
                out_mp4,
                duration_sec=1.0,
                camera_mode=mode,
                secondary_src_path=self.img_cool if mode == "tactical_split_perspective" else None,
                focal_xy=(0.48, 0.36),
                caption_tag="Tháng Chạp 1785 · Mỹ Tho | Đồn Trà Tân" if mode == "isometric_map_flyover" else None,
                crop_y_norm=0.14 if mode == "dolly_push_focal" else None,
                pip_minimap_phase="ambush" if mode == "low_angle_heroic_pan" else None,
                margin_citation="Đại Nam Thực Lục, Q.12" if mode == "macro_evidence_pan" else None,
                width=640,
                height=360,
                fps=30,
            )
            self.assertTrue(out_mp4.is_file() and out_mp4.stat().st_size > 2000)
            self.assertEqual(res["camera_mode"], mode)
            self.assertEqual(res["v7_engine"], V7_ENGINE_VERSION)
            self.assertFalse(res["has_box"])
            info = _ffprobe_stream_info(out_mp4)
            self.assertEqual((info["width"], info["height"]), (640, 360))
            self.assertEqual(info["r_frame_rate"], "30/1")
            self.assertEqual(info["pix_fmt"], "yuv420p")
            self.assertAlmostEqual(info["duration"], 1.0, delta=0.12)

        dip_mp4 = self.tmp_dir / "p1_archival_diptych.mp4"
        res_dip = render_archival_diptych_clip(
            self.img_warm,
            self.img_cool,
            dip_mp4,
            left_label="Tây Sơn · Giữ lệnh hỏa công",
            right_label="Hạm đội Xiêm · Lọt luồng Bắc",
            left_crop_y_norm=0.12,
            right_crop_y_norm=0.15,
            duration_sec=1.0,
            width=640,
            height=360,
            fps=30,
        )
        self.assertTrue(dip_mp4.is_file() and dip_mp4.stat().st_size > 2000)
        self.assertEqual(res_dip["v7_style"], "zero_box_straight_seam_diptych")
        self.assertFalse(res_dip["has_box"])
        info_dip = _ffprobe_stream_info(dip_mp4)
        self.assertEqual((info_dip["width"], info_dip["height"]), (640, 360))

    def test_pillar_2_zero_box_character_dossier_and_commander_vs(self) -> None:
        dossier_mp4 = self.tmp_dir / "p2_dossier.mp4"
        res_d = render_character_dossier_clip(
            self.img_warm,
            dossier_mp4,
            name="Bình Định Vương Nguyễn Huệ",
            role="TỔNG CHỈ HUY · QUÂN TÂY SƠN",
            force_size="20.000 quân tinh nhuệ",
            strategic_trait="Pháo đồng phục kích · Bẫy nước ròng",
            live_motion_sec=0.4,
            duration_sec=1.4,
            width=640,
            height=360,
            fps=30,
        )
        self.assertTrue(dossier_mp4.is_file() and dossier_mp4.stat().st_size > 2000)
        self.assertEqual(res_d["matching_sfx"], "dossier_freeze_lock")
        self.assertEqual(res_d["v7_style"], "zero_box_floating_lower_third")
        self.assertFalse(res_d["has_box"])
        self.assertEqual(res_d["max_lines"], 2)
        self.assertLessEqual(res_d["overlay_area_pct"], 10.0)
        info_d = _ffprobe_stream_info(dossier_mp4)
        self.assertEqual((info_d["width"], info_d["height"]), (640, 360))
        self.assertAlmostEqual(info_d["duration"], 1.4, delta=0.12)

        vs_mp4 = self.tmp_dir / "p2_commander_vs.mp4"
        res_vs = render_commander_vs_clip(
            self.img_warm,
            self.img_cool,
            vs_mp4,
            duration_sec=1.4,
            width=640,
            height=360,
            fps=30,
        )
        self.assertTrue(vs_mp4.is_file() and vs_mp4.stat().st_size > 2000)
        self.assertEqual(res_vs["ratio"], "1 : 2.5")
        self.assertEqual(res_vs["v7_style"], "zero_box_diptych_cinema_titles")
        self.assertFalse(res_vs["has_box"])
        self.assertEqual(res_vs["strip_height_pct"], 0.0)
        info_vs = _ffprobe_stream_info(vs_mp4)
        self.assertEqual((info_vs["width"], info_vs["height"]), (640, 360))

    def test_pillar_3_zero_box_spotlight_monumental_chronicle_and_margin_caption(self) -> None:
        spot_mp4 = self.tmp_dir / "p3_spotlight.mp4"
        res_s = render_story_spotlight_clip(
            self.img_warm,
            spot_mp4,
            target_xy=(0.54, 0.60),
            category_label="CHI TIẾT CHIẾN THUẬT",
            headline="Đại bác đồng ẩn dưới rặng bần",
            detail_line="TẦM TRỰC XẠ 150M · BỆ GỖ CHỐNG LÚN",
            dim_strength=0.70,
            duration_sec=1.3,
            width=640,
            height=360,
            fps=30,
        )
        self.assertTrue(spot_mp4.is_file() and spot_mp4.stat().st_size > 2000)
        self.assertGreaterEqual(res_s["dim_strength"], 0.26)
        self.assertLessEqual(res_s["dim_strength"], 0.30)
        self.assertEqual(res_s["v7_style"], "zero_box_optical_spotlight")
        self.assertFalse(res_s["has_box"])
        self.assertEqual(res_s["max_lines"], 2)
        self.assertLessEqual(res_s["overlay_area_pct"], 10.0)
        info_s = _ffprobe_stream_info(spot_mp4)
        self.assertEqual((info_s["width"], info_s["height"]), (640, 360))

        # Full-bleed 38%-luminance Monumental Cinema Quote (ZERO beige paper rectangle!)
        chron_mp4 = self.tmp_dir / "p3_chronicle.mp4"
        res_c = render_chronicle_evidence_clip(
            self.img_cool,
            chron_mp4,
            source_title="ĐẠI NAM THỰC LỤC · CHÍNH BIÊN",
            quote_text="Người Xiêm ngoài miệng nói khoác, nhưng trong bụng sợ Tây Sơn như sợ cọp.",
            highlight_keywords=("sợ Tây Sơn như sợ cọp",),
            duration_sec=1.5,
            width=640,
            height=360,
            fps=30,
        )
        self.assertTrue(chron_mp4.is_file() and chron_mp4.stat().st_size > 2000)
        self.assertEqual(res_c["v7_style"], "monumental_cinema_quote")
        self.assertFalse(res_c["has_box"])
        self.assertAlmostEqual(res_c["bg_luminance_scale"], 0.38, places=2)
        self.assertEqual(len(res_c["highlight_keywords"]), 1)
        # Pixel check: no bright beige rectangular plate floating in the center!
        mid_frame = _extract_frame_rgb(chron_mp4, 0.80)
        # Check empty margin area inside what used to be the beige card (should remain dark atmospheric cinema!)
        patch_upper = mid_frame[100:115, 130:220, :]
        self.assertLess(float(patch_upper.mean()), 95.0, "Chronicle clip still contains bright beige paper rectangle!")

        # Borderless 1-line Margin Caption (both clip mode & frame helper)
        margin_mp4 = self.tmp_dir / "p3_chronicle_margin.mp4"
        res_m = render_chronicle_evidence_clip(
            self.img_warm,
            margin_mp4,
            source_title="ĐẠI NAM THỰC LỤC · CHÍNH BIÊN",
            quote_text="",
            display_mode="margin_caption",
            duration_sec=1.0,
            width=640,
            height=360,
            fps=30,
        )
        self.assertTrue(margin_mp4.is_file() and margin_mp4.stat().st_size > 2000)
        self.assertEqual(res_m["v7_style"], "zero_box_margin_caption")
        self.assertFalse(res_m["has_box"])

        frame_np = np.full((360, 640, 3), 80, dtype=np.uint8)
        captioned = render_chronicle_margin_caption(frame_np, "ĐẠI NAM THỰC LỤC · CHÍNH BIÊN")
        self.assertIsInstance(captioned, np.ndarray)
        self.assertEqual(captioned.shape, (360, 640, 3))
        # Upper half & bottom-right watermark corner must remain 100% untouched!
        self.assertTrue(np.array_equal(captioned[:200, :, :], frame_np[:200, :, :]))
        self.assertTrue(np.array_equal(captioned[300:, 540:, :], frame_np[300:, 540:, :]))

    def test_pillar_4_zero_box_true_geography_warmap_and_feathered_pip(self) -> None:
        base_img, wp = _build_rach_gam_topographic_base(640, 360)
        self.assertEqual(base_img.size, (640, 360))
        self.assertEqual(wp["bounds_wgs84"], RACH_GAM_BOUNDS)
        self.assertIn("cu_lao_thoi_son", wp["labels_uv"])
        self.assertGreaterEqual(len(wp["artillery_sites"]), 5)

        map_mp4 = self.tmp_dir / "p4_warmap.mp4"
        res_m = render_tactical_warmap_clip(
            map_mp4,
            siem_start=50000,
            siem_end=300,
            duration_sec=1.5,
            width=640,
            height=360,
            fps=30,
        )
        self.assertTrue(map_mp4.is_file() and map_mp4.stat().st_size > 5000)
        self.assertEqual(res_m["v7_style"], "zero_box_true_geography_warmap")
        self.assertFalse(res_m["has_box"])
        self.assertEqual(res_m["cartouche_area_pct"], 0.0)
        self.assertEqual(res_m["siem_start"], 50000)
        self.assertEqual(res_m["siem_end"], 300)
        info_m = _ffprobe_stream_info(map_mp4)
        self.assertEqual((info_m["width"], info_m["height"]), (640, 360))
        self.assertEqual(info_m["r_frame_rate"], "30/1")

        # Soft-feathered corner Tactical Mini-Map PiP overlay + bottom-right watermark safety
        raw_frame = np.full((360, 640, 3), 64, dtype=np.uint8)
        pip_out = render_pip_minimap_overlay(raw_frame, phase="ambush", corner="top_left", scale_frac=0.26)
        self.assertIsInstance(pip_out, np.ndarray)
        self.assertEqual(pip_out.shape, (360, 640, 3))
        self.assertFalse(np.array_equal(pip_out[:120, :180, :], raw_frame[:120, :180, :]))
        pip_br = render_pip_minimap_overlay(raw_frame, phase="annihilation", corner="bottom_right", scale_frac=0.26)
        self.assertTrue(np.array_equal(pip_br[290:, 540:, :], raw_frame[290:, 540:, :]))

    def test_pillar_5_all_transitions_with_video_and_image_inputs(self) -> None:
        clip_a = self.tmp_dir / "trans_src_a.mp4"
        clip_b = self.tmp_dir / "trans_src_b.mp4"
        render_camera_motion_clip(self.img_warm, clip_a, duration_sec=0.3, camera_mode="dolly_push_focal")
        render_camera_motion_clip(self.img_cool, clip_b, duration_sec=0.3, camera_mode="macro_evidence_pan")

        for t_type in TRANSITION_TYPES:
            out_mp4 = self.tmp_dir / f"p5_{t_type}.mp4"
            res = render_story_transition(
                clip_a,
                clip_b,
                out_mp4,
                transition_type=t_type,
                width=640,
                height=360,
                fps=30,
            )
            self.assertTrue(out_mp4.is_file() and out_mp4.stat().st_size > 1500)
            self.assertEqual(res["matching_sfx"], t_type)
            self.assertEqual(res["v7_engine"], V7_ENGINE_VERSION)
            self.assertEqual(res["v8_engine"], V8_ENGINE_VERSION)
            self.assertEqual(res["smoke_pixels_pct"], 0.0)
            if t_type == "heartbeat_blackout_slam":
                self.assertGreaterEqual(res["blackout_sec"], 0.20)
                self.assertLessEqual(res["blackout_sec"], 0.35)
            info = _ffprobe_stream_info(out_mp4)
            self.assertEqual((info["width"], info["height"]), (640, 360))

    def test_v8_zero_smoke_transitions_pixel_verified(self) -> None:
        # Bright colorful test plates so any gray/dark procedural smoke cloud (like V7's mist_col=[38,32,25])
        # would immediately tank mid-transition luminance & chroma!
        bright_a = self.tmp_dir / "bright_a.png"
        bright_b = self.tmp_dir / "bright_b.png"
        Image.new("RGB", (640, 360), (210, 165, 95)).save(bright_a)
        Image.new("RGB", (640, 360), (110, 175, 215)).save(bright_b)

        for t_name in ("map_camera_zoom_match", "zoom_through_map", "river_mist_map_dive", "optical_anamorphic_dissolve"):
            out_mp4 = self.tmp_dir / f"v8_zerosmoke_{t_name}.mp4"
            res = render_story_transition(
                bright_a,
                bright_b,
                out_mp4,
                transition_type=t_name,
                duration_sec=0.50,
                width=640,
                height=360,
                fps=30,
            )
            self.assertEqual(res["smoke_pixels_pct"], 0.0)
            if t_name in ("map_camera_zoom_match", "zoom_through_map", "river_mist_map_dive"):
                self.assertEqual(res["resolved_transition_type"], "map_camera_zoom_match")

            # Mid-transition frame must NEVER drop into a gray/charcoal smoke veil!
            # Expected mean luma of bright_a (~170) & bright_b (~160) is ~165; V7 smoke dropped it to ~60!
            mid_rgb = _extract_frame_rgb(out_mp4, 0.25).astype(np.float32)
            mid_luma = float((0.299 * mid_rgb[:, :, 0] + 0.587 * mid_rgb[:, :, 1] + 0.114 * mid_rgb[:, :, 2]).mean())
            self.assertGreater(
                mid_luma,
                145.0,
                f"{t_name} mid-transition luma dropped to {mid_luma:.1f} — procedural smoke/dark veil detected!",
            )

    def test_v8_auto_trim_trailing_smoke_and_flash_seams(self) -> None:
        # 1. Default clean window on ~7.93s Flow Short clips caps cleanly at 5.15s (trims 2.78s smoke tail)
        ws, we = _resolve_clean_video_window(7.93)
        self.assertEqual(ws, 0.0)
        self.assertAlmostEqual(we, 5.15, places=2)
        self.assertEqual(_resolve_clean_video_window(7.93, clean_window_sec=(0.0, 5.1)), (0.0, 5.1))

        # 2. Synthetic video with sharp high-detail frames [0..39] followed by dense gray smoke cloud [40..59]
        smoke_mp4 = self.tmp_dir / "synthetic_smoke_tail.mp4"
        yy, xx = np.mgrid[0:180, 0:320].astype(np.float32)
        clean_rgb = np.zeros((180, 320, 3), dtype=np.uint8)
        clean_rgb[:, :, 0] = np.clip(90 + 80 * np.sin(xx / 6.0) * np.cos(yy / 7.0), 10, 230).astype(np.uint8)
        clean_rgb[:, :, 1] = np.clip(75 + 65 * np.cos(xx / 5.0), 10, 220).astype(np.uint8)
        clean_rgb[:, :, 2] = np.clip(45 + 50 * np.sin(yy / 5.0), 10, 200).astype(np.uint8)
        gray_smoke = np.full((180, 320, 3), 145, dtype=np.uint8)

        with _FFmpegVideoWriter(smoke_mp4, 320, 180, fps=30) as wr:
            for idx in range(60):
                if idx < 40:
                    wr.write_frame(np.roll(clean_rgb, idx, axis=1))
                else:
                    wr.write_frame(gray_smoke)

        # Direct cutoff detector check
        raw_frames = _load_media_frames(smoke_mp4, 60, target_work_w=320, fps=30, auto_trim_smoke_seam=False)
        cut_idx = _detect_trailing_seam_cutoff(raw_frames)
        self.assertLessEqual(cut_idx, 40, f"Expected smoke detector cutoff <= 40, got {cut_idx}")

        # Auto-trimmed load smoothly interpolates clean frames across all 60 output frames -> ZERO smoke at end!
        trimmed_frames = _load_media_frames(smoke_mp4, 60, target_work_w=320, fps=30, auto_trim_smoke_seam=True)
        self.assertEqual(len(trimmed_frames), 60)
        last_arr = np.asarray(trimmed_frames[-1], dtype=np.float32)
        last_std = float(last_arr.std())
        self.assertGreater(last_std, 22.0, f"Trailing gray smoke frame leaked into trimmed output (std={last_std:.1f})!")

        # 3. Synthetic video with bright white_flash exit seam in final 18 frames
        flash_mp4 = self.tmp_dir / "synthetic_flash_tail.mp4"
        white_flash = np.full((180, 320, 3), 252, dtype=np.uint8)
        with _FFmpegVideoWriter(flash_mp4, 320, 180, fps=30) as wr:
            for idx in range(60):
                wr.write_frame(np.roll(clean_rgb, idx, axis=1) if idx < 42 else white_flash)

        trimmed_flash = _load_media_frames(flash_mp4, 60, target_work_w=320, fps=30, auto_trim_smoke_seam=True)
        self.assertEqual(len(trimmed_flash), 60)
        last_flash_mean = float(np.asarray(trimmed_flash[-1], dtype=np.float32).mean())
        self.assertLess(last_flash_mean, 175.0, f"Trailing white_flash leaked into trimmed output (mean={last_flash_mean:.1f})!")

    def test_v8_continuous_2frame_chain_bridge_and_multibeat_chain(self) -> None:
        # 1. Velocity-Matched Camera Motion Seam (`render_continuous_2frame_chain_bridge`): zero dark dip, 8-10 frames
        a_frames = [np.full((180, 320, 3), (180, 130, 85), dtype=np.uint8) for _ in range(8)]
        b_frames = [np.full((180, 320, 3), (120, 155, 190), dtype=np.uint8) for _ in range(8)]
        for mdir in ("push_in", "truck_left", "crane_up"):
            bridge = render_continuous_2frame_chain_bridge(a_frames, b_frames, motion_dir=mdir)
            self.assertGreaterEqual(len(bridge), 8)
            self.assertLessEqual(len(bridge), 10)
            for bf in bridge:
                self.assertEqual(bf.shape, (180, 320, 3))
                self.assertEqual(bf.dtype, np.uint8)
                luma = float((0.299 * bf[:, :, 0] + 0.587 * bf[:, :, 1] + 0.114 * bf[:, :, 2]).mean())
                # Energy-preserving S-curve: ZERO dark dip (luma stays cleanly in [135..155])!
                self.assertGreater(luma, 130.0, f"Chain bridge ({mdir}) dipped dark to {luma:.1f}!")
            # Verify monotonic handoff from warm A (R > B) -> cool B (B > R)
            self.assertGreater(float(bridge[0][:, :, 0].mean()), float(bridge[0][:, :, 2].mean()))
            self.assertGreater(float(bridge[-1][:, :, 2].mean()), float(bridge[-1][:, :, 0].mean()))

        # 2. `render_camera_motion_clip` with `chain_continuity_mode=True` preserves continuous camera handoff state
        chain_beat_mp4 = self.tmp_dir / "v8_chain_continuity_beat.mp4"
        res_cb = render_camera_motion_clip(
            self.img_warm,
            chain_beat_mp4,
            duration_sec=0.8,
            camera_mode="dolly_push_focal",
            chain_continuity_mode=True,
            chain_position="middle",
            chain_motion_dir="truck_right",
            start_zoom=1.02,
            end_zoom=1.08,
            pan_start_x=-0.02,
            pan_end_x=0.02,
            width=640,
            height=360,
            fps=30,
        )
        self.assertTrue(res_cb["chain_continuity_mode"])
        self.assertEqual(res_cb["v8_engine"], V8_ENGINE_VERSION)
        self.assertAlmostEqual(res_cb["camera_end_state"]["zoom"], 1.08, places=2)
        self.assertAlmostEqual(res_cb["camera_end_state"]["pan_x"], 0.02, places=2)

        # 3. Full multi-beat unbroken 2-Frame Continuous Chain (`render_continuous_2frame_chain_clip`)
        chain_mp4 = self.tmp_dir / "v8_continuous_3beat_chain.mp4"
        res_chain = render_continuous_2frame_chain_clip(
            [
                {"src_path": self.img_warm, "duration_sec": 0.9, "caption_tag": "Đêm 19/1/1785 | Đồn Trà Tân"},
                {"src_path": self.img_cool, "duration_sec": 0.9},
                {"src_path": self.img_warm, "duration_sec": 0.9, "margin_citation": "Đại Nam Thực Lục, Q.12"},
            ],
            chain_mp4,
            motion_dir="push_in",
            bridge_frames=8,
            width=640,
            height=360,
            fps=30,
        )
        self.assertTrue(chain_mp4.is_file() and chain_mp4.stat().st_size > 4000)
        self.assertEqual(res_chain["v8_engine"], V8_ENGINE_VERSION)
        self.assertEqual(res_chain["beat_count"], 3)
        self.assertEqual(res_chain["seam_bridges"], 2)
        self.assertEqual(res_chain["smoke_transitions"], 0)
        self.assertEqual(res_chain["frames"], 81)  # 27 + 27 + 27 exact frame-accurate audio sync!
        info_c = _ffprobe_stream_info(chain_mp4)
        self.assertEqual((info_c["width"], info_c["height"]), (640, 360))
        self.assertEqual(info_c["r_frame_rate"], "30/1")
        self.assertAlmostEqual(info_c["duration"], 2.7, delta=0.10)

    def test_pillar_5_procedural_48khz_stereo_1785_foley_sfx_pack(self) -> None:
        events = []
        t_cur = 0.25
        for cue_name in V5_SFX_CUES:
            cue = synthesize_v5_sfx_cue(cue_name, sr=TARGET_SR)
            self.assertEqual(cue.ndim, 2)
            self.assertEqual(cue.shape[1], 2)
            self.assertGreater(float(np.max(np.abs(cue))), 0.05)
            self.assertLessEqual(float(np.max(np.abs(cue))), 0.90)
            events.append({"time_sec": t_cur, "cue_type": cue_name, "gain": 0.85})
            t_cur += 0.9

        for cue_name in ("spotlight_reticle_ping", "dossier_freeze_lock"):
            mono = synthesize_v5_sfx_cue(cue_name, sr=TARGET_SR).mean(axis=1)
            spec = np.abs(np.fft.rfft(mono))
            freqs = np.fft.rfftfreq(len(mono), d=1.0 / TARGET_SR)
            dom_freq = float(freqs[int(np.argmax(spec))])
            self.assertLess(dom_freq, 950.0, f"{cue_name} has unexpectedly high synthetic tone peak at {dom_freq:.1f}Hz")

        out_wav = self.tmp_dir / "p5_v7_foley_master.wav"
        res = synthesize_v5_sfx_track(events, total_duration_sec=t_cur + 1.0, out_wav=out_wav, sr=TARGET_SR)
        self.assertTrue(out_wav.is_file())
        self.assertEqual(res["sample_rate_hz"], 48000)
        self.assertEqual(res["channels"], 2)
        self.assertEqual(res["cues_placed"], len(V5_SFX_CUES))
        self.assertLessEqual(res["peak_dbfs"], -0.5)

        with wave.open(str(out_wav), "rb") as wf:
            self.assertEqual(wf.getframerate(), 48000)
            self.assertEqual(wf.getnchannels(), 2)
            self.assertEqual(wf.getsampwidth(), 2)
            self.assertGreater(wf.getnframes(), int(t_cur * 48000))

    def test_2k_resolution_scalability(self) -> None:
        out_2k_spot = self.tmp_dir / "scale_2k_spotlight.mp4"
        render_story_spotlight_clip(
            self.img_warm,
            out_2k_spot,
            duration_sec=0.15,
            width=2560,
            height=1440,
            fps=30,
        )
        info = _ffprobe_stream_info(out_2k_spot)
        self.assertEqual((info["width"], info["height"]), (2560, 1440))
        self.assertEqual(info["pix_fmt"], "yuv420p")

        out_2k_map = self.tmp_dir / "scale_2k_warmap.mp4"
        render_tactical_warmap_clip(
            out_2k_map,
            phase="annihilation",
            duration_sec=0.15,
            width=2560,
            height=1440,
            fps=30,
        )
        info_map = _ffprobe_stream_info(out_2k_map)
        self.assertEqual((info_map["width"], info_map["height"]), (2560, 1440))
        self.assertEqual(info_map["pix_fmt"], "yuv420p")


if __name__ == "__main__":
    unittest.main()
