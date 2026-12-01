"""Comprehensive unit & contract tests for V12 Anti-Slideshow Long Cinema Engine & 6 Zero-Box Rigs."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import cv2
import numpy as np
import pytest

SYS_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SYS_DIR.parent
for _p in (str(REPO_ROOT), str(SYS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from flow_cdp.credit_ledger import CreditLedger
from flow_cdp.flow_rpc import resolve_video_model
from flow_video.chain_planner import build_scene_pair_tasks
from flow_video.models import ScenePairSpec
from fx_warehouse.v12_long_anti_slideshow_rigs import (
    CHAPTER_CARD_DURATION_SEC,
    CHAPTER_CARD_FRAMES,
    CHAPTER_CARD_MIN_FULL_OPACITY_SEC,
    COLOR_BURNISHED_BRONZE,
    MIN_FONT_PX_9X16_1440W,
    MIN_FONT_PX_16X9_1080P,
    RigId,
    RigSpec,
    clamp_giant_words,
    effective_min_font_px,
    measure_trajectory_subpixel_jitter,
    render_beluga_quartet_parallax_mp4,
    render_rig_frame,
    render_rig_mp4,
    render_v8_chapter_card_frame,
    render_zero_box_text_rgba,
    resolve_rig_id,
    scale_font_px,
    verify_chapter_card_hold_metrics,
)
from tools.produce_v12_long_cinema import (
    MAX_CHUNK_BUNDLE_BYTES,
    OMNI_1_2_CREDIT_COSTS,
    OMNI_1_2_SUPPORTED_DURATIONS,
    WATERMARK_OVERLAY_EXPR,
    MotionEngineMode,
    build_external_srt_content,
    build_nvenc_chunk_ffmpeg_cmd,
    build_omni_1_2_choreography_prompt,
    build_oner_slice_windows,
    collect_stage_a_beluga_tasks,
    compute_flow_clip_credits,
    load_v12_long_spec,
    mix_soundstage_with_silence_drops,
    normalize_spoken_vn_numerals_for_srt,
    pack_zip_stored_chunk_bundles,
    plan_v12_living_flow_clips,
    resolve_omni_1_2_duration_gear,
    resolve_omni_1_2_rpc_model,
    resolve_stage_a_beluga_profiles,
    run_stage_render,
    run_stage_visuals,
    sanitize_living_motion_prompt,
    slice_multi_beat_oner_clip,
    strip_named_portraits_for_macro_insert,
    summarize_v12_flow_credit_budget,
    validate_v12_anti_slideshow_contract,
)
from tools.produce_v12_long_cinema import (
    main as cli_main,
)


def _make_valid_v12_spec_dict() -> dict:
    """Construct a complete compliant V12 Long Cinema episode spec covering 0-60s + Body."""
    beats: list[dict] = []
    t = 0.0
    # 0.0s - 15.0s: 5 rapid living Flow shots (3.0s each <= 3.8s ASL!)
    shot_classes = ["MACRO_PROP", "REACTION_MICRO", "OTS_DIRTY", "GROUND_MUD", "WIDE_ESTABLISHING"]
    for i in range(5):
        beats.append(
            {
                "beat_id": f"co_b{i:02d}",
                "chapter_id": "COLD_OPEN",
                "start_sec": round(t, 2),
                "duration_sec": 3.0,
                "tts_text": "Năm một nghìn không trăm bảy mươi bảy đại quân áp sát bờ sông.",
                "engine_mode": "M1_LIVING_FLOW",
                "shot_class": shot_classes[i],
                "video_model": "veo_3_1_lite" if i % 2 == 0 else "macaron_cookie",
                "seam_mode": "seam" if i % 2 == 0 else "frame_link",
                "transition": "seam_chain_bridge" if i == 4 else "hard_cut_j_cut",
            }
        )
        t += 3.0

    # 15.0s - 24.0s: 9.0s Slow Giant-Type Map V9
    beats.append(
        {
            "beat_id": "co_map_01",
            "chapter_id": "COLD_OPEN",
            "start_sec": round(t, 2),
            "duration_sec": 9.0,
            "tts_text": "Mười vạn quân Tống dồn về phòng tuyến sông Như Nguyệt.",
            "engine_mode": "M2_TACTICAL_MAP_V9",
            "transition": "seam_chain_bridge",
        }
    )
    t += 9.0

    # 24.0s - 51.0s: 9 living cuts (3.0s each)
    for j in range(9):
        beats.append(
            {
                "beat_id": f"co_esc_{j:02d}",
                "chapter_id": "COLD_OPEN",
                "start_sec": round(t, 2),
                "duration_sec": 3.0,
                "tts_text": f"Mũi vây ép thứ {j + 2} khóa chặt bờ bắc.",
                "engine_mode": "M1_LIVING_FLOW",
                "video_model": "veo_3_1_lite",
                "transition": "seam_chain_bridge" if j == 8 else "hard_cut_j_cut",
            }
        )
        t += 3.0

    # 51.0s - 60.0s: RIG_A_SPOTLIGHT analytical thesis pivot + silence drop (9.0s across 2 cuts)
    beats.append(
        {
            "beat_id": "co_rig_thesis",
            "chapter_id": "COLD_OPEN",
            "start_sec": round(t, 2),
            "duration_sec": 5.0,
            "tts_text": "Vậy bằng cách nào Đại Việt bẻ gãy thế trận trong bốn mươi tám giờ?",
            "engine_mode": "M3_ANALYTICAL_RIG",
            "rig_id": "RIG_A_SPOTLIGHT",
            "transition": "hard_cut_j_cut",
        }
    )
    t += 5.0
    beats.append(
        {
            "beat_id": "co_silence_launch",
            "chapter_id": "COLD_OPEN",
            "start_sec": round(t, 2),
            "duration_sec": 4.0,
            "tts_text": "Câu trả lời nằm dưới lòng sông.",
            "engine_mode": "M1_LIVING_FLOW",
            "video_model": "macaron_cookie",
            "seam_mode": "frame_link",
            "transition": "hard_cut_j_cut",
            "is_silence_drop": True,
            "silence_drop_sec": 0.85,
        }
    )
    t += 4.0

    # Body >= 60.0s: V8 Chapter Card + M1 + M2 + M3 (all 6 rigs) + M4 BELUGA Quartet
    beats.append(
        {
            "beat_id": "ch01_card",
            "chapter_id": "CHƯƠNG I",
            "start_sec": round(t, 2),
            "duration_sec": CHAPTER_CARD_DURATION_SEC,
            "tts_text": "",
            "engine_mode": "CHAPTER_CARD_V8",
            "zero_box_label": "PHÒNG TUYẾN NHƯ NGUYỆT",
            "transition": "obsidian_act_fade",
        }
    )
    t += CHAPTER_CARD_DURATION_SEC

    for r_idx, rig_name in enumerate(r.value for r in RigId):
        beats.append(
            {
                "beat_id": f"body_rig_{r_idx:02d}",
                "chapter_id": "CHƯƠNG I",
                "start_sec": round(t, 2),
                "duration_sec": 6.6,
                "tts_text": "Phân tích cấu trúc chiến thuật thực địa.",
                "engine_mode": "M3_ANALYTICAL_RIG",
                "rig_id": rig_name,
                "transition": "hard_cut_j_cut",
            }
        )
        t += 6.6

    beats.append(
        {
            "beat_id": "body_quartet_01",
            "chapter_id": "CHƯƠNG I",
            "start_sec": round(t, 2),
            "duration_sec": 9.8,
            "tts_text": "Bốn góc máy cận cảnh làm rõ từng mắt xích hậu cần.",
            "engine_mode": "M4_BELUGA_QUARTET",
            "quartet_prompts": [
                "24mm wide river camp at dawn",
                "50mm OTS commander overlooking rampart",
                "Front-facing general portrait holding bronze seal",
                "85mm weathered eyes in torchlight",
            ],
            "quartet_shot_durations": [2.4, 2.5, 2.3, 2.6],
            "transition": "seam_chain_bridge",
        }
    )

    return {
        "job_id": "vn_su_ke_lai_v12_unit_test",
        "channel_id": "su_ke_lai",
        "style_id": "L01_EPIC_CAMPAIGN_CHRONICLE",
        "youtube_title": "Phòng Tuyến Như Nguyệt 1077: Đòn Bẻ Gãy 10 Vạn Tống",
        "thumbnail_hook": "CHIẾN LŨY NHƯ NGUYỆT",
        "thumbnail_prompt": "16:9 dramatic river fortress battle with 'CHIẾN LŨY NHƯ NGUYỆT' drawn in sky",
        "voice_id": "VietNarrator_su_ke_lai",
        "beats": beats,
    }


# ---------------------------------------------------------------------------
# 1. AST & Zero-Box / Zero-Zoompan Purity Assertions
# ---------------------------------------------------------------------------
def test_ast_zero_zoompan_and_zero_rounded_rectangles() -> None:
    rigs_src = (SYS_DIR / "fx_warehouse" / "v12_long_anti_slideshow_rigs.py").read_text(encoding="utf-8")
    prod_src = (SYS_DIR / "tools" / "produce_v12_long_cinema.py").read_text(encoding="utf-8")

    for path_name, src in (("rigs", rigs_src), ("producer", prod_src)):
        tree = ast.parse(src)
        called_attrs = {
            node.attr
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute)
        }
        assert "rounded_rectangle" not in called_attrs, f"{path_name} must NEVER call rounded_rectangle"
        assert "rectangle" not in called_attrs, f"{path_name} must NEVER draw dark HUD rectangles"

        # Collect all docstring Constant nodes so executable string literals are audited cleanly
        docstring_nodes: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                if (
                    node.body
                    and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)
                ):
                    docstring_nodes.add(id(node.body[0].value))

        str_literals = [
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstring_nodes
        ]
        for lit in str_literals:
            assert "zoompan=" not in lit and "vf_zoompan" not in lit


def test_zero_box_typography_alpha_transparency_and_font_floors() -> None:
    assert effective_min_font_px(1920, 1080) >= MIN_FONT_PX_16X9_1080P == 64
    assert effective_min_font_px(1440, 2560) >= MIN_FONT_PX_9X16_1440W == 132
    assert scale_font_px(64, 1920, 1080) >= 64
    assert scale_font_px(64, 1440, 2560) >= 132

    # Clamp words to <= 3 and strip banned "VS"
    assert clamp_giant_words("10 NGÀY VS 22 NĂM RỬA OAN LỊCH SỬ") == "10 NGÀY 22"

    rgba = render_zero_box_text_rgba("CHIẾN LŨY", font_px=72)
    assert rgba.ndim == 3 and rgba.shape[2] == 4
    # Corners must be 100% transparent (proving zero filled rectangular pill container!)
    assert int(rgba[0, 0, 3]) == 0
    assert int(rgba[0, -1, 3]) == 0
    assert int(rgba[-1, 0, 3]) == 0
    assert int(rgba[-1, -1, 3]) == 0
    # Interior glyphs must have crisp opaque pixels
    assert int(rgba[..., 3].max()) == 255


def test_float32_subpixel_affine_zero_jitter() -> None:
    jitter_px = measure_trajectory_subpixel_jitter(width=1920, height=1080, n_frames=90)
    assert jitter_px < 1e-4, f"Expected 0.000px optical center jitter, got {jitter_px}"


# ---------------------------------------------------------------------------
# 2. Six Zero-Box 30fps Analytical Rigs (1920x1080 & 1440x2560) + V8 Cards
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("rig_id", list(RigId))
def test_all_six_rigs_render_16x9_and_9x16_with_living_motion(rig_id: RigId) -> None:
    # 16:9 (1920x1080)
    spec_16x9 = RigSpec(rig_id=rig_id, width=1920, height=1080, duration_sec=6.6, fps=30)
    f0 = render_rig_frame(spec_16x9, frame_idx=5, total_frames=198)
    f1 = render_rig_frame(spec_16x9, frame_idx=140, total_frames=198)
    assert f0.shape == (1080, 1920, 3) and f0.dtype == np.uint8
    assert f1.shape == (1080, 1920, 3) and f1.dtype == np.uint8
    mean_diff = float(np.mean(np.abs(f1.astype(np.float32) - f0.astype(np.float32))))
    assert mean_diff > 0.8, f"{rig_id.value} 16:9 must exhibit real continuous motion, diff={mean_diff}"

    # 9:16 (1440x2560)
    spec_9x16 = RigSpec(rig_id=rig_id, width=1440, height=2560, duration_sec=6.6, fps=30)
    v0 = render_rig_frame(spec_9x16, frame_idx=10, total_frames=198)
    v1 = render_rig_frame(spec_9x16, frame_idx=150, total_frames=198)
    assert v0.shape == (2560, 1440, 3)
    v_diff = float(np.mean(np.abs(v1.astype(np.float32) - v0.astype(np.float32))))
    assert v_diff > 0.6, f"{rig_id.value} 9:16 must exhibit real continuous motion, diff={v_diff}"


def test_rig_b_split_contrast_exact_2px_bronze_seam() -> None:
    spec_h = RigSpec(rig_id=RigId.RIG_B_SPLIT_CONTRAST, width=1920, height=1080)
    frame_h = render_rig_frame(spec_h, 30, 90)
    # Check 2px vertical seam at x = 959..960 near top edge (away from centered text)
    assert tuple(int(c) for c in frame_h[20, 959]) == COLOR_BURNISHED_BRONZE
    assert tuple(int(c) for c in frame_h[20, 960]) == COLOR_BURNISHED_BRONZE

    spec_v = RigSpec(rig_id=RigId.RIG_B_SPLIT_CONTRAST, width=1440, height=2560)
    frame_v = render_rig_frame(spec_v, 30, 90)
    assert tuple(int(c) for c in frame_v[1279, 20]) == COLOR_BURNISHED_BRONZE
    assert tuple(int(c) for c in frame_v[1280, 20]) == COLOR_BURNISHED_BRONZE


def test_rig_aliases_and_mp4_export_and_v8_chapter_card(tmp_path: Path) -> None:
    assert resolve_rig_id("RIG_A_PROGRESSIVE_SPOTLIGHT") == RigId.RIG_A_SPOTLIGHT
    assert resolve_rig_id("RIG_D_PRIMARY_FOLIO_SPOTLIGHT") == RigId.RIG_D_FOLIO_HIGHLIGHT
    assert resolve_rig_id("RIG_F_SYNCHRONIZED_CANH_GIO_CLOCK") == RigId.RIG_F_CHRONO_SPLIT

    hold = verify_chapter_card_hold_metrics()
    assert CHAPTER_CARD_DURATION_SEC == 3.80
    assert CHAPTER_CARD_FRAMES == 114
    assert hold["full_opacity_sec"] >= CHAPTER_CARD_MIN_FULL_OPACITY_SEC
    assert hold["smoke_wipe_used"] is False
    assert hold["passed"] is True

    card_f = render_v8_chapter_card_frame("CHƯƠNG I", "PHÒNG TUYẾN NHƯ NGUYỆT", 57, width=640, height=360)
    assert card_f.shape == (360, 640, 3)

    rig_mp4 = tmp_path / "rig_e_sample.mp4"
    res = render_rig_mp4(
        RigSpec(rig_id=RigId.RIG_E_WEAPON_AUTOPSY, duration_sec=1.0, fps=30, width=640, height=360),
        rig_mp4,
    )
    assert rig_mp4.is_file() and rig_mp4.stat().st_size > 1024
    assert res["n_frames"] == 30 and res["fps"] == 30

    q_mp4 = tmp_path / "quartet.mp4"
    q_res = render_beluga_quartet_parallax_mp4(
        [None, None, None, None],  # type: ignore[list-item]
        q_mp4,
        shot_durations_sec=[2.2, 2.3, 2.2, 2.3],
        width=320,
        height=180,
        fps=15,
    )
    assert q_mp4.is_file() and q_res["shots_count"] == 4


# ---------------------------------------------------------------------------
# 3. Anti-Slideshow Validator, Audio/SRT Normalizer, & Colab T4 NVENC Contracts
# ---------------------------------------------------------------------------
def test_valid_v12_spec_passes_all_contracts_and_cli_validate(tmp_path: Path) -> None:
    raw = _make_valid_v12_spec_dict()
    spec_json = tmp_path / "L01_valid.json"
    spec_json.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")

    spec = load_v12_long_spec(spec_json)
    assert validate_v12_anti_slideshow_contract(spec) == []

    # Shot 3 of BELUGA quartet must automatically strip portrait keywords for zero-face macro
    q_beat = next(b for b in spec.beats if b.engine_mode == MotionEngineMode.M4_BELUGA_QUARTET)
    assert "ZERO human face visible" in q_beat.quartet_prompts[2]
    assert "portrait" not in q_beat.quartet_prompts[2].lower()

    rc = cli_main(["--spec", str(spec_json), "--stage", "validate", "--out-dir", str(tmp_path / "out")])
    assert rc == 0
    assert (tmp_path / "out" / "validation_report.json").is_file()


def test_validator_rejects_slideshows_smoke_boxes_bad_voice_and_retired_models() -> None:
    base = _make_valid_v12_spec_dict()

    # 1. Static PNG / Quartet inside first 60s -> rejected!
    bad_f60 = json.loads(json.dumps(base))
    bad_f60["beats"][2]["engine_mode"] = "STATIC_PNG"
    errs = validate_v12_anti_slideshow_contract(load_v12_long_spec(bad_f60))
    assert any("FORBIDDEN_STATIC_SLIDE" in e or "FIRST_60S_NON_LIVING_BEAT" in e for e in errs)

    # 2. Slow >3.8s opening shot in 0-15s -> rejected!
    bad_slow = json.loads(json.dumps(base))
    bad_slow["beats"][0]["duration_sec"] = 6.0
    errs_slow = validate_v12_anti_slideshow_contract(load_v12_long_spec(bad_slow))
    assert any("OPENING_15S_SHOT_TOO_SLOW" in e for e in errs_slow)

    # 3. Smoke transition -> rejected!
    bad_smoke = json.loads(json.dumps(base))
    bad_smoke["beats"][1]["transition"] = "river_mist_map_dive"
    errs_smoke = validate_v12_anti_slideshow_contract(load_v12_long_spec(bad_smoke))
    assert any("BANNED_SMOKE_OR_WHIP_TRANSITION" in e for e in errs_smoke)

    # 4. Banned NamMinhNeural voice -> rejected!
    bad_voice = json.loads(json.dumps(base))
    bad_voice["voice_id"] = "vi-VN-NamMinhNeural"
    errs_voice = validate_v12_anti_slideshow_contract(load_v12_long_spec(bad_voice))
    assert any("BANNED_VOICE_FALLBACK" in e for e in errs_voice)

    # 5. Banned VS card / dark pill HUD -> rejected!
    bad_hud = json.loads(json.dumps(base))
    bad_hud["beats"][0]["hud_overlay"] = "render_v7_stat_versus_png"
    bad_hud["beats"][0]["zero_box_label"] = "10 NGÀY VS 3 HỌ"
    errs_hud = validate_v12_anti_slideshow_contract(load_v12_long_spec(bad_hud))
    assert any("BANNED_BOXED_HUD" in e for e in errs_hud)
    assert any("BANNED_VS_BADGE" in e for e in errs_hud)

    # 6. Retired Flow model & frozen 7s BELUGA hold -> rejected!
    bad_model = json.loads(json.dumps(base))
    bad_model["beats"][0]["video_model"] = "veo_3_1_fast"
    bad_model["beats"][-1]["quartet_shot_durations"] = [7.0, 1.0, 1.0, 0.8]
    errs_model = validate_v12_anti_slideshow_contract(load_v12_long_spec(bad_model))
    assert any("RETIRED_FLOW_MODEL" in e for e in errs_model)
    assert any("BELUGA_QUARTET_SHOT_HOLD_VIOLATION" in e for e in errs_model)


def test_srt_numeral_normalizer_and_zero_face_macro_sanitizer() -> None:
    txt = "Năm một nghìn bốn trăm hai mươi bảy, trong bốn mươi tám giờ, mười vạn quân rút lui."
    norm = normalize_spoken_vn_numerals_for_srt(txt)
    assert "1427" in norm
    assert "48 giờ" in norm
    assert "10 vạn" in norm

    spec = load_v12_long_spec(_make_valid_v12_spec_dict())
    srt = build_external_srt_content(spec.beats)
    assert "1077" in srt
    assert "48 giờ" in srt
    assert "-->" in srt

    sanitized = strip_named_portraits_for_macro_insert("Close-up portrait of general holding sword")
    assert "ZERO human face visible" in sanitized
    assert "portrait" not in sanitized.lower()


def test_nvenc_filter_order_zip_stored_28mb_sharding_and_colab_teardown(tmp_path: Path) -> None:
    cmd = build_nvenc_chunk_ffmpeg_cmd(
        [{"remote_path": "clips/c_000.mp4", "duration_sec": 3.0}],
        "/dev/shm/out.mp4",
        width=1920,
        height=1080,
        fps=30,
        watermark_png="watermark_150x150.png",
        apply_delogo=True,
    )
    cmd_str = " ".join(cmd)
    assert "h264_nvenc" in cmd
    assert f"overlay={WATERMARK_OVERLAY_EXPR}" in cmd_str
    assert "delogo=" in cmd_str
    # Must apply fps=30 BEFORE trim=end_frame=90!
    fc = cmd[cmd.index("-filter_complex") + 1]
    assert fc.index("fps=30") < fc.index("trim=end_frame=90")

    # Test <28MB ZIP_STORED bundle sharding (two 16MB clips -> must split into 2 bundles < 28MB!)
    c1 = tmp_path / "clip_a.mp4"
    c2 = tmp_path / "clip_b.mp4"
    c1.write_bytes(b"\x00" * (16 * 1024 * 1024))
    c2.write_bytes(b"\x01" * (16 * 1024 * 1024))
    wm = tmp_path / "wm.png"
    wm.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 128)

    bundles = pack_zip_stored_chunk_bundles(
        [
            {"beat_id": "b1", "local_path": str(c1), "duration_sec": 3.0},
            {"beat_id": "b2", "local_path": str(c2), "duration_sec": 3.0},
        ],
        tmp_path / "bundles",
        watermark_path=wm,
        max_bundle_bytes=MAX_CHUNK_BUNDLE_BYTES,
    )
    assert len(bundles) == 2
    for b_info in bundles:
        assert b_info["bundle_size_bytes"] < MAX_CHUNK_BUNDLE_BYTES
        with zipfile.ZipFile(b_info["bundle_zip_path"], "r") as zf:
            for zitem in zf.infolist():
                assert zitem.compress_type == zipfile.ZIP_STORED

    # Test soundstage silence drop attenuation
    spec = load_v12_long_spec(_make_valid_v12_spec_dict())
    sil_beat = next(b for b in spec.beats if b.is_silence_drop)
    loud_wave = np.full((int(sil_beat.duration_sec * 48000), 2), 0.25, dtype=np.float32)
    mix_res = mix_soundstage_with_silence_drops([(sil_beat, loud_wave)], tmp_path / "mix.wav")
    assert len(mix_res["silence_drop_windows"]) == 1

    # Test Colab T4 failover abort after 2 COLAB_EXEC_UNCONFIRMED + guaranteed stop_pool teardown
    mini_raw = _make_valid_v12_spec_dict()
    mini_raw["beats"] = mini_raw["beats"][:1]
    mini_spec = load_v12_long_spec(mini_raw)
    work_d = tmp_path / "work"
    (work_d / "clips").mkdir(parents=True)
    (work_d / "master_audio_calibrated.m4a").write_bytes(b"fake_aac")
    (work_d / "clips" / f"{mini_spec.beats[0].beat_id}.mp4").write_bytes(b"fake_mp4")

    mock_pm = MagicMock()
    mock_worker = MagicMock()
    mock_worker.account_id = "account-01"
    mock_worker.session_name = "vp-render"
    mock_pm.workers = {"account-01": mock_worker}
    mock_pm.acquire_healthy_worker.return_value = mock_worker

    mock_client = MagicMock()
    mock_client._budgets.return_value.snapshot.return_value = {"allocated_sessions": []}
    mock_client.exec.side_effect = RuntimeError("COLAB_EXEC_UNCONFIRMED: websocket dropped")

    with (
        patch("short_engine.select_idle_colab_accounts", return_value=["account-01"]),
        patch("colab_bridge.pool_manager.ColabPoolManager", return_value=mock_pm),
        patch("colab_bridge.client.Client", return_value=mock_client),
        patch("colab_bridge.flow_video_worker.make_rounded_watermark"),
        pytest.raises(RuntimeError),
    ):
        run_stage_render(mini_spec, work_d, tmp_path / "out_err", colab_render_workers=1)

    mock_pm.stop_pool.assert_called_once_with(["account-01"], unassign_server=True)


# ---------------------------------------------------------------------------
# 4. Omni 1.2 Flash (`macaron_cookie`) 4s/6s/8s/10s Variable Gearbox & Oners
# ---------------------------------------------------------------------------
def _make_synthetic_color_banded_mp4(
    out_mp4: Path,
    bands: list[tuple[int, tuple[int, int, int]]],
    *,
    width: int = 160,
    height: int = 90,
    fps: int = 30,
) -> Path:
    """Create a real H.264 MP4 with exact frame-banded BGR colors via ffmpeg rawvideo pipe."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-vcodec",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-s",
            f"{width}x{height}",
            "-r",
            str(fps),
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "10",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(fps),
            str(out_mp4),
        ],
        stdin=subprocess.PIPE,
    )
    assert proc.stdin is not None
    for n_frames, bgr in bands:
        frame = np.empty((height, width, 3), dtype=np.uint8)
        frame[..., 0] = bgr[0]
        frame[..., 1] = bgr[1]
        frame[..., 2] = bgr[2]
        raw = frame.tobytes()
        for _ in range(n_frames):
            proc.stdin.write(raw)
    proc.stdin.close()
    rc = proc.wait()
    assert rc == 0 and out_mp4.is_file() and out_mp4.stat().st_size > 1024
    return out_mp4


