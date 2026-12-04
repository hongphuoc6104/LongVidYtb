"""Tests for V14 High-ROI Max-Flow Short, Anti-Monotone Storytelling, Audio/LUT Upgrades & Bugfixes."""
from __future__ import annotations

import ast
import math
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
SYS_DIR = REPO_ROOT / "sys"
if str(SYS_DIR) not in sys.path:
    sys.path.insert(0, str(SYS_DIR))


def test_v4_scaffold_v14_fixes_and_smart_max_flow_fields() -> None:
    from short_engine.archetype_packs import build_v4_short_spec_scaffold
    from short_engine.storytelling_gate import audit_short_storytelling_cadence

    spec = build_v4_short_spec_scaffold(
        "su_ke_lai",
        "Trận đánh quyết định thay đổi cục diện phương Nam",
        format_profile="viral_fast_loop_short",
        visual_mode="smart_max_flow",
    )
    assert spec["visual_mode"] == "smart_max_flow"
    beats = spec["beats"]
    assert len(beats) >= 6

    delivery_modes: set[str] = set()
    by_id = {b["beat_id"]: b for b in beats}
    for idx, beat in enumerate(beats):
        assert beat["beat_index"] == idx
        assert isinstance(beat.get("prompt"), str) and beat["prompt"].strip()
        assert beat.get("lighting_key")
        assert "seam_mode" not in beat
        if beat.get("delivery_mode"):
            delivery_modes.add(beat["delivery_mode"])
        if beat.get("video_mode") == "frame_link" and beat.get("end_beat_id"):
            target = by_id[beat["end_beat_id"]]
            assert target["visual_source"] == "flow_video"
            assert target["lighting_key"] == beat["lighting_key"]

    assert len(delivery_modes) >= 3
    gate = audit_short_storytelling_cadence(spec)
    assert gate["passed"], f"Scaffold failed anti-monotone cadence gate: {gate}"


def test_smart_max_flow_classification_and_3_ingredient_refs(tmp_path: Path) -> None:
    from short_engine.flow_stage import (
        VALID_VISUAL_MODES,
        _resolve_beat_ingredient_refs,
        classify_hybrid_beats,
        format_isolated_flow_video_prompt,
    )

    assert VALID_VISUAL_MODES == ("hybrid_2k", "full_video", "smart_max_flow")

    spec = {
        "visual_mode": "smart_max_flow",
        "beats": [
            {"beat_id": "B00", "beat_index": 0, "act": 1, "visual_source": "flow_video", "dialogue_source": "flow_native", "prompt": "General on cliff", "tts_text": "Lệnh đánh ngay!"},
            {"beat_id": "B01", "beat_index": 1, "act": 2, "visual_source": "static_2k", "prompt": "Troops marching through mist", "tts_text": "Đoàn quân tiến sát."},
            {"beat_id": "B02", "beat_index": 2, "act": 3, "visual_source": "flow_video", "video_mode": "frame_link", "prompt": "Spear thrust forward", "tts_text": "Nhưng bẫy đã sập."},
            {"beat_id": "B03", "beat_index": 3, "act": 4, "visual_source": "static_2k", "prompt": "Victory banner raised in storm", "tts_text": "Cờ thắng tung bay."},
        ],
    }
    plan = classify_hybrid_beats(spec, visual_mode="smart_max_flow")
    assert isinstance(plan, list)
    assert len(plan) == 4
    # In smart_max_flow, all beats should be routed to animated flow_video (0 static holds)
    for item in plan:
        assert item["asset_mode"] == "flow_video"
        assert item["smart_flow_tier"] in ("omni_hero", "veo_lite_seam")
        assert item["video_model"] in ("omni_flash", "veo_3_1_lite")

    # Prompt isolation should preserve clean dialogue + SFX & Ambience + No background music
    isolated = format_isolated_flow_video_prompt(
        {
            "beat_id": "B00",
            "dialogue_source": "flow_native",
            "tts_text": "Giữ vững trận địa!",
            "sfx_cue": "heavy wooden shield impact and thunder crack",
        },
        "Close-up weathered commander barking orders in driving rain.",
    )
    assert "No background music" in isolated
    assert "SFX & Ambience" in isolated
    assert "Giữ vững trận địa!" in isolated

    # 3-Ingredient REF_TYPE_IMAGE resolution from character_anchors/<id>.json
    anchors_dir = tmp_path / "character_anchors"
    anchors_dir.mkdir(parents=True, exist_ok=True)
    for cid, prof, mid in [
        ("hero_a", "profile_2", "CAM_A_001"),
        ("hero_b", "profile_2", "CAM_B_002"),
        ("prop_c", "profile_2", "CAM_C_003"),
        ("extra_d", "profile_2", "CAM_D_004"),
    ]:
        (anchors_dir / f"{cid}.json").write_text(
            f'{{"profile_media_ids": {{"{prof}": "{mid}"}}}}',
            encoding="utf-8",
        )

    pinned_profile, refs = _resolve_beat_ingredient_refs(
        {
            "beat_id": "B00",
            "pinned_profile": "profile_2",
            "character_ids": ["hero_a", "hero_b", "prop_c", "extra_d"],
        },
        tmp_path,
    )
    assert pinned_profile == "profile_2"
    assert len(refs) == 3
    assert refs == ["CAM_A_001", "CAM_B_002", "CAM_C_003"]


