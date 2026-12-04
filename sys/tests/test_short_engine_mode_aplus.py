"""Unit tests for Mode A+ (`viral_fast_loop_short`, 15–16 beats, 54–72s) Short engine support."""
from __future__ import annotations

import json
import wave
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import short_engine.audio_epic as audio_epic
from short_engine.audio_epic import (
    FORMAT_DURATION_BOUNDS,
    MAX_TOTAL_DURATION_SEC,
    MIN_TOTAL_DURATION_SEC,
    resolve_short_duration_bounds,
    resolve_short_format_profile,
    run_audio_stage,
)
from short_engine.render_single_pass import plan_chunked_render_timeline
from tools.produce_serialized_short import main as produce_short_main
from visual_pacing import check_see_say_beat_density


def _make_mode_spec_and_timings(
    n_beats: int,
    total_sec: float,
    *,
    format_profile: str | None = None,
    mode: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    beats: list[dict[str, Any]] = []
    t_beats: list[dict[str, Any]] = []
    total_frames = int(round(total_sec * 30))
    dur_sec = ((total_frames - 4) / 30.0) / float(n_beats)
    cur = 4 / 30.0
    for i in range(n_beats):
        bid = f"B{i:02d}"
        act = 1 if i < 3 else (2 if i < 6 else (3 if i < 9 else (4 if i < n_beats - 2 else 5)))
        end_t = total_sec if i == n_beats - 1 else (cur + dur_sec)
        beats.append({
            "beat_index": i,
            "beat_id": bid,
            "act": act,
            "role": "hook" if i == 0 else ("payoff" if i == n_beats - 1 else "context"),
            "scene_type": "live_action",
            "asset_mode_override": "flow_video" if i % 2 == 0 else "2k_native_kenburns",
            "delivery_mode": "climax_heroic" if i in (0, n_beats - 1) else "narrative_cinema",
            "transition_mode": "seam",
            "camera_move": ("push_in", "pull_back", "truck_lateral", "crane_up", "orbit")[i % 5],
            "clip_duration_seconds": 6,
            "display_text": f"Câu chuyện số {i}",
            "tts_text": "Một câu nói ngắn gọn rõ ràng",
        })
        t_beats.append({
            "beat_id": bid,
            "start_sec": round(cur, 6),
            "end_sec": round(end_t, 6),
            "duration_sec": round(end_t - cur, 6),
        })
        cur = end_t

    spec: dict[str, Any] = {
        "job_id": f"synth_{n_beats}",
        "channel_id": "su_ke_lai",
        "beats": beats,
    }
    if format_profile is not None:
        spec["format_profile"] = format_profile
    if mode is not None:
        spec["mode"] = mode
    return spec, {"total_duration_sec": total_sec, "beats": t_beats}


def _build_pacing_scenes(n_beats: int, total_sec: float) -> list[dict[str, Any]]:
    step = total_sec / float(n_beats)
    scenes: list[dict[str, Any]] = []
    cur = 0.0
    for i in range(n_beats):
        end = total_sec if i == n_beats - 1 else round(cur + step, 6)
        scenes.append({
            "id": f"B{i:02d}",
            "start": round(cur, 6),
            "end": end,
            "duration": round(end - cur, 6),
            "images": [{"id": f"img_{i:02d}", "at": 0.0}],
        })
        cur = end
    return scenes


def test_resolve_short_format_profile_and_duration_bounds() -> None:
    assert MIN_TOTAL_DURATION_SEC == 95.0
    assert MAX_TOTAL_DURATION_SEC == 175.0
    assert FORMAT_DURATION_BOUNDS == {
        "viral_fast_loop_short": (52.0, 75.0),
        "serialized_detail_short": (90.0, 175.0),
        "short_9x16": (44.0, 62.0),
        "v7_model_twin_short": (64.0, 115.0),
    }

    spec15, _ = _make_mode_spec_and_timings(15, 62.0)
    spec16, _ = _make_mode_spec_and_timings(16, 65.0)
    spec20, _ = _make_mode_spec_and_timings(20, 108.0)

    # Auto-inference from beat count
    assert resolve_short_format_profile(spec15) == "viral_fast_loop_short"
    assert resolve_short_format_profile(spec16) == "viral_fast_loop_short"
    assert resolve_short_format_profile(spec20) == "serialized_detail_short"
    assert resolve_short_format_profile(spec15, explicit_profile="auto") == "viral_fast_loop_short"
    assert resolve_short_format_profile(spec20, explicit_profile="auto") == "serialized_detail_short"

    # Spec-level format_profile / mode overrides beat count
    spec15_mode_a, _ = _make_mode_spec_and_timings(15, 55.0, mode="short_9x16")
    assert resolve_short_format_profile(spec15_mode_a) == "short_9x16"
    spec20_forced_aplus, _ = _make_mode_spec_and_timings(20, 70.0, format_profile="viral_fast_loop_short")
    assert resolve_short_format_profile(spec20_forced_aplus) == "viral_fast_loop_short"

    # Explicit CLI profile overrides spec fields
    assert resolve_short_format_profile(spec15, explicit_profile="serialized_detail_short") == "serialized_detail_short"
    assert resolve_short_format_profile(spec20, explicit_profile="viral_fast_loop_short") == "viral_fast_loop_short"
    assert resolve_short_format_profile(spec20, explicit_profile="short_9x16") == "short_9x16"

    # Duration bounds resolution (including default fallback)
    assert resolve_short_duration_bounds("viral_fast_loop_short") == (52.0, 75.0)
    assert resolve_short_duration_bounds("serialized_detail_short") == (90.0, 175.0)
    assert resolve_short_duration_bounds("short_9x16") == (44.0, 62.0)
    assert resolve_short_duration_bounds("unknown_profile") == (95.0, 175.0)


def test_visual_pacing_viral_fast_loop_short_15_and_16_beats() -> None:
    scenes15 = _build_pacing_scenes(15, 62.0)
    assert check_see_say_beat_density(scenes15, format_profile="viral_fast_loop_short") == []

    scenes16 = _build_pacing_scenes(16, 64.0)
    assert check_see_say_beat_density(scenes16, format_profile="viral_fast_loop_short") == []

    # Mode B backward compatibility
    scenes20 = _build_pacing_scenes(20, 108.0)
    assert check_see_say_beat_density(scenes20, format_profile="serialized_detail_short") == []

    # Mode A (`short_9x16`) stays strict on ~4.13s/beat holds
    strict_errs = check_see_say_beat_density(scenes15, format_profile="short_9x16")
    assert strict_errs


def test_plan_chunked_render_timeline_mode_aplus_4_zero_overhang_chunks() -> None:
    # 15 beats -> 4+4+4+3 across 4 Colab T4 GPUs, 0 overhang
    spec15, tim15 = _make_mode_spec_and_timings(15, 62.0, format_profile="viral_fast_loop_short")
    items15, chunks15, tf15 = plan_chunked_render_timeline(
        spec15, tim15, visual_mode="hybrid_2k", render_mode="single_pass", require_media=False
    )
    assert tf15 == 1860
    assert len(chunks15) == 4
    assert [len(c["clip_indices"]) for c in chunks15] == [4, 4, 4, 3]
    assert all(c["overhang_frames"] == 0 for c in chunks15)
    assert sum(c["expected_frames"] for c in chunks15) == tf15
    assert len(items15) == 15

    # 16 beats -> 4+4+4+4 across 4 Colab T4 GPUs, 0 overhang
    spec16, tim16 = _make_mode_spec_and_timings(16, 64.0, format_profile="viral_fast_loop_short")
    items16, chunks16, tf16 = plan_chunked_render_timeline(
        spec16, tim16, visual_mode="hybrid_2k", render_mode="single_pass", require_media=False
    )
    assert tf16 == 1920
    assert len(chunks16) == 4
    assert [len(c["clip_indices"]) for c in chunks16] == [4, 4, 4, 4]
    assert all(c["overhang_frames"] == 0 for c in chunks16)
    assert sum(c["expected_frames"] for c in chunks16) == tf16
    assert len(items16) == 16

    # 12 beats Mode A -> 3+3+3+3 across 4 chunks
    spec12, tim12 = _make_mode_spec_and_timings(12, 50.0, format_profile="short_9x16")
    _, chunks12, tf12 = plan_chunked_render_timeline(
        spec12, tim12, visual_mode="hybrid_2k", render_mode="single_pass", require_media=False
    )
    assert len(chunks12) == 4
    assert [len(c["clip_indices"]) for c in chunks12] == [3, 3, 3, 3]
    assert all(c["overhang_frames"] == 0 for c in chunks12)
    assert sum(c["expected_frames"] for c in chunks12) == tf12

    # 20 beats Mode B -> 5+5+5+5 preserved
    spec20, tim20 = _make_mode_spec_and_timings(20, 108.0, format_profile="serialized_detail_short")
    _, chunks20, tf20 = plan_chunked_render_timeline(
        spec20, tim20, visual_mode="hybrid_2k", render_mode="single_pass", require_media=False
    )
    assert len(chunks20) == 4
    assert [len(c["clip_indices"]) for c in chunks20] == [5, 5, 5, 5]
    assert all(c["overhang_frames"] == 0 for c in chunks20)
    assert sum(c["expected_frames"] for c in chunks20) == tf20


def test_produce_serialized_short_cli_format_profile_prep_only(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    spec15, _ = _make_mode_spec_and_timings(15, 62.0)
    spec_path = tmp_path / "short_spec.json"
    spec_path.write_text(json.dumps(spec15, ensure_ascii=False, indent=2), encoding="utf-8")

    captured_specs: list[dict[str, Any]] = []

    def fake_run_render_stage(short_spec: dict[str, Any], *_a: Any, **_kw: Any) -> dict[str, Any]:
        captured_specs.append(dict(short_spec))
        return {"status": "prep_only_ok"}

    monkeypatch.setattr("tools.produce_serialized_short.run_render_stage", fake_run_render_stage)

    rc = produce_short_main(["--spec", str(spec_path), "--format-profile", "viral_fast_loop_short", "--prep-only"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["format_profile"] == "viral_fast_loop_short"
    assert captured_specs[-1]["format_profile"] == "viral_fast_loop_short"

    # Default auto infers viral_fast_loop_short for 15 beats
    rc_auto = produce_short_main(["--spec", str(spec_path), "--prep-only"])
    assert rc_auto == 0
    out_auto = json.loads(capsys.readouterr().out)
    assert out_auto["format_profile"] == "viral_fast_loop_short"
    assert "format_profile" not in captured_specs[-1]


def test_run_audio_stage_validates_bounds_and_passes_resolved_profile(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    spec15, _ = _make_mode_spec_and_timings(15, 62.0)
    spec_dir = tmp_path / "ep_aplus"
    work_root = spec_dir / "_work_short"
    lint_dir = work_root / "lint"
    lint_dir.mkdir(parents=True, exist_ok=True)
    (lint_dir / "brief.json").write_text(json.dumps({"format_profile": "viral_fast_loop_short"}), encoding="utf-8")
    (lint_dir / "content.json").write_text(
        json.dumps({"scenes": _build_pacing_scenes(15, 62.0)}),
        encoding="utf-8",
    )

    ref_wav = tmp_path / "reference.wav"
    ref_wav.write_bytes(b"RIFF")

    monkeypatch.setattr(audio_epic, "SYS_DIR", tmp_path)
    (tmp_path / "assets/voices/ch_su_ke_lai").mkdir(parents=True, exist_ok=True)
    (tmp_path / "assets/voices/ch_su_ke_lai/reference.wav").write_bytes(b"RIFF")
    monkeypatch.setattr(audio_epic, "load_voice_profile", lambda _cid, root=None: {"source_speed": 1.0, "reference_text": "ok"})
    monkeypatch.setattr(audio_epic, "_utterance_ok", lambda _p, _s: True)

    beat_dur_holder = {"sec": 62.0 / 15.0}

    def fake_assemble_single_beat(b: dict[str, Any], **_kw: Any) -> dict[str, Any]:
        dur = beat_dur_holder["sec"]
        n_samples = int(round(dur * audio_epic.TARGET_SR))
        wf = np.zeros((n_samples, 2), dtype=np.float32)
        return {
            "waveform": wf,
            "n_samples": n_samples,
            "atempo_used": 1.10,
            "micro_gain_db": 0.0,
            "gap_after_sec": 0.1,
            "pause_sec": 0.0,
            "speech_duration_sec": dur - 0.1,
            "duration_sec": dur,
            "parts": [{
                "type": "speech",
                "seg_idx": 0,
                "text": b["tts_text"],
                "local_start_sec": 0.0,
                "local_end_sec": dur - 0.1,
                "waveform": wf[: max(1, n_samples - 4800)],
            }],
        }

    def fake_write_wav_stereo(path: Path, arr: np.ndarray, sr: int = 48000) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(np.zeros((len(arr), 2), dtype=np.int16).tobytes())

    monkeypatch.setattr(audio_epic, "_assemble_single_beat", fake_assemble_single_beat)
    monkeypatch.setattr(audio_epic, "_extract_segment_words_acoustic", lambda *_a, **_kw: [])
    monkeypatch.setattr(audio_epic, "_build_bgm_and_sfx_bed", lambda voice_buf, *_a, **_kw: (np.zeros_like(voice_buf), np.zeros_like(voice_buf), {"placed_events": []}))
    monkeypatch.setattr(audio_epic, "_write_wav_stereo", fake_write_wav_stereo)
    monkeypatch.setattr(audio_epic, "polish_lufs_true_peak", lambda *_a, **_kw: {"integrated_lufs": -11.0, "true_peak_dbtp": -1.2})
    monkeypatch.setattr(audio_epic, "lint_cta", lambda *_a, **_kw: [])

    seen_profiles: list[str | None] = []
    real_check = check_see_say_beat_density

    def spy_check(scenes: list[dict[str, Any]], format_profile: str | None = None) -> list[str]:
        seen_profiles.append(format_profile)
        return real_check(scenes, format_profile=format_profile)

    monkeypatch.setattr(audio_epic, "check_see_say_beat_density", spy_check)

    # 1. Valid 15-beat 62s Mode A+ passes and writes format_profile into audio_timings.json
    res = run_audio_stage(spec15, spec_dir, work_root)
    assert res["status"] == "completed"
    assert res["format_profile"] == "viral_fast_loop_short"
    assert seen_profiles == ["viral_fast_loop_short"]
    timings_data = json.loads((spec_dir / "audio_timings.json").read_text(encoding="utf-8"))
    assert timings_data["format_profile"] == "viral_fast_loop_short"
    assert 52.0 <= timings_data["total_duration_sec"] <= 75.0

    # 2. Too-short 45s fails Mode A+ bounds [52.0s, 75.0s]
    beat_dur_holder["sec"] = 45.0 / 15.0
    with pytest.raises(RuntimeError, match="out of bounds"):
        run_audio_stage(spec15, spec_dir, work_root)

    # 3. Too-long 80s fails Mode A+ bounds [52.0s, 75.0s]
    beat_dur_holder["sec"] = 80.0 / 15.0
    with pytest.raises(RuntimeError, match="out of bounds"):
        run_audio_stage(spec15, spec_dir, work_root)
