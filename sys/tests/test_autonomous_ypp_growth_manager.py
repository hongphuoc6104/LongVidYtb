from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest
from tools.autonomous_ypp_growth_manager import (
    DEFAULT_ROADMAP_PATH,
    LONG_CTR_BACKUP_BANK,
    TZ_VN,
    audit_schedule_health,
    collect_channel_ypp_status,
    estimate_public_long_watch_hours,
    evaluate_ctr_ab_swap_candidates,
    fetch_video_comments_http,
    parse_compact_count,
    parse_duration_mmss,
    run_autonomous_studio_actions,
    tokenize_vn_words,
    validate_backup_hook_entry,
)


def test_backup_bank_zero_overlap_and_curiosity_rules() -> None:
    assert len(LONG_CTR_BACKUP_BANK) >= 20
    for code, entry in LONG_CTR_BACKUP_BANK.items():
        errs = validate_backup_hook_entry(code, entry)
        assert errs == [], f"Validation failed for {code}: {errs}"
        shared = tokenize_vn_words(entry["backup_title"]) & tokenize_vn_words(entry["backup_thumbnail_hook"])
        assert shared == set()


def test_parse_compact_counts_and_durations() -> None:
    assert parse_compact_count("693 subscribers") == 693
    assert parse_compact_count("41.2K views") == 41200
    assert parse_compact_count("1,2 N") == 1200
    assert parse_compact_count("122,736") == 122736
    assert parse_compact_count("3 Tr") == 3_000_000
    assert parse_duration_mmss("15:50") == 950
    assert parse_duration_mmss("1:02:05") == 3725


def test_ctr_ab_swap_flags_impressions_ge_300_and_ctr_lt_4_5(tmp_path: Path) -> None:
    sched_path = tmp_path / "sched.json"
    sched_path.write_text(
        json.dumps(
            {
                "entries": [
                    {"code": "L02", "kind": "long_16x9", "video_id": "JdYxkBVpFuY"},
                    {"code": "L05", "kind": "long_16x9", "video_id": "BoSkNTNIOGc"},
                ]
            }
        ),
        encoding="utf-8",
    )
    metrics = {
        "JdYxkBVpFuY": {
            "episode_code": "L02",
            "video_id": "JdYxkBVpFuY",
            "title": "Đêm Lệ Chi Viên 1442: Ai Đứng Sau Án Tru Di?",
            "impressions": 420,
            "ctr_pct": 3.8,
            "avd_sec": 340.0,
            "apv_pct": 54.0,
        },
        "BoSkNTNIOGc": {
            "episode_code": "L05",
            "video_id": "BoSkNTNIOGc",
            "title": "Vì Sao Quang Trung Phá Tan 29 Vạn Quân Thanh Thần Tốc?",
            "impressions": 850,
            "ctr_pct": 6.4,
            "avd_sec": 370.0,
            "apv_pct": 58.0,
        },
        "7ht-AqW1ZmU": {
            "episode_code": "EP04",
            "video_id": "7ht-AqW1ZmU",
            "title": "Phòng Tuyến Như Nguyệt 1077",
            "impressions": 231,
            "ctr_pct": 3.9,
            "avd_sec": 355.0,
            "apv_pct": 60.0,
        },
    }
    res = evaluate_ctr_ab_swap_candidates(metrics, schedule_path=sched_path)
    assert res["backup_bank_valid"] is True
    assert res["flagged_for_immediate_swap_count"] == 1
    flagged = res["flagged_for_immediate_swap"][0]
    assert flagged["video_id"] == "JdYxkBVpFuY"
    assert flagged["status"] == "ACTION_REQUIRED_CTR_SWAP"
    assert flagged["zero_token_overlap_verified"] is True
    assert len(flagged["backup_title"]) <= 55
    assert len(res["watchlist_approaching_threshold"]) == 1
    assert res["watchlist_approaching_threshold"][0]["video_id"] == "7ht-AqW1ZmU"


def test_duplicate_comment_detector_flags_2_top_level_and_ignores_replies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import io

    import tools.autonomous_ypp_growth_manager as mod

    watch_html = (
        '"INNERTUBE_API_KEY":"fake_key";'
        'var ytInitialData = {"contents":{"itemSectionRenderer":{"sectionIdentifier":"comment-item-section",'
        '"contents":[{"continuationItemRenderer":{"continuationEndpoint":{"continuationCommand":{"token":"tok1"}}}}]}}};</script>'
    )
    next_json = {
        "onResponseReceivedEndpoints": [
            {
                "reloadContinuationItemsCommand": {
                    "continuationItems": [
                        {
                            "commentThreadRenderer": {
                                "commentViewModel": {
                                    "commentViewModel": {"commentId": "c_new", "pinnedText": "Pinned by @SuKeLaiVN"}
                                }
                            }
                        },
                        {
                            "commentThreadRenderer": {
                                "commentViewModel": {"commentViewModel": {"commentId": "c_old"}}
                            }
                        },
                    ]
                }
            }
        ],
        "frameworkUpdates": {
            "entityBatchUpdate": {
                "mutations": [
                    {
                        "payload": {
                            "commentEntityPayload": {
                                "properties": {
                                    "commentId": "c_new",
                                    "replyLevel": 0,
                                    "publishedTime": "5 minutes ago",
                                    "content": {"content": "New pinned comment ▶ Video liên quan"},
                                },
                                "author": {"displayName": "@SuKeLaiVN", "isCreator": True},
                            }
                        }
                    },
                    {
                        "payload": {
                            "commentEntityPayload": {
                                "properties": {
                                    "commentId": "c_old",
                                    "replyLevel": 0,
                                    "publishedTime": "3 days ago",
                                    "content": {"content": "Old pre-posted comment"},
                                },
                                "author": {"displayName": "@SuKeLaiVN", "isCreator": True},
                            }
                        }
                    },
                    {
                        "payload": {
                            "commentEntityPayload": {
                                "properties": {
                                    "commentId": "c_reply",
                                    "replyLevel": 1,
                                    "publishedTime": "1 hour ago",
                                    "content": {"content": "Creator reply to viewer"},
                                },
                                "author": {"displayName": "@SuKeLaiVN", "isCreator": True},
                            }
                        }
                    },
                ]
            }
        },
    }

    monkeypatch.setattr(mod, "_fetch_url_text", lambda url, timeout=10.0: watch_html)

    class _FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(
        mod.urllib.request,
        "urlopen",
        lambda req, timeout=10.0: _FakeResp(json.dumps(next_json).encode("utf-8")),
    )
    audit = fetch_video_comments_http("IvP9q7fqBRM")
    assert audit["reachable"] is True
    assert audit["creator_top_level_count"] == 2
    assert audit["has_duplicate_self_comment"] is True
    assert audit["creator_comments"][0]["is_pinned"] is True