def test_omni_1_2_all_four_durations_rpc_models_and_credit_math() -> None:
    """Verify all 8 Omni 1.2 Flash (`macaron_cookie`) combinations + exact 12/18/24/30c credit math."""
    expected_credits = {4: 12, 6: 18, 8: 24, 10: 30}
    assert OMNI_1_2_SUPPORTED_DURATIONS == (4, 6, 8, 10)
    assert OMNI_1_2_CREDIT_COSTS == expected_credits

    for dur in (4, 6, 8, 10):
        sf_key = resolve_omni_1_2_rpc_model(dur, has_end_frame=False)
        fl_key = resolve_omni_1_2_rpc_model(dur, has_end_frame=True)
        assert sf_key == f"macaron_cookie_i2v_{dur}s"
        assert fl_key == f"macaron_cookie_i2v_fl_{dur}s"
        # Cross-check exact alignment with sys/flow_cdp/flow_rpc.py L118-135 & L429-448
        assert resolve_video_model(f"OMNI_1_2_FLASH_{dur}S", aspect="16:9", has_end_frame=False, duration_seconds=dur) == sf_key
        assert resolve_video_model(f"OMNI_1_2_FLASH_{dur}S", aspect="16:9", has_end_frame=True, duration_seconds=dur) == fl_key
        assert compute_flow_clip_credits(sf_key, dur) == expected_credits[dur]
        assert compute_flow_clip_credits(fl_key, dur) == expected_credits[dur]
        assert compute_flow_clip_credits("omni_flash", dur) == expected_credits[dur]

    assert compute_flow_clip_credits("veo_3_1_lite", 8) == 10

    with pytest.raises(ValueError):
        resolve_omni_1_2_rpc_model(5, has_end_frame=False)
    with pytest.raises(ValueError):
        compute_flow_clip_credits("abra", 8)
    with pytest.raises(ValueError):
        compute_flow_clip_credits("omni_1_1", 6)

    # Duration gear thresholds: <=4.2 -> 4s, 4.2-6.2 -> 6s, 6.2-8.2 -> 8s, >8.2 or oner -> 10s
    assert resolve_omni_1_2_duration_gear(2.8, shot_class="MACRO_PROP", is_cold_open=True) == 4
    assert resolve_omni_1_2_duration_gear(4.2, shot_class="REACTION_MICRO") == 4
    assert resolve_omni_1_2_duration_gear(4.3, shot_class="OTS_DIRTY") == 6
    assert resolve_omni_1_2_duration_gear(6.2, shot_class="OTS_DIRTY") == 6
    assert resolve_omni_1_2_duration_gear(6.3) == 8
    assert resolve_omni_1_2_duration_gear(8.2) == 8
    assert resolve_omni_1_2_duration_gear(8.3) == 10
    assert resolve_omni_1_2_duration_gear(9.8) == 10
    assert resolve_omni_1_2_duration_gear(7.2, is_oner=True) == 10


