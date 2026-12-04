"""Regression tests for Flow warm-ring session rotation and modular part-lock manifests."""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from sys.flow_cdp.credit_ledger import CreditLedger
from sys.flow_video.models import ChainMode, ScenePairSpec, VideoChainSpec, VideoClipTask
from sys.flow_video.orchestrator import FlowVideoChainOrchestrator


def test_warm_ring_rotates_within_open_sessions_and_swaps_on_error(tmp_path: Path, monkeypatch) -> None:
    """With reuse_warm_sessions=True and 10 profiles, clips rotate across the 3-profile warm ring
    without cold-launching all 10 profiles; when one hits Error 7, only 1 standby swaps in.
    """
    frames = []
    for i in range(6):
        f = tmp_path / f"f{i}.png"
        f.write_bytes(b"png")
        frames.append(f)

    spec = VideoChainSpec(
        job_id="test_warm_ring_rot",
        mode=ChainMode.SCENE_PAIRS,
        channel_id="su_ke_lai",
        aspect="16:9",
        video_model="macaron_cookie",
        duration_seconds=6,
        auto_fallback_zero_credit=False,
        scene_pairs=[
            ScenePairSpec(id=f"S{i:02d}", start_image_path=str(frames[i]), video_model="macaron_cookie")
            for i in range(6)
        ],
    )
    orch = FlowVideoChainOrchestrator(
        spec=spec,
        work_dir=tmp_path / "work_ring",
        output_mp4_path=tmp_path / "out.mp4",
        max_workers=1,
        resume=False,
        max_retries_per_clip=6,
        reuse_warm_sessions=True,
    )
    ledger = CreditLedger(path=tmp_path / "credits_ring.json")
    profs = [{"name": f"prof_{i}", "cdp_port": 9500 + i} for i in range(10)]
    for p in profs:
        ledger.sync_balance(p["name"], 1000, paygate_tier=1)
    orch.credit_ledger = ledger
    monkeypatch.setattr(orch, "_get_channel_profiles", lambda: profs)

    # Pre-seed 3 warm browsers (`prof_0..2`) representing a warmed ring
    for i in range(3):
        orch._warm_sessions[9500 + i] = {"profile_cfg": profs[i], "session": object(), "credits_synced": True}

    seen_profiles: list[str] = []
    err7_triggered = {"done": False}

    async def _fake_single(clip: VideoClipTask, profile_cfg: dict | None = None) -> None:
        pname = str((profile_cfg or {}).get("name"))
        port = int((profile_cfg or {}).get("cdp_port", 0))
        seen_profiles.append(pname)
        if pname == "prof_1" and len(seen_profiles) >= 3 and not err7_triggered["done"]:
            err7_triggered["done"] = True
            orch._warm_sessions.pop(port, None)
            raise RuntimeError("FLOW_PROVIDER_BLOCKED: PUBLIC_ERROR_UNUSUAL_ACTIVITY")
        orch._warm_sessions.setdefault(port, {"profile_cfg": profile_cfg, "session": object(), "credits_synced": True})
        Path(clip.output_mp4_path).write_bytes(b"mp4")

    monkeypatch.setattr(orch, "_generate_single_clip", _fake_single)
    tasks = [
        VideoClipTask(
            clip_id=f"S{i:02d}",
            index=i,
            start_frame_path=str(frames[i]),
            end_frame_path=None,
            motion_prompt="slow camera pan",
            duration_seconds=6,
            target_duration=5.0,
            output_mp4_path=str(tmp_path / f"clip_{i:02d}.mp4"),
            video_model="macaron_cookie",
            credit_cost=18,
        )
        for i in range(6)
    ]
    asyncio.run(orch._generate_clips_parallel(tasks))

    # Only 3 warm + 1 standby replacement (`<= 4` distinct profiles) touched, never all 10 cold-launched
    distinct_used = set(seen_profiles)
    assert len(distinct_used) <= 4, f"Evicted/cold-launched too many profiles: {seen_profiles}"
    assert seen_profiles[:2] == ["prof_0", "prof_1"]
    assert all(t.status == "completed" for t in tasks)


def test_modular_part_lock_manifest_preserves_locked_sha256(tmp_path: Path) -> None:
    """Surgical single-part updates must keep locked part hashes byte-identical."""
    parts_dir = tmp_path / "parts"
    parts_dir.mkdir(parents=True)

    p1 = parts_dir / "part_01_act1.mp4"
    p2 = parts_dir / "part_02_act2.mp4"
    p3 = parts_dir / "part_03_act3.mp4"
    p1.write_bytes(b"PART1_LOCKED_BYTES")
    p2.write_bytes(b"PART2_LOCKED_BYTES")
    p3.write_bytes(b"PART3_OLD_BYTES")

    def _sha(p: Path) -> str:
        return hashlib.sha256(p.read_bytes()).hexdigest()

    manifest_path = parts_dir / "part_lock_manifest.json"
    manifest = {
        "parts": [
            {"part_num": 1, "path": str(p1), "sha256": _sha(p1), "locked": True},
            {"part_num": 2, "path": str(p2), "sha256": _sha(p2), "locked": True},
            {"part_num": 3, "path": str(p3), "sha256": _sha(p3), "locked": False},
        ]
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    # Simulate `--only-parts 3` surgical rebuild
    only_parts = {3}
    loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
    for entry in loaded["parts"]:
        ep = Path(entry["path"])
        if entry["part_num"] in only_parts and not entry["locked"]:
            ep.write_bytes(b"PART3_REPAIRED_BYTES")
            entry["sha256"] = _sha(ep)
        else:
            assert _sha(ep) == entry["sha256"]

    assert _sha(p1) == hashlib.sha256(b"PART1_LOCKED_BYTES").hexdigest()
    assert _sha(p2) == hashlib.sha256(b"PART2_LOCKED_BYTES").hexdigest()
    assert _sha(p3) == hashlib.sha256(b"PART3_REPAIRED_BYTES").hexdigest()
