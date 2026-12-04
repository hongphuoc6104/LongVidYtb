"""Unit and integration tests for `@SuKeLaiVN` V5.0 Million-View Short Engine Upgrade."""
from __future__ import annotations

import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from short_engine import SYS_DIR, TARGET_SR
from short_engine.audio_epic import slice_ass_for_window, write_short_v5_karaoke_ass_2k
from short_engine.neural_soundstage_v5 import (
    _extract_clip_audio_48k,
    harvest_veo_diegetic_ambience,
    is_rich_acoustic_wav,
)
from short_engine.render_single_pass import (
    build_hud_stamps,
    plan_chunked_render_timeline,
    render_ai_disclosure_pill_png,
    render_chronicle_stamp_png,
    resolve_beat_xfade_transition,
)
from short_engine.vn_phrase_grouper import group_words_into_vn_phrases
from tools.publish_youtube_cdp import parse_metadata_file, validate_no_sister_channel_leak


def _words_from_sentence(sentence: str, start: float = 0.0, step: float = 0.25) -> list[dict]:
    out: list[dict] = []
    t = start
    for raw in sentence.split():
        out.append({"word": raw, "start": round(t, 3), "end": round(t + step * 0.9, 3), "beat_id": "B00"})
        t += step
    return out


def test_vn_phrase_grouper_never_splits_historical_compounds():
    sentence = (
        "Năm 1075 thái úy Lý Thường Kiệt dẫn mười vạn quân đánh thẳng Thành Ung Châu "
        "vượt qua bốn mươi hai ngày vây hãm như thiếu niên mười sáu tuổi giương cao chiến thắng trên thuyền rồng."
    )
    words = _words_from_sentence(sentence)
    phrases = group_words_into_vn_phrases(words)
    lines = [p["text"] for p in phrases]
    joined = " | ".join(lines)

    for intact in (
        "Lý Thường Kiệt",
        "Thành Ung Châu",
        "mười vạn quân",
        "bốn mươi hai ngày",
        "mười sáu tuổi",
        "chiến thắng",
        "thuyền rồng",
    ):
        assert any(intact.lower() in ln.lower() for ln in lines), f"Split compound {intact!r} in {joined}"


def test_v5_karaoke_ass_2k_and_live_ffmpeg_render(tmp_path: Path):
    words = _words_from_sentence("Lý Thường Kiệt đánh Ung Châu.", start=0.0, step=0.45)
    ass_path = tmp_path / "v5_karaoke.ass"
    write_short_v5_karaoke_ass_2k(words, total_duration=3.0, out_ass=ass_path)
    ass_txt = ass_path.read_text(encoding="utf-8")

    assert "Be Vietnam Pro ExtraBold" in ass_txt
    assert "660,1" in ass_txt
    assert r"\1c&HF5FDFF&" in ass_txt
    assert r"\1c&H3BD4FF&" in ass_txt

    sliced = tmp_path / "sliced.ass"
    slice_ass_for_window(ass_path, 0.0, 2.5, sliced)
    assert "Dialogue:" in sliced.read_text(encoding="utf-8")

    # Render black canvas with real libass + unified su_ke_lai font dir to verify glyph & highlight shift
    fonts_dir = SYS_DIR / "assets" / "fonts" / "su_ke_lai"
    f1 = tmp_path / "frame_w0.png"
    f2 = tmp_path / "frame_w1.png"
    vf = f"ass=filename='{sliced.as_posix()}':fontsdir='{fonts_dir.as_posix()}'"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=1440x2560:d=2.4:r=20", "-vf", vf, "-frames:v", "1", str(f1)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=1440x2560:d=2.4:r=20", "-ss", "0.52", "-vf", vf, "-frames:v", "1", str(f2)],
        check=True,
        capture_output=True,
    )
    im1 = np.asarray(Image.open(f1).convert("RGB"), dtype=np.int16)
    im2 = np.asarray(Image.open(f2).convert("RGB"), dtype=np.int16)
    assert int(im1.max()) > 180
    assert int(np.max(np.abs(im1 - im2))) > 50