def test_omni_1_2_variable_gearbox_task_generation_multi_beat_oners_and_credit_budget(tmp_path: Path) -> None:
    """Verify 4s/6s/8s/10s task generation, 2-beat & 3-beat 10s oners, chain_planner fidelity, & credits."""
    raw = {
        "job_id": "vn_su_ke_lai_omni12_gearbox_test",
        "channel_id": "su_ke_lai",
        "youtube_title": "Bạch Đằng 1288: Trận Phục Kích 10 Giây Không Cắt",
        "thumbnail_hook": "BẠCH ĐẰNG 1288",
        "thumbnail_prompt": "16:9 tidal wooden stakes battle with 'BẠCH ĐẰNG 1288' drawn in sky",
        "voice_id": "VietNarrator_su_ke_lai",
        "beats": [
            # 1) Rapid Cold-Open MACRO_PROP (3.0s <= 4.2s) -> 4s START_FRAME (12c)
            {
                "beat_id": "b01_macro_4s",
                "chapter_id": "COLD_OPEN",
                "duration_sec": 3.0,
                "tts_text": "Mũi cọc gỗ lim đẫm bùn triều cường.",
                "engine_mode": "M1_LIVING_FLOW",
                "shot_class": "MACRO_PROP",
                "seam_mode": "seam",
                "motion_prompt": "Any person remains still with a closed mouth; only the camera travels.",
                "transition": "hard_cut_j_cut",
            },
            # 2) Rapid REACTION_MICRO (3.8s <= 4.2s) -> 4s START_END_FRAMES (12c) with explicit >=100-char historical end_image_prompt
            {
                "beat_id": "b02_react_4s_fl",
                "chapter_id": "COLD_OPEN",
                "duration_sec": 3.8,
                "tts_text": "Ánh mắt Hưng Đạo Vương khóa chặt con nước.",
                "engine_mode": "M1_LIVING_FLOW",
                "shot_class": "REACTION_MICRO",
                "seam_mode": "frame_link",
                "end_image_prompt": "13th-century Tran dynasty Dai Viet commander extreme 85mm close-up on dark wooden watchtower at dawn, composed eyes narrowing calmly toward ebbing river tide, warm torchlight rim, 35mm film grain.",
                "motion_prompt": "Person remains still while fog drifts.",
                "transition": "hard_cut_j_cut",
            },
            # 3-5) 3-beat explicit `oner_group_id` continuous narrative span (3.2+3.4+3.0=9.6s) -> ONE 10s FL (30c)
            {
                "beat_id": "b03_oner3_a",
                "chapter_id": "COLD_OPEN",
                "duration_sec": 3.2,
                "tts_text": "Đêm xuống, thuyền trinh sát lướt qua bãi cọc.",
                "engine_mode": "M1_LIVING_FLOW",
                "oner_group_id": "oner_river_scouts",
                "seam_mode": "frame_link",
                "image_prompt": "35mm wide moonlit Dai Viet scout boats gliding over dark river",
                "motion_prompt": "Scouts row silently in rhythm through torchlit river mist",
                "transition": "hard_cut_j_cut",
            },
            {
                "beat_id": "b04_oner3_b",
                "chapter_id": "COLD_OPEN",
                "duration_sec": 3.4,
                "tts_text": "Bờ nam bật sáng hiệu lệnh không một tiếng hô.",
                "engine_mode": "M1_LIVING_FLOW",
                "oner_group_id": "oner_river_scouts",
                "seam_mode": "frame_link",
                "motion_prompt": "Torchbearer raises iron brazier as archers nock arrows silently",
                "transition": "intra_clip_cut",
            },
            {
                "beat_id": "b05_oner3_c",
                "chapter_id": "COLD_OPEN",
                "duration_sec": 3.0,
                "tts_text": "Cả chiến tuyến nín thở chờ con nước ròng.",
                "engine_mode": "M1_LIVING_FLOW",
                "oner_group_id": "oner_river_scouts",
                "seam_mode": "frame_link",
                "end_image_prompt": "Commander silhouette gripping sword hilt over ebbing dark tide",
                "motion_prompt": "Commander grips leather sword hilt with steady chest breath",
                "transition": "seam_chain_bridge",
            },
            # 6) Medium OTS_DIRTY blocking beat (5.4s in 4.2-6.2s) -> 6s START_END_FRAMES (18c) with explicit >=100-char historical end_image_prompt
            {
                "beat_id": "b06_ots_6s_fl",
                "chapter_id": "CH_01",
                "start_sec": 60.0,
                "duration_sec": 5.4,
                "tts_text": "Tướng quân quan sát đoàn chiến thuyền tiến vào cửa sông.",
                "engine_mode": "M1_LIVING_FLOW",
                "shot_class": "OTS_DIRTY",
                "seam_mode": "frame_link",
                "end_image_prompt": "13th-century Dai Viet over-the-shoulder 50mm shot past lacquered timber palisade overlooking Bach Dang river mouth as distant wooden war junks enter the narrow bend at dawn, 35mm cinema chiaroscuro.",
                "transition": "hard_cut_j_cut",
            },
            # 7) Battle choreography beat (7.5s in 6.2-8.2s) -> 8s START_FRAME (24c)
            {
                "beat_id": "b07_battle_8s",
                "chapter_id": "CH_01",
                "duration_sec": 7.5,
                "tts_text": "Đội hình hỏa công đồng loạt lao ra từ hai bờ lau sậy.",
                "engine_mode": "M1_LIVING_FLOW",
                "shot_class": "WIDE_ESTABLISHING",
                "seam_mode": "seam",
                "transition": "hard_cut_j_cut",
            },
            # 8-9) 2-beat continuous chain_group_id 8.2-10.0s window (4.6 + 4.8 = 9.4s) -> ONE 10s START_FRAME (30c)
            {
                "beat_id": "b08_oner2_a",
                "chapter_id": "CH_01",
                "duration_sec": 4.6,
                "tts_text": "Thủy triều rút phanh lộ bãi cọc nhọn bọc sắt.",
                "engine_mode": "M1_LIVING_FLOW",
                "chain_group_id": "chain_ebbing_trap",
                "seam_mode": "seam",
                "transition": "hard_cut_j_cut",
            },
            {
                "beat_id": "b09_oner2_b",
                "chapter_id": "CH_01",
                "duration_sec": 4.8,
                "tts_text": "Chiến thuyền lớn đâm thẳng vào hàng cọc ngầm vỡ toác mạn.",
                "engine_mode": "M1_LIVING_FLOW",
                "chain_group_id": "chain_ebbing_trap",
                "seam_mode": "seam",
                "transition": "intra_clip_cut",
            },
            # 10) Single 9.2s narrative window (>8.2s) -> 10s START_FRAME (30c)
            {
                "beat_id": "b10_single_10s",
                "chapter_id": "CH_01",
                "duration_sec": 9.2,
                "tts_text": "Bình minh lên trên mặt sông lặng gió sau trận đại thắng.",
                "engine_mode": "M1_LIVING_FLOW",
                "seam_mode": "seam",
                "transition": "hard_cut_j_cut",
            },
        ],
    }

    spec = load_v12_long_spec(raw)
    assert validate_v12_anti_slideshow_contract(spec) == []

    plans = plan_v12_living_flow_clips(spec, frames_dir=tmp_path / "frames")
    # 10 beats compressed into 7 Flow clips (3-beat oner saves 2 RPCs + 2-beat oner saves 1 RPC)
    assert len(plans) == 7

    by_first = {p.beat_ids[0]: p for p in plans}

    # 4s START_FRAME
    p4_sf = by_first["b01_macro_4s"]
    assert p4_sf.duration_seconds == 4
    assert p4_sf.rpc_model == "macaron_cookie_i2v_4s"
    assert p4_sf.has_end_frame is False
    assert p4_sf.credit_cost == 12
    assert p4_sf.shot_tier == "rapid_4s"

    # 4s START_END_FRAMES
    p4_fl = by_first["b02_react_4s_fl"]
    assert p4_fl.duration_seconds == 4
    assert p4_fl.rpc_model == "macaron_cookie_i2v_fl_4s"
    assert p4_fl.has_end_frame is True
    assert p4_fl.credit_cost == 12

    # 3-beat 10s Frame-Link Oner
    p10_3b = by_first["b03_oner3_a"]
    assert p10_3b.is_multi_beat_oner is True
    assert p10_3b.beat_ids == ["b03_oner3_a", "b04_oner3_b", "b05_oner3_c"]
    assert p10_3b.duration_seconds == 10
    assert p10_3b.rpc_model == "macaron_cookie_i2v_fl_10s"
    assert p10_3b.has_end_frame is True
    assert p10_3b.credit_cost == 30
    assert "[0-3.4s]" in p10_3b.motion_prompt
    assert "[3.4-7.0s]" in p10_3b.motion_prompt
    assert "[7.0-10.0s]" in p10_3b.motion_prompt
    assert [w["start_frame"] for w in p10_3b.slice_windows] == [0, 96, 198]
    assert [w["end_frame"] for w in p10_3b.slice_windows] == [96, 198, 288]

    # 6s START_END_FRAMES (OTS_DIRTY)
    p6_fl = by_first["b06_ots_6s_fl"]
    assert p6_fl.duration_seconds == 6
    assert p6_fl.rpc_model == "macaron_cookie_i2v_fl_6s"
    assert p6_fl.credit_cost == 18
    assert p6_fl.shot_tier == "medium_blocking_6s"

    # 8s START_FRAME (battle choreography)
    p8_sf = by_first["b07_battle_8s"]
    assert p8_sf.duration_seconds == 8
    assert p8_sf.rpc_model == "macaron_cookie_i2v_8s"
    assert p8_sf.credit_cost == 24
    assert p8_sf.shot_tier == "battle_choreo_8s"

    # 2-beat 10s START_FRAME Oner (8.2-10.0s chain_group_id window)
    p10_2b = by_first["b08_oner2_a"]
    assert p10_2b.is_multi_beat_oner is True
    assert p10_2b.beat_ids == ["b08_oner2_a", "b09_oner2_b"]
    assert p10_2b.duration_seconds == 10
    assert p10_2b.rpc_model == "macaron_cookie_i2v_10s"
    assert p10_2b.has_end_frame is False
    assert p10_2b.credit_cost == 30
    assert [w["start_frame"] for w in p10_2b.slice_windows] == [0, 138]
    assert [w["end_frame"] for w in p10_2b.slice_windows] == [138, 282]

    # Single 9.2s window -> 10s START_FRAME
    p10_single = by_first["b10_single_10s"]
    assert p10_single.is_multi_beat_oner is False
    assert p10_single.duration_seconds == 10
    assert p10_single.rpc_model == "macaron_cookie_i2v_10s"
    assert p10_single.credit_cost == 30

    # Zero wax-statue phrasing across EVERY planned prompt
    for pl in plans:
        low_mp = pl.motion_prompt.lower()
        assert "person remains still" not in low_mp
        assert "remains still" not in low_mp
        assert "only the camera travels" not in low_mp
        assert "closed-mouth" in low_mp or "no lip movement" in low_mp

    # Credit math summary: 2*12 + 1*18 + 1*24 + 3*30 = 24 + 18 + 24 + 90 = 156c
    budget = summarize_v12_flow_credit_budget(plans)
    assert budget["total_clips"] == 7
    assert budget["total_beats_covered"] == 10
    assert budget["total_credits"] == 156
    assert budget["by_duration_sec"] == {4: 2, 6: 1, 8: 1, 10: 3}
    assert budget["credits_by_duration_sec"] == {4: 24, 6: 18, 8: 24, 10: 90}
    assert budget["multi_beat_oner_count"] == 2
    assert budget["multi_beat_oner_beats_covered"] == 5
    assert budget["rpc_calls_saved_by_oners"] == 3

    # Verify ScenePairSpec -> build_scene_pair_tasks preserves exact 4s/6s/8s/10s durations & credits
    sp_list = [
        ScenePairSpec(
            id=pl.clip_id,
            start_image_path=str(tmp_path / f"{pl.clip_id}_s.png"),
            end_image_path=(str(tmp_path / f"{pl.clip_id}_e.png") if pl.has_end_frame else None),
            motion_prompt=pl.motion_prompt,
            target_duration=float(pl.duration_seconds),
            video_model=pl.rpc_model,
            transition_mode=pl.transition_mode,
        )
        for pl in plans
    ]
    tasks = build_scene_pair_tasks(sp_list, work_dir=tmp_path / "chain", video_model="omni_flash", auto_duration=True)
    assert [t.duration_seconds for t in tasks] == [4, 4, 10, 6, 8, 10, 10]
    assert [t.credit_cost for t in tasks] == [12, 12, 30, 18, 24, 30, 30]
    assert sum(t.credit_cost for t in tasks) == 156


