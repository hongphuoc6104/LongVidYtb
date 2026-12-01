#!/usr/bin/env python3
"""Autonomous YPP Channel Manager & Growth Engine CLI for @SuKeLaiVN.

Manages the path to YouTube Partner Program (1,000 Subscribers + 4,000 Public Long Watch Hours)
with zero-Chrome read-only telemetry by default and strict port-9226 collision protection:

1. --status:
   - Pulls live public YouTube Innertube metrics (subscribers, public Long/Short views, velocity)
     without touching Chrome or port 9226.
   - Computes honest YPP Public Long Watch-Hours estimate (separating non-eligible Shorts hours
     from eligible 16:9 Long watch hours, incorporating Studio settled baselines + Big-Screen TV
     42.2% co-viewing AVD).
   - Audits channel-wide duplicate @SuKeLaiVN top-level self-comments across PUBLIC Longs & Shorts
     via parallel read-only Innertube comment continuations (strictly <= 1 creator comment/video).
   - Audits upcoming schedule health (19:00 Golden Hour Longs, >= 450m / 7.5h Short-free buffer,
     <= 55c '?' curiosity titles, 0 shared title/thumbnail tokens, --no-notify-subscribers).
   - Flags any Long with impressions >= 300 and CTR < 4.5% with ready-to-apply zero-overlap
     backup title & Flow thumbnail hooks.

2. --post-publish-sync / --dedup-comments:
   - Detects newly PUBLIC videos (oEmbed HTTP 200), runs T+5m post-publish sync (Rule-4 (A)/(B)
     pinned debate comment + Short -> Long Related Video bridging), and executes the duplicate
     @SuKeLaiVN self-comment guard so unpinned/legacy self-comments are purged automatically.
   - Honors strict port-9226 lock guard: refuses to steal or kill an active Chrome session.

3. --apply-ctr-swaps:
   - Applies ready-to-use zero-overlap backup curiosity titles (and optional backup <2MB thumbnails)
     on any Long flagged with impressions >= 300 and CTR < 4.5%.
"""
from __future__ import annotations