def test_voice_prosody_v14_preserves_base_keys_and_storytelling_gate() -> None:
    import voice_prosody
    from short_engine.storytelling_gate import audit_short_storytelling_cadence

    expected_base = {
        "tense_whisper",
        "narrative_cinema",
        "tactical_breakdown",
        "urgent_escalation",
        "climax_heroic",
        "reflective_lesson",
    }
    assert set(voice_prosody.VOICE_DELIVERY_PROFILES.keys()) == expected_base

    # Aliases & new expressive V14 delivery modes
    assert (
        voice_prosody.resolve_delivery_profile("punchy_hook")["omni_speed"]
        == voice_prosody.VOICE_DELIVERY_PROFILES["climax_heroic"]["omni_speed"]
    )
    brake = voice_prosody.resolve_delivery_profile("dramatic_brake")
    assert brake["omni_speed"] <= 0.97
    campfire = voice_prosody.resolve_delivery_profile("campfire_intrigue")
    assert campfire["omni_speed"] <= 1.00

    # Bad monotone textbook spec fails gate
    bad_spec = {
        "beats": [
            {"beat_id": f"B0{i}", "delivery_mode": "narrative_cinema", "tts_text": t}
            for i, t in enumerate([
                "Vào năm 1075 quân đội bắt đầu di chuyển lên phía bắc chuẩn bị chiến dịch.",
                "Sau đó lực lượng chia làm nhiều cánh tiến về phía thành lũy biên giới xa.",
                "Tiếp theo quân tiên phong dựng trại nghỉ ngơi chờ đợi tin tức từ trinh sát.",
                "Và rồi các tướng lĩnh họp bàn kế hoạch tấn công vào buổi sáng hôm sau.",
                "Sau đó toàn quân đồng loạt tiến lên áp sát chân thành kiên cố.",
                "Tiếp theo trận đánh kết thúc nhanh chóng trước khi trời tối hoàn toàn.",
            ])
        ]
    }
    bad_audit = audit_short_storytelling_cadence(bad_spec)
    assert not bad_audit["passed"]
    err_joined = " ".join(bad_audit["errors"])
    assert "TEXTBOOK_CHRONICLE_OPENER_AT_B00" in err_joined
    assert "ADDITIVE_TEXTBOOK_CHAIN" in err_joined
    assert "FLAT_DELIVERY_PROSODY" in err_joined