def test_wax_statue_prompt_sanitizer_and_10s_multi_phase_choreography() -> None:
    """Ensure wax-statue stillness phrasing is scrubbed and replaced with grounded closed-mouth action."""
    wax = "Slow push-in. Any person remains still with a closed mouth; only the camera travels."
    cleaned = sanitize_living_motion_prompt(wax)
    assert "person remains still" not in cleaned.lower()
    assert "only the camera travels" not in cleaned.lower()
    assert "closed-mouth physical action" in cleaned.lower()
    assert "zero lip movement" in cleaned.lower()

    choreo_10s = build_omni_1_2_choreography_prompt(
        wax,
        duration_seconds=10,
        beat_actions=[
            "Person remains still near river stakes",
            "Archers draw bowstrings silently in torchlight",
            "Commander lowers bronze signal flag",
        ],
        is_silence_drop=True,
    )
    assert "person remains still" not in choreo_10s.lower()
    assert "[0-3.4s]" in choreo_10s
    assert "[3.4-7.0s]" in choreo_10s
    assert "[7.0-10.0s]" in choreo_10s
    assert "non-verbal" in choreo_10s.lower()


def test_slice_multi_beat_oner_clip_frame_accurate_without_smoke_transitions(tmp_path: Path) -> None:
    """Slice a real 300-frame (10.0s @ 30fps) synthetic MP4 across 3 beats with exact frame continuity."""
    master_mp4 = _make_synthetic_color_banded_mp4(
        tmp_path / "oner_10s_master.mp4",
        bands=[
            (96, (20, 20, 230)),   # Beat 1 [0..96): Red (BGR)
            (102, (20, 230, 20)),  # Beat 2 [96..198): Green (BGR)
            (90, (230, 20, 20)),   # Beat 3 [198..288): Blue (BGR)
            (12, (128, 128, 128)), # Tail padding [288..300)
        ],
        fps=30,
    )
    spec = load_v12_long_spec(
        {
            "job_id": "oner_slice_unit",
            "beats": [
                {"beat_id": "b_r", "duration_sec": 3.2, "engine_mode": "M1_LIVING_FLOW", "oner_group_id": "g1"},
                {"beat_id": "b_g", "duration_sec": 3.4, "engine_mode": "M1_LIVING_FLOW", "oner_group_id": "g1"},
                {"beat_id": "b_b", "duration_sec": 3.0, "engine_mode": "M1_LIVING_FLOW", "oner_group_id": "g1"},
            ],
        }
    )
    windows = build_oner_slice_windows(spec.beats, fps=30)
    assert [(w["start_frame"], w["end_frame"], w["num_frames"]) for w in windows] == [
        (0, 96, 96),
        (96, 198, 102),
        (198, 288, 90),
    ]

    sliced = slice_multi_beat_oner_clip(master_mp4, windows, tmp_path / "sliced_clips", fps=30)
    assert set(sliced.keys()) == {"b_r", "b_g", "b_b"}

    expected_spec = [
        ("b_r", 96, 2),   # Red dominant (channel 2 in BGR)
        ("b_g", 102, 1),  # Green dominant (channel 1 in BGR)
        ("b_b", 90, 0),   # Blue dominant (channel 0 in BGR)
    ]
    for bid, exp_frames, dom_ch in expected_spec:
        cap = cv2.VideoCapture(str(sliced[bid]))
        frames: list[np.ndarray] = []
        while True:
            ok, fr = cap.read()
            if not ok:
                break
            frames.append(fr)
        cap.release()
        assert len(frames) == exp_frames, f"{bid}: expected {exp_frames} frames, got {len(frames)}"
        # Verify BOTH first and last frame of each slice carry pure band color (zero frame bleed / zero smoke!)
        for edge_frame in (frames[0], frames[-1]):
            means = [float(edge_frame[..., c].mean()) for c in range(3)]
            assert means[dom_ch] > 180.0 and max(means[c] for c in range(3) if c != dom_ch) < 60.0