def test_schedule_health_detects_short_buffer_violation(tmp_path: Path) -> None:
    sched_path = tmp_path / "sched.json"
    rep_path = tmp_path / "rep.json"
    sched_path.write_text(
        json.dumps(
            {
                "schema": "publish_schedule_v12_su_ke_lai/6",
                "entries": [
                    {
                        "code": "S_BAD",
                        "job_id": "job_s_bad",
                        "kind": "short_9x16",
                        "video_id": "abc12345678",
                        "title": "Vì Sao Quân Thanh Thua Nhanh?",
                        "publish_at_local": "2026-11-28 15:00",
                        "publish_at_utc7": "2026-11-28T15:00:00+07:00",
                    },
                    {
                        "code": "L05",
                        "job_id": "job_l05",
                        "kind": "long_16x9",
                        "video_id": "BoSkNTNIOGc",
                        "title": "Vì Sao Quang Trung Phá Tan 29 Vạn Quân Thanh Thần Tốc?",
                        "thumbnail_hook": "120 GIỜ TẾT 1789",
                        "publish_at_local": "2026-11-28 19:00",
                        "publish_at_utc7": "2026-11-28T19:00:00+07:00",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    rep_path.write_text(json.dumps({"episodes": {}}), encoding="utf-8")
    now = datetime(2026, 11, 28, 8, 30, tzinfo=TZ_VN)
    health = audit_schedule_health(sched_path, rep_path, now_vn=now, check_live_oembed_due=False)
    assert health["ok"] is False
    assert len(health["buffer_violations"]) == 1
    assert health["buffer_violations"][0]["gap_minutes"] == 240.0


def test_master_roadmap_day_by_day_math_and_offline_status(tmp_path: Path) -> None:
    assert DEFAULT_ROADMAP_PATH.is_file()
    rm = json.loads(DEFAULT_ROADMAP_PATH.read_text(encoding="utf-8"))
    days = rm["day_by_day_trajectory_28d"]
    assert len(days) == 28
    base_subs = rm["executive_trajectory_summary"]["live_baseline_2026_11_28_0835_vn"]["subscribers_live"]
    base_wh = rm["executive_trajectory_summary"]["live_baseline_2026_11_28_0835_vn"][
        "starting_public_long_watch_hours_eligible"
    ]
    c_s, a_s = base_subs, base_subs
    c_w, a_w = base_wh, base_wh
    for d in days:
        c_s += d["conservative"]["daily_subs_gained"]
        a_s += d["accelerated"]["daily_subs_gained"]
        c_w = round(c_w + d["conservative"]["daily_public_long_watch_hours"], 2)
        a_w = round(a_w + d["accelerated"]["daily_public_long_watch_hours"], 2)
        assert d["conservative"]["cumulative_subscribers"] == c_s
        assert d["accelerated"]["cumulative_subscribers"] == a_s
        assert d["conservative"]["cumulative_public_long_watch_hours"] == c_w
        assert d["accelerated"]["cumulative_public_long_watch_hours"] == a_w
    assert c_s >= 1000 and a_s >= 1000
    assert c_w >= 4000.0 and a_w >= 4000.0

    wh = estimate_public_long_watch_hours(
        public_longs_live=[{"video_id": "JdYxkBVpFuY", "title": "L02", "views_live": 360, "duration_sec": 950}],
        studio_metrics_by_vid={},
        deep_analytics_path=tmp_path / "nonexistent.json",
    )
    assert wh["current_public_long_watch_hours_est"] > wh["settled_studio_long_watch_hours"]

    status = collect_channel_ypp_status(
        offline=True,
        skip_comment_audit=True,
        now_vn=datetime(2026, 11, 28, 8, 30, tzinfo=TZ_VN),
    )
    assert status["channel"]["chrome_opened_by_status"] is False
    assert status["roadmap_and_competitor_intelligence"]["master_roadmap_present"] is True


def test_port_busy_guard_defers_live_mutation(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import asyncio

    import tools.autonomous_ypp_growth_manager as mod

    monkeypatch.setattr(mod, "is_port_listening", lambda port: True)
    res = asyncio.run(
        run_autonomous_studio_actions(
            do_post_publish_sync=False,
            do_dedup_comments=True,
            do_apply_ctr_swaps=False,
            cdp_port=9226,
            schedule_path=tmp_path / "s.json",
            report_path=tmp_path / "r.json",
            long_audit_path=tmp_path / "a.json",
            dry_run=False,
        )
    )
    assert res["status"] == "PORT_BUSY_DEFERRED"
