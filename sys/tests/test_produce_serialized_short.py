"""Unit and CLI tests for the modular Single-Pass Turbo Serialized Short Engine."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
import short_engine
from tools.produce_serialized_short import (
    build_kenburns_filter,
    classify_hybrid_beats,
    main,
    plan_chunked_render_timeline,
    render_heroic_banner_png,
    resolve_worker_count,
    select_idle_colab_accounts,
    slice_ass_for_window,
    synthesize_heroic_epic_score,
)


def _make_synthetic_28_beat_spec_and_timings() -> tuple[dict, dict]:
    beats: list[dict] = []
    t_beats: list[dict] = []
    dur_sec = (4371 / 30.0) / 28.0
    cur = 4 / 30.0
    for i in range(28):
        bid = f"B{i:02d}"
        act = 1 if i < 5 else (2 if i < 8 else (3 if i < 14 else (4 if i < 22 else 5)))
        if i == 0:
            role, stype, deliv, tmode = "hook", "live_action", "climax_heroic", "seam"
        elif i in (3, 7, 12, 22, 24):
            role, stype, deliv, tmode = "mechanism", "tactical_sand_table", "tactical_breakdown", "seam"
        elif i == 17:
            role, stype, deliv, tmode = "twist", "live_action", "urgent_escalation", "frame_link"
        elif i == 18:
            role, stype, deliv, tmode = "mechanism", "live_action", "tactical_breakdown", "seam"
        elif i in (2, 11):
            role, stype, deliv, tmode = "mechanism", "live_action", "tactical_breakdown", "seam"
        elif i == 23:
            role, stype, deliv, tmode = "payoff", "live_action", "reflective_lesson", "seam"
        else:
            role, stype, deliv, tmode = "context", "live_action", "narrative_cinema", "seam"

        end_t = (4375 / 30.0) if i == 27 else (cur + dur_sec)
        beats.append({
            "beat_index": i,
            "beat_id": bid,
            "act": act,
            "role": role,
            "scene_type": stype,
            "delivery_mode": deliv,
            "transition_mode": tmode,
            "camera_move": ("push_in", "pull_back", "truck_lateral", "orbit", "crane_up")[i % 5],
            "clip_duration_seconds": 6,
        })
        t_beats.append({
            "beat_id": bid,
            "start_sec": round(cur, 6),
            "end_sec": round(end_t, 6),
            "duration_sec": round(end_t - cur, 6),
        })
        cur = end_t

    return {"job_id": "synth_28", "channel_id": "su_ke_lai", "beats": beats}, {"total_duration_sec": round(4375 / 30.0, 6), "beats": t_beats}


def _make_synthetic_20_beat_v3_spec_and_timings() -> tuple[dict, dict]:
    beats: list[dict] = []
    t_beats: list[dict] = []
    total_sec = 108.0
    total_frames = int(round(total_sec * 30))
    dur_sec = ((total_frames - 4) / 30.0) / 20.0
    cur = 4 / 30.0
    flow_set = {0, 1, 4, 6, 8, 11, 12, 13, 14, 15, 16, 19}
    for i in range(20):
        bid = f"B{i:02d}"
        act = 1 if i < 5 else (2 if i < 7 else (3 if i < 10 else (4 if i < 17 else 5)))
        override = "flow_video" if i in flow_set else "2k_native_kenburns"
        deliv = "tense_whisper" if i in (10, 11, 12) else ("climax_heroic" if i in (0, 14, 15, 16, 19) else "narrative_cinema")
        end_t = total_sec if i == 19 else (cur + dur_sec)
        beats.append({
            "beat_index": i,
            "beat_id": bid,
            "act": act,
            "role": "silence_vacuum" if i == 12 else ("twist" if i in (13, 14) else "context"),
            "scene_type": "live_action",
            "asset_mode_override": override,
            "delivery_mode": deliv,
            "transition_mode": "seam",
            "camera_move": ("push_in", "pull_back", "truck_lateral", "crane_up", "orbit")[i % 5],
            "clip_duration_seconds": 6,
        })
        t_beats.append({"beat_id": bid, "start_sec": round(cur, 6), "end_sec": round(end_t, 6), "duration_sec": round(end_t - cur, 6)})
        cur = end_t

    hud_stamps = [
        {"beat_id": "B00", "kind": "heroic_banner", "headline": "KHÔNG 1 MŨI TÊN", "font_size": 136, "anchor_y": 150},
        {"beat_id": "B05", "kind": "heroic_banner", "headline": "LỪA THỜI GIAN", "font_size": 136, "anchor_y": 150},
        {"beat_id": "B09", "kind": "heroic_banner", "headline": "BỊT MẮT ĐỊCH", "font_size": 136, "anchor_y": 150},
        {"beat_id": "B13", "kind": "heroic_banner", "headline": "VÒNG LỬA RỰC TRỜI", "font_size": 136, "anchor_y": 150},
        {"beat_id": "B17", "kind": "heroic_banner", "headline": "MƯU TRÍ QUANG TRUNG", "font_size": 136, "anchor_y": 150},
    ]
    spec = {
        "job_id": "synth_20_v3",
        "channel_id": "su_ke_lai",
        "bgm_plan": {"mode": "heroic_vietnam_epic", "silence_vacuum": {"beat_id": "B12"}, "climax_beats": ["B13", "B14", "B15", "B16"], "proud_beats": ["B17", "B18", "B19"]},
        "hud_stamps": hud_stamps,
        "beats": beats,
    }
    return spec, {"total_duration_sec": total_sec, "beats": t_beats}


def test_classify_hybrid_beats_full_video_hybrid_2k_and_override() -> None:
    spec, _ = _make_synthetic_28_beat_spec_and_timings()
    spec["beats"][14].update({"act": 4, "role": "mechanism", "delivery_mode": "tactical_breakdown"})
    spec["beats"][18].update({"act": 5, "scene_type": "tactical_sand_table", "role": "mechanism", "delivery_mode": "tactical_breakdown"})

    assert all(b["asset_mode"] == "flow_video" for b in classify_hybrid_beats(spec, visual_mode="full_video"))
    by_id = {b["beat_id"]: b for b in classify_hybrid_beats(spec, visual_mode="hybrid_2k")}
    assert by_id["B00"]["asset_mode"] == "flow_video"
    assert by_id["B14"]["asset_mode"] == "flow_video"
    assert by_id["B17"]["asset_mode"] == "flow_video"
    assert by_id["B18"]["asset_mode"] == "flow_video"
    for bid in ("B02", "B03", "B07", "B11", "B12", "B22", "B23", "B24"):
        assert by_id[bid]["asset_mode"] == "2k_native_kenburns"

    spec20, _ = _make_synthetic_20_beat_v3_spec_and_timings()
    cls20 = classify_hybrid_beats(spec20, visual_mode="hybrid_2k")
    assert sum(1 for b in cls20 if b["asset_mode"] == "flow_video") == 12
    assert sum(1 for b in cls20 if b["asset_mode"] == "2k_native_kenburns") == 8
    assert all(b["asset_mode"] == "flow_video" for b in classify_hybrid_beats(spec20, visual_mode="full_video"))


def test_plan_chunked_render_timeline_single_pass_and_two_pass() -> None:
    spec28, tim28 = _make_synthetic_28_beat_spec_and_timings()
    items28, chunks28, tf28 = plan_chunked_render_timeline(spec28, tim28, visual_mode="hybrid_2k", render_mode="two_pass", require_media=False)
    assert len(chunks28) == 4 and [len(c["clip_indices"]) for c in chunks28] == [7, 7, 7, 7]
    assert tf28 == 4375 and sum(chk["chunk_base_frames"] for chk in chunks28) == 4375
    assert items28[17]["overlap_frames"] == 2 and items28[18]["trim_lead_frame"] is True

    spec20, tim20 = _make_synthetic_20_beat_v3_spec_and_timings()
    items20, chunks20, tf20 = plan_chunked_render_timeline(spec20, tim20, visual_mode="hybrid_2k", render_mode="single_pass", require_media=False)
    assert tf20 == 3240 and len(chunks20) == 4 and [len(c["clip_indices"]) for c in chunks20] == [5, 5, 5, 5]
    assert all(chk["overhang_frames"] == 0 for chk in chunks20)
    assert sum(chk["expected_frames"] for chk in chunks20) == 3240
    assert sum(1 for it in items20 if it["asset_mode"] == "flow_video") == 12
    assert chunks20[0]["has_poster"] is True


def test_render_heroic_banner_png_enforces_min_132px_and_max_4_words() -> None:
    banner_1, sz_1 = render_heroic_banner_png({"headline": "KHÔNG 1 MŨI TÊN", "font_size": 80})
    assert sz_1 == 132 and banner_1.mode == "RGBA" and banner_1.width <= 1400
    banner_2, sz_2 = render_heroic_banner_png({"headline": "MƯU TRÍ QUANG TRUNG", "font_size": 140})
    assert sz_2 == 140 and banner_2.height >= 180
    with pytest.raises(ValueError, match="1..4 words"):
        render_heroic_banner_png({"headline": "QUÁ NĂM TỪ TRÊN MÀN"})
    with pytest.raises(ValueError, match="1..4 words"):
        render_heroic_banner_png({"headline": "   "})


def test_slice_ass_for_window_rebases_and_clamps(tmp_path: Path) -> None:
    src = tmp_path / "full.ass"
    src.write_text(
        "[Script Info]\nPlayResX: 1440\n\n[V4+ Styles]\nStyle: KineticRed,Noto Sans,132,&H00303BFF\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        "Dialogue: 0,0:00:02.00,0:00:05.00,KineticRed,,0,0,0,,Một\n"
        "Dialogue: 0,0:00:26.00,0:00:28.50,KineticRed,,0,0,0,,Hai\n"
        "Dialogue: 0,0:00:29.50,0:00:31.00,KineticRed,,0,0,0,,Ba\n",
        encoding="utf-8",
    )
    out = slice_ass_for_window(src, 27.0, 30.0, tmp_path / "chunk.ass")
    lines = [ln for ln in out.read_text(encoding="utf-8").splitlines() if ln.startswith("Dialogue:")]
    assert lines == [
        "Dialogue: 0,0:00:00.00,0:00:01.50,KineticRed,,0,0,0,,Hai",
        "Dialogue: 0,0:00:02.50,0:00:03.00,KineticRed,,0,0,0,,Ba",
    ]


def test_synthesize_heroic_epic_score_climax_stronger_than_vacuum() -> None:
    spec, tim = _make_synthetic_20_beat_v3_spec_and_timings()
    measured = [{"beat_id": b["beat_id"], "act": b["act"], "role": b["role"], "delivery_mode": b["delivery_mode"], "start_sec": t["start_sec"], "end_sec": t["end_sec"]} for b, t in zip(spec["beats"], tim["beats"], strict=True)]
    sr = 48000
    score = synthesize_heroic_epic_score(measured, spec, int(tim["total_duration_sec"] * sr), sr=sr)
    assert score.shape == (int(tim["total_duration_sec"] * sr), 2) and np.isfinite(score).all()
    b12 = measured[12]
    b14 = measured[14]
    vac_slice = score[int(b12["start_sec"] * sr) : int((b12["start_sec"] + 2.0) * sr)]
    clx_slice = score[int(b14["start_sec"] * sr) : int(b14["end_sec"] * sr)]
    vac_rms = float(np.sqrt(np.mean(vac_slice ** 2)))
    clx_rms = float(np.sqrt(np.mean(clx_slice ** 2)))
    assert clx_rms > vac_rms * 5.0


def test_resolve_worker_count_and_kenburns_trajectories() -> None:
    assert 2 <= resolve_worker_count("auto") <= 6
    assert 2 <= resolve_worker_count("auto", stage="image") <= 6
    assert 2 <= resolve_worker_count("auto", stage="video") <= 3
    assert resolve_worker_count("9") == 9
    assert resolve_worker_count(0) == 1
    expected_z = {
        "push_in": "z='1.0+0.12*(on/119)'",
        "pull_back": "z='1.12-0.12*(on/119)'",
        "truck_lateral": "z='1.12'",
        "tracking_alongside": "z='1.12'",
        "crane_up": "z='1.12'",
        "orbit": "z='1.04+0.08*(on/119)'",
    }
    for move, z_expr in expected_z.items():
        kb = build_kenburns_filter(move, 120)
        assert kb.startswith("scale=1698:3020:flags=bicubic:")
        assert z_expr in kb
        assert ":d=120:s=1440x2560:fps=30,setsar=1" in kb


def test_select_idle_colab_accounts_probes_with_refresh_auth_and_fast_boot_order(monkeypatch, tmp_path: Path) -> None:
    probe_server_calls, probe_calls = [], []

    class FakePoolManager:
        binary = "/usr/bin/colab"

        def get_status(self, probe_server: bool = False) -> dict:
            probe_server_calls.append(probe_server)
            return {
                "workers": [
                    {"id": "account-01", "state": "healthy", "external_lock_busy": False, "local_sessions": []},
                    {"id": "account-02", "state": "healthy", "external_lock_busy": False, "local_sessions": []},
                    {"id": "account-08", "state": "healthy", "external_lock_busy": False, "local_sessions": []},
                    {"id": "account-13", "state": "healthy", "external_lock_busy": False, "local_sessions": []},
                ]
            }

    class FakeBudgets:
        path = tmp_path / "budgets.json"

        def read(self) -> dict:
            return {"aliases": {f"colab:account-{k}": f"id-{k}" for k in ("01", "02", "08", "13")}}

        def snapshot(self, alias: str) -> dict:
            base = {"identity_configured": True, "blocks": {}, "allocated_sessions": [], "uncertain": False, "needs_service_recheck": False, "available_seconds": 12000.0}
            if alias == "colab:account-02":
                return {**base, "blocks": {"colab": {"error": "429"}}}
            if alias == "colab:account-08":
                return {**base, "needs_service_recheck": True}
            return base

    class FakeClient:
        def __init__(self, *_a, **_kw) -> None:
            pass

        def _budgets(self) -> FakeBudgets:
            return FakeBudgets()

    def fake_assign(_bin: str, acc: str, session: str, *, refresh_auth: bool = False) -> dict:
        probe_calls.append((acc, session, refresh_auth))
        assert refresh_auth is True
        return {"verified": True, "assignment_count": 1 if acc == "account-13" else 0}

    target_mod = sys.modules[select_idle_colab_accounts.__module__]
    assert target_mod is short_engine
    monkeypatch.setattr(target_mod, "ColabPoolManager", FakePoolManager)
    monkeypatch.setattr(target_mod, "Client", FakeClient)
    monkeypatch.setattr(target_mod.colab_accounts, "assignment_state", fake_assign)

    selected = select_idle_colab_accounts("vp-r1-test", max_accounts=4, min_seconds=360.0)
    assert selected == ["account-01"]
    assert probe_server_calls == [False]
    assert probe_calls == [("account-01", "vp-r1-test", True), ("account-13", "vp-r1-test", True)]


def test_cli_prep_only_validates_single_pass_20_beat_v3(tmp_path: Path, capsys) -> None:
    spec, tim = _make_synthetic_20_beat_v3_spec_and_timings()
    job_dir = tmp_path / "ep06_v3"
    job_dir.mkdir()
    spec_path = job_dir / "ep06_p1_short_spec.json"
    spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    (job_dir / "audio_timings.json").write_text(json.dumps(tim, ensure_ascii=False), encoding="utf-8")

    out_bench = job_dir / "bench.mp4"
    rc = main(["--spec", str(spec_path), "--prep-only", "--render-mode", "single_pass", "--visual-mode", "hybrid_2k", "--out-mp4", str(out_bench)])
    assert rc == 0
    r = json.loads(capsys.readouterr().out)["render"]
    assert r["prep_only"] is True and r["render_mode"] == "single_pass"
    assert r["total_beats"] == 20 and r["flow_video_beats"] == 12 and r["kenburns_2k_beats"] == 8
    assert r["total_frames"] == 3240 and r["hud_stamps_count"] == 5
    assert [c["items"] for c in r["chunks"]] == [5, 5, 5, 5]
    assert all(c["overhang_frames"] == 0 for c in r["chunks"])
    assert Path(r["hud_stamps_preview"]).is_file() and not out_bench.exists()


def test_run_flow_stage_b_maps_orchestrator_clip_ids_to_beat_indices(monkeypatch, tmp_path: Path) -> None:
    import short_engine.flow_stage as fs_mod
    from PIL import Image

    spec, _ = _make_synthetic_20_beat_v3_spec_and_timings()
    spec_dir = tmp_path / "job_b"
    frames_dir = spec_dir / "frames"
    frames_dir.mkdir(parents=True)
    rng = np.random.default_rng(42)
    for b in spec["beats"]:
        arr = rng.integers(0, 255, (1920, 1080, 3), dtype=np.uint8)
        Image.fromarray(arr, mode="RGB").save(frames_dir / f"beat_{b['beat_index']:02d}.png")

    class FakeOrchestrator:
        def __init__(self, spec, work_dir, **_kwargs) -> None:
            self.spec = spec
            self.clips_dir = Path(work_dir) / "clips"
            self.clips_dir.mkdir(parents=True, exist_ok=True)

        def run(self) -> dict:
            out_clips = []
            for idx, sp in enumerate(self.spec.scene_pairs):
                cid = f"clip_{idx:03d}_{sp.id}"
                mp = self.clips_dir / f"{cid}.mp4"
                mp.write_bytes(b"fake-mp4-" + sp.id.encode() + b"\x00" * 200_000)
                out_clips.append({"clip_id": cid, "output_mp4_path": str(mp)})
            return {"clips": out_clips, "total_credit_cost": 120, "credits_deducted": {"profile_en17": 120}}

    monkeypatch.setattr(fs_mod, "FlowVideoChainOrchestrator", FakeOrchestrator)
    monkeypatch.setattr(fs_mod, "_cleanup_all_chrome", lambda: None)

    res = fs_mod.run_flow_stage_b(spec, spec_dir, spec_dir / "_work_short", visual_mode="hybrid_2k", max_workers=2)
    assert res["clips_count"] == 12
    assert (spec_dir / "clips" / "clip_00.mp4").read_bytes().startswith(b"fake-mp4-B00")
    assert (spec_dir / "clips" / "clip_04.mp4").read_bytes().startswith(b"fake-mp4-B04")
    assert (spec_dir / "clips" / "clip_19.mp4").read_bytes().startswith(b"fake-mp4-B19")
    assert not (spec_dir / "clips" / "clip_02.mp4").exists()


def test_run_flow_stage_b_rejects_undersized_clip_and_stage_a_copies_sidecar(monkeypatch, tmp_path: Path) -> None:
    import short_engine.flow_stage as fs_mod
    from PIL import Image

    spec, _ = _make_synthetic_20_beat_v3_spec_and_timings()
    for b in spec["beats"]:
        b["prompt"] = f"35mm cinema prompt {b['beat_id']}"
    spec["thumbnail_spec"] = {"prompt": "thumb"}
    spec_dir = tmp_path / "job_ab"
    work_root = spec_dir / "_work_short"
    rng = np.random.default_rng(7)

    class FakePool:
        def __init__(self, **_kwargs) -> None:
            self.tasks: list[dict] = []

        def start(self) -> None:
            pass

        def submit_task(self, payload: dict, priority: int = 0) -> None:
            self.tasks.append(payload)

        def wait_completion(self, timeout: float = 0.0) -> bool:
            for t in self.tasks:
                raw_p = Path(t["output_path"])
                raw_p.parent.mkdir(parents=True, exist_ok=True)
                arr = rng.integers(0, 255, (1376, 768, 3), dtype=np.uint8)
                Image.fromarray(arr, mode="RGB").save(raw_p, format="JPEG")
                raw_p.with_suffix(".json").write_text(
                    json.dumps({"forgeId": f"mid_{t['id']}", "profile_id": "profile_en18"}),
                    encoding="utf-8",
                )
            return True

        def shutdown(self) -> None:
            pass

    monkeypatch.setattr(fs_mod, "PersistentWorkerPool", FakePool)
    monkeypatch.setattr(fs_mod, "_cleanup_all_chrome", lambda: None)

    stage_a_res = fs_mod.run_flow_stage_a(spec, spec_dir, work_root, max_workers=4)
    assert stage_a_res["generated_count"] == 21
    sc0 = json.loads((spec_dir / "frames" / "beat_00.json").read_text(encoding="utf-8"))
    assert sc0["forgeId"] == "mid_short_beat_00"
    assert sc0["profile_id"] == "profile_en18"

    class UndersizedOrchestrator:
        def __init__(self, spec, work_dir, **_kwargs) -> None:
            self.spec = spec
            self.clips_dir = Path(work_dir) / "clips"
            self.clips_dir.mkdir(parents=True, exist_ok=True)

        def run(self) -> dict:
            out_clips = []
            for idx, sp in enumerate(self.spec.scene_pairs):
                cid = f"clip_{idx:03d}_{sp.id}"
                mp = self.clips_dir / f"{cid}.mp4"
                mp.write_bytes(b"too-small")
                out_clips.append({"clip_id": cid, "output_mp4_path": str(mp)})
            return {"clips": out_clips, "total_credit_cost": 0, "credits_deducted": {}}

    monkeypatch.setattr(fs_mod, "FlowVideoChainOrchestrator", UndersizedOrchestrator)
    with pytest.raises(RuntimeError, match="without valid >200KB clips"):
        fs_mod.run_flow_stage_b(spec, spec_dir, work_root, visual_mode="hybrid_2k", max_workers=3)


def test_remote_single_pass_chunk_script_has_clean_base_prefix_and_fast_kenburns() -> None:
    import short_engine.render_single_pass as rsp_mod

    kb = build_kenburns_filter("push_in", 120)
    assert kb.startswith("scale=1698:3020:flags=bicubic:")
    assert "z='1.0+0.12*(on/119)'" in kb
    assert 'base_prefix = "[vposter][vchunk]concat=n=2:v=1:a=0," if has_poster else "[vchunk]"' in rsp_mod.REMOTE_SINGLE_PASS_CHUNK_SCRIPT
    assert 'fc.append(f"{base_prefix}fps={fps}' in rsp_mod.REMOTE_SINGLE_PASS_CHUNK_SCRIPT

    for script in (rsp_mod.REMOTE_SINGLE_PASS_CHUNK_SCRIPT, rsp_mod.REMOTE_PASS1_CHUNK_SCRIPT):
        assert 'dseg = f"{delogo_f}," if delogo_f else ""' in script
        assert "{ce['kenburns_filter']},{dseg}unsharp=3:3:0.45:3:3:0.25" in script
        assert 'cmd.extend(["-i", "poster_9x16.png"])' in script
        assert "zoompan=z='1.0+0.08*(on/{pn})'" in script
        assert "trim=end_frame={poster_frames}" in script


def test_write_short_kinetic_ass_2k_groups_phrases_cleanly(tmp_path: Path) -> None:
    from short_engine.audio_epic import write_short_kinetic_ass_2k

    # 5-word clause + emphatic 3-word clause across same/next segments
    words = [
        {"beat_id": "B00", "seg_idx": 0, "word": "Đêm", "start": 0.00, "end": 0.22, "seg_end": 1.40},
        {"beat_id": "B00", "seg_idx": 0, "word": "mùng", "start": 0.22, "end": 0.44, "seg_end": 1.40},
        {"beat_id": "B00", "seg_idx": 0, "word": "ba", "start": 0.44, "end": 0.68, "seg_end": 1.40},
        {"beat_id": "B00", "seg_idx": 0, "word": "tháng", "start": 0.68, "end": 0.94, "seg_end": 1.40},
        {"beat_id": "B00", "seg_idx": 0, "word": "Giêng,", "start": 0.94, "end": 1.32, "seg_end": 1.40},
        {"beat_id": "B00", "seg_idx": 1, "word": "không", "start": 1.50, "end": 1.75, "seg_end": 2.40},
        {"beat_id": "B00", "seg_idx": 1, "word": "một", "start": 1.75, "end": 2.00, "seg_end": 2.40},
        {"beat_id": "B00", "seg_idx": 1, "word": "tiếng!", "start": 2.00, "end": 2.35, "seg_end": 2.40},
    ]
    out_ass = write_short_kinetic_ass_2k(words, total_duration=3.0, out_ass=tmp_path / "sub.ass")
    text = out_ass.read_text(encoding="utf-8")
    assert "Style: KineticRed,Noto Sans,132," in text
    assert "Style: KineticYellow,Noto Sans,132," in text

    dialogues = [ln for ln in text.splitlines() if ln.startswith("Dialogue:")]
    assert len(dialogues) == 3
    parsed = [d.split(",", 9) for d in dialogues]
    texts = [p[9] for p in parsed]
    styles = [p[3] for p in parsed]
    assert texts == ["Đêm mùng ba", "tháng Giêng", "không một tiếng"]
    assert styles == ["KineticYellow", "KineticYellow", "KineticRed"]
    assert all(2 <= len(t.split()) <= 4 for t in texts)
    assert parsed[0][1] == "0:00:00.00" and parsed[2][1] == "0:00:01.50"

    sliced = slice_ass_for_window(out_ass, 0.50, 2.20, tmp_path / "chunk.ass")
    s_lines = [ln for ln in sliced.read_text(encoding="utf-8").splitlines() if ln.startswith("Dialogue:")]
    assert len(s_lines) == 3
    assert s_lines[0].endswith(",Đêm mùng ba") and s_lines[-1].endswith(",không một tiếng")


def test_clear_air_exit_seams_and_beat_matched_xfade_transitions() -> None:
    import short_engine.render_single_pass as rsp_mod
    from channels.vn_flow_video_formulas import VN_FLOW_VIDEO_FORMULAS
    from flow_video.motion_library import EXIT_SEAMS

    # 1. Anti-smoke-spam EXIT_SEAMS check
    dust = EXIT_SEAMS["dust_smoke_cloud"]
    assert "fills the frame" not in dust["final_second_sentence"].lower()
    assert "crisp focus" in dust["final_second_sentence"].lower()
    assert "warm torch embers" in dust["final_second_sentence"].lower()
    assert "kurosawa" in EXIT_SEAMS["edge_pass"]["final_second_sentence"].lower()
    assert "caravaggio" in EXIT_SEAMS["dark_opening"]["final_second_sentence"].lower()
    assert "bamboo" in EXIT_SEAMS["leaves_wipe"]["final_second_sentence"].lower()
    assert "anamorphic" in EXIT_SEAMS["white_flash"]["final_second_sentence"].lower()
    assert "rack-focus" in EXIT_SEAMS["final_hold"]["final_second_sentence"].lower()

    # 2. Clear-air default style lock check (zero blanket mist/fog tokens)
    skl = VN_FLOW_VIDEO_FORMULAS["su_ke_lai"]
    for field in ("visual_style_lock", "style_description", "continuity_anchor"):
        low = skl[field].lower()
        assert "crisp optical clarity" in low
        assert "river mist" not in low
        assert "gunsmoke fog" not in low
        assert "battlefield mist" not in low

    # 3. Beat-matched xfade rotation & exact expected_frames preservation
    spec20, tim20 = _make_synthetic_20_beat_v3_spec_and_timings()
    seams = ("dark_opening", "edge_pass", "leaves_wipe", "white_flash", "final_hold")
    for idx, b in enumerate(spec20["beats"]):
        b["exit_seam"] = seams[idx % len(seams)]
    items, chunks, tf = plan_chunked_render_timeline(spec20, tim20, visual_mode="hybrid_2k", render_mode="single_pass", require_media=False)
    assert sum(chk["expected_frames"] for chk in chunks) == tf
    transitions = {it["xfade_transition"] for it in items}
    assert {"fadeblack", "smoothleft", "smoothright", "circleopen"}.issubset(transitions)
    assert "xfade=transition={tr}:" in rsp_mod.REMOTE_SINGLE_PASS_CHUNK_SCRIPT
    assert "xfade=transition={tr}:" in rsp_mod.REMOTE_PASS1_CHUNK_SCRIPT


def test_run_flow_stage_a_rescues_valid_raw_staging_without_chrome(monkeypatch, tmp_path: Path) -> None:
    import short_engine.flow_stage as fs_mod
    from PIL import Image

    spec20, _ = _make_synthetic_20_beat_v3_spec_and_timings()
    spec20["beats"] = spec20["beats"][:1]
    spec_dir = tmp_path / "ep_rescue"
    work_root = spec_dir / "_work_short"
    staging_dir = work_root / "flow_raw_staging"
    staging_dir.mkdir(parents=True, exist_ok=True)

    # Create valid large noisy RGB JPEGs (> 30KB) in flow_raw_staging
    rng = np.random.default_rng(7)
    arr = rng.integers(0, 255, (1376, 768, 3), dtype=np.uint8)
    Image.fromarray(arr, mode="RGB").save(staging_dir / "short_beat_00.jpg", quality=95)
    (staging_dir / "short_beat_00.json").write_text('{"forgeId":"f0","profile_id":"p1"}', encoding="utf-8")
    Image.fromarray(arr, mode="RGB").save(staging_dir / "short_thumb_9x16.jpg", quality=95)

    def _forbid_pool(*_a, **_kw):
        raise AssertionError("PersistentWorkerPool should NOT start when staging assets rescue 100% of jobs")

    monkeypatch.setattr(fs_mod, "PersistentWorkerPool", _forbid_pool)
    res = fs_mod.run_flow_stage_a(spec20, spec_dir, work_root, max_workers=2)
    assert res["status"] == "completed"
    assert res["generated_count"] == 0
    assert (spec_dir / "frames" / "beat_00.png").is_file()
    assert (spec_dir / "frames" / "beat_00.json").is_file()
    assert (spec_dir / "thumbnail_9x16.png").is_file()


def test_stage_a_uses_beluga_zero_credit_specialists_and_falls_back_gracefully(monkeypatch, tmp_path: Path) -> None:
    import short_engine.flow_stage as fs_mod
    from flow_cdp.credit_ledger import CreditLedger
    from PIL import Image

    monkeypatch.delenv("VP_FLOW_PROFILES", raising=False)
    credits_path = tmp_path / "credits.json"
    ledger = CreditLedger(path=credits_path)
    for pid, bal, tier, ts in (
        ("profile_ultra", 25000, 2, 300.0),
        ("profile_pool", 600, 1, 200.0),
        ("profile_zero", 0, 0, 100.0),
        ("profile_low4", 4, 0, 120.0),
    ):
        ledger.set_credits(pid, bal, status=("active" if bal > 0 else "exhausted"))
        with ledger._locked_store() as data:
            data["profiles"][pid]["paygate_tier"] = tier
            data["profiles"][pid]["last_used_at"] = ts

    configured = [
        {"name": "profile_ultra", "cdp_port": 9270},
        {"name": "profile_pool", "cdp_port": 9230},
        {"name": "profile_low4", "cdp_port": 9266},
        {"name": "profile_zero", "cdp_port": 9226},
    ]

    ordered = fs_mod._resolve_stage_a_beluga_profiles(profiles=configured, credits_path=credits_path)
    assert [p["name"] for p in ordered] == ["profile_zero", "profile_low4", "profile_pool", "profile_ultra"]

    # Fallback when CreditLedger.select_beluga_zero_credit_specialists fails
    class BrokenLedger:
        def __init__(self, **_kw) -> None:
            pass

        def select_beluga_zero_credit_specialists(self, **_kw):
            raise RuntimeError("ledger unavailable")

    monkeypatch.setattr(fs_mod, "CreditLedger", BrokenLedger)
    fallback = fs_mod._resolve_stage_a_beluga_profiles(profiles=configured, credits_path=tmp_path / "missing.json")
    assert [p["name"] for p in fallback] == [p["name"] for p in configured]

    # Verify run_flow_stage_a passes specialist-ordered profiles into PersistentWorkerPool
    seen_profiles: list[list[str]] = []

    class CapturePool:
        def __init__(self, profiles, **_kw) -> None:
            seen_profiles.append([str(p.get("name") or p.get("id")) for p in profiles])
            self.tasks: list[dict] = []

        def start(self) -> None:
            pass

        def submit_task(self, payload: dict, priority: int = 0) -> None:
            self.tasks.append(payload)

        def wait_completion(self, timeout: float = 0.0) -> bool:
            rng = np.random.default_rng(11)
            for t in self.tasks:
                raw_p = Path(t["output_path"])
                raw_p.parent.mkdir(parents=True, exist_ok=True)
                arr = rng.integers(0, 255, (1376, 768, 3), dtype=np.uint8)
                Image.fromarray(arr, mode="RGB").save(raw_p, format="JPEG")
            return True

        def shutdown(self) -> None:
            pass

    monkeypatch.setattr(fs_mod, "CreditLedger", lambda path=None: CreditLedger(path=credits_path))
    monkeypatch.setattr(fs_mod, "get_all_configured_profiles", lambda: configured)
    monkeypatch.setattr(fs_mod, "PersistentWorkerPool", CapturePool)
    monkeypatch.setattr(fs_mod, "_cleanup_all_chrome", lambda: None)

    spec_dir = tmp_path / "stage_a_spec"
    mini_spec = {
        "job_id": "stage_a_specialist_job",
        "channel_id": "su_ke_lai",
        "thumbnail_spec": {"prompt": "thumb"},
        "beats": [{"beat_index": 0, "beat_id": "B00", "prompt": "cinema beat 0"}],
    }
    res = fs_mod.run_flow_stage_a(mini_spec, spec_dir, spec_dir / "_work", max_workers=2)
    assert res["generated_count"] == 2
    assert seen_profiles == [["profile_zero", "profile_low4", "profile_pool", "profile_ultra"]]


def test_chain_planner_explicit_clip_duration_and_v12_omni12_variable_gearbox(monkeypatch, tmp_path: Path) -> None:
    import short_engine.flow_stage as fs_mod
    from flow_cdp import flow_rpc
    from flow_video.chain_planner import build_scene_pair_tasks, plan_tasks
    from flow_video.models import ChainMode, ScenePairSpec, VideoChainSpec
    from PIL import Image

    # 1. Direct chain_planner explicit clip_duration_sec & duration_seconds overrides
    sp4 = ScenePairSpec(id="p4", start_image_path="/a.png", target_duration=7.5, video_model="macaron_cookie", transition_mode="seam")
    sp4.clip_duration_sec = 4  # type: ignore[attr-defined]
    sp6 = ScenePairSpec(id="p6", start_image_path="/a.png", end_image_path="/b.png", target_duration=3.0, video_model="omni_flash", transition_mode="frame_link")
    sp6.clip_duration_sec = 6  # type: ignore[attr-defined]
    sp8 = ScenePairSpec(id="p8", start_image_path="/b.png", target_duration=4.0, video_model="omni_flash", transition_mode="seam")
    sp8.duration_seconds = 8  # type: ignore[attr-defined]
    sp10 = ScenePairSpec(id="p10", start_image_path="/c.png", end_image_path="/d.png", target_duration=5.0, video_model="omni_flash", transition_mode="frame_link")
    sp10.duration_seconds = 10  # type: ignore[attr-defined]

    direct_tasks = build_scene_pair_tasks([sp4, sp6, sp8, sp10], work_dir=tmp_path, aspect="9:16", video_model="omni_flash")
    assert [(t.duration_seconds, t.credit_cost) for t in direct_tasks] == [(4, 12), (6, 18), (8, 24), (10, 30)]

    chain_spec_direct = VideoChainSpec(job_id="direct_plan", mode=ChainMode.SCENE_PAIRS, aspect="9:16", video_model="omni_flash", scene_pairs=[sp4, sp6, sp8, sp10])
    planned_direct = plan_tasks(chain_spec_direct, work_dir=tmp_path)
    assert [(t.duration_seconds, t.credit_cost) for t in planned_direct] == [(4, 12), (6, 18), (8, 24), (10, 30)]

    # 2. Stage B V12 Omni 1.2 Flash 4s/6s/8s/10s variable gearbox routing
    spec_dir = tmp_path / "v12_gearbox"
    frames_dir = spec_dir / "frames"
    frames_dir.mkdir(parents=True)
    rng = np.random.default_rng(19)
    beats = [
        {"beat_index": 0, "beat_id": "B00", "duration_sec": 3.8, "transition_mode": "seam", "asset_mode_override": "flow_video"},
        {"beat_index": 1, "beat_id": "B01", "duration_sec": 4.6, "transition_mode": "frame_link", "end_beat_id": "B02", "asset_mode_override": "flow_video"},
        {"beat_index": 2, "beat_id": "B02", "duration_sec": 7.5, "transition_mode": "seam", "asset_mode_override": "flow_video"},
        {"beat_index": 3, "beat_id": "B03", "duration_sec": 8.9, "transition_mode": "frame_link", "end_beat_id": "B04", "asset_mode_override": "flow_video"},
        {"beat_index": 4, "beat_id": "B04", "duration_sec": 5.5, "clip_duration_sec": 4, "transition_mode": "seam", "asset_mode_override": "flow_video"},
        {"beat_index": 5, "beat_id": "B05", "duration_sec": 6.0, "video_model": "veo_3_1_lite", "transition_mode": "seam", "asset_mode_override": "flow_video"},
    ]
    for b in beats:
        arr = rng.integers(0, 255, (1920, 1080, 3), dtype=np.uint8)
        Image.fromarray(arr, mode="RGB").save(frames_dir / f"beat_{b['beat_index']:02d}.png")

    v12_spec = {
        "job_id": "v12_gearbox_test",
        "channel_id": "su_ke_lai",
        "schema_version": "v12.0",
        "v12_omni12_gearbox": True,
        "beats": beats,
    }
    captured_tasks: list = []

    class InspectOrchestrator:
        def __init__(self, spec, work_dir, **_kwargs) -> None:
            self.spec = spec
            self.work_dir = Path(work_dir)
            self.clips_dir = self.work_dir / "clips"
            self.clips_dir.mkdir(parents=True, exist_ok=True)

        def run(self) -> dict:
            tasks = plan_tasks(self.spec, work_dir=self.work_dir)
            captured_tasks.extend(tasks)
            out_clips = []
            for t in tasks:
                mp = Path(t.output_mp4_path)
                mp.parent.mkdir(parents=True, exist_ok=True)
                mp.write_bytes(b"fake-v12-" + t.clip_id.encode() + b"\x00" * 210_000)
                out_clips.append({"clip_id": t.clip_id, "output_mp4_path": str(mp)})
            return {"clips": out_clips, "total_credit_cost": sum(t.credit_cost for t in tasks), "credits_deducted": {}}

    monkeypatch.setattr(fs_mod, "FlowVideoChainOrchestrator", InspectOrchestrator)
    monkeypatch.setattr(fs_mod, "_cleanup_all_chrome", lambda: None)

    res = fs_mod.run_flow_stage_b(v12_spec, spec_dir, spec_dir / "_work", visual_mode="hybrid_2k", max_workers=2)
    assert res["clips_count"] == 6
    assert res["total_credit_cost"] == 12 + 18 + 24 + 30 + 12 + 10
    assert [(t.video_model, t.duration_seconds, t.credit_cost, bool(t.end_frame_path)) for t in captured_tasks] == [
        ("omni_flash", 4, 12, False),
        ("omni_flash", 6, 18, True),
        ("omni_flash", 8, 24, False),
        ("omni_flash", 10, 30, True),
        ("omni_flash", 4, 12, False),
        ("veo_3_1_lite", 8, 10, False),
    ]
    resolved_rpc = [
        flow_rpc.resolve_video_model(
            t.video_model,
            aspect="9:16",
            duration_seconds=t.duration_seconds,
            has_start_frame=True,
            has_end_frame=bool(t.end_frame_path),
        )
        for t in captured_tasks[:5]
    ]
    assert resolved_rpc == [
        "macaron_cookie_i2v_4s",
        "macaron_cookie_i2v_fl_6s",
        "macaron_cookie_i2v_8s",
        "macaron_cookie_i2v_fl_10s",
        "macaron_cookie_i2v_4s",
    ]


def test_run_flow_stage_b_splits_10s_unbroken_oner_group_across_two_beats(monkeypatch, tmp_path: Path) -> None:
    import subprocess

    import short_engine.flow_stage as fs_mod
    from flow_cdp import flow_rpc
    from flow_video.chain_planner import plan_tasks
    from PIL import Image

    spec_dir = tmp_path / "v12_oner_job"
    frames_dir = spec_dir / "frames"
    frames_dir.mkdir(parents=True)
    rng = np.random.default_rng(23)

    beats = [
        {"beat_index": 0, "beat_id": "B00", "duration_sec": 3.6, "transition_mode": "seam", "motion_prompt": "hook push in"},
        {"beat_index": 1, "beat_id": "B01", "duration_sec": 4.6, "transition_mode": "seam", "oner_group_id": "tam_diep_steadicam", "motion_prompt": "steadicam enters Tam Diep pass"},
        {"beat_index": 2, "beat_id": "B02", "duration_sec": 4.8, "transition_mode": "seam", "oner_group_id": "tam_diep_steadicam", "motion_prompt": "steadicam sweeps past torchlit infantry"},
        {"beat_index": 3, "beat_id": "B03", "duration_sec": 4.4, "transition_mode": "frame_link", "oner_group_id": "underwater_dive", "motion_prompt": "camera dives into river"},
        {"beat_index": 4, "beat_id": "B04", "duration_sec": 4.9, "transition_mode": "frame_link", "end_beat_id": "B05", "oner_group_id": "underwater_dive", "motion_prompt": "camera reveals iron-tipped stakes underwater"},
        {"beat_index": 5, "beat_id": "B05", "duration_sec": 7.1, "transition_mode": "seam", "motion_prompt": "hero wide reveal"},
    ]
    for b in beats:
        arr = rng.integers(0, 255, (1920, 1080, 3), dtype=np.uint8)
        Image.fromarray(arr, mode="RGB").save(frames_dir / f"beat_{b['beat_index']:02d}.png")

    oner_spec = {
        "job_id": "v12_oner_split_test",
        "channel_id": "su_ke_lai",
        "schema_version": "v12.0",
        "beats": beats,
    }
    captured_tasks: list = []

    def _make_high_entropy_mp4(dst: Path, duration_sec: float) -> None:
        dst.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", f"testsrc2=size=540x960:rate=24:duration={duration_sec}",
                "-vf", "noise=alls=28:allf=t+u",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p",
                str(dst),
            ],
            check=True,
            capture_output=True,
        )

    class OnerFakeOrchestrator:
        def __init__(self, spec, work_dir, **_kwargs) -> None:
            self.spec = spec
            self.work_dir = Path(work_dir)

        def run(self) -> dict:
            tasks = plan_tasks(self.spec, work_dir=self.work_dir)
            captured_tasks.extend(tasks)
            out_clips = []
            for t in tasks:
                mp = Path(t.output_mp4_path)
                if t.duration_seconds == 10:
                    _make_high_entropy_mp4(mp, 10.0)
                else:
                    mp.parent.mkdir(parents=True, exist_ok=True)
                    mp.write_bytes(b"fake-single-" + t.clip_id.encode() + b"\x00" * 220_000)
                out_clips.append({"clip_id": t.clip_id, "output_mp4_path": str(mp)})
            return {"clips": out_clips, "total_credit_cost": sum(t.credit_cost for t in tasks), "credits_deducted": {}}

    monkeypatch.setattr(fs_mod, "FlowVideoChainOrchestrator", OnerFakeOrchestrator)
    monkeypatch.setattr(fs_mod, "_cleanup_all_chrome", lambda: None)

    res = fs_mod.run_flow_stage_b(oner_spec, spec_dir, spec_dir / "_work", visual_mode="hybrid_2k", max_workers=2)
    # 6 beats covered by only 4 RPC tasks (2 single + 2 shared 10s oners)
    assert res["clips_count"] == 4
    assert res["oner_pairs_split"] == 2
    assert len(captured_tasks) == 4
    assert [(t.video_model, t.duration_seconds, t.credit_cost) for t in captured_tasks] == [
        ("omni_flash", 4, 12),
        ("omni_flash", 10, 30),
        ("omni_flash", 10, 30),
        ("omni_flash", 8, 24),
    ]

    # Oner 1 (B01+B02): seam 10s (macaron_cookie_i2v_10s), start=B01, no end frame
    t_oner1 = captured_tasks[1]
    assert Path(t_oner1.start_frame_path).name == "beat_01.png"
    assert t_oner1.end_frame_path is None
    assert (
        flow_rpc.resolve_video_model(t_oner1.video_model, aspect="9:16", duration_seconds=t_oner1.duration_seconds, has_start_frame=True, has_end_frame=False)
        == "macaron_cookie_i2v_10s"
    )

    # Oner 2 (B03+B04): frame_link 10s (macaron_cookie_i2v_fl_10s), start=B03, end=B05
    t_oner2 = captured_tasks[2]
    assert Path(t_oner2.start_frame_path).name == "beat_03.png"
    assert t_oner2.end_frame_path is not None and Path(t_oner2.end_frame_path).name == "beat_05.png"
    assert (
        flow_rpc.resolve_video_model(t_oner2.video_model, aspect="9:16", duration_seconds=t_oner2.duration_seconds, has_start_frame=True, has_end_frame=True)
        == "macaron_cookie_i2v_fl_10s"
    )

    # Verify all 6 beat clips exist, >200KB, and split durations match t = dur(B01)=4.6s and t = dur(B03)=4.4s
    for idx in range(6):
        cp = spec_dir / "clips" / f"clip_{idx:02d}.mp4"
        assert cp.is_file() and cp.stat().st_size > 200_000, f"{cp.name} invalid"

    d1 = fs_mod._probe_mp4_duration_sec(spec_dir / "clips" / "clip_01.mp4")
    d2 = fs_mod._probe_mp4_duration_sec(spec_dir / "clips" / "clip_02.mp4")
    d3 = fs_mod._probe_mp4_duration_sec(spec_dir / "clips" / "clip_03.mp4")
    d4 = fs_mod._probe_mp4_duration_sec(spec_dir / "clips" / "clip_04.mp4")
    assert 4.4 <= d1 <= 4.8 and 5.1 <= d2 <= 5.6
    assert 4.2 <= d3 <= 4.6 and 5.3 <= d4 <= 5.8