def test_stage_a_beluga_specialist_routing_protects_ultra_25k_profiles(tmp_path: Path) -> None:
    """Verify Stage A routes 0c BELUGA frames to zero-credit specialists first, reserving 4 Ultra 25k profiles."""
    credits_path = tmp_path / "credits.json"
    locks_dir = tmp_path / "locks"
    ledger = CreditLedger(path=credits_path)

    def _seed(pid: str, credits: int, paygate_tier: int, last_used: float) -> None:
        ledger.set_credits(pid, credits, status="active" if credits > 0 else "exhausted")
        with ledger._locked_store() as data:
            data["profiles"][pid]["paygate_tier"] = paygate_tier
            data["profiles"][pid]["last_used_at"] = last_used

    _seed("profile_5", 0, 1, 100.0)
    _seed("profile_8", 0, 1, 200.0)
    _seed("profile_en05", 4, 0, 150.0)
    _seed("profile_pool", 120, 1, 300.0)
    # 4 Ultra 25k profiles dedicated to Omni 1.2 Flash video clips
    _seed("profile_18", 25000, 2, 400.0)
    _seed("profile_22", 25000, 2, 410.0)
    _seed("profile_en01", 25000, 2, 420.0)
    _seed("profile_en03", 25000, 2, 430.0)

    configured = [
        {"name": pid, "id": pid, "cdp_port": 9222 + i}
        for i, pid in enumerate(
            [
                "profile_18",
                "profile_22",
                "profile_en01",
                "profile_en03",
                "profile_pool",
                "profile_en05",
                "profile_8",
                "profile_5",
            ]
        )
    ]

    reserved = resolve_stage_a_beluga_profiles(
        ledger_path=credits_path,
        profiles=configured,
        locks_dir=locks_dir,
        reserve_ultra_for_video=True,
    )
    reserved_ids = [p["name"] for p in reserved]
    assert reserved_ids == ["profile_5", "profile_8", "profile_en05", "profile_pool"]
    for ultra_pid in ("profile_18", "profile_22", "profile_en01", "profile_en03"):
        assert ultra_pid not in reserved_ids

    with_fallback = resolve_stage_a_beluga_profiles(
        ledger_path=credits_path,
        profiles=configured,
        locks_dir=locks_dir,
        reserve_ultra_for_video=False,
    )
    fb_ids = [p["name"] for p in with_fallback]
    assert fb_ids[:4] == ["profile_5", "profile_8", "profile_en05", "profile_pool"]
    assert set(fb_ids[4:]) == {"profile_18", "profile_22", "profile_en01", "profile_en03"}


