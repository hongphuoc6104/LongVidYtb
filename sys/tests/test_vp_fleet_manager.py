"""Unit tests for the 38-Channel AI Fleet Manager & Simple Dashboard Integration."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SYS_DIR = REPO_ROOT / "sys"
for _p in (str(REPO_ROOT), str(SYS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
if not hasattr(sys, "__path__"):
    sys.__path__ = [str(SYS_DIR)]

from tools.dashboard_ui_template import get_dashboard_html  # noqa: E402
from tools.produce_vn_dual_mode import _resolve_channel_spec_file  # noqa: E402
from tools.vp_fleet_manager import (  # noqa: E402
    _select_non_duplicate_episode_blueprint,
    audit_channel_learning_and_impact,
    build_execution_plan,
    build_fleet_diagnostics,
    diagnose_channel,
    format_human_report,
    get_canonical_38_channel_ids,
    load_queue_state,
    materialize_episode_specs_for_channel,
    resolve_target_channels,
    save_learning_ledger,
    save_queue_state,
    trigger_fleet_action,
)


def test_canonical_38_channel_ids_count_and_split() -> None:
    """Verify exactly 38 physical channels (20 VN + 18 EN) are resolved without aliases."""
    canon_ids = get_canonical_38_channel_ids()
    assert len(canon_ids) == 38
    vi_ids = [c for c in canon_ids if not c.startswith("en_")]
    en_ids = [c for c in canon_ids if c.startswith("en_")]
    assert len(vi_ids) == 20
    assert len(en_ids) == 18
    assert "en_scale_and_bone" not in canon_ids
    assert "ho_so_ky_la" in canon_ids
    assert "ban_do_quyen_luc" in canon_ids


def test_resolve_target_channels_scopes_and_aliases() -> None:
    """Verify 'all', 'vi', 'en', 'tier_a', and alias resolution."""
    assert len(resolve_target_channels("all")) == 38
    assert len(resolve_target_channels("vi")) == 20
    assert len(resolve_target_channels("en")) == 18
    tier_a = resolve_target_channels("tier_a")
    assert len(tier_a) >= 8
    assert "ho_so_ky_la" in tier_a

    # Alias and slug resolution
    resolved = resolve_target_channels("ho-so-ky-la,en-scale-and-bone")
    assert resolved == ["ho_so_ky_la", "en_plain_sight_ai"]

    with pytest.raises(ValueError, match="Unknown channel"):
        resolve_target_channels("nonexistent_channel_xyz")


def test_diagnose_channel_verdicts() -> None:
    """Verify SCALE, REPAIR_FUNNEL, ITERATE, and COLLECT verdicts."""
    # 1. REPAIR_FUNNEL when short is unlinked and long exists
    ch_unlinked = {
        "channel_id": "ban_do_quyen_luc",
        "channel_name": "Bản Đồ Quyền Lực",
        "videos": [
            {"video_id": "L1", "format": "long_16x9", "is_short": False, "view_count": 200},
            {"video_id": "S1", "format": "short_9x16", "is_short": True, "view_count": 500, "has_funnel_link": False},
        ],
    }
    d1 = diagnose_channel(ch_unlinked)
    assert d1["verdict"] == "REPAIR_FUNNEL"
    assert d1["funnel_ok"] is False
    assert d1["recommended_action"] == "studio_sync"

    # 2. SCALE when views >= 1500 and funnel is linked
    ch_scale = {
        "channel_id": "ho_so_ky_la",
        "channel_name": "Hồ Sơ Kỳ Lạ",
        "channel_views": 4200,
        "videos": [
            {"video_id": "L1", "format": "long_16x9", "is_short": False, "view_count": 1200},
            {"video_id": "S1", "format": "short_9x16", "is_short": True, "view_count": 3000, "has_funnel_link": True},
        ],
    }
    d2 = diagnose_channel(ch_scale)
    assert d2["verdict"] == "SCALE"
    assert d2["tier"] == "tier_a"
    assert d2["funnel_ok"] is True

    # 3. ITERATE when >= 4 videos but < 250 views
    ch_iter = {
        "channel_id": "tam_tinh_dem",
        "channel_name": "Tâm Tĩnh Đêm",
        "channel_views": 80,
        "videos": [
            {"video_id": f"V{i}", "format": "short_9x16", "is_short": True, "view_count": 20, "has_funnel_link": True}
            for i in range(4)
        ],
    }
    d3 = diagnose_channel(ch_iter)
    assert d3["verdict"] == "ITERATE"


def test_build_execution_plan_three_modes(tmp_path: Path) -> None:
    """Verify single, wave, and auto_queue execution plans."""
    # Mode 1: single (bundle + analytics + studio_sync actions)
    p_single = build_execution_plan("single", ["ho_so_ky_la"], action="bundle")
    assert p_single["mode"] == "single"
    assert p_single["total_channels"] == 1
    assert p_single["total_waves"] == 1
    assert p_single["active_command"].startswith(f"cd {REPO_ROOT} && ")
    assert "--mode single --channel ho_so_ky_la" in p_single["active_command"]

    p_analytics = build_execution_plan("single", ["su_ke_lai"], action="analytics")
    item_a = p_analytics["waves"][0]["items"][0]
    assert item_a["channel_id"] == "su_ke_lai"
    assert "--mode diagnose --channel su_ke_lai" in item_a["steps"][1]
    assert "verdict_label" in item_a
    report_txt = format_human_report(p_analytics)
    assert "su_ke_lai" in report_txt
    assert "KẾ HOẠCH THỰC THI" in report_txt

    # Mode 2: wave (4 parallel channels)
    p_wave = build_execution_plan(
        "wave",
        ["ban_do_quyen_luc", "ho_so_ky_la", "co_the_ke", "su_ke_lai", "ai_binh_dan"],
        wave_size=4,
    )
    assert p_wave["mode"] == "wave"
    assert p_wave["total_channels"] == 4
    assert p_wave["total_waves"] == 1
    assert len(p_wave["waves"][0]["channels"]) == 4

    # Mode 3: auto_queue across all 38 channels
    all_38 = get_canonical_38_channel_ids()
    p_queue = build_execution_plan("auto-queue", all_38, wave_size=4)
    assert p_queue["mode"] == "auto_queue"
    assert p_queue["total_channels"] == 38
    assert p_queue["total_waves"] == 10
    assert len(p_queue["waves"][0]["channels"]) == 4
    assert len(p_queue["waves"][-1]["channels"]) == 2

    # Save & load queue state
    q_file = tmp_path / "queue_state.json"
    save_queue_state(p_queue, q_file)
    loaded = load_queue_state(q_file)
    assert loaded["total_channels"] == 38
    assert loaded["total_waves"] == 10


def test_simple_dashboard_hub_html_and_api_endpoints(tmp_path: Path) -> None:
    """Verify Simple 38-Channel Command Center HTML elements and trigger_fleet_action."""
    q_file = tmp_path / "fleet_queue.json"
    plan = trigger_fleet_action(
        mode="wave",
        channels_arg="ho_so_ky_la,co_the_ke,su_ke_lai",
        wave_size=3,
        queue_state_path=q_file,
    )
    assert plan["status"] == "QUEUED"
    assert plan["total_channels"] == 3

    diag = build_fleet_diagnostics(output_plan_path=tmp_path / "plan.json")
    assert diag["total_physical_channels"] == 38

    html = get_dashboard_html({"channels": [], "fleet_diagnostics": diag, "fleet_queue": plan})
    assert 'id="simple-command-hub"' in html
    assert 'id="simple-38-channels-table"' in html
    assert 'id="simple-action-result-panel"' in html
    assert "1️⃣ Chạy Chuyên Sâu 1 Kênh" in html
    assert "2️⃣ Chạy 1 Ca 3–4 Kênh Song Song" in html
    assert "3️⃣ Dây Chuyền Cuốn Chiếu 38 Kênh" in html
    assert "const API_BASE =" in html
    assert "const REPO_CD_PREFIX =" in html
    assert "function renderSimpleHub()" in html
    assert "function triggerSimpleFleetAction(" in html
    assert "function renderSimpleActionResultPanel(" in html
    assert "function buildOfflineFallbackPlan(" in html

    # Verify restructured 4-tab V4 clean layout & hidden obsolete legacy compat DOM
    assert "FLEET COMMAND V4" in html
    assert "38/38 Kênh Active" in html
    assert "1. Điều Phối & Sản Xuất 38 Kênh" in html
    assert "2. Duyệt Đăng Video Mới" in html
    assert "3. Kho Video Đã Đăng" in html
    assert "4. Hồ Sơ Kênh Mẫu & Tài Khoản" in html
    assert 'id="btn-toggle-advanced-view"' not in html
    assert 'id="legacy-compat-dom" style="display:none !important;"' in html
    assert html.index('id="tab-fleet"') < html.index('id="simple-command-hub"')
    assert html.index('id="tab-catalog"') < html.index('class="filters-row"')
    assert html.index('id="legacy-compat-dom"') < html.index('id="btn-tab-funnel"')
    assert "Kênh, Email & CDP" in html
    assert "removedAliases" in html
    assert "Hợp Đồng Thực Thi Tự Động (Không Hỏi Lại)" in html
    assert "--fx-mode" in html


def test_non_duplicate_episode_blueprint_and_autonomous_contract(tmp_path: Path) -> None:
    """Verify duplicate topic skipping, epXX locking, ZERO-QUESTION AUTO contract, and slug normalization."""
    # Simulate su_ke_lai having published 4 Long videos (including Bach Dang 938 & Dien Bien Phu)
    mock_ch = {
        "channel_id": "su_ke_lai",
        "channel_name": "Sử Kể Lại",
        "videos": [
            {"video_id": "v1", "format": "long_16x9", "is_short": False, "title": "Trận Bạch Đằng 938: Giải Mã Bẫy Cọc Và Con Nước Tử Thần"},
            {"video_id": "v2", "format": "long_16x9", "is_short": False, "title": "Hành Quân Thần Tốc 1789: Bí Mật Ba Người Một Cáng"},
            {"video_id": "v3", "format": "long_16x9", "is_short": False, "title": "Phòng Tuyến Như Nguyệt 1077: Chặn 10 Vạn Quân Tống"},
            {"video_id": "v4", "format": "long_16x9", "is_short": False, "title": "Điện Biên Phủ: Quyết Định Khó Khăn Nhất Của Tướng Giáp"},
        ],
    }
    # Create an unfinished draft directory without MP4 (should NOT consume ep05)
    draft_dir = tmp_path / "vn_su_ke_lai_ep05_chieu_doi_do_1010_long"
    draft_dir.mkdir(parents=True)

    bp = _select_non_duplicate_episode_blueprint("su_ke_lai", ch_obj=mock_ch, video_root=tmp_path)
    assert bp["episode_tag"] == "ep05"
    assert "Dời Đô" in bp["long_title"]
    assert "Bạch Đằng" not in bp["long_title"]
    assert bp["execution_mode"] == "AUTO"
    assert bp["fx_mode"] == "auto_niche"
    assert bp["long_job_id"] == "vn_su_ke_lai_ep05_long"
    assert bp["short_job_id"] == "vn_su_ke_lai_ep05_short"

    diag = diagnose_channel(mock_ch, video_root=tmp_path)
    plan = build_execution_plan("single", ["su_ke_lai"], action="bundle", diagnostics_by_channel={"su_ke_lai": diag})
    contract = plan["ai_autonomous_contract"]
    assert contract["zero_question_mode"] is True
    assert contract["execution_mode"] == "AUTO"
    assert contract["fx_mode"] == "auto_niche"
    item_steps = plan["waves"][0]["items"][0]["steps"]
    assert "--fx-mode auto_niche" in item_steps[1]
    assert "--channel su-ke-lai" in item_steps[1]
    assert "su_ke_lai_ep05_long_spec.json" in item_steps[1]
    assert "--fx-mode auto_niche" in item_steps[2]
    assert "PENDING_REVIEW" in item_steps[3] or "Cổng Duyệt" in item_steps[3]

    report_txt = format_human_report(plan)
    assert "ZERO-QUESTION AUTO MODE" in report_txt
    assert "Dời Đô" in report_txt

    # Verify slug normalization resolves underscore input -> hyphenated spec directories
    short_spec = _resolve_channel_spec_file("su_ke_lai", ("short_fullchain_spec.json", "rebuilt_spec.json"))
    long_spec = _resolve_channel_spec_file("su_ke_lai", ("long_master_spec.json", "rebuilt_spec.json"))
    assert short_spec is not None and short_spec.is_file()
    assert long_spec is not None and long_spec.is_file()


def test_continuous_learning_impact_ledger_and_clean_episode_specs(tmp_path: Path) -> None:
    """Verify closed-loop impact verification, ledger persistence, evolved 3-topic queue, and clean spec scaffolds."""
    mock_su_ke_lai = {
        "channel_id": "su_ke_lai",
        "channel_name": "Sử Kể Lại",
        "language": "vi",
        "niche": "Lịch sử chiến trận & bước ngoặt Việt Nam",
        "seed_topics": ["Trận Bạch Đằng 938: cái bẫy cọc gỗ của Ngô Quyền"],
        "videos": [
            {
                "video_id": "old_l1",
                "format": "long_16x9",
                "is_short": False,
                "view_count": 10,
                "like_count": 1,
                "has_funnel_link": True,
                "published_at": "2026-10-31T10:00:00Z",
                "title": "Trận Bạch Đằng 938: Giải Mã Bẫy Cọc Và Con Nước Tử Thần",
            },
            {
                "video_id": "old_s1",
                "format": "short_9x16",
                "is_short": True,
                "view_count": 1200,
                "like_count": 40,
                "has_funnel_link": True,
                "published_at": "2026-10-31T10:05:00Z",
                "title": "Bí Mật Bẫy Cọc Bạch Đằng 938",
            },
            {
                "video_id": "new_l1",
                "format": "long_16x9",
                "is_short": False,
                "view_count": 25,
                "like_count": 4,
                "has_funnel_link": True,
                "published_at": "2026-11-13T10:00:00Z",
                "title": "Phòng Tuyến Như Nguyệt 1077: Chặn 10 Vạn Quân Tống",
            },
            {
                "video_id": "new_s1",
                "format": "short_9x16",
                "is_short": True,
                "view_count": 2352,
                "like_count": 90,
                "has_funnel_link": True,
                "published_at": "2026-11-13T10:05:00Z",
                "title": "Lũy Tre 100km Chặn 10 Vạn Quân Tống #Shorts",
            },
        ],
    }

    ep_bp = _select_non_duplicate_episode_blueprint("su_ke_lai", ch_obj=mock_su_ke_lai, video_root=tmp_path)
    fresh_q = ep_bp["fresh_topic_queue"]
    assert len(fresh_q) == 3
    assert all("Bạch Đằng" not in q["long_title"] for q in fresh_q)
    assert all("Như Nguyệt" not in q["long_title"] for q in fresh_q)
    assert fresh_q[0]["episode_tag"] == "ep03"
    assert fresh_q[1]["episode_tag"] == "ep04"
    assert fresh_q[2]["episode_tag"] == "ep05"

    learning = audit_channel_learning_and_impact("su_ke_lai", mock_su_ke_lai, ep_bp)
    assert learning["top_video"]["views"] == 2352
    assert learning["change_impact_audit"]["impact_verdict"] == "POSITIVE_GROWTH"
    assert learning["change_impact_audit"]["delta_vs_baseline_pct"] > 50.0
    assert "Lũy Tre 100km" in learning["learned_rule_vi"]

    diag = diagnose_channel(mock_su_ke_lai)
    ledger_file = tmp_path / "channel_learning_ledger.json"
    ledger = save_learning_ledger([diag], ledger_path=ledger_file)
    assert ledger_file.is_file()
    assert ledger["impact_verdict_counts"]["POSITIVE_GROWTH"] == 1
    assert len(ledger["channels"]["su_ke_lai"]["impact_history"]) == 1

    # Calling save again with unchanged metrics must not duplicate identical history snapshot
    ledger2 = save_learning_ledger([diag], ledger_path=ledger_file)
    assert len(ledger2["channels"]["su_ke_lai"]["impact_history"]) == 1

    # Verify exhausted channels never fall back to raw lowercase seed fragments like "xem bản đồ thế giới"
    mock_ban_do = {
        "channel_id": "ban_do_quyen_luc",
        "channel_name": "Bản Đồ Quyền Lực",
        "seed_topics": ["xem bản đồ thế giới"],
        "videos": [
            {"video_id": "v1", "title": "Eo Biển Malacca 2,8 Km", "is_short": True, "view_count": 661, "has_funnel_link": True},
            {"video_id": "v2", "title": "Kênh Panama Cạn Đáy: 200 Tàu", "is_short": True, "view_count": 1070, "has_funnel_link": True},
            {"video_id": "v3", "title": "Eo Biển Hormuz: Nút Thắt Dầu Mỏ", "is_short": True, "view_count": 5852, "has_funnel_link": True},
            {"video_id": "v4", "title": "Siêu Đập Tây Tạng 137 Tỷ USD", "is_short": True, "view_count": 2436, "has_funnel_link": True},
            {"video_id": "v5", "title": "Bản Đồ Đất Hiếm: Khóa Cổ Ngành Chip", "is_short": False, "view_count": 55},
        ],
    }
    bp_bd = _select_non_duplicate_episode_blueprint("ban_do_quyen_luc", ch_obj=mock_ban_do, video_root=tmp_path)
    assert len(bp_bd["fresh_topic_queue"]) == 3
    assert "xem bản đồ thế giới" not in bp_bd["long_title"].lower()

    # Verify clean episode spec materialization without carrying over stale Episode 1 beats
    specs_root = tmp_path / "vn_rebuilt_style_specs"
    (specs_root / "su-ke-lai").mkdir(parents=True)
    created = materialize_episode_specs_for_channel("su_ke_lai", ep_bp, learning_entry=learning, specs_root=specs_root)
    l_spec = json.loads(Path(created["spec_long_path"]).read_text(encoding="utf-8"))
    s_spec = json.loads(Path(created["spec_short_path"]).read_text(encoding="utf-8"))
    assert l_spec["spec_status"] == "AUTO_GENERATED_EPISODE_SPEC"
    assert l_spec["youtube_title"] == ep_bp["long_title"]
    assert "Bạch Đằng" not in json.dumps(l_spec, ensure_ascii=False)
    assert len(l_spec["chapters"]) == 10
    assert l_spec["beats"] == []
    assert l_spec["learning_applied"]["impact_verdict"] == "POSITIVE_GROWTH"
    assert s_spec["youtube_title"] == ep_bp["short_title"]
    assert len(s_spec["beats"]) == 3

    # Verify HTML dashboard renders continuous learning & fresh topics sections
    html = get_dashboard_html({"channels": [mock_su_ke_lai], "fleet_diagnostics": {"channels": [diag]}})
    assert "Đề Tài Mới Cập Nhật Liên Tục" in html
    assert "isTopicPublishedInChannel" in html
    assert "Kiểm chứng thay đổi" in html