def test_audio_epic_pauses_rubberband_and_anti_gong_guard(tmp_path: Path) -> None:
    from short_engine.audio_epic import REMOTE_TTS_WORKER_CODE, _build_tempo_and_deess_filter
    from short_engine.neural_soundstage_v5 import apply_anti_gong_spectral_guard

    # Extract clean_tts_text() defined inside REMOTE_TTS_WORKER_CODE
    tree = ast.parse(REMOTE_TTS_WORKER_CODE)
    fn_node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "clean_tts_text")
    ns: dict = {"re": __import__("re")}
    exec(compile(ast.Module(body=[fn_node], type_ignores=[]), "<remote_worker>", "exec"), ns)
    cleaned = ns["clean_tts_text"]("Họ tưởng xong... nhưng không — tất cả đảo chiều.")
    assert "..." in cleaned or "," in cleaned

    filt = _build_tempo_and_deess_filter(0.96, eq_chain="", use_rubberband=True)
    assert "rubberband=" in filt
    assert "formant=preserved" in filt
    assert "deesser" in filt

    # Verify the actual installed ffmpeg binary executes the rubberband + deesser filtergraph cleanly
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        sr = 48000
        t = np.linspace(0.0, 0.8, int(sr * 0.8), endpoint=False)
        sig = (0.25 * np.sin(2.0 * math.pi * 220.0 * t) * 32767.0).astype(np.int16)
        in_wav = tmp_path / "in.wav"
        out_wav = tmp_path / "out.wav"
        with wave.open(str(in_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(sig.tobytes())
        res = subprocess.run(
            [ffmpeg, "-y", "-i", str(in_wav), "-af", filt, "-ar", "48000", str(out_wav)],
            capture_output=True,
            text=True,
        )
        assert res.returncode == 0, f"FFmpeg rubberband+deesser failed: {res.stderr}"
        assert out_wav.is_file() and out_wav.stat().st_size > 1000

    # Harsh 3500 Hz metallic gong spike over warm 140 Hz body + light shimmer must be notched
    sr = 48000
    rng = np.random.default_rng(14)
    t = np.linspace(0.0, 1.0, sr, endpoint=False)
    harsh_gong = (
        0.20 * np.sin(2.0 * math.pi * 140.0 * t)
        + 0.02 * rng.normal(0.0, 1.0, sr)
        + 0.65 * np.sin(2.0 * math.pi * 3500.0 * t)
    ).astype(np.float32)
    guarded, stats = apply_anti_gong_spectral_guard(harsh_gong, sr=sr, max_crest=20.0)
    assert guarded.shape == harsh_gong.shape
    assert stats["guarded"] is True
    assert stats["crest_after"] < stats["crest_before"]
    assert stats["band_rms_db_delta"] < -6.0
    assert float(np.sqrt(np.mean(guarded**2))) < float(np.sqrt(np.mean(harsh_gong**2)))


def test_character_bible_dialogue_tail_and_kodak_2383_lut_real_ffmpeg(tmp_path: Path) -> None:
    from fx_warehouse.kodak_2383_lut import (
        build_kodak_2383_ffmpeg_grade,
        generate_kodak_2383_cube_lut,
        harmonize_shot_cdf_lab,
    )
    from short_engine.character_bible import CLEAN_35MM_FLOW_DIALOGUE_TAIL, apply_cast_continuity_to_spec
    from short_engine.render_single_pass import plan_chunked_render_timeline

    assert "dialogue" in CLEAN_35MM_FLOW_DIALOGUE_TAIL.lower() or "music" in CLEAN_35MM_FLOW_DIALOGUE_TAIL.lower()

    short_spec = {
        "channel_id": "su_ke_lai",
        "color_grade_mode": "kodak_2383_lut3d",
        "beats": [
            {"beat_id": "B00", "visual_source": "flow_video", "dialogue_source": "flow_native", "prompt": "Commander speaks at rampart", "character_ids": []},
        ],
    }
    enriched = apply_cast_continuity_to_spec(short_spec, channel_id="su_ke_lai")
    assert "lips moving in exact natural sync with spoken line" in CLEAN_35MM_FLOW_DIALOGUE_TAIL
    assert "lips moving in exact natural sync with spoken line" in enriched["beats"][0]["prompt"]
    assert "zero background music" in enriched["beats"][0]["prompt"]

    cube_path = generate_kodak_2383_cube_lut(tmp_path / "kodak_2383.cube", size=17)
    cube_lines = cube_path.read_text(encoding="utf-8").splitlines()
    assert "LUT_3D_SIZE 17" in cube_lines[1]
    assert len(cube_lines) == 4 + 17**3

    src = np.full((64, 64, 3), [30, 180, 90], dtype=np.uint8)
    ref = np.full((64, 64, 3), [45, 110, 195], dtype=np.uint8)
    matched = harmonize_shot_cdf_lab(src, ref, strength=0.75)
    assert matched.shape == src.shape
    assert float(matched[:, :, 2].mean()) > float(src[:, :, 2].mean())

    vf = build_kodak_2383_ffmpeg_grade(str(cube_path), deflicker=True, grain_strength=4)
    assert "deflicker=" in vf and "lut3d=" in vf and "noise=" in vf

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        out_mp4 = tmp_path / "kodak_check.mp4"
        res = subprocess.run(
            [
                ffmpeg,
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc=size=128x128:rate=30:duration=0.4",
                "-vf",
                vf,
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                str(out_mp4),
            ],
            capture_output=True,
            text=True,
        )
        assert res.returncode == 0, f"FFmpeg Kodak 2383 grade failed: {res.stderr}"
        assert out_mp4.is_file() and out_mp4.stat().st_size > 1000

    # Verify render_single_pass injects Kodak LUT3D when color_grade_mode == "kodak_2383_lut3d"
    manifest_items, _chunks, _total_frames = plan_chunked_render_timeline(
        {
            "job_id": "v14_lut_test",
            "channel_id": "su_ke_lai",
            "color_grade_mode": "kodak_2383_lut3d",
            "beats": [
                {"beat_id": "B00", "beat_index": 0, "visual_source": "flow_video", "duration_sec": 3.0},
            ],
        },
        {
            "total_duration_sec": 3.2,
            "beats": [
                {"beat_id": "B00", "start_sec": round(4 / 30.0, 6), "end_sec": 3.2, "duration_sec": round(3.2 - 4 / 30.0, 6)},
            ],
        },
    )
    assert "kodak_2383.cube" in manifest_items[0]["color_grade_filter"]
    assert "lut3d=" in manifest_items[0]["color_grade_filter"]


def test_v14_skills_playbooks_and_boundary_contracts() -> None:
    skills_dir = REPO_ROOT / ".agents" / "skills"
    skill_dirs = sorted(p.name for p in skills_dir.iterdir() if p.is_dir())
    assert len(skill_dirs) == 10, f"Expected exact 10 skills, got {skill_dirs}"

    vp_prod = (skills_dir / "vp-production" / "SKILL.md").read_text(encoding="utf-8")
    for slug in ("su_ke_lai", "co_the_ke", "ho_so_ky_la", "ban_do_quyen_luc", "chanh_niem_ke"):
        assert slug not in vp_prod, f"Channel slug {slug!r} leaked into vp-production/SKILL.md"
    assert "smart_max_flow" in vp_prod

    sop_path = skills_dir / "vp-production" / "references" / "short-all-in-max-flow-and-storytelling-sop.md"
    assert sop_path.is_file()
    assert "kodak_2383" in sop_path.read_text(encoding="utf-8")

    for name in ("overview.md", "content.md", "visual.md", "pacing.md"):
        pb_txt = (REPO_ROOT / "sys" / "channels" / "su_ke_lai" / "playbook" / name).read_text(encoding="utf-8")
        assert "su_ke_lai_short_v14_all_in_max_flow" in pb_txt or "V14.0" in pb_txt

    root_pb = (REPO_ROOT / "PLAYBOOK.md").read_text(encoding="utf-8")
    assert len(root_pb.splitlines()) <= 200
    assert "[ERR-20261204-01]" in root_pb
    assert "[ERR-20261122-01]" in root_pb


def test_stage_b_measured_audio_gearbox_and_bounded_slowmo_regression(tmp_path: Path) -> None:
    from short_engine.flow_stage import _resolve_stage_b_beat_model_and_duration
    from short_engine.render_single_pass import plan_chunked_render_timeline

    # Bug A regression: stale pre-TTS clip_duration_sec=6 must upgrade to omni_flash 10s when measured TTS > 7.8s
    model_name, dur_sec = _resolve_stage_b_beat_model_and_duration(
        {"beat_id": "B16", "duration_sec": 6.0, "clip_duration_sec": 6},
        is_v12_spec=True,
        measured_duration_sec=8.98 + 0.25,
    )
    assert model_name == "omni_flash"
    assert dur_sec == 10

    # Bug B regression: 1.38x slow-mo succeeds cleanly while >1.65x rejects
    clips_dir = tmp_path / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    clip0 = clips_dir / "clip_00.mp4"
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        subprocess.run(
            [ffmpeg, "-y", "-f", "lavfi", "-i", "color=c=black:s=64x64:d=4.0:r=24", "-c:v", "libx264", str(clip0)],
            check=True,
            capture_output=True,
        )
        ok_spec = {
            "job_id": "slowmo_ok",
            "beats": [{"beat_id": "B00", "beat_index": 0, "visual_source": "flow_video", "duration_sec": 5.5}],
        }
        items, _, _ = plan_chunked_render_timeline(
            ok_spec,
            {"total_duration_sec": 5.5, "beats": [{"beat_id": "B00", "start_sec": round(4 / 30.0, 6), "end_sec": 5.5, "duration_sec": round(5.5 - 4 / 30.0, 6)}]},
            visual_mode="full_video",
            clips_dir=clips_dir,
            require_media=True,
        )
        assert items[0]["raw_dur"] < items[0]["render_frames"] / 30.0

        import pytest as _pytest

        with _pytest.raises(RuntimeError, match="1.65x"):
            plan_chunked_render_timeline(
                ok_spec,
                {"total_duration_sec": 7.5, "beats": [{"beat_id": "B00", "start_sec": round(4 / 30.0, 6), "end_sec": 7.5, "duration_sec": round(7.5 - 4 / 30.0, 6)}]},
                visual_mode="full_video",
                clips_dir=clips_dir,
                require_media=True,
            )