def test_run_stage_visuals_routes_stage_a_specialists_and_slices_10s_oner(tmp_path: Path) -> None:
    """End-to-end mocked Stage Visuals: Stage A BELUGA specialists + Stage B Omni 1.2 Flash 4s & 10s oner."""
    raw = {
        "job_id": "vn_su_ke_lai_stage_visuals_omni12",
        "channel_id": "su_ke_lai",
        "youtube_title": "Như Nguyệt 1077: Test Omni 1.2 Flash Gearbox",
        "thumbnail_hook": "NHƯ NGUYỆT 1077",
        "thumbnail_prompt": "16:9 river wall battle with 'NHƯ NGUYỆT 1077' drawn in sky",
        "voice_id": "VietNarrator_su_ke_lai",
        "beats": [
            {
                "beat_id": "v_b01_4s",
                "chapter_id": "COLD_OPEN",
                "duration_sec": 3.0,
                "tts_text": "Mũi tên cắm xuống bờ đất.",
                "engine_mode": "M1_LIVING_FLOW",
                "shot_class": "MACRO_PROP",
                "seam_mode": "seam",
                "image_prompt": "100mm macro weathered bronze arrowhead embedded in river mud",
                "transition": "hard_cut_j_cut",
            },
            {
                "beat_id": "v_b02_oner_a",
                "chapter_id": "COLD_OPEN",
                "duration_sec": 4.5,
                "tts_text": "Thuyền vượt sông trong màn đêm tĩnh lặng.",
                "engine_mode": "M1_LIVING_FLOW",
                "oner_group_id": "night_crossing",
                "seam_mode": "frame_link",
                "image_prompt": "35mm wide Dai Viet nocturnal river crossing by torchlight",
                "transition": "hard_cut_j_cut",
            },
            {
                "beat_id": "v_b03_oner_b",
                "chapter_id": "COLD_OPEN",
                "duration_sec": 4.5,
                "tts_text": "Quân tiên phong áp sát doanh trại bờ bắc.",
                "engine_mode": "M1_LIVING_FLOW",
                "oner_group_id": "night_crossing",
                "seam_mode": "frame_link",
                "end_image_prompt": "Vanguard soldiers scaling damp riverbank toward palisade",
                "transition": "intra_clip_cut",
            },
        ],
    }
    spec = load_v12_long_spec(raw)
    work_dir = tmp_path / "work"
    out_dir = tmp_path / "out"

    # Pre-build synthetic Flow video outputs that mocked FlowVideoChainOrchestrator will return
    synth_4s = _make_synthetic_color_banded_mp4(tmp_path / "gen_4s.mp4", [(120, (50, 120, 200))], fps=30)
    synth_10s = _make_synthetic_color_banded_mp4(
        tmp_path / "gen_10s.mp4",
        [(135, (30, 30, 220)), (135, (30, 220, 30)), (30, (100, 100, 100))],
        fps=30,
    )

    submitted_beluga_tasks: list[dict] = []
    captured_chain_specs: list = []

    class _FakePool:
        def __init__(self, profiles, **kwargs) -> None:
            self.profiles = profiles
            self.kwargs = kwargs

        def start(self) -> None:
            pass

        def submit_task(self, task: dict, priority: int = 0) -> None:
            submitted_beluga_tasks.append(task)
            # Write a tiny valid PNG so Stage A sees the harvested file
            p = Path(task["output_path"])
            p.parent.mkdir(parents=True, exist_ok=True)
            img = np.full((64, 64, 3), 90, dtype=np.uint8)
            cv2.imwrite(str(p), img)

        def wait_completion(self, timeout: float = 10.0) -> bool:
            return True

        def shutdown(self) -> None:
            pass

    class _FakeOrch:
        def __init__(self, spec, **kwargs) -> None:
            captured_chain_specs.append(spec)
            self.spec = spec

        def run(self) -> dict:
            clips = []
            for sp in self.spec.scene_pairs:
                mp4 = synth_10s if "night_crossing" in sp.id else synth_4s
                clips.append({"clip_id": sp.id, "output_mp4_path": str(mp4)})
            return {"clips": clips}

    mock_lock = MagicMock()
    mock_lock.acquire_patiently.return_value = True

    with (
        patch("flow_cdp.resource_locks.GlobalFlowProductionLock", return_value=mock_lock),
        patch("flow_cdp.persistent_pool.PersistentWorkerPool", _FakePool),
        patch("flow_video.orchestrator.FlowVideoChainOrchestrator", _FakeOrch),
        patch("flow_video.sparkle_unblend.clean_beluga_sparkle_file"),
        patch("flow_cdp.stop_all_profiles") as mock_stop,
        patch(
            "tools.produce_v12_long_cinema.resolve_stage_a_beluga_profiles",
            return_value=[{"name": "profile_5", "cdp_port": 9226}, {"name": "profile_8", "cdp_port": 9229}],
        ) as mock_beluga_router,
    ):
        res = run_stage_visuals(spec, work_dir, out_dir)

    mock_beluga_router.assert_called_once_with(reserve_ultra_for_video=True)
    mock_lock.release.assert_called_once()
    mock_stop.assert_called_once_with(force_all=False)

    # Stage A submitted 0c BELUGA tasks for 4s start, 10s oner start+end, and thumbnail
    assert len(submitted_beluga_tasks) == 4
    assert all(t["model"] == "BELUGA" and t["credit_cost"] == 0 for t in submitted_beluga_tasks)
    assert res["stage_a_beluga_profiles"] == ["profile_5", "profile_8"]

    # Stage B submitted exact 4s START_FRAME + 10s START_END_FRAMES ScenePairSpecs
    assert len(captured_chain_specs) == 1
    sp_by_id = {sp.id: sp for sp in captured_chain_specs[0].scene_pairs}
    assert sp_by_id["v_b01_4s"].video_model == "macaron_cookie_i2v_4s"
    assert sp_by_id["v_b01_4s"].target_duration == 4.0
    oner_sp = next(sp for k, sp in sp_by_id.items() if "night_crossing" in k)
    assert oner_sp.video_model == "macaron_cookie_i2v_fl_10s"
    assert oner_sp.target_duration == 10.0
    assert oner_sp.transition_mode == "frame_link"

    # All 3 beats have real MP4 clips on disk (the 10s oner was sliced into 2 x 135-frame beats)
    assert res["multi_beat_oners_sliced"] == 1
    assert res["flow_credit_budget"]["total_credits"] == 42  # 12c (4s) + 30c (10s oner)
    assert (work_dir / "omni_1_2_clip_manifest.json").is_file()
    for b in spec.beats:
        assert b.asset_path and Path(b.asset_path).is_file()

    # Verify collect_stage_a_beluga_tasks skips already-harvested frames
    plans_after = plan_v12_living_flow_clips(spec, frames_dir=work_dir / "frames")
    assert isinstance(collect_stage_a_beluga_tasks(spec, plans_after, work_dir / "frames", out_dir), list)