def test_v5_hud_stamps_and_timeline_subcut_execution(tmp_path: Path):
    assert resolve_beat_xfade_transition({"xfade_transition": "circleopen"}, 0, cinematic_v5=True) == "fade"

    chron_img, _ = render_chronicle_stamp_png({"headline": "📜 ĐẠI VIỆT SỬ KÝ TOÀN THƯ · BẢN KỶ Q.3"})
    ai_img, _ = render_ai_disclosure_pill_png({"headline": "PHỤC DỰNG MINH HỌA LỊCH SỬ"})
    assert chron_img.mode == "RGBA" and chron_img.width <= 1360
    assert ai_img.mode == "RGBA" and ai_img.width > 120

    short_spec = {
        "job_id": "test_v5_short",
        "channel_id": "su_ke_lai",
        "cinematic_v5": True,
        "hud_stamps": [
            {"beat_id": "B00", "end_beat_id": "B01", "kind": "ai_disclosure_pill", "headline": "PHỤC DỰNG MINH HỌA LỊCH SỬ", "anchor_x_expr": "W-w-36", "anchor_y": 52},
            {"beat_id": "B00", "kind": "chronicle_stamp", "headline": "📜 ĐẠI VIỆT SỬ KÝ TOÀN THƯ", "anchor_y": 295},
        ],
        "beats": [
            {"beat_index": 0, "beat_id": "B00", "act": 1, "transition_mode": "seam", "sub_cut_ratio": 0.50, "focus_zoom": 1.26, "clip_duration_seconds": 6},
            {"beat_index": 1, "beat_id": "B01", "act": 4, "transition_mode": "frame_link", "sub_cut_ratio": 0.50, "focus_zoom": 1.28, "clip_duration_seconds": 6},
        ],
    }
    timings = {
        "total_duration_sec": 7.0,
        "beats": [
            {"beat_id": "B00", "start_sec": 0.0, "end_sec": 3.5, "duration_sec": 3.5},
            {"beat_id": "B01", "start_sec": 3.5, "end_sec": 7.0, "duration_sec": 3.5},
        ],
    }

    huds = build_hud_stamps(short_spec, timings, tmp_path / "hud", tmp_path / "hud_preview.png")
    assert len(huds) == 2
    assert huds[0]["anchor_x_expr"] == "W-w-36"
    assert huds[0]["hud_end"] > 6.5

    clips_dir = tmp_path / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    for idx, color in enumerate(("navy", "crimson")):
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c={color}:s=720x1280:d=5.0:r=24", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clips_dir / f"clip_{idx:02d}.mp4")],
            check=True,
            capture_output=True,
        )

    items, chunks, total_frames = plan_chunked_render_timeline(
        short_spec,
        timings,
        visual_mode="full_video",
        render_mode="single_pass",
        clips_dir=clips_dir,
        frames_dir=tmp_path / "frames",
        fps=30,
        poster_frames=0,
        width=1440,
        height=2560,
    )
    assert len(items) == 2 and all(it["cinematic_v5"] for it in items)
    assert items[0]["overscan_scale"] == pytest.approx(1.09)
    assert items[0]["sub_cut_ratio"] == pytest.approx(0.50)

    # Execute the exact Sub-Beat Axial Match Punch-Cut filtergraph math on synthetic clip locally at 720x1280
    ce = items[0]
    rf = int(ce["render_frames"])
    f_a = int(round(rf * float(ce["sub_cut_ratio"])))
    ptsf = (rf / 30.0) / float(ce["raw_dur"])
    w, h = 720, 1280
    fw, fh = 786, 1396
    fw1, fh1 = 908, 1612
    fc = (
        f"[0:v]setpts={ptsf:.8f}*PTS,tpad=stop_mode=clone:stop_duration=0.6,fps=30,settb=1/30,"
        f"trim=end_frame={rf},setpts=PTS-STARTPTS,split=2[sa][sb];"
        f"[sa]scale={fw}:{fh}:flags=bicubic,crop={w}:{h}:33:58,setsar=1,trim=start_frame=0:end_frame={f_a},setpts=PTS-STARTPTS[ca];"
        f"[sb]scale={fw1}:{fh1}:flags=bicubic,crop={w}:{h}:94:112,setsar=1,trim=start_frame={f_a}:end_frame={rf},setpts=PTS-STARTPTS[cb];"
        f"[ca][cb]concat=n=2:v=1:a=0,fps=30,settb=1/30,trim=end_frame={rf},setpts=PTS-STARTPTS,format=yuv420p[vout]"
    )
    test_mp4 = tmp_path / "subcut_test.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(clips_dir / "clip_00.mp4"), "-filter_complex", fc, "-map", "[vout]", "-c:v", "libx264", "-r", "30", str(test_mp4)],
        check=True,
        capture_output=True,
    )
    got_f = int(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries", "stream=nb_read_frames", "-of", "default=noprint_wrappers=1:nokey=1", str(test_mp4)],
            text=True,
        ).strip()
    )
    assert got_f == rf


