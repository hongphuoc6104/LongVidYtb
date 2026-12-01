"""Tests for the turnkey V11.5 Reborn Long Documentary `/run-workflow` script & `./vp workflows` CLI."""

from __future__ import annotations

import ast
import asyncio
import io
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SYS_DIR = REPO_ROOT / "sys"
for _p in (str(REPO_ROOT), str(SYS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from channels.playbook_registry import get_workflows_catalog  # noqa: E402
from vp_cli import main as vp_cli_main  # noqa: E402

WF_SCRIPT_PATH = REPO_ROOT / ".agents" / "skills" / "vp-production" / "scripts" / "wf_reborn_long.py"


def _load_wf_helpers() -> dict[str, Any]:
    """Extract pure helper functions and constants from `wf_reborn_long.py` without running top-level awaits."""
    src = WF_SCRIPT_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(WF_SCRIPT_PATH))
    safe_body: list[ast.stmt] = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "cfg" for t in node.targets
        ):
            break
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.Assign)):
            safe_body.append(node)
    safe_mod = ast.Module(body=safe_body, type_ignores=[])
    ns: dict[str, Any] = {"WORKSPACES": (str(REPO_ROOT),)}
    exec(compile(safe_mod, str(WF_SCRIPT_PATH), "exec"), ns)
    return ns