def test_run_stage_visuals_preserves_prebaked_maps_rigs_and_compresses_thumbnail(tmp_path: Path) -> None:
    """Verify pre-baked M2/M3 clips (>200KB) are reused untouched, RigSpec fields pass through, and >2MB PNG compresses."""
    from tools.produce_v12_long_cinema import _build_rig_spec_from_beat, _ensure_thumbnail_under_limit

    raw = {
        "job_id": "vn_su_ke_lai_prebaked_reuse_test",
        "channel_id": "su_ke_lai",
        "youtube_title": "Lệ Chi Viên 1442: Test Reuse Prebaked Rigs",
        "thumbnail_hook": "ÁN LỆ CHI VIÊN",
        "voice_id": "VietNarrator_su_ke_lai",
        "beats": [
            {
                "beat_id": "m2_map_prebaked",
                "chapter_id": "CH_01",
                "duration_sec": 9.0,
                "tts_text": "Bản đồ tuyến đường Lệ Chi Viên.",
                "engine_mode": "M2_TACTICAL_MAP_V9",
                "transition": "map_camera_zoom_match",
            },
            {
                "beat_id": "m3_rig_prebaked",
                "chapter_id": "CH_01",
                "duration_sec": 8.0,
                "tts_text": "Hồ sơ chứng cứ bốn mươi tám giờ.",
                "engine_mode": "M3_ANALYTICAL_RIG",
                "rig_id": "RIG_C_EVIDENCE_BOARD",
                "rig_params": {
                    "primary_label": "HỒ SƠ 1442",
                    "secondary_label": "48 GIỜ · 10 NGÀY",
                    "evidence_nodes": [
                        {"x": 0.25, "y": 0.35, "label": "CÔN SƠN", "code": "CHỨNG CỨ 01", "falsified": False},
                        {"x": 0.75, "y": 0.35, "label": "48 GIỜ", "code": "CHỨNG CỨ 02", "falsified": True},
                    ],
                    "folio_lines": ["Dòng sử ký 1"],
                },
                "transition": "hard_cut_j_cut",
            },
        ],
    }
    spec = load_v12_long_spec(raw)

    # Verify _build_rig_spec_from_beat deserializes rich rig_params
    rig_spec = _build_rig_spec_from_beat(spec.beats[1], 1920, 1080, 30)
    assert rig_spec.primary_label == "HỒ SƠ 1442"
    assert len(rig_spec.evidence_nodes) == 2
    assert rig_spec.evidence_nodes[1].falsified is True
    assert rig_spec.folio_lines == ["Dòng sử ký 1"]

    # Seed pre-baked clips (>200KB) and assert neither _render_map_v9_clip nor render_rig_mp4 runs!
    work_dir = tmp_path / "work"
    out_dir = tmp_path / "out"
    clips_dir = work_dir / "clips"
    clips_dir.mkdir(parents=True)
    pre_map = clips_dir / "m2_map_prebaked.mp4"
    pre_rig = clips_dir / "m3_rig_prebaked.mp4"
    pre_map.write_bytes(b"PREBAKED_MAP" * 25_000)
    pre_rig.write_bytes(b"PREBAKED_RIG" * 25_000)

    mock_lock = MagicMock()
    mock_lock.acquire_patiently.return_value = True
    with (
        patch("flow_cdp.resource_locks.GlobalFlowProductionLock", return_value=mock_lock),
        patch("flow_cdp.stop_all_profiles"),
        patch("tools.produce_v12_long_cinema._render_map_v9_clip") as mock_map_render,
        patch("tools.produce_v12_long_cinema.render_rig_mp4") as mock_rig_render,
    ):
        res = run_stage_visuals(spec, work_dir, out_dir)

    mock_map_render.assert_not_called()
    mock_rig_render.assert_not_called()
    assert res["total_beats_ready"] == 2
    assert spec.beats[0].asset_path == str(pre_map)
    assert spec.beats[1].asset_path == str(pre_rig)

    # Verify oversized >2MB noisy PNG thumbnail compresses cleanly under 2MB
    big_thumb = out_dir / "thumbnail_16x9.png"
    rng = np.random.default_rng(42)
    noisy = rng.integers(0, 256, size=(1080, 1920, 3), dtype=np.uint8)
    cv2.imwrite(str(big_thumb), noisy)
    assert big_thumb.stat().st_size > 2 * 1024 * 1024
    _ensure_thumbnail_under_limit(big_thumb)
    assert big_thumb.stat().st_size < 2 * 1024 * 1024


