#!/usr/bin/env python3
"""Comprehensive Unit & HTTP Integration Tests for Studio V7 Director Backend."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SYS_DIR = REPO_ROOT / "sys"

import tools.studio_director_v7 as studio_director_v7  # noqa: E402
from tools.youtube_dashboard import DashboardHTTPHandler  # noqa: E402


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    data_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=10.0) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def test_real_repo_director_v7_overview_and_bach_dang_episode() -> None:
    """Verify real repo overview, Bạch Đằng 1288 V7 episode inspector, and 5-gate strict linter."""
    overview = studio_director_v7.get_director_overview()
    assert overview["ok"] is True
    assert len(overview["characters"]) >= 8
    assert len(overview["sets"]) >= 4
    assert len(overview["episodes"]) >= 1
    assert overview["competitors"]["ok"] is True
    assert len(overview["competitors"]["scorecard"]["metrics"]) >= 5
    assert overview["v7_blueprint"].get("schema_version") == "7.0.0"

    by_job = {e["job_id"]: e for e in overview["episodes"]}
    if "vn_su_ke_lai_v7_bach_dang_1288_short" not in by_job:
        pytest.skip("Untracked vn_su_ke_lai_v7_bach_dang_1288_short episode not present in local workspace")
    bd_summary = by_job["vn_su_ke_lai_v7_bach_dang_1288_short"]
    assert bd_summary["viral_v7"] is True
    assert bd_summary["spec_version"] == "7.0"
    assert bd_summary["beat_count"] == 20
    assert bd_summary["hud_count"] >= 1
    assert bd_summary["visual_events_per_min_est"] >= 28.0

    # Check character portrait resolution to real rendered frames
    portraits_with_media = [c for c in overview["characters"] if str(c.get("portrait_url") or "").startswith("/media/")]
    assert len(portraits_with_media) >= 3

    ep = studio_director_v7.get_director_episode("video:vn_su_ke_lai_v7_bach_dang_1288_short/short_spec.json")
    assert ep["ok"] is True
    assert ep["job_id"] == "vn_su_ke_lai_v7_bach_dang_1288_short"
    assert len(ep["beats"]) == 20
    assert len(ep["hud_stamps"]) >= 1
    assert len(ep["cast_roster"]) >= 3
    assert len(ep["locations_bible"]) >= 3
    assert len(ep["fact_vault"].get("verified_facts") or []) >= 8
    assert len(ep["readiness_gates"]) == 12
    assert ep["readiness_score"]["passed"] >= 11

    b0 = ep["beats"][0]
    assert b0["beat_id"] == "B00"
    assert b0["v7_transition"] == "whip_blur"
    assert b0["sub_cut_ratio"] == pytest.approx(0.48)
    assert b0["focus_zoom"] == pytest.approx(1.32)
    assert b0["lens_mm"] in (24, 28, 35, 50, 85)

    # Verify all 5 strict linters pass on flagship Bạch Đằng V7 spec
    lint_res = studio_director_v7.lint_director_episode({
        "spec_id": "video:vn_su_ke_lai_v7_bach_dang_1288_short/short_spec.json"
    })
    assert lint_res["ok"] is True
    assert lint_res["total_gates"] == 5
    assert lint_res["all_passed"] is True, f"Failed gates: {[g for g in lint_res['gates'] if not g['passed']]}"


@pytest.fixture
def director_v7_server(tmp_path: Path):
    """Spin up DashboardHTTPHandler against isolated tmp_path roots and restore class state."""
    video_dir = tmp_path / "video"
    runs_dir = tmp_path / "runs"
    channels_dir = tmp_path / "channels"
    analytics_dir = tmp_path / "analytics_v7"
    cmap_path = tmp_path / "channel_map.json"
    metrics_path = tmp_path / "metrics.json"
    history_path = tmp_path / "history.jsonl"
    lifecycle_path = tmp_path / "lifecycle.json"

    video_dir.mkdir(parents=True)
    runs_dir.mkdir(parents=True)
    (channels_dir / "su_ke_lai" / "assets").mkdir(parents=True)
    (analytics_dir / "competitor_radar").mkdir(parents=True)
    (analytics_dir / "global").mkdir(parents=True)
    (analytics_dir / "vn").mkdir(parents=True)
    (analytics_dir / "v6_self_audit").mkdir(parents=True)

    cmap_path.write_text(
        json.dumps({"channels": {"su_ke_lai": {"channel_name": "Sử Kể Lại", "handle": "@SuKeLaiVN"}}}),
        encoding="utf-8",
    )
    metrics_path.write_text(
        json.dumps({"schema_version": "3.0", "totals": {}, "channels": [], "all_videos": []}),
        encoding="utf-8",
    )
    history_path.write_text("", encoding="utf-8")

    # Seed blueprint + radar slice
    (analytics_dir / "v7_formula_blueprint.json").write_text(
        json.dumps({
            "schema_version": "7.0.0",
            "model_twins": {"global_rank_1": {"channel": "@AIHistorianOfficial"}},
            "v6_root_cause_deficits": {"deficits": ["Bare HUD desert"]},
        }),
        encoding="utf-8",
    )
    (analytics_dir / "competitor_radar" / "slice_custom.json").write_text(
        json.dumps({
            "slice_id": "slice_custom",
            "channels": [
                {
                    "handle": "@StellarSagasTest",
                    "name": "Stellar Sagas",
                    "region": "GLOBAL",
                    "subscribers_tier": "1M+",
                    "archetype": "AI 35mm Cinema",
                    "similarity_to_su_ke_lai_score": 96,
                    "top_viral_shorts": [],
                    "stealable_v7_upgrades": ["35mm torch rim-light"],
                }
            ],
            "viral_topic_ideas_for_su_ke_lai": [
                {
                    "topic_slug": "ham_tu_1285",
                    "title_vi": "Vì Sao Trận Hàm Tử Bẻ Gãy Cánh Quân Toa Đô Năm 1285?",
                    "thumbnail_hook": "BẪY HÀM TỬ",
                    "model_twin_ref": "@Yarnhub",
                    "core_dilemma": "Khóa chặt thủy binh Toa Đô trên sông Hồng.",
                    "key_characters": ["tran_quoc_tuan"],
                }
            ],
        }),
        encoding="utf-8",
    )

    # Seed media files across video/, runs/, and channels/
    sample_vid_job = video_dir / "vn_su_ke_lai_sample_short"
    (sample_vid_job / "frames").mkdir(parents=True)
    (sample_vid_job / "frames" / "beat_00.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"P" * 512)
    (sample_vid_job / "final_short_2k.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"M" * 150_000)
    (sample_vid_job / "narration_master.wav").write_bytes(b"RIFF" + b"W" * 2048)
    (channels_dir / "su_ke_lai" / "assets" / "watermark_150x150.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"C" * 256)

    saved_attrs = {
        "channel_map_path": DashboardHTTPHandler.channel_map_path,
        "metrics_path": DashboardHTTPHandler.metrics_path,
        "history_path": DashboardHTTPHandler.history_path,
        "lifecycle_path": DashboardHTTPHandler.lifecycle_path,
        "runs_dir": DashboardHTTPHandler.runs_dir,
        "video_dir": DashboardHTTPHandler.video_dir,
        "channels_dir": DashboardHTTPHandler.channels_dir,
        "analytics_v7_dir": DashboardHTTPHandler.analytics_v7_dir,
        "export_paths": DashboardHTTPHandler.export_paths,
    }

    DashboardHTTPHandler.channel_map_path = cmap_path
    DashboardHTTPHandler.metrics_path = metrics_path
    DashboardHTTPHandler.history_path = history_path
    DashboardHTTPHandler.lifecycle_path = lifecycle_path
    DashboardHTTPHandler.runs_dir = runs_dir
    DashboardHTTPHandler.video_dir = video_dir
    DashboardHTTPHandler.channels_dir = channels_dir
    DashboardHTTPHandler.analytics_v7_dir = analytics_dir
    DashboardHTTPHandler.export_paths = [tmp_path / "export.html"]

    server = ThreadingHTTPServer(("127.0.0.1", 0), DashboardHTTPHandler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()

    try:
        yield {
            "base_url": f"http://127.0.0.1:{port}",
            "video_dir": video_dir,
            "runs_dir": runs_dir,
            "channels_dir": channels_dir,
        }
    finally:
        server.shutdown()
        server.server_close()
        for k, v in saved_attrs.items():
            setattr(DashboardHTTPHandler, k, v)


def test_http_v7_director_endpoints_crud_save_lint_scaffold_and_media_range(director_v7_server) -> None:
    """Verify full E2E HTTP lifecycle across all V7 Director endpoints and Range media serving."""
    base = director_v7_server["base_url"]
    runs_dir: Path = director_v7_server["runs_dir"]

    # 1. Character CRUD (`GET` + `POST /api/v7/director/characters/save`)
    st, chars_init = _http_json(f"{base}/api/v7/director/characters")
    assert st == 200
    assert chars_init["ok"] is True
    assert len(chars_init["characters"]) >= 5

    st, saved_char_res = _http_json(
        f"{base}/api/v7/director/characters/save",
        method="POST",
        payload={
            "channel_id": "su_ke_lai",
            "character": {
                "character_id": "tran_binh_trong",
                "name_vi": "Bảo Nghĩa Vương Trần Bình Trọng",
                "aliases": ["Trần Bình Trọng", "Bảo Nghĩa Vương"],
                "dynasty_era": "Nhà Trần",
                "years_active": "1259-1285",
                "faction": "dai_viet",
                "role_archetype": "Unyielding Rearguard General",
                "face_and_age_dna": "defiant 26-year-old Đại Việt general with mud-streaked face and fiery gaze",
                "armor_and_wardrobe_lock": "battle-scarred bronze lamellar armor over torn crimson war tunic",
                "signature_weapons_and_props": ["notched steel broadsword"],
                "sample_frame_relpath": "vn_su_ke_lai_sample_short/frames/beat_00.png",
            },
        },
    )
    assert st == 200
    assert saved_char_res["ok"] is True
    assert saved_char_res["character"]["character_id"] == "tran_binh_trong"
    assert saved_char_res["character"]["portrait_url"] == "/media/vn_su_ke_lai_sample_short/frames/beat_00.png"

    # 2. Competitor Radar (`GET /api/v7/director/competitors`)
    st, comp_res = _http_json(f"{base}/api/v7/director/competitors")
    assert st == 200
    assert comp_res["ok"] is True
    assert "slice_custom" in comp_res["slices_loaded"]
    handles = {c["handle"] for c in comp_res["channels"]}
    assert "@StellarSagasTest" in handles
    assert "@AIHistorianOfficial" in handles
    idea_slugs = {i["topic_slug"] for i in comp_res["viral_topic_ideas"]}
    assert "ham_tu_1285" in idea_slugs

    # 3. Scaffold V7 Episode (`POST /api/v7/director/scaffold-v7`)
    st, scaf_res = _http_json(
        f"{base}/api/v7/director/scaffold-v7",
        method="POST",
        payload={
            "channel_id": "su_ke_lai",
            "topic_title": "Vì Sao Trần Bình Trọng Chặn Đứng Quân Nguyên Ở Thiên Mạc?",
            "topic_slug": "thien_mac_1285",
            "thumbnail_hook": "TỬ CHIẾN THIÊN MẠC",
            "model_twin_preset": "yarnhub_warfare_v7",
            "character_ids": ["tran_binh_trong", "thoat_hoan"],
        },
    )
    assert st == 200
    assert scaf_res["ok"] is True
    spec_id = scaf_res["spec_id"]
    assert spec_id == "runs:vn_su_ke_lai_v7_thien_mac_1285_short/short_spec.json"
    assert len(scaf_res["episode"]["beats"]) == 20
    scaf_huds = scaf_res["episode"]["hud_stamps"]
    assert 1 <= len(scaf_huds) <= 3
    for h in scaf_huds:
        assert h["zero_box"] is True
        assert 1 <= len(str(h["headline"]).split()) <= 3
        assert int(h.get("font_size") or 0) >= 132
        assert h["kind"] not in ("v7_hook_headline", "v7_stat_versus", "prestige_dateline")
        assert h.get("show_underline_bar") is False
        assert not h.get("left_stat") and not h.get("right_stat")
    assert scaf_res["episode"]["viral_v7"] is True
    assert scaf_res["episode"]["readiness_score"]["passed"] >= 11

    # Verify studio_spec_manager V7 metadata hooks via `/api/specs`
    st, specs_res = _http_json(f"{base}/api/specs")
    assert st == 200
    v7_spec_row = next(s for s in specs_res["specs"] if s["spec_id"] == spec_id)
    assert v7_spec_row["viral_v7"] is True
    assert v7_spec_row["spec_version"] == "7.0"
    assert v7_spec_row["v7_badge"] == "V7 MODEL-TWIN"
    assert v7_spec_row["format_label"] == "Short 9:16 V7"
    assert v7_spec_row["hud_count"] == len(scaf_huds)
    assert v7_spec_row["cast_count"] == 2

    # 4. Strict 5-Gate Linter on freshly scaffolded V7 episode (`POST /api/v7/director/episode/lint`)
    st, lint_res = _http_json(
        f"{base}/api/v7/director/episode/lint",
        method="POST",
        payload={"spec_id": spec_id},
    )
    assert st == 200
    assert lint_res["ok"] is True
    assert lint_res["all_passed"] is True, f"Gates failed: {lint_res['gates']}"

    # 5. Apply Cast (`POST /api/v7/director/episode/apply-cast`)
    st, cast_res = _http_json(
        f"{base}/api/v7/director/episode/apply-cast",
        method="POST",
        payload={
            "spec_id": spec_id,
            "character_ids": ["tran_binh_trong"],
            "beat_ids": ["B00", "B01"],
        },
    )
    assert st == 200
    assert cast_res["ok"] is True
    assert cast_res["beats_updated"] == 2
    assert "battle-scarred bronze lamellar armor" in cast_res["episode"]["beats"][0]["prompt"]
    assert "Cast Lock — Bảo Nghĩa Vương Trần Bình Trọng" in cast_res["episode"]["beats"][1]["prompt"]

    # 6. Save Episode Edits (`POST /api/v7/director/episode/save`) + cache invalidation check
    st, save_res = _http_json(
        f"{base}/api/v7/director/episode/save",
        method="POST",
        payload={
            "spec_id": spec_id,
            "metadata_patch": {
                "youtube_title": "Trần Bình Trọng Giữ Bến Thiên Mạc Năm 1285 Ra Sao?",
                "thumbnail_text": "BẾN MÁU THIÊN MẠC",
            },
            "beat_patches": {
                "B00": {
                    "focus_zoom": 1.35,
                    "focus_cx": 0.46,
                    "focus_cy": 0.12,  # Should be clamped >= 0.20 for head crop safety
                    "sub_cut_ratio": 0.52,
                    "v7_transition": "luma_flash",
                }
            },
        },
    )
    assert st == 200
    assert save_res["ok"] is True
    ep_after = save_res["episode"]
    assert ep_after["youtube_title"] == "Trần Bình Trọng Giữ Bến Thiên Mạc Năm 1285 Ra Sao?"
    assert ep_after["thumbnail_text"] == "BẾN MÁU THIÊN MẠC"
    assert ep_after["beats"][0]["focus_zoom"] == pytest.approx(1.35)
    assert ep_after["beats"][0]["focus_cy"] == pytest.approx(0.20)
    assert ep_after["beats"][0]["v7_transition"] == "luma_flash"

    # Verify `/api/specs` cache was invalidated immediately
    _, specs_after = _http_json(f"{base}/api/specs")
    row_after = next(s for s in specs_after["specs"] if s["spec_id"] == spec_id)
    assert row_after["title"] == "Trần Bình Trọng Giữ Bến Thiên Mạc Năm 1285 Ra Sao?"

    # 7. Overview & `/api/metrics` initial snapshot injection
    st, ov_res = _http_json(f"{base}/api/v7/director/overview")
    assert st == 200
    assert ov_res["ok"] is True
    assert ov_res["fleet_kpis"]["v7_episodes"] >= 1

    st, metrics_res = _http_json(f"{base}/api/metrics")
    assert st == 200
    assert "director_v7" in metrics_res
    assert metrics_res["director_v7"]["overview"]["ok"] is True

    # 8. Safe `/media/` static serving across video/, runs/, and channels/ + HTTP Range
    run_frame = runs_dir / "vn_su_ke_lai_v7_thien_mac_1285_short" / "frames" / "beat_00.png"
    run_frame.parent.mkdir(parents=True, exist_ok=True)
    run_frame.write_bytes(b"\x89PNG\r\n\x1a\n" + b"R" * 400)

    for url_path, expected_ctype in [
        ("/media/vn_su_ke_lai_sample_short/frames/beat_00.png", "image/png"),
        ("/media/vn_su_ke_lai_sample_short/narration_master.wav", "audio/wav"),
        ("/media/runs/vn_su_ke_lai_v7_thien_mac_1285_short/frames/beat_00.png", "image/png"),
        ("/media/channels/su_ke_lai/assets/watermark_150x150.png", "image/png"),
    ]:
        with urllib.request.urlopen(f"{base}{url_path}", timeout=5.0) as m_resp:
            assert m_resp.status == 200
            assert expected_ctype in m_resp.headers.get("Content-Type", "")
            assert len(m_resp.read()) > 100

    # Range request on MP4 (`206 Partial Content`)
    range_req = urllib.request.Request(
        f"{base}/media/vn_su_ke_lai_sample_short/final_short_2k.mp4",
        headers={"Range": "bytes=24-123"},
    )
    with urllib.request.urlopen(range_req, timeout=5.0) as r_resp:
        assert r_resp.status == 206
        assert r_resp.headers.get("Accept-Ranges") == "bytes"
        assert r_resp.headers.get("Content-Range", "").startswith("bytes 24-123/")
        chunk = r_resp.read()
        assert len(chunk) == 100
        assert chunk == b"M" * 100

    # Path traversal attempt must fail with 404
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        urllib.request.urlopen(f"{base}/media/../../etc/passwd", timeout=5.0)
    assert exc_info.value.code == 404


def test_real_repo_long_v10_l01_l10_discovery_and_inspection() -> None:
    """Verify real repo discovers & inspects all Long 16:9 `vn_su_ke_lai_v10_*_long/long_spec.json` episodes."""
    overview = studio_director_v7.get_director_overview()
    assert overview["ok"] is True
    long_eps = [e for e in overview["episodes"] if e.get("is_long")]
    assert overview["fleet_kpis"]["long_episodes"] == len(long_eps)
    v10_long_eps = [e for e in long_eps if "v10_" in e["job_id"]]
    if len(v10_long_eps) < 10:
        pytest.skip("Untracked vn_su_ke_lai_v10_l01..l10 episodes not present in local workspace")

    style_codes_found = {e["history_style_code"] for e in long_eps if e.get("history_style_code")}
    for expected_code in ("L01", "L02", "L03", "L04", "L05", "L06", "L07", "L08", "L09", "L10"):
        assert expected_code in style_codes_found, f"Missing {expected_code} in discovered Long episodes"

    for le in long_eps:
        assert le["aspect_ratio"] == "16:9"
        assert le["format_profile"] == "long_16x9"

    for le in v10_long_eps:
        assert le["spec_version"] == "10.0"
        assert le["beat_count"] >= 60

    # Inspect a nested-chapter Long episode (L08) AND the multi-style Bạch Đằng V10 Masterpiece
    l08_row = next(e for e in long_eps if "l08_" in e["job_id"])
    ep_l08 = studio_director_v7.get_director_episode(l08_row["spec_id"])
    assert ep_l08["ok"] is True
    assert ep_l08["is_long"] is True
    assert ep_l08["aspect_ratio"] == "16:9"
    assert ep_l08["resolution"] == "1920x1080"
    assert len(ep_l08["beats"]) >= 80
    assert len(ep_l08["readiness_gates"]) == 12
    assert ep_l08["optical_lut"].get("grade_id") == "humanist_35mm_natural"
    assert ep_l08["acoustic_soundstage"].get("code") == "L08"

    master_spec_path = SYS_DIR / "runs" / "vn_su_ke_lai_v10_masterpiece_bach_dang_1288_long" / "long_spec.json"
    if master_spec_path.is_file():
        ep_master = studio_director_v7.get_director_episode(
            "runs:vn_su_ke_lai_v10_masterpiece_bach_dang_1288_long/long_spec.json"
        )
        assert ep_master["ok"] is True
        assert ep_master["is_long"] is True
        assert len(ep_master["beats"]) >= 100
        assert ep_master["readiness_score"]["passed"] >= 11


def test_http_v8_styles_10x10_map_preview_hud_preview_and_style_scaffold_apply(director_v7_server) -> None:
    """Verify `/styles-10x10`, `/map-preview`, `/style-hud-preview`, and `S01..S10`/`L01..L10` scaffold + apply."""
    import struct

    base = director_v7_server["base_url"]

    # 1. GET /api/v7/director/styles-10x10
    st, styles_res = _http_json(f"{base}/api/v7/director/styles-10x10")
    assert st == 200
    assert styles_res["ok"] is True
    assert len(styles_res["short_styles"]) == 10
    assert len(styles_res["long_styles"]) == 10
    assert len(styles_res["styles"]) == 20
    assert [s["short_code"] for s in styles_res["short_styles"]] == [f"S{i:02d}" for i in range(1, 11)]
    assert [s["short_code"] for s in styles_res["long_styles"]] == [f"L{i:02d}" for i in range(1, 11)]
    assert len(styles_res["optical_luts"]) == 10
    assert len(styles_res["acoustic_soundstages"]) == 20
    assert len(styles_res["gis_map_presets"]) == 5
    assert styles_res["packaging_vault"]["total_entries"] == 100
    assert styles_res["debate_flywheel_bank"]["total_prompts"] == 40
    assert len(styles_res["world_10x10"]) >= 3

    # 2. GET /api/v7/director/map-preview (9x16, 16x9, short alias, warm <120ms, 400 on invalid)
    for query, exp_size in [
        ("preset=bach_dang_1288&t=0.65&aspect=9x16", (360, 640)),
        ("preset=ngoc_hoi_1789&t=0.55&aspect=16x9", (640, 360)),
    ]:
        with urllib.request.urlopen(f"{base}/api/v7/director/map-preview?{query}", timeout=10.0) as m_resp:
            assert m_resp.status == 200
            assert m_resp.headers.get("Content-Type") == "image/png"
            png_bytes = m_resp.read()
            assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
            w_px, h_px = struct.unpack(">II", png_bytes[16:24])
            assert (w_px, h_px) == exp_size

    # Warm cached request must be well under <120ms
    with urllib.request.urlopen(
        f"{base}/api/v7/director/map-preview?preset=bach_dang_1288&t=0.65&aspect=9x16", timeout=5.0
    ) as warm_resp:
        assert warm_resp.status == 200
        render_ms = float(warm_resp.headers.get("X-Render-Ms") or "999")
        assert render_ms < 120.0

    with pytest.raises(urllib.error.HTTPError) as bad_map:
        urllib.request.urlopen(f"{base}/api/v7/director/map-preview?preset=unknown_campaign_9999", timeout=5.0)
    assert bad_map.value.code == 400

    # 3. GET /api/v7/director/style-hud-preview (Short S02 & Long L05 RGBA PNGs)
    for sid in ("S02_POV_TIME_TRAVEL_SURVIVAL", "L05_REALTIME_COUNTDOWN_CHRONICLE"):
        with urllib.request.urlopen(
            f"{base}/api/v7/director/style-hud-preview?style_id={sid}&crop=1", timeout=10.0
        ) as h_resp:
            assert h_resp.status == 200
            assert h_resp.headers.get("Content-Type") == "image/png"
            hud_bytes = h_resp.read()
            assert hud_bytes[:8] == b"\x89PNG\r\n\x1a\n"
            color_type = hud_bytes[25]
            assert color_type == 6  # RGBA PNG

    with pytest.raises(urllib.error.HTTPError) as bad_hud:
        urllib.request.urlopen(f"{base}/api/v7/director/style-hud-preview?style_id=INVALID_STYLE_99", timeout=5.0)
    assert bad_hud.value.code == 400

    # 4. POST /api/v7/director/scaffold-v7 with S02 Short style AND L05 Long style
    st, scaf_s02 = _http_json(
        f"{base}/api/v7/director/scaffold-v7",
        method="POST",
        payload={
            "channel_id": "su_ke_lai",
            "style_id": "S02_POV_TIME_TRAVEL_SURVIVAL",
            "topic_slug": "van_don_1288",
        },
    )
    assert st == 200
    assert scaf_s02["ok"] is True
    assert scaf_s02["history_style_id"] == "S02_POV_TIME_TRAVEL_SURVIVAL"
    assert scaf_s02["optical_lut_id"] == "pov_adrenaline_grit"
    assert scaf_s02["acoustic_style_code"] == "S02"
    assert scaf_s02["episode"]["is_long"] is False
    assert "[Cast Lock —" in scaf_s02["episode"]["beats"][0]["prompt"]
    for h in scaf_s02["episode"]["hud_stamps"]:
        assert h["zero_box"] is True
        assert 1 <= len(str(h["headline"]).split()) <= 3
        assert h["kind"] not in ("v7_hook_headline", "v7_stat_versus", "prestige_dateline")

    st, scaf_l05 = _http_json(
        f"{base}/api/v7/director/scaffold-v7",
        method="POST",
        payload={
            "channel_id": "su_ke_lai",
            "style_id": "L05_REALTIME_COUNTDOWN_CHRONICLE",
            "topic_title": "Đếm Ngược 12 Giờ Trước Thủy Triều Bạch Đằng Năm 1288",
            "topic_slug": "countdown_bach_dang_1288",
        },
    )
    assert st == 200
    assert scaf_l05["ok"] is True
    assert scaf_l05["format_profile"] == "long_16x9"
    assert scaf_l05["history_style_id"] == "L05_REALTIME_COUNTDOWN_CHRONICLE"
    assert scaf_l05["optical_lut_id"] == "chrono_tension_teal_amber"
    assert scaf_l05["acoustic_style_code"] == "L05"
    assert scaf_l05["episode"]["is_long"] is True
    assert scaf_l05["episode"]["aspect_ratio"] == "16:9"
    assert len(scaf_l05["episode"]["beats"]) >= 60
    l05_map_beats = [b for b in scaf_l05["episode"]["beats"] if b.get("scene_type") == "gis_map"]
    assert l05_map_beats
    for mb in l05_map_beats:
        assert mb["map_engine"] == "tactical_battle_map_v9"
        assert mb["mute_subtitles"] is True
        assert mb["est_duration_sec"] >= 6.0

    # 5. POST /api/v7/director/apply-style (in-place Short S03 + counterpart Long L03)
    st, app_s03 = _http_json(
        f"{base}/api/v7/director/apply-style",
        method="POST",
        payload={
            "spec_id": scaf_s02["spec_id"],
            "style_id": "S03_TACTICAL_MAP_BLITZ",
        },
    )
    assert st == 200
    assert app_s03["ok"] is True
    assert app_s03["mode"] == "applied_in_place"
    assert app_s03["history_style_code"] == "S03"
    assert app_s03["optical_lut_id"] == "imperial_cartography_gold"
    s03_map_beats = [b for b in app_s03["episode"]["beats"] if b.get("scene_type") == "gis_map"]
    assert s03_map_beats
    split_durs: dict[str, float] = {}
    for mb in s03_map_beats:
        assert mb["map_engine"] == "tactical_battle_map_v9"
        assert mb["mute_subtitles"] is True
        if mb.get("split_group_id"):
            gid = str(mb["split_group_id"])
            split_durs[gid] = split_durs.get(gid, 0.0) + float(mb["est_duration_sec"])
        else:
            assert mb["est_duration_sec"] >= 6.0
    assert all(tot >= 6.0 for tot in split_durs.values())
    for h in app_s03["episode"]["hud_stamps"]:
        assert h["zero_box"] is True
        assert 1 <= len(str(h["headline"]).split()) <= 3

    st, app_l03 = _http_json(
        f"{base}/api/v7/director/apply-style",
        method="POST",
        payload={
            "spec_id": scaf_s02["spec_id"],
            "style_id": "L03_GRAND_STRATEGY_WAR_ROOM",
        },
    )
    assert st == 200
    assert app_l03["ok"] is True
    assert app_l03["mode"] == "scaffolded_counterpart"
    assert app_l03["format_profile"] == "long_16x9"
    assert app_l03["episode"]["is_long"] is True
    l03_map_beats = [b for b in app_l03["episode"]["beats"] if b.get("scene_type") == "gis_map"]
    assert l03_map_beats
    for mb in l03_map_beats:
        assert mb["map_engine"] == "tactical_battle_map_v9"
        assert mb["mute_subtitles"] is True
        assert mb["est_duration_sec"] >= 6.0

    # 6. Verify Dashboard HTML serves tab-v8-styles cleanly
    with urllib.request.urlopen(f"{base}/", timeout=10.0) as html_resp:
        assert html_resp.status == 200
        html_txt = html_resp.read().decode("utf-8")
        assert 'id="tab-v8-styles"' in html_txt
        assert "Kho 20 Phong Cách 10×10" in html_txt


def test_v12_su_ke_lai_zero_box_and_tactical_map_v9_qc_compliance(director_v7_server) -> None:
    """Verify V12 Zero-Box HUDs & `tactical_battle_map_v9` pass historical_visual_qc & 5-gate linters."""
    from fx_warehouse.historical_visual_qc import (
        audit_slow_giant_map_v9_gate,
        audit_zero_box_hud_gate,
    )

    runs_dir: Path = director_v7_server["runs_dir"]
    video_dir: Path = director_v7_server["video_dir"]
    channels_dir: Path = director_v7_server["channels_dir"]

    # 1. Scaffold Short S03 (tactical map 2-beat split) + Long L03 (6s+ single-beat map)
    s03_res = studio_director_v7.scaffold_v7_episode(
        {
            "channel_id": "su_ke_lai",
            "style_id": "S03_TACTICAL_MAP_BLITZ",
            "topic_title": "Vì Sao Thế Trận Chi Lăng Bẻ Gãy Kỵ Binh Liễu Thăng?",
            "topic_slug": "v12_chi_lang_1427",
            "thumbnail_hook": "ẢI TỬ CHI LĂNG",
        },
        runs_dir=runs_dir,
        video_dir=video_dir,
        channels_dir=channels_dir,
    )
    s03_spec = json.loads(Path(s03_res["spec_path"]).read_text(encoding="utf-8"))

    gate_a_short = audit_zero_box_hud_gate(s03_spec)
    assert gate_a_short["passed"] is True, f"Short Gate A violations: {gate_a_short['violations']}"

    gate_b_short = audit_slow_giant_map_v9_gate(s03_spec, format_profile="short_9x16")
    assert gate_b_short["passed"] is True, f"Short Gate B violations: {gate_b_short['violations']}"

    lint_s03 = studio_director_v7.lint_director_episode(
        {"spec_id": s03_res["spec_id"]},
        runs_dir=runs_dir,
        video_dir=video_dir,
    )
    assert lint_s03["all_passed"] is True, f"S03 failed gates: {[g for g in lint_s03['gates'] if not g['passed']]}"

    l03_res = studio_director_v7.scaffold_v7_episode(
        {
            "channel_id": "su_ke_lai",
            "style_id": "L03_GRAND_STRATEGY_WAR_ROOM",
            "topic_title": "Giải Mã Bẫy Cọc Bạch Đằng Năm 1288 Trong 12 Phút",
            "topic_slug": "v12_bach_dang_1288",
            "thumbnail_hook": "BẪY TRIỀU BẠCH ĐẰNG",
        },
        runs_dir=runs_dir,
        video_dir=video_dir,
        channels_dir=channels_dir,
    )
    l03_spec = json.loads(Path(l03_res["spec_path"]).read_text(encoding="utf-8"))

    gate_a_long = audit_zero_box_hud_gate(l03_spec)
    assert gate_a_long["passed"] is True, f"Long Gate A violations: {gate_a_long['violations']}"

    gate_b_long = audit_slow_giant_map_v9_gate(l03_spec, format_profile="long_16x9")
    assert gate_b_long["passed"] is True, f"Long Gate B violations: {gate_b_long['violations']}"

    # 2. Saving a battle-map beat patch on `su_ke_lai` auto-maps to tactical_battle_map_v9 + mute_subtitles
    save_res = studio_director_v7.save_director_episode(
        {
            "spec_id": s03_res["spec_id"],
            "beat_patches": {
                "B05": {
                    "scene_type": "gis_map",
                    "duration_sec": 6.2,
                }
            },
        },
        runs_dir=runs_dir,
        video_dir=video_dir,
        channels_dir=channels_dir,
    )
    b05 = save_res["episode"]["beats"][5]
    assert b05["scene_type"] == "gis_map"
    assert b05["map_engine"] == "tactical_battle_map_v9"
    assert b05["mute_subtitles"] is True
    assert b05["est_duration_sec"] == pytest.approx(6.2)

    # 3. Pure No-Overlay Cinema mode (`hud_stamps=[]`) passes readiness Gate 1 & Gate 7
    pure_res = studio_director_v7.save_director_episode(
        {
            "spec_id": s03_res["spec_id"],
            "metadata_patch": {"overlay_mode": "pure_no_overlay"},
            "hud_stamps": [],
        },
        runs_dir=runs_dir,
        video_dir=video_dir,
        channels_dir=channels_dir,
    )
    assert pure_res["episode"]["hud_stamps"] == []
    gates_by_id = {g["gate_id"]: g for g in pure_res["episode"]["readiness_gates"]}
    assert gates_by_id["hook_0_3s_card"]["passed"] is True
    assert gates_by_id["hud_coverage"]["passed"] is True

