"""Comprehensive Tests for the 38-Channel V5 Fleet Reform, Multi-Archetype V4 Short Engine, Unified `./vp` CLI & Modular Studio V5 Dashboard."""

from __future__ import annotations

import json
import sys
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SYS_DIR = REPO_ROOT / "sys"
for _p in (str(REPO_ROOT), str(SYS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from channels.lifecycle_ssot import (  # noqa: E402
    EN_TO_VN_TWIN_MAP,
    VN_TO_EN_TWIN_MAP,
    WAVE_ASSIGNMENTS,
    deduplicate_channel_map_aliases,
    get_channels_by_state,
    lifecycle_counts,
    load_fleet_lifecycle,
    set_channel_lifecycle_state,
    set_wave_lifecycle_state,
)
from channels.registry import channel_ids  # noqa: E402
from short_engine.archetype_packs import (  # noqa: E402
    build_v4_short_spec_scaffold,
    clone_vn_short_spec_to_en_twin,
    default_bgm_plan_for_channel,
    get_channel_short_pack,
    validate_v4_short_spec,
)
from short_engine.audio_epic import run_audio_stage  # noqa: E402
from short_engine.render_single_pass import render_heroic_banner_png  # noqa: E402
from tools.produce_vn_dual_mode import resolve_channel_logo_source  # noqa: E402
from tools.youtube_dashboard import DashboardHTTPHandler  # noqa: E402
from vp_cli import main as vp_cli_main  # noqa: E402


def test_38_channel_lifecycle_waves_and_alias_dedup(tmp_path: Path) -> None:
    """Verify exact 38-channel wave governance, valve toggling, twin maps, and alias deduplication."""
    all_wave_channels = [cid for members in WAVE_ASSIGNMENTS.values() for cid in members]
    assert len(all_wave_channels) == 38
    assert set(all_wave_channels) == set(channel_ids())
    assert len(VN_TO_EN_TWIN_MAP) == 20
    assert len(EN_TO_VN_TWIN_MAP) == 18

    lc_path = tmp_path / "fleet_lifecycle.json"
    lc = load_fleet_lifecycle(lc_path)
    assert lc["total_channels"] == 38
    counts = lifecycle_counts(lc_path)
    assert counts == {"ACTIVE": 1, "CANARY": 0, "STANDBY": 37, "NEEDS_AUTH": 0, "total": 38}
    assert get_channels_by_state(("ACTIVE",), path=lc_path) == ["su_ke_lai"]

    set_wave_lifecycle_state("wave_1", "CANARY", path=lc_path)
    canary = set(get_channels_by_state(("CANARY",), path=lc_path))
    assert canary == {"ban_do_quyen_luc", "co_the_ke", "ho_so_ky_la", "chanh_niem_ke"}

    set_channel_lifecycle_state("ban_do_quyen_luc", "ACTIVE", path=lc_path)
    assert "ban_do_quyen_luc" in get_channels_by_state(("ACTIVE",), path=lc_path)

    with pytest.raises(ValueError, match="Invalid lifecycle state"):
        set_channel_lifecycle_state("su_ke_lai", "INVALID_VALVE", path=lc_path)

    # Alias deduplication preserves videos and merges 42 -> 38 entries cleanly
    cmap_path = tmp_path / "youtube_channel_map.json"
    sample_channels = {cid: {"channel_id": cid, "published_videos": []} for cid in channel_ids()}
    sample_channels["en_plain_sight_ai"]["published_videos"] = [
        {"video_url": "https://youtube.com/shorts/1FeFS6GdT20", "title": "V1"}
    ]
    sample_channels["en_scale_and_bone"] = {
        "channel_id": "en_scale_and_bone",
        "short_video_url": "https://youtube.com/shorts/1FeFS6GdT20",
        "branding_v3_verified": True,
        "published_videos": [
            {"video_url": "https://youtube.com/shorts/1FeFS6GdT20", "title": "V1"},
            {"video_url": "https://youtu.be/extraVid001", "title": "V2"},
        ],
    }
    sample_channels["en_root_and_canopy"] = {"channel_id": "en_root_and_canopy", "published_videos": []}
    sample_channels["en_spawn_to_apex"] = {"channel_id": "en_spawn_to_apex", "published_videos": []}
    sample_channels["en_deep_time_strata"] = {"channel_id": "en_deep_time_strata", "published_videos": []}
    cmap_path.write_text(json.dumps({"version": 1, "channels": sample_channels}), encoding="utf-8")

    dedup_res = deduplicate_channel_map_aliases(cmap_path)
    assert dedup_res["changed"] is True
    assert len(dedup_res["removed_aliases"]) == 4
    assert dedup_res["total_channels"] == 38
    merged_map = json.loads(cmap_path.read_text(encoding="utf-8"))["channels"]
    assert len(merged_map) == 38
    assert len(merged_map["en_plain_sight_ai"]["published_videos"]) == 2
    assert merged_map["en_plain_sight_ai"]["branding_v3_verified"] is True


def test_multi_archetype_packs_bilingual_v4_and_en_audio_gate(tmp_path: Path) -> None:
    """Verify all 38 short packs, 5 archetype BGM/banner themes, VN->EN cloner & EN TTS validation."""
    packs = [get_channel_short_pack(cid) for cid in channel_ids()]
    assert len(packs) == 38
    for p in packs:
        assert p.voice_dir.is_dir(), f"Missing voice dir for {p.channel_id}"
        assert (p.voice_dir / "reference.wav").is_file()
        assert resolve_channel_logo_source(p.channel_id) is not None

    skl_pack = get_channel_short_pack("su_ke_lai")
    noir_pack = get_channel_short_pack("ho_so_ky_la")
    xray_pack = get_channel_short_pack("co_the_ke")
    assert skl_pack.bgm_mode == "heroic_vietnam_epic"
    assert noir_pack.primary_bgm == "bgm_forensic_noir_drone.wav"
    assert xray_pack.primary_bgm == "bgm_scifi_biotech_pad.wav"
    assert noir_pack.banner_bar_rgba != skl_pack.banner_bar_rgba

    # Heroic banner renders cleanly with custom archetype colors & >= 132px font
    banner_img, font_sz = render_heroic_banner_png({
        "headline": "CỔ CHAI 26 KM",
        "bar_rgba": list(xray_pack.banner_bar_rgba),
        "accent_rgba": list(xray_pack.banner_accent_rgba),
    })
    assert font_sz >= 132
    assert banner_img.size[0] > 200 and banner_img.size[1] > 100

    # V4 scaffold validation for both fast-loop (16 beats) and serialized (20 beats)
    spec_fast = build_v4_short_spec_scaffold(
        "ban_do_quyen_luc",
        "P1: Eo Biển Bab-el-Mandeb 26 Km Bóp Nghẹt Biển Đỏ",
        format_profile="viral_fast_loop_short",
    )
    assert len(spec_fast["beats"]) == 16
    assert len(spec_fast["youtube_title"]) <= 55
    assert not spec_fast["youtube_title"].startswith("P1")
    assert validate_v4_short_spec(spec_fast) == []

    spec_ser = build_v4_short_spec_scaffold(
        "co_the_ke",
        "1 Cốc Trà Sữa 23h Đêm: Lá Gan Phải Tăng Ca Thế Nào?",
        format_profile="serialized_detail_short",
    )
    assert len(spec_ser["beats"]) == 20
    assert validate_v4_short_spec(spec_ser) == []
    assert default_bgm_plan_for_channel("co_the_ke", spec_ser["beats"])["primary_bgm"] == "bgm_scifi_biotech_pad.wav"

    # Clone VN V4 spec onto its symmetric EN twin channel
    cloned_en = clone_vn_short_spec_to_en_twin(spec_fast, translated_title="Why 26 km of Water Chokes Global Trade")
    assert cloned_en["channel_id"] == "en_choke_point"
    assert cloned_en["language"] == "en"
    assert cloned_en["cloned_from_vn"]["source_channel_id"] == "ban_do_quyen_luc"
    assert validate_v4_short_spec(cloned_en) == []

    # Verify English TTS validation skips VN-only token check while catching digits
    bad_en = dict(cloned_en)
    bad_en["beats"] = [dict(cloned_en["beats"][0], tts_text="Twenty six kilometers in 2026!")]
    with pytest.raises(ValueError, match="Invalid TTS text"):
        run_audio_stage(bad_en, tmp_path, tmp_path / "w_bad")

    ok_en = dict(cloned_en)
    ok_en["beats"] = [dict(cloned_en["beats"][0], tts_text="Twenty six kilometers of water chokes global trade.")]
    with patch("short_engine.audio_epic._run_colab_tts_shards", side_effect=RuntimeError("STOP_AFTER_VALIDATION")):
        with pytest.raises(RuntimeError, match="STOP_AFTER_VALIDATION"):
            run_audio_stage(ok_en, tmp_path, tmp_path / "w_ok")


def test_unified_vp_cli_and_modular_dashboard_endpoints(tmp_path: Path, capsys) -> None:
    """Verify `./vp` CLI subcommands and VP Studio V5 modular HTTP API endpoints."""
    lc_file = tmp_path / "fleet_lifecycle.json"
    spec_out = tmp_path / "vn_spec.json"
    en_out = tmp_path / "en_spec.json"

    assert vp_cli_main(["status", "--json", "--lifecycle-path", str(lc_file)]) == 0
    status_json = json.loads(capsys.readouterr().out)
    assert status_json["lifecycle_counts"]["total"] == 38
    assert "su_ke_lai" in status_json["active_channels"]

    assert vp_cli_main(["channels", "--wave", "wave_1", "--json", "--lifecycle-path", str(lc_file)]) == 0
    w1_json = json.loads(capsys.readouterr().out)
    assert w1_json["count"] == 4

    assert vp_cli_main(["activate", "wave_1", "--state", "CANARY", "--lifecycle-path", str(lc_file)]) == 0
    act_json = json.loads(capsys.readouterr().out)
    assert act_json["counts"]["CANARY"] == 4

    assert vp_cli_main([
        "scaffold-short",
        "--channel", "ho_so_ky_la",
        "--topic", "3 Người Gác Hải Đăng Biến Mất Năm 1900",
        "--series-id", "hskl_sea_mysteries",
        "--series-title", "Bí Ẩn Hàng Hải Cổ",
        "--series-order", "1",
        "--series-total", "3",
        "--out", str(spec_out),
    ]) == 0
    sc_json = json.loads(capsys.readouterr().out)
    assert sc_json["channel_id"] == "ho_so_ky_la"
    assert sc_json["series_id"] == "hskl_sea_mysteries"
    assert sc_json["series_order"] == 1
    assert spec_out.is_file()

    assert vp_cli_main(["clone-en", "--spec", str(spec_out), "--out", str(en_out)]) == 0
    cl_json = json.loads(capsys.readouterr().out)
    assert cl_json["target_channel_id"] == "en_cold_case_ink"
    assert en_out.is_file()
    en_saved = json.loads(en_out.read_text(encoding="utf-8"))
    assert en_saved["series_id"] == "hskl_sea_mysteries_en"
    assert en_saved["series_order"] == 1

    # Modular dashboard_ui_template.py is concise and backed by sys/dashboard/
    tmpl_lines = len((SYS_DIR / "tools" / "dashboard_ui_template.py").read_text(encoding="utf-8").splitlines())
    assert tmpl_lines < 150
    for asset in ("index.html", "styles.css", "app.js", "legacy_compat.html", "legacy_compat.js"):
        assert (SYS_DIR / "dashboard" / asset).is_file()

    # Spin up DashboardHTTPHandler with isolated tmp paths and test V5 endpoints
    cmap_file = tmp_path / "cmap.json"
    metrics_file = tmp_path / "metrics.json"
    hist_file = tmp_path / "history.jsonl"
    runs_dir = tmp_path / "runs"
    cmap_file.write_text(json.dumps({"channels": {}}), encoding="utf-8")
    metrics_file.write_text(json.dumps({"schema_version": "5.0", "totals": {}, "channels": [], "all_videos": []}), encoding="utf-8")
    hist_file.write_text("", encoding="utf-8")

    DashboardHTTPHandler.channel_map_path = cmap_file
    DashboardHTTPHandler.metrics_path = metrics_file
    DashboardHTTPHandler.history_path = hist_file
    DashboardHTTPHandler.lifecycle_path = lc_file
    DashboardHTTPHandler.runs_dir = runs_dir
    DashboardHTTPHandler.video_dir = tmp_path / "video"
    DashboardHTTPHandler.export_paths = [tmp_path / "export.html"]

    server = ThreadingHTTPServer(("127.0.0.1", 0), DashboardHTTPHandler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(f"{base}/api/system-health", timeout=5.0) as resp:
            assert resp.status == 200
            h_data = json.loads(resp.read().decode("utf-8"))
            assert h_data["lifecycle_counts"]["total"] == 38

        req_lc = urllib.request.Request(
            f"{base}/api/channel-lifecycle",
            data=json.dumps({"channel_id": "ban_do_quyen_luc", "state": "ACTIVE"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_lc, timeout=5.0) as resp:
            lc_res = json.loads(resp.read().decode("utf-8"))
            assert lc_res["status"] == "ok"
            assert lc_res["fleet_lifecycle"]["channels"]["ban_do_quyen_luc"]["state"] == "ACTIVE"

        req_sc = urllib.request.Request(
            f"{base}/api/scaffold-short",
            data=json.dumps({
                "channel_id": "co_the_ke",
                "topic_title": "Lá Gan Làm Gì Lúc 2 Giờ Sáng?",
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_sc, timeout=5.0) as resp:
            sc_res = json.loads(resp.read().decode("utf-8"))
            assert sc_res["status"] == "ok"
            assert Path(sc_res["spec_path"]).is_file()

        req_cl = urllib.request.Request(
            f"{base}/api/clone-twin-spec",
            data=json.dumps({"spec_path": sc_res["spec_path"], "translated_title": "What Your Liver Does At 2 AM"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_cl, timeout=5.0) as resp:
            cl_res = json.loads(resp.read().decode("utf-8"))
            assert cl_res["status"] == "ok"
            assert cl_res["target_channel_id"] == "en_inside_vessel"
            assert Path(cl_res["spec_path"]).is_file()

        with urllib.request.urlopen(f"{base}/api/channel-playbook?channel=su_ke_lai", timeout=5.0) as resp:
            assert resp.status == 200
            pb_res = json.loads(resp.read().decode("utf-8"))
            assert pb_res["status"] == "ok"
            assert pb_res["channel_id"] == "su_ke_lai"
            assert pb_res["missing"] == []
            assert set(pb_res["sections"]) == {"overview", "content", "visual", "pacing"}
    finally:
        server.shutdown()
        server.server_close()


def test_consolidated_seven_skills_and_38_channel_playbooks(capsys) -> None:
    """Verify exact 10 consolidated skills, zero per-channel skills, and 38/38 valid channel playbooks."""
    from channels.playbook_registry import validate_all_channel_playbooks

    skills_dir = REPO_ROOT / ".agents" / "skills"
    found = sorted(p.parent.name for p in skills_dir.glob("*/SKILL.md"))
    expected = [
        "vp-channel-registry",
        "vp-character-studio",
        "vp-colab-bridge",
        "vp-content-studio",
        "vp-engineering",
        "vp-flow-cdp",
        "vp-flow-short-cinema",
        "vp-omni-flash-cinema",
        "vp-production",
        "vp-visual-fx",
    ]
    assert found == expected
    assert not any(name.startswith("vp-channel-") and name != "vp-channel-registry" for name in found)

    report = validate_all_channel_playbooks()
    assert report["total_channels"] == 38
    assert report["valid_channels"] == 38
    assert report["all_valid"] is True
    assert report["errors"] == []

    assert vp_cli_main(["playbook", "su_ke_lai", "--pillar", "overview"]) == 0
    out_single = capsys.readouterr().out
    assert "su_ke_lai_35mm_live_action_v3" in out_single

    assert vp_cli_main(["playbook", "--validate-all", "--json"]) == 0
    out_val = json.loads(capsys.readouterr().out)
    assert out_val["total_channels"] == 38
    assert out_val["all_valid"] is True


def test_turnkey_run_workflow_scripts_and_cli(capsys) -> None:
    """Verify the 4 turnkey /run-workflow scripts compile, enforce safe sequential render, and stay zero-skill."""
    import ast

    from channels.playbook_registry import get_workflows_catalog

    scripts_dir = REPO_ROOT / ".agents" / "skills" / "vp-production" / "scripts"
    expected_scripts = (
        "wf_series_shorts.py",
        "wf_batch_shorts.py",
        "wf_clone_en_twins.py",
        "wf_qa_and_publish.py",
    )
    for name in expected_scripts:
        fpath = scripts_dir / name
        assert fpath.is_file(), f"Missing turnkey workflow script: {fpath}"
        src = fpath.read_text(encoding="utf-8")
        compile(src, str(fpath), "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
        assert "parallel(" in src, f"{name} missing parallel()"
        if name != "wf_qa_and_publish.py":
            assert "pipeline(" in src, f"{name} missing safe sequential pipeline() render guard"

    prod_skill = (REPO_ROOT / ".agents" / "skills" / "vp-production" / "SKILL.md").read_text(encoding="utf-8")
    for forbidden_slug in ("su_ke_lai", "co_the_ke", "ho_so_ky_la", "ban_do_quyen_luc", "chanh_niem_ke"):
        assert forbidden_slug not in prod_skill, f"Channel slug {forbidden_slug} leaked into vp-production/SKILL.md"
    for name in expected_scripts:
        assert name in prod_skill

    assert len(list((REPO_ROOT / ".agents" / "skills").glob("*/SKILL.md"))) == 10

    assert vp_cli_main(["workflows", "--json"]) == 0
    wf_out = json.loads(capsys.readouterr().out)
    assert wf_out["count"] == 5
    assert all(item["exists"] for item in wf_out["workflows"])
    assert any(item["id"] == "reborn_long" for item in wf_out["workflows"])
    assert len(get_workflows_catalog(REPO_ROOT)) == 5


def test_studio_spec_queue_editor_and_production_runner(tmp_path: Path) -> None:
    """Verify Spec Queue discovery, inline editing, cloning by spec_id, runner & >5 wf-count."""
    import io
    import time

    from tools.dashboard_ui_template import get_dashboard_html
    from tools.studio_spec_manager import StudioProductionRunner, discover_specs

    runs_dir = tmp_path / "runs"
    video_dir = tmp_path / "video"
    cmap_file = tmp_path / "cmap.json"
    metrics_file = tmp_path / "metrics.json"
    hist_file = tmp_path / "history.jsonl"
    lc_file = tmp_path / "fleet_lifecycle.json"
    cmap_file.write_text(json.dumps({"channels": {}}), encoding="utf-8")
    metrics_file.write_text(json.dumps({"schema_version": "5.0", "totals": {}, "channels": [], "all_videos": []}), encoding="utf-8")
    hist_file.write_text("", encoding="utf-8")

    # 1. Drafted spec under video/ (READY)
    draft_spec = build_v4_short_spec_scaffold(
        "su_ke_lai",
        "Bí Mật 3 Người 1 Cáng 1789",
        format_profile="serialized_detail_short",
        job_id="vn_su_ke_lai_ep22_test_short",
    )
    draft_dir = video_dir / "vn_su_ke_lai_ep22_test_short"
    draft_dir.mkdir(parents=True, exist_ok=True)
    (draft_dir / "ep22_viral_short_spec.json").write_text(json.dumps(draft_spec, ensure_ascii=False, indent=2), encoding="utf-8")

    # 2. Already rendered spec under video/ (RENDERED) + ignored files
    done_spec = build_v4_short_spec_scaffold(
        "su_ke_lai",
        "Nỏ Thần Cổ Loa",
        format_profile="viral_fast_loop_short",
        job_id="vn_su_ke_lai_ep21_done_short",
    )
    done_dir = video_dir / "vn_su_ke_lai_ep21_done_short"
    done_dir.mkdir(parents=True, exist_ok=True)
    (done_dir / "ep21_viral_short_spec.json").write_text(json.dumps(done_spec, ensure_ascii=False, indent=2), encoding="utf-8")
    (done_dir / "final_short_2k.mp4").write_bytes(b"0" * 120_000)
    (done_dir / "short_spec_15beat_backup.json").write_text("{}", encoding="utf-8")

    # 3. Drafted spec under sys/runs/ (READY)
    run_spec = build_v4_short_spec_scaffold(
        "co_the_ke",
        "Vì Sao Tim Đập Nhanh Khi Hoảng Sợ?",
        format_profile="viral_fast_loop_short",
        job_id="vn_co_the_ke_heart_v4_short",
    )
    run_dir = runs_dir / "vn_co_the_ke_heart_v4_short"
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "short_spec.json").write_text(json.dumps(run_spec, ensure_ascii=False, indent=2), encoding="utf-8")
    work_ignored = runs_dir / "_work_short"
    work_ignored.mkdir(parents=True, exist_ok=True)
    (work_ignored / "ignored_spec.json").write_text(json.dumps(run_spec), encoding="utf-8")

    disc = discover_specs(runs_dir=runs_dir, video_dir=video_dir, channel_map_path=cmap_file)
    assert disc["total"] == 3
    assert disc["counts"]["ready"] == 2
    assert disc["counts"]["rendered"] == 1
    by_job = {s["job_id"]: s for s in disc["specs"]}
    assert by_job["vn_su_ke_lai_ep22_test_short"]["prod_status"] == "READY"
    assert by_job["vn_su_ke_lai_ep21_done_short"]["prod_status"] == "RENDERED"
    assert by_job["vn_su_ke_lai_ep21_done_short"]["mp4_relpath"] == "vn_su_ke_lai_ep21_done_short/final_short_2k.mp4"
    assert by_job["vn_co_the_ke_heart_v4_short"]["spec_id"] == "runs:vn_co_the_ke_heart_v4_short/short_spec.json"

    # Spin up HTTP server with fresh runner instance
    fresh_runner = StudioProductionRunner()
    DashboardHTTPHandler.channel_map_path = cmap_file
    DashboardHTTPHandler.metrics_path = metrics_file
    DashboardHTTPHandler.history_path = hist_file
    DashboardHTTPHandler.lifecycle_path = lc_file
    DashboardHTTPHandler.runs_dir = runs_dir
    DashboardHTTPHandler.video_dir = video_dir
    DashboardHTTPHandler.channels_dir = tmp_path / "channels"
    DashboardHTTPHandler.archive_dir = tmp_path / "archive"
    DashboardHTTPHandler.export_paths = [tmp_path / "export.html"]
    (tmp_path / "channels").mkdir(parents=True, exist_ok=True)

    class _FakeProc:
        def __init__(self, *args, **kwargs):
            self.pid = 999999
            self.stdout = io.StringIO(
                "audio_epic: starting\nflow_stage_b: generating\nrender_single_pass: DONE\n"
            )

        def poll(self):
            return 0

        def wait(self, timeout=None):
            return 0

    server = ThreadingHTTPServer(("127.0.0.1", 0), DashboardHTTPHandler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"
    try:
        with patch("tools.youtube_dashboard.studio_spec_manager.STUDIO_RUNNER", fresh_runner):
            with urllib.request.urlopen(f"{base}/api/specs", timeout=5.0) as resp:
                api_specs = json.loads(resp.read().decode("utf-8"))
                assert api_specs["total"] == 3

            ep22_id = by_job["vn_su_ke_lai_ep22_test_short"]["spec_id"]
            with urllib.request.urlopen(
                f"{base}/api/spec-detail?spec_id={urllib.request.quote(ep22_id, safe='')}",
                timeout=5.0,
            ) as resp:
                detail = json.loads(resp.read().decode("utf-8"))
                assert detail["status"] == "ok"
                assert len(detail["beats"]) == 20

            req_save = urllib.request.Request(
                f"{base}/api/spec-save",
                data=json.dumps({
                    "spec_id": ep22_id,
                    "title": "Bí Mật 3 Người 1 Cáng 1789 Bản Mới",
                    "thumbnail_text": "3 NGƯỜI 1 CÁNG",
                    "pinned_comment": "Theo bạn A hay B?",
                    "beats": [
                        {"index": 0, "spoken_text": "Sáu trăm cây số [pause:300ms] chỉ trong một tháng!"}
                    ],
                }).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req_save, timeout=5.0) as resp:
                saved = json.loads(resp.read().decode("utf-8"))
                assert saved["status"] == "ok"
                assert saved["summary"]["title"] == "Bí Mật 3 Người 1 Cáng 1789 Bản Mới"

            saved_raw = json.loads((draft_dir / "ep22_viral_short_spec.json").read_text(encoding="utf-8"))
            assert saved_raw["beats"][0]["tts_text"] == "Sáu trăm cây số [pause:300ms] chỉ trong một tháng!"
            assert saved_raw["beats"][0]["display_text"] == "Sáu trăm cây số chỉ trong một tháng!"

            req_clone = urllib.request.Request(
                f"{base}/api/clone-twin-spec",
                data=json.dumps({"spec_id": ep22_id, "translated_title": "The Secret 1789 Forced March"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req_clone, timeout=5.0) as resp:
                cl = json.loads(resp.read().decode("utf-8"))
                assert cl["status"] == "ok"
                assert cl["target_channel_id"] == "en_parable_lamp"
                assert cl["spec_id"].startswith("runs:")

            with patch("tools.studio_spec_manager.subprocess.Popen", side_effect=_FakeProc):
                req_prod = urllib.request.Request(
                    f"{base}/api/produce-specs",
                    data=json.dumps({"spec_ids": [ep22_id], "prep_only": True}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req_prod, timeout=5.0) as resp:
                    pr = json.loads(resp.read().decode("utf-8"))
                    assert pr["status"] == "ok"
                    assert len(pr["added"]) == 1

                deadline = time.time() + 5.0
                final_runner = {}
                while time.time() < deadline:
                    with urllib.request.urlopen(f"{base}/api/production-jobs", timeout=5.0) as resp:
                        pj = json.loads(resp.read().decode("utf-8"))
                        final_runner = pj["runner"]
                        if final_runner["state"] == "IDLE" and final_runner.get("recent"):
                            break
                    time.sleep(0.05)
                assert final_runner["state"] == "IDLE"
                assert final_runner["recent"][0]["status"] == "DONE"
                assert final_runner["recent"][0]["job_id"] == "vn_su_ke_lai_ep22_test_short"

            # Verify /media serves rendered MP4 directly from video_dir & caps large Range requests
            with urllib.request.urlopen(
                f"{base}/media/vn_su_ke_lai_ep21_done_short/final_short_2k.mp4",
                timeout=5.0,
            ) as resp:
                assert resp.status == 200
                assert len(resp.read()) == 120_000

            big_mp4 = done_dir / "big_stream_test.mp4"
            big_mp4.write_bytes(b"A" * (5 * 1024 * 1024))
            req_rng = urllib.request.Request(
                f"{base}/media/vn_su_ke_lai_ep21_done_short/big_stream_test.mp4",
                headers={"Range": "bytes=0-"},
            )
            with urllib.request.urlopen(req_rng, timeout=5.0) as resp:
                assert resp.status == 206
                assert resp.headers.get("Content-Range") == f"bytes 0-{4 * 1024 * 1024 - 1}/{5 * 1024 * 1024}"
                assert len(resp.read()) == 4 * 1024 * 1024

            # Verify Series-First Scaffolding, grouping, filtering & safe draft deletion
            req_series = urllib.request.Request(
                f"{base}/api/scaffold-series",
                data=json.dumps({
                    "channel_id": "su_ke_lai",
                    "series_title": "Chiến Dịch Bạch Đằng 1288",
                    "episode_titles": [
                        "Mưu Nhử Hạm Đội Ô Mã Nhi Vào Cửa Sông",
                        "Rừng Cọc Gỗ Lim Bịt Sắt Dưới Đáy Bạch Đằng",
                        "Ba Canh Thủy Triều Xóa Sổ Đoàn Thuyền Nguyên",
                        "Số Phận Thống Soái Ô Mã Nhi Sau Trận Bạch Đằng",
                    ],
                }).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req_series, timeout=5.0) as resp:
                sr = json.loads(resp.read().decode("utf-8"))
                assert sr["status"] == "ok"
                assert sr["count"] == 4
                ser_id = sr["series_id"]

            with urllib.request.urlopen(f"{base}/api/specs?series={urllib.request.quote(ser_id, safe='')}", timeout=5.0) as resp:
                ser_specs = json.loads(resp.read().decode("utf-8"))
                assert ser_specs["filtered_count"] == 4
                assert [s["series_order"] for s in ser_specs["specs"]] == [1, 2, 3, 4]
                grp = next(g for g in ser_specs["series_groups"] if g["series_id"] == ser_id)
                assert grp["ready_count"] == 4
                assert grp["total_planned"] == 4

            # Draft without MP4 deletes cleanly into archive; rendered MP4 spec deletion fails with 400
            orphan_sid = by_job["vn_co_the_ke_heart_v4_short"]["spec_id"]
            req_del_ok = urllib.request.Request(
                f"{base}/api/spec-delete",
                data=json.dumps({"spec_ids": [orphan_sid]}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req_del_ok, timeout=5.0) as resp:
                d_res = json.loads(resp.read().decode("utf-8"))
                assert d_res["status"] == "ok"
                assert d_res["count"] == 1
                assert Path(d_res["archived_to"][0]).is_file()

            rendered_sid = by_job["vn_su_ke_lai_ep21_done_short"]["spec_id"]
            req_del_bad = urllib.request.Request(
                f"{base}/api/spec-delete",
                data=json.dumps({"spec_ids": [rendered_sid]}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with pytest.raises(urllib.error.HTTPError) as exc_info:
                urllib.request.urlopen(req_del_bad, timeout=5.0)
            assert exc_info.value.code == 400
            assert (done_dir / "final_short_2k.mp4").is_file()
    finally:
        server.shutdown()
        server.server_close()

    # Verify simplified 3-step Studio HTML & un-clamped wf-count (allows 6..20, not clamped to 5)
    app_js = (SYS_DIR / "dashboard" / "app.js").read_text(encoding="utf-8")
    assert "Math.min(5," not in app_js
    assert "Math.min(20," in app_js
    html = get_dashboard_html()
    for token in (
        "oneclick-hero-bar",
        "oneclick-channel",
        "btn-oneclick-series",
        "oneclick-ai-modal",
        "openOneClickSeriesModal",
        "studio-specs-tbody",
        "series-cards-strip",
        "spec-filter-series",
        "studio-series-title",
        "wf-series-topic",
        "btn-produce-selected",
        "spec-editor-modal",
        "quick-video-player",
        "wf-human-summary",
    ):
        assert token in html