def test_is_rich_acoustic_wav_and_veo_foley_harvest(tmp_path: Path):
    sr = TARGET_SR
    t = np.linspace(0.0, 1.0, sr, endpoint=False, dtype=np.float32)
    sine = np.column_stack([0.2 * np.sin(2.0 * np.pi * 440.0 * t)] * 2)
    sine_wav = tmp_path / "sine.wav"
    with wave.open(str(sine_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(np.clip(sine * 32767.0, -32767, 32767).astype("<i2").tobytes())
    assert is_rich_acoustic_wav(sine_wav) is False

    rng = np.random.default_rng(7)
    noise = 0.08 * rng.standard_normal((sr, 2)).astype(np.float32)
    rich_wav = tmp_path / "rich.wav"
    with wave.open(str(rich_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(np.clip(noise * 32767.0, -32767, 32767).astype("<i2").tobytes())
    assert is_rich_acoustic_wav(rich_wav) is True

    clips_dir = tmp_path / "veo_clips"
    clips_dir.mkdir()
    clip0 = clips_dir / "clip_00.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=64x64:d=2.0:r=24",
            "-f", "lavfi", "-i", "anoisesrc=color=brown:r=48000:a=0.1:d=2.0",
            "-shortest", "-c:v", "libx264", "-c:a", "aac", str(clip0),
        ],
        check=True,
        capture_output=True,
    )
    extracted = _extract_clip_audio_48k(clip0, 1.8, tmp_path / "amb0.wav")
    assert extracted is not None and extracted.shape == (int(round(1.8 * sr)), 2)

    amb_buf, diag = harvest_veo_diegetic_ambience(
        clips_dir,
        [{"index": 0, "beat_id": "B00", "role": "hook", "start_sec": 0.0, "duration_sec": 1.8}],
        n_samples=2 * sr,
        voice_active_rms=0.12,
        work_dir=tmp_path / "work",
    )
    assert diag["count"] == 1
    assert float(np.max(np.abs(amb_buf))) > 1e-4


def test_publish_altered_content_and_sister_guard(tmp_path: Path):
    md = tmp_path / "meta.md"
    md.write_text(
        "## 1. Tiêu đề (Title)\n```text\nLý Thường Kiệt Bắc Phạt 1075\n```\n"
        "- **Nội dung đã chỉnh sửa (Altered content)**: Có\n"
        "## 5. Bình luận ghim\n```text\nBình luận sạch 100%\n```\n",
        encoding="utf-8",
    )
    parsed = parse_metadata_file(md)
    assert parsed["altered_content"] == "yes"

    validate_no_sister_channel_leak("su_ke_lai", "Mô tả lịch sử", "Chọn phe 1 hay 2?")
    with pytest.raises(ValueError, match="SISTER_CHANNEL_COMMENT_FORBIDDEN"):
        validate_no_sister_channel_leak("su_ke_lai", "Ủng hộ @FirstPrinciplesInk nhé")


def test_stage_a_profile_ordering_puts_rested_verified_first(tmp_path: Path, monkeypatch):
    import json
    import time

    from short_engine.flow_stage import _ordered_stage_a_profiles

    monkeypatch.delenv("VP_FLOW_PROFILES", raising=False)

    now = time.time()
    cpath = tmp_path / "credits.json"
    cpath.write_text(
        json.dumps({
            "profiles": {
                "profile_2": {"last_used_at": 0.0, "credits_remaining": 1050},
                "profile_6": {"last_used_at": now - 1800.0, "credits_remaining": 1038},
                "profile_11": {"last_used_at": now - 20000.0, "credits_remaining": 974},
                "profile_en15": {"last_used_at": now - 30000.0, "credits_remaining": 1050},
            }
        }),
        encoding="utf-8",
    )
    profs = [{"name": n, "port": i + 9200} for i, n in enumerate(("profile_2", "profile_6", "profile_11", "profile_en15"))]
    ordered = _ordered_stage_a_profiles(profiles=profs, credits_path=cpath)
    assert [p["name"] for p in ordered] == ["profile_en15", "profile_11", "profile_6", "profile_2"]


def test_stage_a_profile_ordering_honors_vp_flow_profiles_env(tmp_path: Path, monkeypatch):
    from short_engine.flow_stage import _ordered_stage_a_profiles

    profs = [{"name": n, "port": i + 9200} for i, n in enumerate(("profile_2", "profile_4", "profile_6", "profile_en15"))]
    monkeypatch.setenv("VP_FLOW_PROFILES", "profile_6, profile_4")
    ordered = _ordered_stage_a_profiles(profiles=profs, credits_path=tmp_path / "missing.json")
    assert [p["name"] for p in ordered] == ["profile_6", "profile_4"]


def test_v6_goldilocks_ordering_ranks_warm_funded_above_stale_and_zero(tmp_path: Path, monkeypatch):
    import json
    import time

    from short_engine.flow_stage import _ordered_stage_a_profiles

    monkeypatch.delenv("VP_FLOW_PROFILES", raising=False)
    now = time.time()
    cpath = tmp_path / "credits.json"
    cpath.write_text(
        json.dumps({
            "profiles": {
                "profile_en18": {"last_used_at": now - 1296000.0, "credits_remaining": 1544},
                "profile_4": {"last_used_at": now - 900000.0, "credits_remaining": 0},
                "profile_6": {"last_used_at": now - 14400.0, "credits_remaining": 1038},
                "profile_20": {"last_used_at": now - 15120.0, "credits_remaining": 1040},
                "profile_19": {"last_used_at": now - 900.0, "credits_remaining": 230},
            }
        }),
        encoding="utf-8",
    )
    profs = [{"name": n, "port": i + 9200} for i, n in enumerate(("profile_4", "profile_en18", "profile_19", "profile_6", "profile_20"))]
    ordered = _ordered_stage_a_profiles(profiles=profs, credits_path=cpath)
    assert [p["name"] for p in ordered] == ["profile_20", "profile_6", "profile_19", "profile_en18", "profile_4"]


def test_v6_veo_native_foley_prompt_preserves_diegetic_audio():
    from flow_video.chain_planner import apply_prompt_guard
    from flow_video.motion_library import build_timecoded_video_prompt

    prompt = build_timecoded_video_prompt(
        camera_move="push_in",
        hero_subject="steel sword clashing shield",
        setting="stone fortress parapet",
        model="veo_3_1_lite",
        has_person=True,
        diegetic_audio_cue="fierce metallic sword-on-shield clashes and battle drums",
    )
    assert "synchronized diegetic sound: fierce metallic sword-on-shield clashes and battle drums." in prompt
    assert "silent visual storytelling" not in prompt
    assert apply_prompt_guard(prompt, guard_enabled=True) == prompt
    assert apply_prompt_guard("raw sword fight", guard_enabled=False) == "raw sword fight"


def test_v6_natural_realtime_seam_caps_clip_speed_ratio():
    beats = []
    t = 0.0
    for i in range(4):
        d = 4.6
        beats.append({
            "beat_index": i,
            "beat_id": f"B{i:02d}",
            "asset_mode_override": "flow_video",
            "transition_mode": "seam",
            "clip_duration_seconds": 8.0,
            "duration_sec": d,
            "start_sec": t,
            "end_sec": t + d,
        })
        t += d
    timings = {"total_duration_sec": t, "beats": beats}
    spec = {
        "job_id": "v6_test_speed",
        "natural_realtime_seam": True,
        "beats": beats,
    }
    items, _, _ = plan_chunked_render_timeline(spec, timings, visual_mode="full_video", render_mode="single_pass", require_media=False)
    for it in items:
        assert it["usable_raw_dur"] is not None
        vis_dur = it["render_frames"] / 30.0
        assert it["usable_raw_dur"] <= vis_dur * 1.12 + 1e-4


def test_v6_frame_locked_veo_foley_extraction_and_p98_gate(tmp_path: Path):
    from short_engine.neural_soundstage_v5 import extract_v6_frame_locked_veo_foley

    clips_dir = tmp_path / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    clip0 = clips_dir / "clip_00.mp4"
    # 8s clip: quiet hiss at -60dB except a crisp 1kHz transient in [0.5s..2.5s]
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=black:s=128x128:d=6.0:r=24",
            "-f", "lavfi", "-i", "sine=frequency=1100:sample_rate=48000:duration=6.0",
            "-af", "volume=0.05",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-ac", "2",
            str(clip0),
        ],
        check=True,
        capture_output=True,
    )
    sr = TARGET_SR
    measured_beats = [
        {"index": 0, "beat_id": "B00", "role": "hook", "start_sec": 0.0, "end_sec": 4.2, "duration_sec": 4.2},
    ]
    short_spec = {
        "fps": 30,
        "poster_frames": 4,
        "natural_realtime_seam": True,
        "beats": [{"beat_id": "B00", "foley_level": "high", "max_clip_speed": 1.12}],
    }
    amb_buf, diag = extract_v6_frame_locked_veo_foley(
        clips_dir,
        measured_beats,
        short_spec,
        n_samples=int(round(4.2 * sr)),
        voice_active_rms=0.14,
        work_dir=tmp_path / "work",
        sr=sr,
    )
    assert diag["count"] == 1
    ev = diag["extracted_beats"][0]
    assert ev["vis_start_sec"] == 0.0
    assert ev["gain"] <= 1.8
    assert float(np.max(np.abs(amb_buf))) > 1e-4