async def _execute_workflow_with_mocks(
    wf_args: dict[str, Any],
    *,
    fail_act2_rounds: int = 0,
) -> dict[str, Any]:
    """Execute `wf_reborn_long.py` end-to-end inside an async harness mocking `run_workflow` primitives."""
    src = WF_SCRIPT_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(WF_SCRIPT_PATH))
    fn_def = ast.AsyncFunctionDef(
        name="_wf_entry",
        args=ast.arguments(posonlyargs=[], args=[], kwonlyargs=[], kw_defaults=[], defaults=[]),
        body=tree.body,
        decorator_list=[],
    )
    wrapper = ast.Module(body=[fn_def], type_ignores=[])
    ast.fix_missing_locations(wrapper)

    phases_seen: list[str] = []
    logs_seen: list[str] = []
    agent_calls: list[dict[str, Any]] = []
    harvester_turns: list[dict[str, Any]] = []
    act2_qa_attempts = {"count": 0}

    def mock_phase(name: str) -> None:
        phases_seen.append(name)

    def mock_log(*parts: Any) -> None:
        logs_seen.append(" ".join(str(p) for p in parts))

    def _dispatch_result(role: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        agent_calls.append({"role": role, "prompt": prompt, "schema": schema})
        if role.startswith("Spec & Character Bible"):
            return {
                "channel_id": wf_args.get("channel", "su_ke_lai"),
                "job_id": wf_args.get("job") or "vn_su_ke_lai_test_reborn_full",
                "spec_path": "sys/runs/vn_su_ke_lai_test_reborn_full/full_spec.json",
                "fact_vault_path": "sys/runs/vn_su_ke_lai_test_reborn_full/fact_vault.json",
                "out_dir": "video/vn_su_ke_lai_test_reborn_full",
                "youtube_title": "Trận Chiến Đổi Vận Lịch Sử Trong Một Đêm",
                "beat_count": 88,
                "fact_count": 28,
                "unverified_claims": 0,
                "character_ids": ["ngo_quyen", "luu_hoang_thao", "dai_viet_marine"],
                "acts": [
                    {
                        "act_index": idx,
                        "act_title": f"Hồi {idx}",
                        "start_beat_id": f"beat_{(idx - 1) * 14 + 1:03d}",
                        "end_beat_id": f"beat_{idx * 14:03d}",
                        "beat_ids": [f"beat_{(idx - 1) * 14 + 1:03d}"],
                    }
                    for idx in range(1, 7)
                ],
                "linters_passed": True,
                "anti_ai_contract_passed": True,
                "summary": "6-Act V11.5 spec validated.",
            }
        if role.startswith("Audio 1.30x 5-Stem"):
            return {
                "master_wav_path": "video/vn_su_ke_lai_test_reborn_full/audio/master_audio_48k.wav",
                "timings_path": "video/vn_su_ke_lai_test_reborn_full/audio/audio_timings.json",
                "subtitles_path": "video/vn_su_ke_lai_test_reborn_full/audio/subtitles.srt",
                "duration_sec": 604.2,
                "integrated_lufs": -11.1,
                "true_peak_dbtp": -1.2,
                "syllables_per_sec": 4.35,
                "silence_drop_count": 5,
                "colab_stopped": True,
                "passed": True,
                "notes": "5-stem mix mastered cleanly.",
            }
        if role.startswith("Anti-AI QA Act") or role.startswith("Anti-AI Recheck Act"):
            act_idx = int(role.split("Act ")[1].split()[0])
            failed_beats: list[dict[str, Any]] = []
            if act_idx == 2:
                act2_qa_attempts["count"] += 1
                if act2_qa_attempts["count"] <= fail_act2_rounds:
                    failed_beats = [
                        {
                            "beat_id": "beat_021",
                            "act_index": 2,
                            "defect_category": "modern_flag_hallucination",
                            "reason": "Red/yellow star flag hallucinated on wooden vessel.",
                            "fix_directive": "Replace with plain weathered hemp pennant.",
                        }
                    ]
            return {
                "act_index": act_idx,
                "audit_json_path": f"sys/runs/vn_su_ke_lai_test_reborn_full/motion_audit_act_{act_idx}.json",
                "clips_checked": 12,
                "color_continuity_passed": True,
                "passed": len(failed_beats) == 0,
                "failed_beats": failed_beats,
                "notes": f"Act {act_idx} checked.",
            }
        if "GPU T4 Render" in role:
            return {
                "mp4_path": "video/vn_su_ke_lai_test_reborn_full/final_1080p.mp4",
                "render_report_path": "video/vn_su_ke_lai_test_reborn_full/render_report.json",
                "colab_workers_used": int(wf_args.get("colab_workers", 6)),
                "color_grade": str(wf_args.get("color_grade", "kodak_2383_anti_ai")),
                "duration_sec": 604.2,
                "size_bytes": 1_200_000_000,
                "colab_stopped": True,
                "rendered": True,
                "notes": "6-GPU Colab T4 NVENC render complete.",
            }
        if role.startswith("Final Audit Act") or role == "Tech Probe & Teardown":
            return {
                "audit_id": role,
                "passed": True,
                "findings": [],
                "report_path": f"sys/runs/vn_su_ke_lai_test_reborn_full/{role.lower().replace(' ', '_')}.json",
            }
        if role.startswith("YouTube Publish"):
            return {
                "published": True,
                "video_id": "abc123XYZ99",
                "watch_url": "https://www.youtube.com/watch?v=abc123XYZ99",
                "oembed_status": 200,
                "has_custom_thumbnail": True,
                "subtitles_attached": True,
                "pinned_comment_verified": True,
                "receipt_path": "sys/runs/vn_su_ke_lai_test_reborn_full/publish_receipt.json",
                "notes": "Verified live.",
            }
        raise AssertionError(f"Unexpected mock agent role: {role!r}")

    class _MockAgent:
        def __init__(self, prompt: str | None = None, schema: Any = None, role: str | None = None, **_kw: Any) -> None:
            self.standing_prompt = prompt or ""
            self.default_schema = schema
            self.role = role or ""
            self.turn_count = 0

        def __await__(self):
            async def _run():
                return _dispatch_result(self.role, self.standing_prompt, self.default_schema)

            return _run().__await__()

        def __call__(self, prompt: str, schema: Any = None):
            async def _turn():
                self.turn_count += 1
                harvester_turns.append({"turn": self.turn_count, "role": self.role, "prompt": prompt})
                if self.turn_count == 1:
                    return {
                        "anchor_manifest_path": "video/vn_su_ke_lai_test_reborn_full/character_anchors/anchor_manifest.json",
                        "character_anchor_count": 3,
                        "scene_frame_count": 88,
                        "moving_clip_count": 71,
                        "tactical_overlay_count": 16,
                        "forensic_plate_count": 17,
                        "thumbnail_path": "video/vn_su_ke_lai_test_reborn_full/thumbnail_16x9.png",
                        "thumbnail_bytes": 1_180_000,
                        "flow_teardown_clean": True,
                        "passed": True,
                        "notes": "Stage A0/A/B harvest complete.",
                    }
                return {
                    "round_index": self.turn_count - 1,
                    "rerolled_beat_ids": ["beat_021"],
                    "flow_teardown_clean": True,
                    "notes": "Surgical re-roll complete.",
                }

            return _turn()

    async def mock_parallel(items: list[Any], fn: Any) -> list[Any]:
        coros = [fn(item) for item in items]
        return list(await asyncio.gather(*coros))

    ns: dict[str, Any] = {
        "WORKSPACES": (str(REPO_ROOT),),
        "args": dict(wf_args),
        "phase": mock_phase,
        "log": mock_log,
        "agent": _MockAgent,
        "parallel": mock_parallel,
    }
    exec(compile(wrapper, str(WF_SCRIPT_PATH), "exec"), ns)

    buf = io.StringIO()
    with redirect_stdout(buf):
        await ns["_wf_entry"]()

    return {
        "phases": phases_seen,
        "logs": logs_seen,
        "agent_calls": agent_calls,
        "harvester_turns": harvester_turns,
        "stdout_json": json.loads(buf.getvalue()),
    }


def test_wf_reborn_long_ast_syntax_and_primitives() -> None:
    """Verify `wf_reborn_long.py` compiles with top-level await and uses proper `run_workflow` primitives."""
    assert WF_SCRIPT_PATH.is_file(), f"Missing workflow script: {WF_SCRIPT_PATH}"
    src = WF_SCRIPT_PATH.read_text(encoding="utf-8")

    # Must compile cleanly under top-level await mode
    compile(src, str(WF_SCRIPT_PATH), "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
    tree = ast.parse(src, filename=str(WF_SCRIPT_PATH))

    called_names: set[str] = set()
    await_count = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Await):
            await_count += 1
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            called_names.add(node.func.id)

    for primitive in ("phase", "agent", "parallel", "log"):
        assert primitive in called_names, f"Missing run_workflow primitive: {primitive}"
    assert await_count >= 5, f"Expected >=5 await expressions across 5 phases, got {await_count}"


def test_wf_reborn_long_default_args_and_config_resolution() -> None:
    """Verify clean defaults, clamping, job slug derivation, and color-grade validation."""
    ns = _load_wf_helpers()
    defaults = ns["DEFAULT_ARGS"]
    resolve_cfg = ns["_resolve_config"]

    assert defaults["channel"] == "su_ke_lai"
    assert defaults["target_duration_sec"] == 600
    assert defaults["colab_workers"] == 6
    assert defaults["color_grade"] == "kodak_2383_anti_ai"
    assert defaults["render"] is True
    assert defaults["publish"] is False

    cfg = resolve_cfg({})
    assert cfg["channel"] == "su_ke_lai"
    assert cfg["target_duration_sec"] == 600
    assert cfg["colab_workers"] == 6
    assert cfg["color_grade"] == "kodak_2383_anti_ai"
    assert cfg["render"] is True
    assert cfg["publish"] is False

    cfg_topic = resolve_cfg({"topic": "Bach Dang 1288", "colab_workers": 99, "target_duration_sec": 300})
    assert cfg_topic["job"] == "vn_su_ke_lai_bach_dang_1288_reborn_full"
    assert cfg_topic["colab_workers"] == 6
    assert cfg_topic["target_duration_sec"] == 510

    with pytest.raises(ValueError, match="Invalid color_grade"):
        resolve_cfg({"color_grade": "neon_plastic_lut"})


def test_wf_reborn_long_v11_5_anti_ai_character_and_color_gates() -> None:
    """Verify all 5 V11.5 phases enforce Anti-AI, Character Bible, 35mm Color Harmony, and Publish contracts."""
    src = WF_SCRIPT_PATH.read_text(encoding="utf-8")

    # Phase 1: Fact Vault + Character Bible + 4 Linters + Anti-AI validator
    for token in (
        "fact_vault.json",
        ">= 24",
        "character_roster",
        "character_ids",
        "80–92",
        "4s",
        "6s",
        "8s",
        "10s",
        "0.12*H <= y <= 0.72*H",
        "Zero-Box",
        "< 2MB",
        "<= 55",
        "fact_grounding_linter.py",
        "script_cadence_checker.py",
        "script_diversity_linter.py",
        "cta_tone_linter.py",
        "validate_beat_anti_ai_contract",
        "--strict-anti-ai",
    ):
        assert token in src, f"Phase 1 contract missing token: {token}"

    # Phase 2: 1.30x 5-Stem OmniVoice + Stage A0/A/B Character-Locked Flow Harvest
    for token in (
        "VietNarrator_",
        "omni_speed=1.12",
        "atempo=1.15",
        "4.2–4.5 syl/s",
        "5-stem",
        "GlobalFlowProductionLock",
        "harvest_character_anchors",
        "reference_media_ids",
        "inject_character_reference_prompt",
        "macaron_cookie",
        "thumbnail_16x9.png",
    ):
        assert token in src, f"Phase 2 contract missing token: {token}"

    # Phase 3: 6-Shard Anti-AI & Motion-Police + Surgical Re-Roll
    for token in (
        "6-frame contact strips",
        "ANTI_AI_QA_RULES",
        "clone-stamp crowds",
        "red/yellow star flag",
        "floating oars",
        "dry-deck waterfalls",
        "180-deg hull flips",
        "audit_color_continuity",
        "Surgical Re-Roll",
    ):
        assert token in src, f"Phase 3 contract missing token: {token}"

    # Phase 4: 6-GPU Parallel Colab T4 NVENC Render with Kodak 2383
    for token in (
        "tools.produce_reborn_long_pilot",
        "--stage render",
        "--colab-render-workers",
        "--color-grade",
        "kodak_2383_anti_ai",
        "match_frame_to_act_palette",
        "build_35mm_anti_ai_grade_filter",
        "concat",
        "colab stop",
    ):
        assert token in src, f"Phase 4 contract missing token: {token}"

    # Phase 5: Final Audit + Tech Probe + Conditional YouTube Publish
    for token in (
        "ffprobe",
        "ebur128",
        "-11.0 ± 0.7 LUFS",
        "<= -1.0 dBTP",
        "publish_youtube_cdp.py",
        "--strict-thumbnail",
        "--attach-subtitles",
        "--post-pinned-comment",
        "oembed",
    ):
        assert token in src, f"Phase 5 contract missing token: {token}"


def test_wf_reborn_long_runtime_e2e_with_surgical_reroll_and_publish() -> None:
    """Verify full 5-phase execution including persistent harvester surgical re-roll and conditional publish."""
    result = asyncio.run(
        _execute_workflow_with_mocks(
            {
                "channel": "su_ke_lai",
                "topic": "Trận Bạch Đằng 1288",
                "colab_workers": 6,
                "color_grade": "kodak_2383_anti_ai",
                "render": True,
                "publish": True,
            },
            fail_act2_rounds=1,
        )
    )

    assert len(result["phases"]) == 5
    assert result["phases"][0].startswith("1. Fact Vault")
    assert result["phases"][1].startswith("2. Parallel 1.30x 5-Stem Audio")
    assert result["phases"][2].startswith("3. Parallel 6-Shard Anti-AI")
    assert result["phases"][3].startswith("4. 6-GPU Parallel Colab T4 NVENC Render")
    assert result["phases"][4].startswith("5. Parallel 6-Act Final Audit")

    # Persistent harvester ran twice: turn 1 (Phase 2 initial harvest) + turn 2 (Phase 3 surgical re-roll)
    assert len(result["harvester_turns"]) == 2
    assert "beat_021" in result["harvester_turns"][1]["prompt"]
    assert "modern_flag_hallucination" in result["harvester_turns"][1]["prompt"]

    # Verify render prompt carries V11.5 flags
    render_call = next(c for c in result["agent_calls"] if "GPU T4 Render" in c["role"])
    assert "--colab-render-workers 6" in render_call["prompt"]
    assert "--color-grade kodak_2383_anti_ai" in render_call["prompt"]
    assert "--clean-windows-json" in render_call["prompt"]

    out = result["stdout_json"]
    assert out["anti_ai_qa"]["reroll_rounds"] == 1
    assert out["render"]["rendered"] is True
    assert len(out["final_audits"]) == 7  # 6 Act audits + 1 Tech Probe
    assert out["publish"]["published"] is True
    assert out["publish"]["oembed_status"] == 200


def test_wf_reborn_long_runtime_skip_render_and_hard_fail_unresolved_qa() -> None:
    """Verify `render=False` stops after Phase 3 and unresolved QA failures abort before Phase 4."""
    no_render = asyncio.run(
        _execute_workflow_with_mocks(
            {"channel": "su_ke_lai", "topic": "Chiến Dịch Chi Lăng 1427", "render": False, "publish": False},
            fail_act2_rounds=0,
        )
    )
    assert no_render["stdout_json"]["render"] is None
    assert no_render["stdout_json"]["publish"] is None
    assert not any("GPU T4 Render" in c["role"] for c in no_render["agent_calls"])

    with pytest.raises(RuntimeError, match="unresolved failed beat"):
        asyncio.run(
            _execute_workflow_with_mocks(
                {"channel": "su_ke_lai", "topic": "Trận Như Nguyệt 1077", "max_reroll_rounds": 2, "render": True},
                fail_act2_rounds=5,
            )
        )


def test_vp_cli_workflows_displays_reborn_long_with_run_workflow_example(capsys: pytest.CaptureFixture[str]) -> None:
    """Verify `./vp workflows` and `--json` register `wf_reborn_long.py` with `run_workflow(...)` usage."""
    catalog = get_workflows_catalog(REPO_ROOT)
    reborn_entries = [w for w in catalog if w["id"] == "reborn_long"]
    assert len(reborn_entries) == 1
    assert reborn_entries[0]["exists"] is True
    assert reborn_entries[0]["script_path"] == ".agents/skills/vp-production/scripts/wf_reborn_long.py"

    assert vp_cli_main(["workflows"]) == 0
    human_out = capsys.readouterr().out
    assert "[OK] reborn_long" in human_out
    assert ".agents/skills/vp-production/scripts/wf_reborn_long.py" in human_out
    assert "run_workflow(" in human_out
    assert "kodak_2383_anti_ai" in human_out

    assert vp_cli_main(["workflows", "--json"]) == 0
    json_out = json.loads(capsys.readouterr().out)
    assert json_out["status"] == "ok"
    assert json_out["count"] == 5
    reborn_json = next(w for w in json_out["workflows"] if w["id"] == "reborn_long")
    assert reborn_json["exists"] is True
    assert reborn_json["default_args"]["colab_workers"] == 6
    assert reborn_json["default_args"]["color_grade"] == "kodak_2383_anti_ai"
    assert reborn_json["default_args"]["target_duration_sec"] == 600
    assert "run_workflow(" in reborn_json["run_workflow_example"]