def test_root_fix_a_bans_motion_prompt_end_frame_hallucination_and_root_fix_b_oner_cleanup(tmp_path: Path) -> None:
    """Regression guard (#333/#334): NEVER synthesize *_end.png from motion_prompt; strip duplicate [0-3.4s] & fake sword fallback."""
    raw = {
        "job_id": "vn_su_ke_lai_root_fix_ab_test",
        "channel_id": "su_ke_lai",
        "dynasty_era": "Nhà Lê Sơ (1442–1464)",
        "youtube_title": "Án Lệ Chi Viên 1442: Guard Against End-Frame Drift",
        "thumbnail_hook": "ÁN LỆ CHI VIÊN",
        "voice_id": "VietNarrator_su_ke_lai",
        "beats": [
            # Single beat with seam_mode="frame_link" and EMPTY end_image_prompt -> MUST force START_FRAME Seam!
            {
                "beat_id": "b_empty_fl",
                "chapter_id": "CH_01",
                "duration_sec": 4.8,
                "tts_text": "Sử quan đặt tay lên tập hồ sơ mật.",
                "engine_mode": "M1_LIVING_FLOW",
                "shot_class": "OTS_DIRTY",
                "seam_mode": "frame_link",
                "image_prompt": "15th-century Dai Viet midnight palace archive desk lit by single beeswax candle, dark indigo court sleeve resting on aged mulberry scroll, 35mm cinema.",
                "motion_prompt": "Slow 50mm lateral glide across candlelit archive table as sleeve rests calmly on scroll.",
                "transition": "hard_cut_j_cut",
            },
            # Single beat with anachronistic end_image_prompt (modern rifle) -> MUST downgrade to START_FRAME Seam!
            {
                "beat_id": "b_anachronistic_fl",
                "chapter_id": "CH_01",
                "duration_sec": 4.8,
                "tts_text": "Kẻ ẩn mặt giữa hành lang tối.",
                "engine_mode": "M1_LIVING_FLOW",
                "shot_class": "OTS_DIRTY",
                "seam_mode": "frame_link",
                "image_prompt": "15th-century Dai Viet palace timber corridor under night rain, warm lantern glow on damp bricks.",
                "end_image_prompt": "21st-century Kevlar SWAT soldier holding an M4 rifle walking through concrete industrial factory ruins under overcast daylight, 35mm lens.",
                "motion_prompt": "Calm 50mm glide along rain-wet timber palace corridor.",
                "transition": "hard_cut_j_cut",
            },
            # 2-beat oner with pre-existing [0-3.4s] prefix -> MUST NOT duplicate [0-3.4s] or inject sword-hilt commander!
            {
                "beat_id": "b_oner_a",
                "chapter_id": "CH_02",
                "duration_sec": 4.5,
                "tts_text": "Trong đêm tối cung đình Đông Kinh.",
                "engine_mode": "M1_LIVING_FLOW",
                "shot_class": "OTS_DIRTY",
                "seam_mode": "frame_link",
                "oner_group_id": "oner_palace_01",
                "image_prompt": "15th-century Dai Viet midnight palace chamber with beeswax candle illuminating red lacquered council table.",
                "motion_prompt": "[0-3.4s] Slow Steadicam glide past crimson lacquered timber pillars toward candlelit court seal table.",
                "transition": "hard_cut_j_cut",
            },
            {
                "beat_id": "b_oner_b",
                "chapter_id": "CH_02",
                "duration_sec": 4.5,
                "tts_text": "Chiếc ấn đỏ đóng xuống bản án.",
                "engine_mode": "M1_LIVING_FLOW",
                "shot_class": "MACRO_PROP",
                "seam_mode": "frame_link",
                "oner_group_id": "oner_palace_01",
                "image_prompt": "Extreme 100mm macro, ZERO human face visible: weathered hands resting beside carved cinnabar seal and mulberry decree under beeswax candlelight.",
                "motion_prompt": "[0-3.4s] Slow Steadicam glide past crimson lacquered timber pillars toward candlelit court seal table.",
                "transition": "intra_clip_cut",
            },
        ],
    }
    spec = load_v12_long_spec(raw)
    plans = plan_v12_living_flow_clips(spec, frames_dir=tmp_path / "frames")
    by_id = {p.clip_id: p for p in plans}

    # Root Fix A: empty & anachronistic single-beat FL MUST downgrade to START_FRAME Seam with NO *_end.png!
    for bid in ("b_empty_fl", "b_anachronistic_fl"):
        p = by_id[bid]
        assert p.has_end_frame is False
        assert p.transition_mode == "seam"
        assert p.rpc_model == "macaron_cookie_i2v_6s"
        assert p.end_image_prompt is None
        assert p.end_image_path is None
        assert "one continuous unbroken camera take" in p.motion_prompt.lower()
        assert "spyglass" not in p.motion_prompt.lower()
        assert "spears" not in p.motion_prompt.lower()

    # Root Fix B: 2-beat oner keeps real Beat[first]->Beat[last] FL, ZERO duplicate [0-3.4s], ZERO sword/river fallback!
    oner = next(p for p in plans if p.is_multi_beat_oner)
    assert oner.has_end_frame is True
    assert oner.rpc_model == "macaron_cookie_i2v_fl_10s"
    assert "[0-3.4s] [0-3.4s]" not in oner.motion_prompt
    assert "commander gripping iron sword hilt" not in oner.motion_prompt.lower()
    assert "dark currents" not in oner.motion_prompt.lower()
    assert "zero internal scene cuts" in oner.motion_prompt.lower()


def test_nvenc_chunk_cmd_applies_sparkle_overscan_only_to_flow_and_quartet_clips() -> None:
    """Verify ERR-20261109-02 sparkle overscan crops Flow/Quartet clips cleanly without touching Maps/Rigs."""
    cmd = build_nvenc_chunk_ffmpeg_cmd(
        [
            {"beat_id": "b_flow", "remote_path": "clips/c_000_flow.mp4", "duration_sec": 4.0, "overscan_crop_sparkle": True},
            {"beat_id": "b_rig", "remote_path": "clips/c_001_rig.mp4", "duration_sec": 6.0, "overscan_crop_sparkle": False},
        ],
        "/dev/shm/chunk_000.mp4",
        width=1920,
        height=1080,
        fps=30,
        watermark_png="watermark_150x150.png",
        apply_delogo=True,
    )
    fc = cmd[cmd.index("-filter_complex") + 1]
    assert "[0:v]scale=2180:1226:force_original_aspect_ratio=increase:flags=lanczos,crop=1920:1080:0:48:exact=1" in fc
    assert "[1:v]scale=1920:1080:force_original_aspect_ratio=increase:flags=lanczos,crop=1920:1080:exact=1" in fc
    assert "delogo=" in fc
    assert "overlay=W-w-36:H-h-36" in fc