def test_v61_prominent_people_filter_keeps_warm_session_downgrades_and_sanitizes_frame(
    tmp_path: Path, monkeypatch, caplog
) -> None:
    import asyncio
    import logging
    from types import SimpleNamespace

    from flow_cdp.credit_ledger import CreditLedger
    from flow_video.models import ChainMode, ScenePairSpec, VideoChainSpec, VideoClipTask
    from flow_video.orchestrator import FlowVideoChainOrchestrator

    f0 = tmp_path / "portrait_f0.png"
    Image.new("RGB", (120, 160), (140, 100, 70)).save(f0)

    spec = VideoChainSpec(
        job_id="test_v61_filter_recover",
        mode=ChainMode.SCENE_PAIRS,
        channel_id="su_ke_lai",
        aspect="9:16",
        video_model="veo_3_1_lite",
        duration_seconds=8,
        auto_fallback_zero_credit=False,
        scene_pairs=[
            ScenePairSpec(
                id="B00",
                start_image_prompt="general",
                start_image_path=str(f0),
                video_model="veo_3_1_lite",
                transition_mode="seam",
            )
        ],
    )
    orch = FlowVideoChainOrchestrator(
        spec=spec,
        work_dir=tmp_path / "work",
        output_mp4_path=tmp_path / "out.mp4",
        max_workers=1,
        resume=False,
        max_retries_per_clip=5,
        reuse_warm_sessions=True,
    )
    ledger = CreditLedger(path=tmp_path / "credits.json")
    ledger.sync_balance("prof_1", 200, paygate_tier=1)
    orch.credit_ledger = ledger
    p1 = {"name": "prof_1", "cdp_port": 9971}
    monkeypatch.setattr(orch, "_get_channel_profiles", lambda: [p1])
    monkeypatch.setattr(
        "flow_video.orchestrator.get_process_manager",
        lambda: SimpleNamespace(terminate_by_port=lambda port: True),
    )

    # 1. Verify _generate_single_clip keeps warm Chrome session alive on PROMINENT_PEOPLE_FILTER_FAILED
    closed = {"called": False}

    class _FilterSession:
        async def generate_video_from_frames(self, **kwargs):
            raise RuntimeError("eb1hJf failed: PUBLIC_ERROR_PROMINENT_PEOPLE_FILTER_FAILED")

        async def close(self):
            closed["called"] = True

    class _DummyRes:
        def release(self):
            pass

    orch._warm_sessions[9971] = {
        "profile_cfg": p1,
        "session": _FilterSession(),
        "port_lock": _DummyRes(),
        "browser_slot": _DummyRes(),
        "credits_synced": True,
    }
    task = VideoClipTask(
        clip_id="B00",
        index=0,
        start_frame_path=str(f0),
        end_frame_path=None,
        motion_prompt="slow push",
        duration_seconds=8,
        target_duration=5.0,
        output_mp4_path=str(tmp_path / "clip_00.mp4"),
        video_model="veo_3_1_lite",
        transition_mode="seam",
        credit_cost=10,
    )
    with pytest.raises(RuntimeError, match="PROMINENT_PEOPLE_FILTER_FAILED"):
        asyncio.run(orch._generate_single_clip(task, profile_cfg=p1))
    assert 9971 in orch._warm_sessions
    assert closed["called"] is False
    assert (orch._profile_cooldowns["prof_1"] - __import__("time").time()) <= 5.0

    # 2. Verify worker_loop downgrades hit #1 -> omni_flash, sanitizes frame on hit #2, and completes cleanly
    orch._profile_cooldowns.clear()
    orch.credit_ledger.clear_cooldown("prof_1")
    calls: list[tuple[str, str]] = []

    async def _fake_single(clip: VideoClipTask, profile_cfg: dict | None = None) -> None:
        calls.append((clip.video_model, Path(clip.start_frame_path).name))
        if len(calls) <= 2:
            raise RuntimeError("eb1hJf failed: PUBLIC_ERROR_PROMINENT_PEOPLE_FILTER_FAILED")
        Path(clip.output_mp4_path).write_bytes(b"mp4")

    monkeypatch.setattr(orch, "_generate_single_clip", _fake_single)
    with caplog.at_level(logging.WARNING):
        asyncio.run(orch._generate_clips_parallel([task]))

    assert task.status == "completed"
    assert orch._profile_block_streaks.get("prof_1", 0) == 0
    assert calls[0] == ("veo_3_1_lite", "portrait_f0.png")
    assert calls[1] == ("omni_flash", "portrait_f0.png")
    assert calls[2][0] == "omni_flash"
    assert "san2.png" in calls[2][1]
    assert Path(task.start_frame_path).is_file()
    assert any("[CONTENT_FILTER_MODEL_FAILOVER]" in r.message for r in caplog.records)
    assert any("[CONTENT_FILTER_FRAME_SANITIZE]" in r.message for r in caplog.records)