import argparse
import asyncio
import concurrent.futures
import json
import logging
import re
import sys
import unicodedata
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
SYS_DIR = REPO_ROOT / "sys"
for _p in (str(REPO_ROOT), str(SYS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from flow_cdp.process_manager import ProcessGroupManager, is_port_listening  # noqa: E402
from flow_cdp.resource_locks import stagger_cross_process_action  # noqa: E402
from tools.build_publish_kit import assert_no_banned_cta  # noqa: E402
from tools.publish_youtube_cdp import (  # noqa: E402
    DEAD_PRIVATE_VIDEO_IDS,
    YouTubeCDPClient,
    validate_no_sister_channel_leak,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("autonomous_ypp_growth_manager")

TZ_VN = timezone(timedelta(hours=7))
DEFAULT_CHANNEL_SLUG = "su_ke_lai"
DEFAULT_CHANNEL_HANDLE = "@SuKeLaiVN"
DEFAULT_YOUTUBE_CHANNEL_ID = "UCrLlAXwHQlxkDPFN3aW66PA"
DEFAULT_CDP_PORT = 9226

DEFAULT_SCHEDULE_PATH = REPO_ROOT / "video" / "publish_schedule_v12_su_ke_lai.json"
DEFAULT_REPORT_PATH = REPO_ROOT / "video" / "published_v12_su_ke_lai_report.json"
DEFAULT_ROADMAP_PATH = REPO_ROOT / "video" / "ypp_1k_4k_master_roadmap.json"
DEFAULT_TRIAGE_PATH = REPO_ROOT / "sys" / "scratch" / "viral_editorial_triage_v13.json"
DEFAULT_ANALYTICS_DIR = REPO_ROOT / "sys" / "channels" / "analytics_su_ke_lai"
DEFAULT_LONG_AUDIT_PATH = DEFAULT_ANALYTICS_DIR / "su_ke_lai_existing_long_audit.json"
DEFAULT_DEEP_ANALYTICS_PATH = DEFAULT_ANALYTICS_DIR / "yt_studio_deep_analytics_latest.json"
DEFAULT_COMPETITOR_STUDY_PATH = DEFAULT_ANALYTICS_DIR / "ypp_competitor_breakout_study_2026.json"

YPP_SUBSCRIBERS_TARGET = 1_000
YPP_LONG_WATCH_HOURS_TARGET = 4_000.0
YPP_LONG_WATCH_MINUTES_TARGET = 240_000.0
YPP_SHORTS_VIEWS_90D_ALT_TARGET = 10_000_000

CTR_SWAP_MIN_IMPRESSIONS_DEFAULT = 300
CTR_SWAP_THRESHOLD_PCT_DEFAULT = 4.5
CTR_WATCHLIST_MIN_IMPRESSIONS = 200
SHORT_BUFFER_BEFORE_LONG_MIN = 450  # 7.5 hours

HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}

# Empirically grounded AVD defaults from @SuKeLaiVN Studio Analytics:
# - Military/tactical Longs (EP04 Như Nguyệt proven 60% APV = 355s on 9m43s; 15m V12 target 5m30s-6m23s)
# - Civilian/reform Longs (EP05 Chiếu Dời Đô proven 23% APV = 130s)
DEFAULT_MILITARY_AVD_SEC = 345.0  # 5m45s conservative mean inside 5:00-6:23 range
DEFAULT_CIVILIAN_AVD_SEC = 150.0
TV_CO_VIEWING_SHARE = 0.422

# Ready-to-apply Backup Curiosity Titles (<=55 chars, '?' hook, 0 banned CTAs)
# paired with 2-4 uppercase Flow Thumbnail Hooks having MATHEMATICAL ZERO shared word tokens.
LONG_CTR_BACKUP_BANK: dict[str, dict[str, Any]] = {
    "L01": {
        "job_id": "vn_su_ke_lai_v12_l01_nhu_nguyet_1077_imax_long",
        "video_id": "66kNPYHhXHs",
        "backup_title": "Lý Thường Kiệt Khóa Chặt 10 Vạn Quân Tống Bằng Gì?",
        "backup_thumbnail_hook": "PHÁO ĐÀI SÔNG CẦU",
        "archetype": "Tactical Chokepoint Paradox",
    },
    "L02": {
        "job_id": "vn_su_ke_lai_v12_l02_le_chi_vien_forensic_board_long",
        "video_id": "JdYxkBVpFuY",
        "backup_title": "Vì Sao Nguyễn Trãi Bị Khép Tội Chỉ Sau 12 Ngày?",
        "backup_thumbnail_hook": "MẬT LỆNH ĐÊM HÈ",
        "archetype": "Forensic Court Conspiracy",
    },
    "L03": {
        "job_id": "vn_su_ke_lai_v12_l03_bach_dang_1288_opsroom_long",
        "video_id": "Zx3X-CfcA74",
        "backup_title": "Trần Hưng Đạo Đã Khóa Sống Hạm Đội Ô Mã Nhi Thế Nào?",
        "backup_thumbnail_hook": "CỌC GỖ ĐỊNH MỆNH",
        "archetype": "Naval Trap Annihilation",
    },
    "L04": {
        "job_id": "vn_su_ke_lai_v12_l04_chieu_doi_do_1010_timemorph_long",
        "video_id": "iM8EhN0n6yU",
        "backup_title": "Canh Bạc Nào Khiến Lý Công Uẩn Rời Khỏi Hoa Lư 1010?",
        "backup_thumbnail_hook": "MỞ CÕI THĂNG LONG",
        "archetype": "Geopolitical Gamble",
    },
    "L05": {
        "job_id": "vn_su_ke_lai_v12_l05_5_ngay_tet_1789_tminus_long",
        "video_id": "BoSkNTNIOGc",
        "backup_title": "Bí Mật Nào Giúp Tây Sơn Nghiền Nát Đồn Ngọc Hồi 1789?",
        "backup_thumbnail_hook": "BÃO LỬA MÙNG NĂM",
        "archetype": "Blitzkrieg Speed Paradox",
    },
    "L06": {
        "job_id": "vn_su_ke_lai_v12_l06_quan_trung_tu_menh_rashomon_long",
        "video_id": "blbB9mE2yIg",
        "backup_title": "Đòn Tâm Lý Nào Khiến Vương Thông Mở Cửa Thành 1427?",
        "backup_thumbnail_hook": "NÉT BÚT ĐOẠT QUÂN",
        "archetype": "Psychological Siege Mind-Game",
    },
    "L07": {
        "job_id": "vn_su_ke_lai_v12_l07_ho_quy_ly_1400_bipolar_long",
        "video_id": "z0JjwrRLmnk",
        "backup_title": "Sai Lầm Nào Khiến Pháo Đài Nhà Hồ Sụp Đổ Năm 1407?",
        "backup_thumbnail_hook": "MẤT LÒNG DÂN VIỆT",
        "archetype": "Superweapon Regime Collapse",
    },
    "L08": {
        "job_id": "vn_su_ke_lai_v12_l08_24h_thang_long_thoi_tran_long",
        "video_id": "6lpi5N6s6W4",
        "backup_title": "Vì Sao Kinh Đô Nhà Trần Ba Lần Đốt Trống Vẫn Hồi Sinh?",
        "backup_thumbnail_hook": "THẾ TRẬN VƯỜN KHÔNG",
        "archetype": "Scorched-Earth Survival",
    },
    "L09": {
        "job_id": "vn_su_ke_lai_v12_l09_1000_nam_dia_chinh_tri_long",
        "video_id": "Ndb2bNTFHxU",
        "backup_title": "Cái Bẫy Tự Nhiên Nào Đã Chôn Vùi Mọi Đạo Quân Xâm Lược?",
        "backup_thumbnail_hook": "ĐỊA ĐỒ TỬ THẦN",
        "archetype": "Macro Geopolitical Kill-Zone",
    },
    "L10": {
        "job_id": "vn_su_ke_lai_v12_l10_ngu_binh_va_hoa_khi_autopsy_long",
        "video_id": "jdxLlxq_MQg",
        "backup_title": "Thứ Vật Liệu Rẻ Tiền Nào Đã Vô Hiệu Hóa Đại Bác Thanh?",
        "backup_thumbnail_hook": "LÁ CHẮN BÙN RƠM",
        "archetype": "Counter-Intuitive Battlefield Physics",
    },
    "L11": {
        "job_id": "vn_su_ke_lai_v12_l11_rach_gam_xoai_mut_1785_long",
        "video_id": None,
        "backup_title": "15 Phút Trên Sông Tiền Đã Chôn Vùi 300 Thuyền Xiêm Sao?",
        "backup_thumbnail_hook": "TÚI LỬA MỸ THO",
        "archetype": "Tidal Ambush Compression",
    },
    "L12": {
        "job_id": "vn_su_ke_lai_v12_l12_bi_an_chua_chom_le_trung_hung_long",
        "video_id": None,
        "backup_title": "Ai Thực Sự Đứng Sau Ngai Vàng Của Vua Lê Trang Tông?",
        "backup_thumbnail_hook": "MÓN NỢ QUYỀN LỰC",
        "archetype": "Folk-Idiom Kingmaker Mystery",
    },
    "L13": {
        "job_id": "vn_su_ke_lai_v12_l13_5_danh_tuong_bat_bai_dai_viet_long",
        "video_id": None,
        "backup_title": "Điểm Chung Nào Khiến 5 Tướng Này Trăm Trận Trăm Thắng?",
        "backup_thumbnail_hook": "ĐỈNH CAO BINH PHÁP",
        "archetype": "Undefeated Generals Power-Ranking",
    },
    "REBORN_938": {
        "job_id": "vn_su_ke_lai_bach_dang_938_reborn_full",
        "video_id": "1Ag4d_CxZWA",
        "backup_title": "Vì Sao Ngô Quyền Nhấn Chìm Hạm Đội Nam Hán Trong 1 Giờ?",
        "backup_thumbnail_hook": "CỌC SẮT CỬA BIỂN",
        "archetype": "Naval Trap Annihilation",
    },
    "EP04": {
        "job_id": "vn_su_ke_lai_ep04_nhu_nguyet_1077_long",
        "video_id": "7ht-AqW1ZmU",
        "backup_title": "Vì Sao Quách Quỳ Bất Lực Trước Lũy Đất Sông Như Nguyệt?",
        "backup_thumbnail_hook": "ĐÊM ĐỌC THƠ THẦN",
        "archetype": "Siege Psychological Turning Point",
    },
    "EP05": {
        "job_id": "vn_su_ke_lai_ep05_chieu_doi_do_1010_long",
        "video_id": "wo4lyBAeqvI",
        "backup_title": "Vì Sao Lý Thái Tổ Quyết Bỏ Hoa Lư Tiến Ra Đại La 1010?",
        "backup_thumbnail_hook": "TẦM NHÌN NGÀN NĂM",
        "archetype": "Geopolitical Capital Shift",
    },
    "M1_1789": {
        "job_id": "vn_su_ke_lai_1789_ngoc_hoi_dong_da_full_m1",
        "video_id": "ln8E1Lsg_gI",
        "backup_title": "Vì Sao 29 Vạn Quân Tôn Sĩ Nghị Sụp Đổ Trong 5 Ngày Tết?",
        "backup_thumbnail_hook": "ĐẠI PHÁ ĐỐNG ĐA",
        "archetype": "Blitzkrieg Speed Paradox",
    },
    "L14": {
        "job_id": "vn_su_ke_lai_v13_l14_thanh_hoa_4_trieu_dai_long",
        "video_id": None,
        "backup_title": "Bí Mật Địa Hình Nào Biến Xứ Thanh Thành Căn Cứ Vua?",
        "backup_thumbnail_hook": "CÁNH CỬA TAM ĐIỆP",
        "archetype": "ARCH_01_GEO_IDENTITY_ORIGIN_MAP",
    },
    "L15": {
        "job_id": "vn_su_ke_lai_v13_l15_ai_chi_lang_10_van_quan_minh_long",
        "video_id": None,
        "backup_title": "Cú Lừa Nào Khiến Liễu Thăng Mất Mạng Tại Chi Lăng?",
        "backup_thumbnail_hook": "HẺM NÚI ĐOẠT TƯỚNG",
        "archetype": "ARCH_03_ASYMMETRIC_TACTICAL_PARADOX",
    },
    "L16": {
        "job_id": "vn_su_ke_lai_v13_l16_nha_tay_son_sup_do_10_nam_long",
        "video_id": None,
        "backup_title": "Vết Nứt Nào Khiến Cơ Đồ Quang Trung Tan Vỡ Năm 1802?",
        "backup_thumbnail_hook": "BI KỊCH NỘI CHIẾN",
        "archetype": "ARCH_02_DYNASTY_COLLAPSE_MORAL_KARMA",
    },
    "L17": {
        "job_id": "vn_su_ke_lai_v13_l17_nguyen_anh_nguoc_dong_25_nam_long",
        "video_id": None,
        "backup_title": "Bài Toán Hậu Cần Nào Giúp Gia Định Lật Ngược Thế Cờ?",
        "backup_thumbnail_hook": "VŨ KHÍ GIÓ MÙA",
        "archetype": "ARCH_05_STATUS_REVERSAL_MYTH_SHATTER_RANKING",
    },
    "L18": {
        "job_id": "vn_su_ke_lai_v13_l18_700_nam_nam_tien_mo_coi_long",
        "video_id": None,
        "backup_title": "Từ Đèo Ngang Tới Cà Mau, Tổ Tiên Đã Đi Như Thế Nào?",
        "backup_thumbnail_hook": "HÀNH TRÌNH VỀ NAM",
        "archetype": "ARCH_04_MAP_EXPANSION_MACRO_CHRONICLE",
    },
    "L19": {
        "job_id": "vn_su_ke_lai_v13_l19_1000_nam_bac_thuoc_khong_dong_hoa_long",
        "video_id": None,
        "backup_title": "Lá Chắn Nào Giữ Sống Tiếng Việt Suốt Thiên Niên Kỷ?",
        "backup_thumbnail_hook": "LŨY TRE LÀNG CỔ",
        "archetype": "ARCH_01_GEO_IDENTITY_ORIGIN_MAP",
    },
}


def tokenize_vn_words(text: str) -> set[str]:
    """Extract normalized lowercase alphanumeric Vietnamese word tokens."""
    norm = unicodedata.normalize("NFC", str(text or "")).lower()
    return {tok for tok in re.findall(r"[\w]+", norm, flags=re.UNICODE) if tok}


def validate_backup_hook_entry(code: str, entry: dict[str, Any]) -> list[str]:
    """Validate title <=55c, '?' suffix, 2-4 uppercase thumb words, 0 shared tokens, 0 banned CTAs."""
    errors: list[str] = []
    title = str(entry.get("backup_title") or "").strip()
    hook = str(entry.get("backup_thumbnail_hook") or "").strip()
    if not title:
        errors.append(f"{code}: empty backup_title")
    if len(title) > 55:
        errors.append(f"{code}: backup_title exceeds 55 chars ({len(title)})")
    if not title.endswith("?"):
        errors.append(f"{code}: backup_title must end with '?'")
    try:
        assert_no_banned_cta(title)
    except Exception as exc:
        errors.append(f"{code}: banned CTA in backup_title ({exc})")

    hook_words = hook.split()
    if not (2 <= len(hook_words) <= 4):
        errors.append(f"{code}: backup_thumbnail_hook must have 2-4 words ({len(hook_words)})")
    if hook != hook.upper():
        errors.append(f"{code}: backup_thumbnail_hook must be uppercase ({hook!r})")

    overlap = sorted(tokenize_vn_words(title) & tokenize_vn_words(hook))
    if overlap:
        errors.append(f"{code}: shared tokens between title and hook: {overlap}")
    return errors


def _walk_json_key(obj: Any, target_key: str):
    """Yield all values matching target_key anywhere in a nested JSON object."""
    if isinstance(obj, dict):
        if target_key in obj:
            yield obj[target_key]
        for val in obj.values():
            yield from _walk_json_key(val, target_key)
    elif isinstance(obj, list):
        for item in obj:
            yield from _walk_json_key(item, target_key)


def parse_compact_count(raw: Optional[str]) -> int:
    """Parse YouTube compact English/Vietnamese count strings (e.g. '693 subscribers', '41.2K views', '1,2 N')."""
    if not raw:
        return 0
    s = unicodedata.normalize("NFC", str(raw)).strip()
    s_clean = s.replace("\xa0", " ").strip()
    m = re.search(
        r"([0-9]+(?:[.,][0-9]+)*)\s*(K|M|B|N|Tr|k|m|b)?\b",
        s_clean,
    )
    if not m:
        return 0
    num_str = m.group(1)
    suffix = (m.group(2) or "").strip()
    mult_map = {
        "K": 1_000.0,
        "k": 1_000.0,
        "N": 1_000.0,
        "M": 1_000_000.0,
        "m": 1_000_000.0,
        "Tr": 1_000_000.0,
        "B": 1_000_000_000.0,
        "b": 1_000_000_000.0,
    }
    if suffix in mult_map:
        val = float(num_str.replace(",", ".")) * mult_map[suffix]
        return int(round(val))
    # Plain integer with thousands separators (e.g. '122,736' or '122.736')
    digits_only = re.sub(r"[.,]", "", num_str)
    return int(digits_only) if digits_only.isdigit() else 0


def parse_duration_mmss(raw: Optional[str]) -> int:
    """Parse '15:50' or '1:02:15' into integer seconds."""
    if not raw:
        return 0
    parts = [p.strip() for p in str(raw).strip().split(":")]
    if not all(p.isdigit() for p in parts):
        return 0
    nums = [int(p) for p in parts]
    if len(nums) == 2:
        return nums[0] * 60 + nums[1]
    if len(nums) == 3:
        return nums[0] * 3600 + nums[1] * 60 + nums[2]
    return 0


def _fetch_url_text(url: str, timeout: float = 10.0) -> str:
    req = urllib.request.Request(url, headers=HTTP_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def _extract_yt_initial_data(html: str) -> dict[str, Any]:
    for pat in (
        r"var ytInitialData = (\{.*?\});</script>",
        r"ytInitialData\s*=\s*(\{.+?\});</script>",
    ):
        m = re.search(pat, html)
        if m:
            try:
                return json.loads(m.group(1))
            except Exception:
                continue
    return {}


def is_video_public_oembed(video_id: str, timeout: float = 6.0) -> bool:
    """Return True if YouTube public oEmbed endpoint returns HTTP 200 for video_id."""
    vid = str(video_id or "").strip()
    if not vid:
        return False
    url = f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={vid}&format=json"
    req = urllib.request.Request(url, headers=HTTP_HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def fetch_public_channel_telemetry(
    channel_handle: str = DEFAULT_CHANNEL_HANDLE,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Fetch live public subscribers, Longs, and Shorts from YouTube channel tabs via HTTP (0 Chrome)."""
    handle = channel_handle if channel_handle.startswith("@") else f"@{channel_handle}"
    base_url = f"https://www.youtube.com/{handle}"
    result: dict[str, Any] = {
        "live_http_ok": False,
        "subscribers_live": None,
        "public_videos_count_header": None,
        "public_longs": [],
        "public_shorts": [],
        "errors": [],
    }

    # 1. /videos tab -> header subscriber count + public Longs
    try:
        videos_html = _fetch_url_text(f"{base_url}/videos", timeout=timeout)
        sub_matches = re.findall(r'"content":"([^"]*subscribers[^"]*)"', videos_html)
        if not sub_matches:
            sub_matches = re.findall(r'"subscriberCountText":\{[^}]*"simpleText":"([^"]+)"', videos_html)
        if sub_matches:
            result["subscribers_live"] = parse_compact_count(sub_matches[0])

        vc_matches = re.findall(r'"content":"([0-9.,]+\s*videos)"', videos_html)
        if vc_matches:
            result["public_videos_count_header"] = parse_compact_count(vc_matches[0])

        vdata = _extract_yt_initial_data(videos_html)
        seen_longs: set[str] = set()
        for lvm in _walk_json_key(vdata, "lockupViewModel"):
            vid = str(lvm.get("contentId") or "").strip()
            if not vid or len(vid) != 11 or vid in seen_longs:
                continue
            meta_vm = (lvm.get("metadata") or {}).get("lockupMetadataViewModel") or {}
            title = str((meta_vm.get("title") or {}).get("content") or "").strip()
            views = 0
            published_age = ""
            rows = (
                ((meta_vm.get("metadata") or {}).get("contentMetadataViewModel") or {}).get("metadataRows")
                or []
            )
            for row in rows:
                for part in row.get("metadataParts") or []:
                    acc = str(part.get("accessibilityLabel") or "")
                    txt = str((part.get("text") or {}).get("content") or "")
                    if "view" in acc.lower() or "lượt xem" in acc.lower():
                        views = parse_compact_count(acc or txt)
                    elif "ago" in acc.lower() or "trước" in acc.lower() or "ago" in txt.lower():
                        published_age = txt or acc

            dur_sec = 0
            dur_text = ""
            for badge in _walk_json_key(lvm.get("contentImage") or {}, "thumbnailBadgeViewModel"):
                btxt = str(badge.get("text") or "").strip()
                if ":" in btxt:
                    dur_text = btxt
                    dur_sec = parse_duration_mmss(btxt)
                    break

            seen_longs.add(vid)
            result["public_longs"].append(
                {
                    "video_id": vid,
                    "title": title,
                    "views_live": views,
                    "duration_sec": dur_sec,
                    "duration_text": dur_text,
                    "published_age": published_age,
                }
            )

        # Fallback for legacy videoRenderer
        for vr in _walk_json_key(vdata, "videoRenderer"):
            vid = str(vr.get("videoId") or "").strip()
            if not vid or vid in seen_longs:
                continue
            runs = (vr.get("title") or {}).get("runs") or []
            title = str(runs[0].get("text") if runs else (vr.get("title") or {}).get("simpleText") or "")
            vc_txt = str((vr.get("viewCountText") or {}).get("simpleText") or "")
            len_txt = str((vr.get("lengthText") or {}).get("simpleText") or "")
            seen_longs.add(vid)
            result["public_longs"].append(
                {
                    "video_id": vid,
                    "title": title,
                    "views_live": parse_compact_count(vc_txt),
                    "duration_sec": parse_duration_mmss(len_txt),
                    "duration_text": len_txt,
                    "published_age": str((vr.get("publishedTimeText") or {}).get("simpleText") or ""),
                }
            )
        result["live_http_ok"] = True
    except Exception as exc:
        result["errors"].append(f"videos_tab_error: {exc}")

    # 2. /shorts tab -> public Shorts & live Short views
    try:
        shorts_html = _fetch_url_text(f"{base_url}/shorts", timeout=timeout)
        if result["subscribers_live"] is None:
            sub_matches = re.findall(r'"content":"([^"]*subscribers[^"]*)"', shorts_html)
            if sub_matches:
                result["subscribers_live"] = parse_compact_count(sub_matches[0])
        sdata = _extract_yt_initial_data(shorts_html)
        seen_shorts: set[str] = set()
        for sl in _walk_json_key(sdata, "shortsLockupViewModel"):
            ent_id = str(sl.get("entityId") or "")
            vid = ""
            m_ent = re.search(r"([A-Za-z0-9_-]{11})$", ent_id)
            if m_ent:
                vid = m_ent.group(1)
            if not vid:
                for we in _walk_json_key(sl, "reelWatchEndpoint"):
                    if we.get("videoId"):
                        vid = str(we["videoId"])
                        break
            if not vid or vid in seen_shorts:
                continue
            ov = sl.get("overlayMetadata") or {}
            title = str((ov.get("primaryText") or {}).get("content") or "").strip()
            sec_txt = str((ov.get("secondaryText") or {}).get("content") or "").strip()
            seen_shorts.add(vid)
            result["public_shorts"].append(
                {
                    "video_id": vid,
                    "title": title,
                    "views_live": parse_compact_count(sec_txt),
                    "views_text": sec_txt,
                }
            )
        result["live_http_ok"] = True
    except Exception as exc:
        result["errors"].append(f"shorts_tab_error: {exc}")

    return result


def fetch_video_comments_http(
    video_id: str,
    creator_handle: str = DEFAULT_CHANNEL_HANDLE,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Inspect top-level comments on a PUBLIC YouTube video via read-only Innertube HTTP (0 Chrome)."""
    vid = str(video_id or "").strip()
    norm_handle = creator_handle.lower() if creator_handle.startswith("@") else f"@{creator_handle.lower()}"
    out: dict[str, Any] = {
        "video_id": vid,
        "reachable": False,
        "total_top_level_comments": 0,
        "creator_top_level_count": 0,
        "creator_comments": [],
        "external_viewer_comments_count": 0,
        "has_duplicate_self_comment": False,
        "missing_creator_comment": False,
        "error": None,
    }
    if not vid:
        out["error"] = "empty_video_id"
        return out

    try:
        whtml = _fetch_url_text(f"https://www.youtube.com/watch?v={vid}", timeout=timeout)
        wdata = _extract_yt_initial_data(whtml)
        key_m = re.search(r'"INNERTUBE_API_KEY":"([^"]+)"', whtml)
        if not key_m:
            out["error"] = "missing_innertube_api_key"
            return out

        tok: Optional[str] = None
        for isr in _walk_json_key(wdata, "itemSectionRenderer"):
            if isr.get("sectionIdentifier") == "comment-item-section":
                for cc in _walk_json_key(isr, "continuationCommand"):
                    if cc.get("token"):
                        tok = str(cc["token"])
                        break
            if tok:
                break

        if not tok:
            # Video might have 0 comments section or still processing
            out["reachable"] = True
            out["missing_creator_comment"] = True
            return out

        payload = json.dumps(
            {
                "context": {
                    "client": {
                        "clientName": "WEB",
                        "clientVersion": "2.20261120.01.00",
                        "hl": "en",
                    }
                },
                "continuation": tok,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            f"https://www.youtube.com/youtubei/v1/next?key={key_m.group(1)}",
            data=payload,
            headers={"Content-Type": "application/json", **HTTP_HEADERS},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            cjson = json.loads(resp.read().decode("utf-8", errors="ignore"))

        out["reachable"] = True

        # Map commentId -> pinned flag from commentThreadRenderer / commentViewModel
        pinned_comment_ids: set[str] = set()
        for ctr in _walk_json_key(cjson, "commentThreadRenderer"):
            cvm = ctr.get("commentViewModel") or {}
            inner_vm = cvm.get("commentViewModel") if "commentViewModel" in cvm else cvm
            cid = str((inner_vm or {}).get("commentId") or "")
            pinned_text = (inner_vm or {}).get("pinnedText")
            has_legacy_pin = bool(list(_walk_json_key(ctr, "pinnedCommentBadgeRenderer")))
            if cid and (pinned_text or has_legacy_pin):
                pinned_comment_ids.add(cid)

        seen_cids: set[str] = set()
        for cep in _walk_json_key(cjson, "commentEntityPayload"):
            props = cep.get("properties") or {}
            cid = str(props.get("commentId") or "")
            if cid and cid in seen_cids:
                continue
            if cid:
                seen_cids.add(cid)
            # Skip replies (replyLevel > 0) so creator replies to viewers are NEVER flagged as duplicate top-level self-comments!
            reply_level = int(props.get("replyLevel") or 0)
            if reply_level > 0:
                continue

            author = cep.get("author") or {}
            disp = str(author.get("displayName") or "").strip()
            is_creator = bool(author.get("isCreator")) or disp.lower() == norm_handle
            content_txt = str((props.get("content") or {}).get("content") or "").strip()
            published_time = str(props.get("publishedTime") or "").strip()
            is_pinned = (cid in pinned_comment_ids) or ("pinned" in published_time.lower())

            out["total_top_level_comments"] += 1
            if is_creator:
                out["creator_top_level_count"] += 1
                out["creator_comments"].append(
                    {
                        "comment_id": cid,
                        "is_pinned": is_pinned,
                        "published_time": published_time,
                        "has_related_pointer": ("video liên quan" in content_txt.lower()),
                        "snippet": content_txt[:110],
                    }
                )
            else:
                out["external_viewer_comments_count"] += 1

        out["has_duplicate_self_comment"] = out["creator_top_level_count"] >= 2
        out["missing_creator_comment"] = out["creator_top_level_count"] == 0
        return out
    except Exception as exc:
        out["error"] = str(exc)
        return out


def audit_duplicate_self_comments_http(
    video_ids: list[str],
    creator_handle: str = DEFAULT_CHANNEL_HANDLE,
    max_workers: int = 6,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Audit top-level @SuKeLaiVN comment counts across all PUBLIC videos concurrently (0 Chrome)."""
    unique_vids = list(dict.fromkeys(v.strip() for v in video_ids if v and v.strip()))
    per_video: list[dict[str, Any]] = []
    if unique_vids:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(unique_vids)))) as pool:
            futs = {
                pool.submit(fetch_video_comments_http, vid, creator_handle, timeout): vid
                for vid in unique_vids
            }
            results_by_vid: dict[str, dict[str, Any]] = {}
            for fut in concurrent.futures.as_completed(futs):
                vid = futs[fut]
                try:
                    results_by_vid[vid] = fut.result()
                except Exception as exc:
                    results_by_vid[vid] = {"video_id": vid, "reachable": False, "error": str(exc)}
            per_video = [results_by_vid[v] for v in unique_vids]

    duplicates = [r for r in per_video if r.get("has_duplicate_self_comment")]
    missing = [r for r in per_video if r.get("reachable") and r.get("missing_creator_comment")]
    clean = [
        r
        for r in per_video
        if r.get("reachable")
        and not r.get("has_duplicate_self_comment")
        and not r.get("missing_creator_comment")
    ]
    total_external = sum(int(r.get("external_viewer_comments_count") or 0) for r in per_video)

    return {
        "videos_audited": len(unique_vids),
        "clean_single_pin_count": len(clean),
        "duplicate_self_comment_videos_count": len(duplicates),
        "missing_pinned_comment_videos_count": len(missing),
        "external_viewer_top_level_comments_total": total_external,
        "all_videos_strictly_le_1_creator_comment": len(duplicates) == 0,
        "duplicate_videos": [
            {
                "video_id": d["video_id"],
                "creator_top_level_count": d["creator_top_level_count"],
                "creator_comments": d["creator_comments"],
            }
            for d in duplicates
        ],
        "missing_comment_video_ids": [m["video_id"] for m in missing],
        "per_video": per_video,
    }


def parse_iso_vn(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    s = str(ts).strip()
    try:
        if "T" in s:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        else:
            dt = datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=TZ_VN)
        return dt.astimezone(TZ_VN)
    except Exception:
        return None


def audit_schedule_health(
    schedule_path: Path = DEFAULT_SCHEDULE_PATH,
    report_path: Path = DEFAULT_REPORT_PATH,
    now_vn: Optional[datetime] = None,
    check_live_oembed_due: bool = True,
) -> dict[str, Any]:
    """Audit upcoming V12 schedule spacing (>=7.5h Short-free buffer), packaging rules, and due syncs."""
    ref_now = (now_vn or datetime.now(TZ_VN)).astimezone(TZ_VN)
    if not schedule_path.is_file():
        return {"ok": False, "error": f"schedule_not_found: {schedule_path}"}

    sched = json.loads(schedule_path.read_text(encoding="utf-8"))
    report = (
        json.loads(report_path.read_text(encoding="utf-8"))
        if report_path.is_file()
        else {"episodes": {}}
    )
    episodes_map: dict[str, Any] = report.get("episodes") or {}
    entries: list[dict[str, Any]] = sched.get("entries") or []

    parsed_entries: list[dict[str, Any]] = []
    packaging_violations: list[dict[str, Any]] = []
    buffer_violations: list[dict[str, Any]] = []
    notify_violations: list[str] = []
    due_post_publish_sync: list[dict[str, Any]] = []
    upcoming_next_72h: list[dict[str, Any]] = []

    shorts_times: list[tuple[datetime, dict[str, Any]]] = []
    longs_times: list[tuple[datetime, dict[str, Any]]] = []

    for ent in entries:
        code = str(ent.get("code") or "")
        job_id = str(ent.get("job_id") or "")
        kind = str(ent.get("kind") or "")
        title = str(ent.get("title") or "").strip()
        thumb_hook = str(ent.get("thumbnail_hook") or "").strip()
        pub_dt = parse_iso_vn(ent.get("publish_at_utc7") or ent.get("publish_at_local"))
        rep_rec = episodes_map.get(job_id) if isinstance(episodes_map.get(job_id), dict) else {}
        vid = str(ent.get("video_id") or rep_rec.get("video_id") or "").strip() or None

        if len(title) > 55:
            packaging_violations.append({"code": code, "issue": f"title_len={len(title)}>55", "title": title})
        if kind == "long_16x9":
            if not title.endswith("?"):
                packaging_violations.append({"code": code, "issue": "long_title_missing_question_mark", "title": title})
            if thumb_hook:
                overlap = sorted(tokenize_vn_words(title) & tokenize_vn_words(thumb_hook))
                if overlap:
                    packaging_violations.append(
                        {"code": code, "issue": "title_thumb_token_overlap", "shared_tokens": overlap}
                    )
            if rep_rec and rep_rec.get("notify_subscribers") is True:
                notify_violations.append(code)

        if pub_dt:
            if kind == "short_9x16":
                shorts_times.append((pub_dt, ent))
            elif kind == "long_16x9":
                longs_times.append((pub_dt, ent))

            delta_hours = (pub_dt - ref_now).total_seconds() / 3600.0
            if 0.0 <= delta_hours <= 72.0:
                upcoming_next_72h.append(
                    {
                        "code": code,
                        "kind": kind,
                        "video_id": vid,
                        "title": title,
                        "publish_at_local": ent.get("publish_at_local"),
                        "hours_until_publish": round(delta_hours, 2),
                        "uploaded_in_studio": bool(vid),
                    }
                )

            # Check if due for post-publish sync (published in past, report not yet showing pinned_comment)
            if pub_dt <= ref_now and vid:
                pinned_state = rep_rec.get("pinned_comment")
                already_pinned = bool(
                    pinned_state is True
                    or (isinstance(pinned_state, dict) and pinned_state.get("success"))
                )
                if not already_pinned:
                    live_pub = is_video_public_oembed(vid) if check_live_oembed_due else True
                    if live_pub:
                        due_post_publish_sync.append(
                            {
                                "code": code,
                                "job_id": job_id,
                                "kind": kind,
                                "video_id": vid,
                                "publish_at_local": ent.get("publish_at_local"),
                            }
                        )

        parsed_entries.append({"code": code, "kind": kind, "video_id": vid, "publish_dt": pub_dt})

    # Verify >= 450m (7.5h) Short-free buffer before every 19:00 Long premiere
    for l_dt, l_ent in longs_times:
        l_code = str(l_ent.get("code") or "")
        for s_dt, s_ent in shorts_times:
            if s_dt.date() == l_dt.date() and s_dt <= l_dt:
                gap_min = (l_dt - s_dt).total_seconds() / 60.0
                if gap_min < SHORT_BUFFER_BEFORE_LONG_MIN:
                    buffer_violations.append(
                        {
                            "long_code": l_code,
                            "short_code": s_ent.get("code"),
                            "gap_minutes": round(gap_min, 1),
                            "required_minutes": SHORT_BUFFER_BEFORE_LONG_MIN,
                        }
                    )
            elif s_dt.date() == l_dt.date() and s_dt > l_dt:
                buffer_violations.append(
                    {
                        "long_code": l_code,
                        "short_code": s_ent.get("code"),
                        "issue": "evening_short_after_long_premiere_on_same_day",
                        "short_time": s_ent.get("publish_at_local"),
                    }
                )

    uploaded_longs = sum(1 for e in parsed_entries if e["kind"] == "long_16x9" and e["video_id"])
    total_longs = sum(1 for e in parsed_entries if e["kind"] == "long_16x9")
    uploaded_shorts = sum(1 for e in parsed_entries if e["kind"] == "short_9x16" and e["video_id"])
    total_shorts = sum(1 for e in parsed_entries if e["kind"] == "short_9x16")

    return {
        "ok": len(packaging_violations) == 0 and len(buffer_violations) == 0 and len(notify_violations) == 0,
        "schema": sched.get("schema"),
        "reference_now_vn": ref_now.isoformat(),
        "total_entries": len(entries),
        "longs_uploaded_vs_planned": f"{uploaded_longs}/{total_longs}",
        "shorts_uploaded_vs_planned": f"{uploaded_shorts}/{total_shorts}",
        "short_free_buffer_rule_min": SHORT_BUFFER_BEFORE_LONG_MIN,
        "packaging_violations": packaging_violations,
        "buffer_violations": buffer_violations,
        "notify_subscribers_violations": notify_violations,
        "upcoming_next_72h": upcoming_next_72h,
        "due_post_publish_sync": due_post_publish_sync,
    }


def load_studio_long_metrics(
    long_audit_path: Path = DEFAULT_LONG_AUDIT_PATH,
    metrics_override_path: Optional[Path] = None,
) -> dict[str, dict[str, Any]]:
    """Load per-Long Studio impressions, CTR, AVD, and watch-hours from audit JSON + optional override JSON."""
    by_vid: dict[str, dict[str, Any]] = {}
    if long_audit_path.is_file():
        try:
            audit_data = json.loads(long_audit_path.read_text(encoding="utf-8"))
            eps = ((audit_data.get("existing_long_episodes_inventory") or {}).get("episodes")) or []
            for ep in eps:
                vid = str(ep.get("video_id") or "").strip()
                sm = ep.get("studio_metrics") or {}
                if vid:
                    by_vid[vid] = {
                        "episode_code": ep.get("episode_code"),
                        "job_id": ep.get("job_id"),
                        "video_id": vid,
                        "title": ep.get("youtube_title"),
                        "duration_sec": float(ep.get("duration_sec") or 0.0),
                        "views_studio": int(sm.get("views_live_2026_11_22") or sm.get("views_api_2026_11_21") or 0),
                        "impressions": int(sm.get("impressions") or 0),
                        "ctr_pct": float(sm.get("ctr_pct") or 0.0),
                        "avd_sec": float(sm.get("avd_sec") or 0.0),
                        "apv_pct": float(sm.get("apv_pct") or 0.0),
                        "watch_hours_studio": float(sm.get("watch_hours") or 0.0),
                    }
        except Exception as exc:
            logger.warning("Could not parse %s: %s", long_audit_path, exc)

    if metrics_override_path and metrics_override_path.is_file():
        try:
            raw_ov = json.loads(metrics_override_path.read_text(encoding="utf-8"))
            items = raw_ov.get("videos") if isinstance(raw_ov, dict) and "videos" in raw_ov else raw_ov
            if isinstance(items, list):
                for item in items:
                    vid = str(item.get("video_id") or "").strip()
                    if not vid:
                        continue
                    cur = by_vid.get(vid, {"video_id": vid})
                    for k in (
                        "episode_code",
                        "code",
                        "job_id",
                        "title",
                        "duration_sec",
                        "views_studio",
                        "impressions",
                        "ctr_pct",
                        "avd_sec",
                        "apv_pct",
                        "watch_hours_studio",
                    ):
                        if k in item and item[k] is not None:
                            cur[k] = item[k]
                    if "code" in item and not cur.get("episode_code"):
                        cur["episode_code"] = item["code"]
                    by_vid[vid] = cur
            elif isinstance(items, dict):
                for vid, item in items.items():
                    if isinstance(item, dict):
                        cur = by_vid.get(vid, {"video_id": vid})
                        cur.update(item)
                        by_vid[vid] = cur
        except Exception as exc:
            logger.warning("Could not parse metrics override %s: %s", metrics_override_path, exc)

    return by_vid


def evaluate_ctr_ab_swap_candidates(
    studio_metrics_by_vid: dict[str, dict[str, Any]],
    schedule_path: Path = DEFAULT_SCHEDULE_PATH,
    min_impressions: int = CTR_SWAP_MIN_IMPRESSIONS_DEFAULT,
    min_ctr_pct: float = CTR_SWAP_THRESHOLD_PCT_DEFAULT,
) -> dict[str, Any]:
    """Flag any Long with impressions >= min_impressions and CTR < min_ctr_pct with zero-overlap backup hooks."""
    vid_to_code: dict[str, str] = {}
    if schedule_path.is_file():
        try:
            sched = json.loads(schedule_path.read_text(encoding="utf-8"))
            for ent in sched.get("entries") or []:
                if ent.get("kind") == "long_16x9" and ent.get("video_id") and ent.get("code"):
                    vid_to_code[str(ent["video_id"])] = str(ent["code"])
        except Exception:
            pass
    for code, b_item in LONG_CTR_BACKUP_BANK.items():
        if b_item.get("video_id") and str(b_item["video_id"]) not in vid_to_code:
            vid_to_code[str(b_item["video_id"])] = code

    flagged_swaps: list[dict[str, Any]] = []
    watchlist_under_300: list[dict[str, Any]] = []
    healthy_longs: list[dict[str, Any]] = []

    for vid, m in studio_metrics_by_vid.items():
        impr = int(m.get("impressions") or 0)
        ctr = float(m.get("ctr_pct") or 0.0)
        code = str(m.get("episode_code") or vid_to_code.get(vid) or "UNKNOWN")
        backup = LONG_CTR_BACKUP_BANK.get(code) or {}
        backup_title = backup.get("backup_title")
        backup_hook = backup.get("backup_thumbnail_hook")
        rec = {
            "episode_code": code,
            "video_id": vid,
            "current_title": m.get("title"),
            "impressions": impr,
            "ctr_pct": ctr,
            "avd_sec": m.get("avd_sec"),
            "apv_pct": m.get("apv_pct"),
            "backup_title": backup_title,
            "backup_title_chars": len(backup_title) if backup_title else None,
            "backup_thumbnail_hook": backup_hook,
            "zero_token_overlap_verified": (
                len(tokenize_vn_words(backup_title) & tokenize_vn_words(backup_hook)) == 0
                if (backup_title and backup_hook)
                else False
            ),
            "apply_cli_hint": (
                f"sys/.venv/bin/python sys/tools/autonomous_ypp_growth_manager.py "
                f"--apply-ctr-swaps --only {vid}"
            ),
        }

        if impr >= min_impressions and ctr < min_ctr_pct:
            rec["status"] = "ACTION_REQUIRED_CTR_SWAP"
            flagged_swaps.append(rec)
        elif CTR_WATCHLIST_MIN_IMPRESSIONS <= impr < min_impressions and ctr < min_ctr_pct:
            rec["status"] = "WATCHLIST_APPROACHING_300_IMPRESSIONS"
            watchlist_under_300.append(rec)
        else:
            rec["status"] = "HEALTHY_OR_WARMING_UP"
            healthy_longs.append(rec)

    bank_validation_errors: list[str] = []
    for code, entry in LONG_CTR_BACKUP_BANK.items():
        bank_validation_errors.extend(validate_backup_hook_entry(code, entry))

    return {
        "rule": f"impressions >= {min_impressions} AND ctr_pct < {min_ctr_pct}%",
        "backup_bank_entries_count": len(LONG_CTR_BACKUP_BANK),
        "backup_bank_valid": len(bank_validation_errors) == 0,
        "backup_bank_errors": bank_validation_errors,
        "flagged_for_immediate_swap_count": len(flagged_swaps),
        "flagged_for_immediate_swap": flagged_swaps,
        "watchlist_approaching_threshold": watchlist_under_300,
        "healthy_or_warming_up_count": len(healthy_longs),
    }


def estimate_public_long_watch_hours(
    public_longs_live: list[dict[str, Any]],
    studio_metrics_by_vid: dict[str, dict[str, Any]],
    deep_analytics_path: Path = DEFAULT_DEEP_ANALYTICS_PATH,
) -> dict[str, Any]:
    """Compute honest YPP-eligible Public Long Watch Hours (strictly excluding Shorts watch hours)."""
    settled_studio_long_hours = 6.9
    shorts_non_eligible_hours_snapshot = 1993.7
    if deep_analytics_path.is_file():
        try:
            da = json.loads(deep_analytics_path.read_text(encoding="utf-8"))
            summ = da.get("summary") or {}
            if summ.get("longs_total_watch_time_hours_live") is not None:
                settled_studio_long_hours = float(summ["longs_total_watch_time_hours_live"])
            if summ.get("shorts_total_watch_time_hours_live") is not None:
                shorts_non_eligible_hours_snapshot = float(summ["shorts_total_watch_time_hours_live"])
        except Exception:
            pass

    incremental_hours = 0.0
    per_long_breakdown: list[dict[str, Any]] = []
    for pl in public_longs_live:
        vid = str(pl.get("video_id") or "")
        live_views = int(pl.get("views_live") or 0)
        sm = studio_metrics_by_vid.get(vid) or {}
        prev_views = int(sm.get("views_studio") or 0)
        delta_views = max(0, live_views - prev_views)
        avd_sec = float(sm.get("avd_sec") or 0.0)
        if avd_sec <= 0.0:
            dur = float(pl.get("duration_sec") or 600.0)
            # Conservative 50% retention on military battle Longs capped at DEFAULT_MILITARY_AVD_SEC
            avd_sec = min(DEFAULT_MILITARY_AVD_SEC, dur * 0.50)
        delta_wh = (delta_views * avd_sec) / 3600.0
        base_wh = float(sm.get("watch_hours_studio") or 0.0)
        incremental_hours += delta_wh
        per_long_breakdown.append(
            {
                "video_id": vid,
                "title": pl.get("title"),
                "views_live": live_views,
                "views_studio_baseline": prev_views,
                "delta_views": delta_views,
                "avd_sec_used": round(avd_sec, 1),
                "watch_hours_est": round(base_wh + delta_wh, 2),
            }
        )

    total_est_hours = round(settled_studio_long_hours + incremental_hours, 2)
    remaining_hours = round(max(0.0, YPP_LONG_WATCH_HOURS_TARGET - total_est_hours), 2)
    remaining_minutes = round(max(0.0, YPP_LONG_WATCH_MINUTES_TARGET - total_est_hours * 60.0), 1)

    return {
        "ypp_target_public_long_watch_hours": YPP_LONG_WATCH_HOURS_TARGET,
        "ypp_target_public_long_watch_minutes": YPP_LONG_WATCH_MINUTES_TARGET,
        "settled_studio_long_watch_hours": settled_studio_long_hours,
        "incremental_live_long_watch_hours_est": round(incremental_hours, 2),
        "current_public_long_watch_hours_est": total_est_hours,
        "remaining_public_long_watch_hours": remaining_hours,
        "remaining_public_long_watch_minutes": remaining_minutes,
        "progress_pct": round((total_est_hours / YPP_LONG_WATCH_HOURS_TARGET) * 100.0, 3),
        "shorts_watch_hours_non_eligible_note": (
            f"{shorts_non_eligible_hours_snapshot}+ Shorts watch hours do NOT count toward the "
            "4,000h Watch-Page YPP path; only public 16:9 Long + Premiere/TV hours count."
        ),
        "active_public_longs_breakdown": per_long_breakdown,
    }


async def dedup_video_self_comments_cdp(
    client: YouTubeCDPClient,
    video_id: str,
    creator_handle: str = DEFAULT_CHANNEL_HANDLE,
) -> dict[str, Any]:
    """Delete any unpinned duplicate top-level @SuKeLaiVN comment on a watch page so <=1 remains."""
    vid = str(video_id or "").strip()
    norm_handle = creator_handle.lower() if creator_handle.startswith("@") else f"@{creator_handle.lower()}"
    watch_url = f"https://www.youtube.com/watch?v={vid}"
    await client.call("Page.navigate", {"url": watch_url})
    await asyncio.sleep(4.5)
    await client.evaluate(
        """
        (() => {
            document.querySelectorAll('video').forEach(v => { try { v.pause(); } catch (e) {} });
            window.scrollTo(0, 820);
        })()
        """
    )
    await asyncio.sleep(2.5)

    scan_js = f"""
    (() => {{
        const HANDLE = {json.dumps(norm_handle)};
        const threads = Array.from(document.querySelectorAll('ytd-comment-thread-renderer'));
        const mine = [];
        threads.forEach((t, idx) => {{
            const authorEl = t.querySelector('#author-text, a#name, ytd-comment-view-model #author-text');
            const authorTxt = (authorEl ? (authorEl.innerText || authorEl.textContent || '') : '').trim().toLowerCase();
            const badgeEl = t.querySelector('#pinned-comment-badge, ytd-pinned-comment-badge-renderer');
            const isPinned = Boolean(badgeEl && ((badgeEl.innerText || '').toLowerCase().includes('ghim')
                || (badgeEl.innerText || '').toLowerCase().includes('pinned')
                || badgeEl.getBoundingClientRect().height > 0));
            if (authorTxt.includes(HANDLE)) {{
                mine.push({{ idx, isPinned }});
            }}
        }});
        return {{ total_threads: threads.length, creator_threads: mine }};
    }})()
    """
    info = await client.evaluate(scan_js) or {"total_threads": 0, "creator_threads": []}
    creator_threads = info.get("creator_threads") or []
    if len(creator_threads) <= 1:
        return {
            "video_id": vid,
            "creator_threads_before": len(creator_threads),
            "deleted_count": 0,
            "strictly_le_1_after": True,
        }

    # Keep the pinned thread (or index 0 if none is pinned yet); delete unpinned duplicates from bottom up
    keep_idx = next((t["idx"] for t in creator_threads if t.get("isPinned")), creator_threads[0]["idx"])
    to_delete = sorted([t["idx"] for t in creator_threads if t["idx"] != keep_idx], reverse=True)
    deleted = 0
    for d_idx in to_delete:
        clicked_menu = await client.evaluate(
            f"""
            (() => {{
                const threads = Array.from(document.querySelectorAll('ytd-comment-thread-renderer'));
                const t = threads[{d_idx}];
                if (!t) return false;
                const btn = t.querySelector('#action-menu button, ytd-menu-renderer button');
                if (!btn) return false;
                btn.click();
                return true;
            }})()
            """
        )
        if not clicked_menu:
            continue
        await asyncio.sleep(0.8)
        clicked_del = await client.evaluate(
            """
            (() => {
                const items = Array.from(document.querySelectorAll(
                    'ytd-menu-navigation-item-renderer, ytd-menu-service-item-renderer, tp-yt-paper-item'
                ));
                for (const it of items) {
                    const txt = (it.innerText || it.textContent || '').trim().toLowerCase();
                    if (txt.includes('xóa') || txt.includes('xoá') || txt.includes('delete')) {
                        it.click();
                        return true;
                    }
                }
                return false;
            })()
            """
        )
        if not clicked_del:
            continue
        await asyncio.sleep(0.8)
        confirmed = await client.evaluate(
            """
            (() => {
                const btn = document.querySelector(
                    'yt-confirm-dialog-renderer #confirm-button button, #confirm-button button'
                );
                if (btn) { btn.click(); return true; }
                return false;
            })()
            """
        )
        if confirmed:
            deleted += 1
        await asyncio.sleep(1.5)

    after = await client.evaluate(scan_js) or {"creator_threads": []}
    rem = len(after.get("creator_threads") or [])
    return {
        "video_id": vid,
        "creator_threads_before": len(creator_threads),
        "deleted_count": deleted,
        "creator_threads_after": rem,
        "strictly_le_1_after": rem <= 1,
    }


def collect_channel_ypp_status(
    channel_handle: str = DEFAULT_CHANNEL_HANDLE,
    schedule_path: Path = DEFAULT_SCHEDULE_PATH,
    report_path: Path = DEFAULT_REPORT_PATH,
    long_audit_path: Path = DEFAULT_LONG_AUDIT_PATH,
    deep_analytics_path: Path = DEFAULT_DEEP_ANALYTICS_PATH,
    roadmap_path: Path = DEFAULT_ROADMAP_PATH,
    competitor_study_path: Path = DEFAULT_COMPETITOR_STUDY_PATH,
    metrics_override_path: Optional[Path] = None,
    cdp_port: int = DEFAULT_CDP_PORT,
    offline: bool = False,
    skip_comment_audit: bool = False,
    min_impressions: int = CTR_SWAP_MIN_IMPRESSIONS_DEFAULT,
    min_ctr_pct: float = CTR_SWAP_THRESHOLD_PCT_DEFAULT,
    now_vn: Optional[datetime] = None,
) -> dict[str, Any]:
    """Collect full YPP status, comment health, schedule health, and CTR swap flags (0 Chrome)."""
    ref_now = (now_vn or datetime.now(TZ_VN)).astimezone(TZ_VN)
    port_busy = is_port_listening(cdp_port)

    pub_telemetry = (
        {
            "live_http_ok": False,
            "subscribers_live": 693,
            "public_videos_count_header": 28,
            "public_longs": [],
            "public_shorts": [],
            "errors": ["offline_mode_requested"],
        }
        if offline
        else fetch_public_channel_telemetry(channel_handle=channel_handle)
    )

    subs_live = int(pub_telemetry.get("subscribers_live") or 693)
    subs_remaining = max(0, YPP_SUBSCRIBERS_TARGET - subs_live)
    # Current observed overnight velocity: +17 subs in 10h (~40.8 subs/day), accelerated 60-65/day
    subs_vel_cons = 40.0
    subs_vel_accel = 65.0
    days_to_1k_cons = round(subs_remaining / subs_vel_cons, 1) if subs_remaining > 0 else 0.0
    days_to_1k_accel = round(subs_remaining / subs_vel_accel, 1) if subs_remaining > 0 else 0.0

    studio_metrics_by_vid = load_studio_long_metrics(
        long_audit_path=long_audit_path,
        metrics_override_path=metrics_override_path,
    )
    # Merge any public Longs not yet in studio_metrics_by_vid so CTR evaluator tracks the full roster
    for pl in pub_telemetry.get("public_longs") or []:
        vid = str(pl.get("video_id") or "")
        if vid and vid not in studio_metrics_by_vid:
            studio_metrics_by_vid[vid] = {
                "video_id": vid,
                "title": pl.get("title"),
                "duration_sec": pl.get("duration_sec") or 0,
                "views_studio": pl.get("views_live") or 0,
                "impressions": 0,
                "ctr_pct": 0.0,
                "avd_sec": DEFAULT_MILITARY_AVD_SEC,
                "apv_pct": 55.0,
                "watch_hours_studio": 0.0,
            }

    watch_hours_summary = estimate_public_long_watch_hours(
        public_longs_live=pub_telemetry.get("public_longs") or [],
        studio_metrics_by_vid=studio_metrics_by_vid,
        deep_analytics_path=deep_analytics_path,
    )

    schedule_health = audit_schedule_health(
        schedule_path=schedule_path,
        report_path=report_path,
        now_vn=ref_now,
        check_live_oembed_due=not offline,
    )

    ctr_audit = evaluate_ctr_ab_swap_candidates(
        studio_metrics_by_vid=studio_metrics_by_vid,
        schedule_path=schedule_path,
        min_impressions=min_impressions,
        min_ctr_pct=min_ctr_pct,
    )

    all_public_vids = [
        *[str(x["video_id"]) for x in (pub_telemetry.get("public_longs") or []) if x.get("video_id")],
        *[str(x["video_id"]) for x in (pub_telemetry.get("public_shorts") or []) if x.get("video_id")],
    ]
    if skip_comment_audit or offline:
        comment_health: dict[str, Any] = {
            "skipped": True,
            "reason": "offline_or_skip_comment_audit",
            "videos_audited": 0,
        }
    else:
        comment_health = audit_duplicate_self_comments_http(
            video_ids=all_public_vids,
            creator_handle=channel_handle,
        )

    shorts_live_views_sum = sum(
        int(s.get("views_live") or 0) for s in (pub_telemetry.get("public_shorts") or [])
    )
    longs_live_views_sum = sum(
        int(lg.get("views_live") or 0) for lg in (pub_telemetry.get("public_longs") or [])
    )

    roadmap_summary: Optional[dict[str, Any]] = None
    if roadmap_path.is_file():
        try:
            rm = json.loads(roadmap_path.read_text(encoding="utf-8"))
            roadmap_summary = rm.get("executive_trajectory_summary") or {
                "schema": rm.get("schema"),
                "loaded": True,
            }
        except Exception:
            roadmap_summary = {"loaded": False}

    return {
        "tool": "autonomous_ypp_growth_manager",
        "timestamp_vn": ref_now.isoformat(),
        "channel": {
            "slug": DEFAULT_CHANNEL_SLUG,
            "handle": channel_handle,
            "youtube_channel_id": DEFAULT_YOUTUBE_CHANNEL_ID,
            "cdp_port": cdp_port,
            "port_9226_busy": port_busy,
            "chrome_opened_by_status": False,
        },
        "ypp_1k_subscribers_tracker": {
            "current_subscribers": subs_live,
            "target_subscribers": YPP_SUBSCRIBERS_TARGET,
            "remaining_subscribers": subs_remaining,
            "progress_pct": round((subs_live / YPP_SUBSCRIBERS_TARGET) * 100.0, 1),
            "observed_velocity_subs_per_day": subs_vel_cons,
            "accelerated_velocity_subs_per_day": subs_vel_accel,
            "eta_days_conservative": days_to_1k_cons,
            "eta_days_accelerated": days_to_1k_accel,
            "projected_hit_window_vn": (
                f"{(ref_now + timedelta(days=days_to_1k_accel)).strftime('%Y-%m-%d')} .. "
                f"{(ref_now + timedelta(days=days_to_1k_cons)).strftime('%Y-%m-%d')}"
            ),
        },
        "ypp_4k_long_watch_hours_tracker": watch_hours_summary,
        "live_public_inventory_telemetry": {
            "live_http_ok": pub_telemetry.get("live_http_ok"),
            "public_longs_count": len(pub_telemetry.get("public_longs") or []),
            "public_shorts_count": len(pub_telemetry.get("public_shorts") or []),
            "public_longs_views_sum_tab": longs_live_views_sum,
            "public_shorts_views_sum_tab": shorts_live_views_sum,
            "channel_28d_views_studio_baseline": 446_800,
            "top_public_shorts": sorted(
                pub_telemetry.get("public_shorts") or [],
                key=lambda x: int(x.get("views_live") or 0),
                reverse=True,
            )[:8],
            "public_longs": pub_telemetry.get("public_longs") or [],
            "http_errors": pub_telemetry.get("errors") or [],
        },
        "duplicate_self_comment_health": {
            k: v for k, v in comment_health.items() if k != "per_video"
        },
        "upcoming_schedule_health": schedule_health,
        "ctr_48h_ab_swap_monitor": ctr_audit,
        "roadmap_and_competitor_intelligence": {
            "master_roadmap_present": roadmap_path.is_file(),
            "competitor_breakout_study_present": competitor_study_path.is_file(),
            "roadmap_summary": roadmap_summary,
        },
    }


async def run_autonomous_studio_actions(
    *,
    do_post_publish_sync: bool,
    do_dedup_comments: bool,
    do_apply_ctr_swaps: bool,
    only_ids: Optional[set[str]] = None,
    cdp_port: int = DEFAULT_CDP_PORT,
    schedule_path: Path = DEFAULT_SCHEDULE_PATH,
    report_path: Path = DEFAULT_REPORT_PATH,
    long_audit_path: Path = DEFAULT_LONG_AUDIT_PATH,
    metrics_override_path: Optional[Path] = None,
    min_impressions: int = CTR_SWAP_MIN_IMPRESSIONS_DEFAULT,
    min_ctr_pct: float = CTR_SWAP_THRESHOLD_PCT_DEFAULT,
    now_vn: Optional[datetime] = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Execute live or dry-run Studio post-publish sync, duplicate comment guard, and CTR swaps."""
    from scratch.publish_schedule_v12_cdp import (
        ScheduledYouTubeCDPClient,
        load_channel_profile_cfg,
    )
    from scratch.studio_rescue_v12_ops import run_studio_rescue_v12_ops

    ref_now = (now_vn or datetime.now(TZ_VN)).astimezone(TZ_VN)
    actions_report: dict[str, Any] = {
        "timestamp_vn": ref_now.isoformat(),
        "dry_run": dry_run,
        "cdp_port": cdp_port,
        "port_busy_at_start": is_port_listening(cdp_port),
        "post_publish_sync_result": None,
        "comment_dedup_results": [],
        "ctr_swaps_applied": [],
    }

    if not dry_run and is_port_listening(cdp_port):
        actions_report["status"] = "PORT_BUSY_DEFERRED"
        actions_report["reason"] = (
            f"Port {cdp_port} is currently active in another Studio worker; "
            "deferring live Chrome session to prevent CDP collision."
        )
        return actions_report

    # 1. Post-publish sync (pins due comments + links Short -> PUBLIC parent Long)
    if do_post_publish_sync:
        sync_res = await run_studio_rescue_v12_ops(
            schedule_path=schedule_path,
            report_path=report_path,
            cdp_port=cdp_port,
            headless=True,
            uncheck_notify_longs=False,
            sync_long_metadata=False,
            update_long_thumbnails=False,
            assign_playlist=False,
            attach_endscreens=False,
            clean_ln8e1_dead_links=False,
            privatize_ids=[],
            unlisted_ids=[],
            link_shorts_related=True,
            include_wave_shorts=True,
            pin_due_comments=True,
            post_publish_sync=True,
            only_public_parents=True,
            now_vn=ref_now,
            only_codes=only_ids,
            dry_run=dry_run,
        )
        actions_report["post_publish_sync_result"] = sync_res

    # Determine duplicate-comment targets & CTR swap targets
    dedup_targets: list[str] = []
    if do_dedup_comments or do_post_publish_sync:
        pub_tel = fetch_public_channel_telemetry()
        cand_vids = [
            *[str(x["video_id"]) for x in (pub_tel.get("public_longs") or []) if x.get("video_id")],
            *[str(x["video_id"]) for x in (pub_tel.get("public_shorts") or []) if x.get("video_id")],
        ]
        if only_ids:
            cand_vids = [v for v in cand_vids if v in only_ids]
        comm_audit = audit_duplicate_self_comments_http(cand_vids)
        dedup_targets = [d["video_id"] for d in (comm_audit.get("duplicate_videos") or [])]

    ctr_targets: list[dict[str, Any]] = []
    if do_apply_ctr_swaps:
        sm = load_studio_long_metrics(
            long_audit_path=long_audit_path,
            metrics_override_path=metrics_override_path,
        )
        ctr_eval = evaluate_ctr_ab_swap_candidates(
            studio_metrics_by_vid=sm,
            schedule_path=schedule_path,
            min_impressions=min_impressions,
            min_ctr_pct=min_ctr_pct,
        )
        for item in ctr_eval.get("flagged_for_immediate_swap") or []:
            if only_ids and item["video_id"] not in only_ids and item["episode_code"] not in only_ids:
                continue
            if item.get("backup_title") and item.get("zero_token_overlap_verified"):
                ctr_targets.append(item)

    if dry_run:
        actions_report["status"] = "DRY_RUN_READY"
        actions_report["comment_dedup_results"] = [
            {"video_id": v, "planned_action": "delete_unpinned_duplicate_self_comments"}
            for v in dedup_targets
        ]
        actions_report["ctr_swaps_applied"] = [
            {
                "video_id": t["video_id"],
                "episode_code": t["episode_code"],
                "new_title": t["backup_title"],
                "recommended_thumbnail_hook": t["backup_thumbnail_hook"],
                "planned_action": "update_studio_title_ab_swap",
            }
            for t in ctr_targets
        ]
        return actions_report

    if not dedup_targets and not ctr_targets:
        actions_report["status"] = "CLEAN_NO_BROWSER_NEEDED"
        return actions_report

    if is_port_listening(cdp_port):
        actions_report["status"] = "PORT_BUSY_DEFERRED"
        return actions_report

    stagger_cross_process_action("chrome_launch", min_interval_sec=3.2, jitter_sec=0.6)
    profile_cfg = load_channel_profile_cfg(channel_id=DEFAULT_CHANNEL_SLUG, cdp_port=cdp_port)
    client = ScheduledYouTubeCDPClient(profile_cfg, headless=True)
    try:
        await client.connect()
        for vid in dedup_targets:
            d_res = await dedup_video_self_comments_cdp(client, vid)
            actions_report["comment_dedup_results"].append(d_res)
            await asyncio.sleep(2.0)

        for t in ctr_targets:
            new_title = str(t["backup_title"])
            validate_no_sister_channel_leak(DEFAULT_CHANNEL_SLUG, new_title)
            assert_no_banned_cta(new_title)
            s_res = await client.update_existing_video_studio_settings(
                t["video_id"],
                notify_subscribers=None,
                title=new_title,
                clean_dead_links=DEAD_PRIVATE_VIDEO_IDS,
            )
            actions_report["ctr_swaps_applied"].append(
                {
                    "episode_code": t["episode_code"],
                    "video_id": t["video_id"],
                    "applied_title": new_title,
                    "recommended_thumbnail_hook": t["backup_thumbnail_hook"],
                    **s_res,
                }
            )
            await asyncio.sleep(2.5)
        actions_report["status"] = "EXECUTED"
        return actions_report
    finally:
        await client.close()
        client.terminate_browser()
        ProcessGroupManager().terminate_by_port(cdp_port)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Autonomous YPP (1K Subs + 4K Public Long Watch Hours) Channel Manager for @SuKeLaiVN"
    )
    parser.add_argument("--status", action="store_true", help="Pull live public/Studio YPP metrics & health (0 Chrome)")
    parser.add_argument(
        "--post-publish-sync",
        action="store_true",
        help="Run post-publish sync & duplicate-comment guard automatically for newly PUBLIC videos",
    )
    parser.add_argument(
        "--dedup-comments",
        action="store_true",
        help="Audit and purge duplicate @SuKeLaiVN top-level self-comments on PUBLIC videos",
    )
    parser.add_argument(
        "--apply-ctr-swaps",
        action="store_true",
        help="Apply zero-overlap backup curiosity titles to Longs with impressions >= 300 and CTR < 4.5%%",
    )
    parser.add_argument("--dry-run", action="store_true", help="Plan Studio actions without launching Chrome")
    parser.add_argument("--offline", action="store_true", help="Use local Studio snapshots only (no network HTTP)")
    parser.add_argument("--skip-comment-audit", action="store_true", help="Skip per-video HTTP comment scan in --status")
    parser.add_argument("--channel-handle", default=DEFAULT_CHANNEL_HANDLE)
    parser.add_argument("--cdp-port", type=int, default=DEFAULT_CDP_PORT)
    parser.add_argument("--schedule", default=str(DEFAULT_SCHEDULE_PATH))
    parser.add_argument("--report", default=str(DEFAULT_REPORT_PATH))
    parser.add_argument("--long-audit", default=str(DEFAULT_LONG_AUDIT_PATH))
    parser.add_argument("--metrics-override-json", default=None, help="Optional JSON file overriding impressions/CTR per video")
    parser.add_argument("--min-impressions", type=int, default=CTR_SWAP_MIN_IMPRESSIONS_DEFAULT)
    parser.add_argument("--min-ctr", type=float, default=CTR_SWAP_THRESHOLD_PCT_DEFAULT)
    parser.add_argument("--only", nargs="*", default=None, help="Restrict actions to specific video_ids or episode codes")
    parser.add_argument("--now-vn", default=None, help="Optional GMT+7 timestamp override (YYYY-MM-DD HH:MM)")
    parser.add_argument("--output", default=None, help="Optional path to write JSON report")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    now_dt = parse_iso_vn(args.now_vn) if args.now_vn else None
    override_path = Path(args.metrics_override_json) if args.metrics_override_json else None

    has_mutation_flag = bool(args.post_publish_sync or args.dedup_comments or args.apply_ctr_swaps)
    if args.status or not has_mutation_flag:
        payload = collect_channel_ypp_status(
            channel_handle=args.channel_handle,
            schedule_path=Path(args.schedule),
            report_path=Path(args.report),
            long_audit_path=Path(args.long_audit),
            metrics_override_path=override_path,
            cdp_port=args.cdp_port,
            offline=args.offline,
            skip_comment_audit=args.skip_comment_audit,
            min_impressions=args.min_impressions,
            min_ctr_pct=args.min_ctr,
            now_vn=now_dt,
        )
    else:
        payload = asyncio.run(
            run_autonomous_studio_actions(
                do_post_publish_sync=args.post_publish_sync,
                do_dedup_comments=args.dedup_comments,
                do_apply_ctr_swaps=args.apply_ctr_swaps,
                only_ids=set(args.only) if args.only else None,
                cdp_port=args.cdp_port,
                schedule_path=Path(args.schedule),
                report_path=Path(args.report),
                long_audit_path=Path(args.long_audit),
                metrics_override_path=override_path,
                min_impressions=args.min_impressions,
                min_ctr_pct=args.min_ctr,
                now_vn=now_dt,
                dry_run=args.dry_run,
            )
        )

    rendered = json.dumps(payload, indent=2, ensure_ascii=False)
    if args.output:
        out_p = Path(args.output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