def test_v61_round_robin_dispersion_prevents_single_profile_hammering(tmp_path: Path, monkeypatch) -> None:
    import asyncio
    import json

    from flow_cdp.credit_ledger import CreditLedger
    from flow_video.models import ChainMode, ScenePairSpec, VideoChainSpec, VideoClipTask
    from flow_video.orchestrator import FlowVideoChainOrchestrator

    frames: list[Path] = []
    pairs: list[ScenePairSpec] = []
    for i in range(6):
        fp = tmp_path / f"f_{i:02d}.png"
        fp.write_bytes(b"png")
        # All 6 Stage-A sidecars point to profile p1 — Round-Robin affinity cap must still spread load
        fp.with_suffix(".json").write_text(json.dumps({"profile": "p1"}), encoding="utf-8")
        frames.append(fp)
        pairs.append(
            ScenePairSpec(
                id=f"B{i:02d}",
                start_image_prompt="scene",
                start_image_path=str(fp),
                video_model="veo_3_1_lite",
                transition_mode="seam",
            )
        )

    spec = VideoChainSpec(
        job_id="test_v61_rr",
        mode=ChainMode.SCENE_PAIRS,
        channel_id="su_ke_lai",
        aspect="9:16",
        video_model="veo_3_1_lite",
        duration_seconds=8,
        auto_fallback_zero_credit=False,
        scene_pairs=pairs,
    )
    orch = FlowVideoChainOrchestrator(
        spec=spec,
        work_dir=tmp_path / "work_rr",
        output_mp4_path=tmp_path / "out_rr.mp4",
        max_workers=1,
        resume=False,
        max_retries_per_clip=4,
        reuse_warm_sessions=False,
    )
    ledger = CreditLedger(path=tmp_path / "credits_rr.json")
    for pname in ("p1", "p2", "p3"):
        ledger.sync_balance(pname, 300, paygate_tier=1)
    orch.credit_ledger = ledger
    profs = [
        {"name": "p1", "cdp_port": 9981},
        {"name": "p2", "cdp_port": 9982},
        {"name": "p3", "cdp_port": 9983},
    ]
    monkeypatch.setattr(orch, "_get_channel_profiles", lambda: profs)

    used_seq: list[str] = []

    async def _fake_single(clip: VideoClipTask, profile_cfg: dict | None = None) -> None:
        pname = str((profile_cfg or {}).get("name"))
        used_seq.append(pname)
        Path(clip.output_mp4_path).write_bytes(b"mp4")

    monkeypatch.setattr(orch, "_generate_single_clip", _fake_single)
    tasks = [
        VideoClipTask(
            clip_id=f"B{i:02d}",
            index=i,
            start_frame_path=str(frames[i]),
            end_frame_path=None,
            motion_prompt="slow push",
            duration_seconds=8,
            target_duration=5.0,
            output_mp4_path=str(tmp_path / f"clip_{i:02d}.mp4"),
            video_model="veo_3_1_lite",
            transition_mode="seam",
            credit_cost=10,
        )
        for i in range(6)
    ]
    asyncio.run(orch._generate_clips_parallel(tasks))

    assert len(used_seq) == 6
    assert set(used_seq) == {"p1", "p2", "p3"}
    assert all(used_seq.count(p) <= 3 for p in ("p1", "p2", "p3")), used_seq
    # First 3 clips must hit all 3 distinct profiles via Least-Recently-Used Round-Robin
    assert len(set(used_seq[:3])) == 3, used_seq
