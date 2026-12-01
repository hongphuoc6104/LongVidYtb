#!/usr/bin/env python3
"""V12 Quantitative Masterpiece Benchmark Rubric & Auto-Fail Evaluator Engine.

Evaluates ANY `short_spec.json` or `long_spec.json` (plus optional rendered `.mp4`/`.png`
assets and `fact_vault.json`) against the **100-Point V12 Masterpiece Benchmark Rubric**:

- **4 Hard V12 Auto-Fail Gates (0/100 immediate fail if ANY triggers)**:
  1. `ZERO_BOX_HUD_GATE` (AF-01): Zero dark boxed HUDs, pills, or red "VS" plaques.
  2. `SLOW_GIANT_MAP_V9_GATE` (AF-02): Map font >= 5.0% H, <= 3 words/label, <= 2 simultaneous, 0 side/bottom bars, >= 6.0s.
  3. `ANTI_SLIDESHOW_FIRST60S_GATE` (AF-03): Long 0-60s `freezedetect=n=-50dB:d=3.5` + 0-15s ASL <= 3.8s + 0 static PNG holds.
  4. `LIVE_COVERAGE_DIVERSITY_GATE` (AF-04): >= 30% non-portrait (Short), >= 15% MACRO_PROP (Long), zero >= 3 consecutive portraits.

- **5 V12 Scoring Dimensions (100 points total)**:
  - `D1` Analytical Depth (`30 pts`): Hidden Mechanics (M1), Sharp Opinionated Verdicts (M2+M6), Retention Resets (M4->Constraint->Solution).
  - `D2` Transition & Pacing (`20 pts`): Transition Diversity & Zero-Smoke, Shot Duration Arc & Pacing.
  - `D3` VN 7-Mode Commentary & 4-Linter Compliance (`20 pts`): M1..M7 Mode Rotation + Diversity Linter, Cadence & CTA Linters, Sensory Micro-Detail (M3).
  - `D4` Visual & Coverage Quality (`20 pts`): Zero-Box & 35mm Cinema Purity, Camera Rotation & Tactile Coverage, Color/Grain/Packaging Coherence.
  - `D5` Historical Grounding (`10 pts`): Fact Vault Depth & Zero Leakage, Primary Chronicle Authority Display.

- **6 Reference Channel Benchmarks**:
  `Fern`, `Operations Room`, `Johnny Harris`, `Epic History TV`, `CLD Studio`, `Battlecry`.

CLI Usage:
    python3 sys/tools/masterpiece_rubric_evaluator.py --spec <path/to/spec.json>
    python3 sys/tools/masterpiece_rubric_evaluator.py --spec <spec.json> --video <render.mp4> --json
    python3 sys/tools/masterpiece_rubric_evaluator.py --audit-all

Importable API:
    from tools.masterpiece_rubric_evaluator import evaluate_spec, evaluate_spec_file
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import unicodedata
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
SYS_DIR = TOOLS_DIR.parent
ROOT_DIR = SYS_DIR.parent

for _p in (str(ROOT_DIR), str(SYS_DIR), str(TOOLS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from fx_warehouse.historical_visual_qc import (  # noqa: E402
    NON_PORTRAIT_SHOT_CLASSES,
    V12_GATE_ANTI_SLIDESHOW_60S,
    V12_GATE_LIVE_COVERAGE,
    V12_GATE_SLOW_GIANT_MAP,
    V12_GATE_ZERO_BOX_HUD,
    audit_and_sanitize_historical_prompt,
    audit_v12_hard_gates,
    classify_beat_shot_class,
)

try:  # Optional direct integration with the 4 canonical script linters
    from tools.cta_tone_linter import lint_cta as _lint_cta_tool
except Exception:  # pragma: no cover
    _lint_cta_tool = None  # type: ignore[assignment]

try:
    from tools.fact_grounding_linter import lint_fact_grounding as _lint_fact_grounding_tool
except Exception:  # pragma: no cover
    _lint_fact_grounding_tool = None  # type: ignore[assignment]

try:
    from tools.script_cadence_checker import (
        count_syllables as _cadence_count_syllables,
    )
    from tools.script_cadence_checker import (
        extract_pauses as _cadence_extract_pauses,
    )
except Exception:  # pragma: no cover
    _cadence_count_syllables = None  # type: ignore[assignment]
    _cadence_extract_pauses = None  # type: ignore[assignment]

try:
    from tools.script_diversity_linter import (
        check_ai_cliche_phrases as _diversity_check_cliches,
    )
    from tools.script_diversity_linter import (
        check_intra_video_repetitions as _diversity_check_intra_rep,
    )
    from tools.script_diversity_linter import (
        compute_sentence_rhythm_metrics as _diversity_rhythm_metrics,
    )
except Exception:  # pragma: no cover
    _diversity_check_cliches = None  # type: ignore[assignment]
    _diversity_check_intra_rep = None  # type: ignore[assignment]
    _diversity_rhythm_metrics = None  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# V12 Constants, Rubric Dimensions, 7 Commentary Modes & 6 Channel Benchmarks
# ---------------------------------------------------------------------------

RUBRIC_VERSION: str = "12.0"

RUBRIC_DIMENSIONS: dict[str, dict[str, Any]] = {
    "D1_analytical_depth": {
        "code": "D1",
        "max": 30,
        "label": "Analytical Depth & Historical Mechanics",
        "desc": (
            "Hidden mechanics dissection (M1, 10pt), sharp opinionated verdicts (M2+M6, 10pt), "
            "and WHY_NOT->CONSTRAINT->SOLUTION retention resets (10pt)."
        ),
    },
    "D2_transition_pacing": {
        "code": "D2",
        "max": 20,
        "label": "Transition & Cinematic Pacing",
        "desc": (
            "Transition diversity & zero-smoke purity (10pt) and dynamic 5-act shot duration "
            "arc & ASL pacing (10pt)."
        ),
    },
    "D3_vn_commentary_linters": {
        "code": "D3",
        "max": 20,
        "label": "VN 7-Mode Commentary & 4-Linter Compliance",
        "desc": (
            "M1..M7 mode rotation & script_diversity_linter (8pt), script_cadence_checker & "
            "cta_tone_linter compliance (7pt), and M3 sensory micro-detail density (5pt)."
        ),
    },
    "D4_visual_coverage_quality": {
        "code": "D4",
        "max": 20,
        "label": "Visual & Coverage Quality",
        "desc": (
            "Zero-box & 35mm cinema purity (8pt), shot rotation & tactile insert coverage (7pt), "
            "and LUT/grain/packaging/V9-map coherence (5pt)."
        ),
    },
    "D5_historical_grounding": {
        "code": "D5",
        "max": 10,
        "label": "Historical Grounding & Source Authority",
        "desc": (
            "Fact vault grounding & zero leakage (7pt) and Tier-A primary chronicle authority "
            "display & Dó-paper provenance plates (3pt)."
        ),
    },
}

AUTO_FAIL_GATE_IDS: tuple[str, ...] = (
    V12_GATE_ZERO_BOX_HUD,
    V12_GATE_SLOW_GIANT_MAP,
    V12_GATE_ANTI_SLIDESHOW_60S,
    V12_GATE_LIVE_COVERAGE,
)

GRADE_MASTERPIECE: float = 95.0
GRADE_PRESTIGE: float = 88.0
GRADE_PRO: float = 88.0  # Backward-compat alias for PRESTIGE
GRADE_SOLID: float = 75.0
GRADE_PASSABLE: float = 60.0
GRADE_REWORK: float = 40.0

GRADE_TABLE: tuple[tuple[float, str, str], ...] = (
    (95.0, "V12_MASTERPIECE", "Publish immediately. Nominate for pinned playlist 'Kiệt Tác Sử Kể Lại'."),
    (88.0, "PRESTIGE", "Publish. Flag 1-2 specific improvements for next episode."),
    (75.0, "SOLID", "Publish. Mandatory post-mortem on lowest sub-criterion."),
    (60.0, "PASSABLE", "Conditional publish. Fix top 2 scoring gaps first."),
    (40.0, "REWORK", "Do NOT publish. Rework narration (D3) and visuals (D4) first."),
    (0.0, "REJECT_FAIL", "Return to production. Severe rubric gaps detected."),
)

VN_COMMENTARY_MODES: dict[str, dict[str, Any]] = {
    "M1": {
        "name": "Giải Phẫu Cơ Chế Ẩn (Hidden Mechanics Dissection)",
        "patterns": (
            "cơ chế", "nguyên lý", "hấp thụ", "phân tán", "thủy triều", "tải nặng",
            "hậu cần", "vật lý", "địa hình", "hẻm núi", "nước rút", "triều lên",
            "triều xuống", "cọc lim", "bẫy", "vì vậy", "khiến", "đánh đổi",
            "tốc độ", "cự ly", "chiến thuật", "phòng tuyến", "cắt đứt", "lương thảo",
        ),
    },
    "M2": {
        "name": "Phán Xét Chiến Lược Sắc Bén (Sharp Strategic Verdict)",
        "patterns": (
            "thua không phải vì", "không phải vì", "thực chất", "bản chất",
            "sai lầm", "chí mạng", "giáo lý", "chủ quan", "cốt lõi",
            "thất bại vì", "nguyên nhân sâu xa", "tự sát", "ảo tưởng", "ngạo mạn",
            "nước cờ", "phán quyết", "kẻ thắng", "không phải nghi lễ",
        ),
    },
    "M3": {
        "name": "Zoom Vi Giác Quan (Sensory Micro-Detail Zoom)",
        "patterns": (
            "tiếng gỗ", "tiếng rít", "nước đen", "mùi ", "bùn ", "mồ hôi",
            "ánh đuốc", "ngọn đuốc", "rơm ướt", "máu ", "tro ", "lửa ",
            "lạnh", "ẩm", "sương", "gió ", "mưa ", "tiếng trống", "rung chuyển",
            "ngói", "vó ngựa", "khói", "3 giờ sáng", "nửa đêm", "bàn tay", "ánh mắt",
            "rít lên", "khét", "đỏ rực", "ướt sũng", "nhựa thông",
        ),
    },
    "M4": {
        "name": "Phản Vấn Sắc Bén (Sharp Counter-Question)",
        "patterns": (
            "tại sao", "vì sao", "bằng cách nào", "cách nào", "nhưng liệu",
            "liệu ", "có thật", "ai ngờ", "điều gì xảy ra",
        ),
    },
    "M5": {
        "name": "Cầu Nối Hiện Đại Việt Nam (Vietnam Micro-Bridge)",
        "patterns": (
            "tương đương", "bằng đúng", "ngày nay", "hà nội đi", "đà nẵng",
            "sài gòn", "km", "kg", "quận ", "xe máy", "đường trải nhựa",
            "giờ đi xe", "hôm nay", "quốc lộ", "tốc độ ô tô", "chiều dài",
        ),
    },
    "M6": {
        "name": "Phán Quyết Lịch Sử Đáng Nhớ (Memorable Historical Verdict)",
        "patterns": (
            "và chính", "cứu đại việt", "di sản", "ngàn năm", "vĩnh viễn",
            "mãi mãi", "lịch sử nhớ", "cái giá", "bài học", "định đoạt",
            "cuộc chiến thứ", "mở ra kỷ nguyên", "chấm dứt", "khắc sâu",
        ),
    },
    "M7": {
        "name": "Miêu Tả Phim Ngôn Ngữ (Cinematic Description Language)",
        "patterns": (
            "góc rộng", "từ trên cao", "tấm thảm", "khung hình", "đóng lại",
            "trước mắt", "hiện ra", "lặng im", "đổ ập", "sáng rực",
            "bóng tối", "trôi chậm", "máy quay", "khoảng tối", "rực cháy",
        ),
    },
}

CHANNEL_BENCHMARKS: dict[str, dict[str, Any]] = {
    "Fern": {
        "channel": "Fern",
        "tier": "Global 3D Investigative Documentary",
        "scores": {
            "D1_analytical_depth": 25.0,
            "D2_transition_pacing": 19.0,
            "D3_vn_commentary_linters": 15.0,
            "D4_visual_coverage_quality": 19.0,
            "D5_historical_grounding": 8.0,
        },
        "total": 86.0,
        "signature_strengths": (
            "Zero frozen frames in 0-60s, volumetric obsidian spotlight stage, "
            "crisp J-cut pacing, zero rectangular HUD boxes."
        ),
        "v12_edge_target": "Add Vietnamese 7-mode opinionated commentary (D3) & Tier-A chronicle grounding (D5).",
    },
    "Operations Room": {
        "channel": "Operations Room",
        "tier": "Global Military Cartography Benchmark",
        "scores": {
            "D1_analytical_depth": 24.0,
            "D2_transition_pacing": 18.0,
            "D3_vn_commentary_linters": 14.0,
            "D4_visual_coverage_quality": 18.0,
            "D5_historical_grounding": 9.0,
        },
        "total": 83.0,
        "signature_strengths": (
            "0 side gauges, 0 bottom troop bars, <=2 giant labels on screen, "
            "3-6s terrain lock + 10-18s deliberate slow maneuvers."
        ),
        "v12_edge_target": "Pair V9 slow giant cartography with 35mm live-action tactile inserts & VN thesis narration.",
    },
    "Johnny Harris": {
        "channel": "Johnny Harris",
        "tier": "Global Investigative Essay & Tactile Map Journalism",
        "scores": {
            "D1_analytical_depth": 27.0,
            "D2_transition_pacing": 18.0,
            "D3_vn_commentary_linters": 16.0,
            "D4_visual_coverage_quality": 18.0,
            "D5_historical_grounding": 8.0,
        },
        "total": 87.0,
        "signature_strengths": (
            "Sharp counter-questions, tactile map-zoom transitions, progressive "
            "tabletop evidence builds, opinionated investigative pacing."
        ),
        "v12_edge_target": "Outperform via Vietnamese micro-bridges (M5), strict fact-vault grounding & battle cinema.",
    },
    "Epic History TV": {
        "channel": "Epic History TV",
        "tier": "Global Grand Campaign Chronicle",
        "scores": {
            "D1_analytical_depth": 26.0,
            "D2_transition_pacing": 18.0,
            "D3_vn_commentary_linters": 15.0,
            "D4_visual_coverage_quality": 18.0,
            "D5_historical_grounding": 10.0,
        },
        "total": 87.0,
        "signature_strengths": (
            "Gold-standard primary source authority, seamless map-to-live transitions, "
            "dignified dramatic pacing without arcade clutter."
        ),
        "v12_edge_target": "Match 10/10 chronicle authority while elevating 0-15s survival-gate velocity & VN analytical voice.",
    },
    "CLD Studio": {
        "channel": "CLD Studio",
        "tier": "VN #1 30d Historical Documentary (1.28M views/30d)",
        "scores": {
            "D1_analytical_depth": 26.0,
            "D2_transition_pacing": 18.0,
            "D3_vn_commentary_linters": 17.0,
            "D4_visual_coverage_quality": 17.0,
            "D5_historical_grounding": 9.0,
        },
        "total": 87.0,
        "signature_strengths": (
            "85-90% unobstructed live frame, 8-chapter dossier arc, warm Kodak LUT "
            "unified across maps, strong Vietnamese scholarly cadence."
        ),
        "v12_edge_target": "Beat on D4 via strict Zero-Box + V9 giant slow cartography and D1 hidden-mechanics density.",
    },
    "Battlecry": {
        "channel": "Battlecry",
        "tier": "VN #1 Velocity Military History (139k views/day)",
        "scores": {
            "D1_analytical_depth": 28.0,
            "D2_transition_pacing": 15.0,
            "D3_vn_commentary_linters": 16.0,
            "D4_visual_coverage_quality": 14.0,
            "D5_historical_grounding": 7.0,
        },
        "total": 80.0,
        "signature_strengths": (
            "Opinionated thesis-driven narration, relentless 60s retention resets, "
            "sharp strategic critique."
        ),
        "v12_edge_target": "Match D1 punch while completely eliminating arcade crosshairs/HUD clutter (D4) and upgrading chronicles (D5).",
    },
}

# Forbidden openers & AI clichés (from 08_vn_analytical_commentary_and_rubric.json)
FORBIDDEN_OPENERS: tuple[str, ...] = (
    "chào mừng các bạn",
    "trong video hôm nay",
    "hãy cùng khám phá",
    "như chúng ta đã biết",
    "ít ai biết rằng",
    "bí mật nằm ở",
    "điều thú vị là",
    "nghịch lý nằm ở",
)

AI_CLICHE_PATTERNS: tuple[str, ...] = (
    r"\bcó một sự thật mất lòng\b",
    r"\bsự thật mất lòng là\b",
    r"\bđánh giá công bằng thì\b",
    r"\bnói đi cũng phải nói lại\b",
    r"\bnghịch lý nằm ở chỗ\b",
    r"\bnghịch lý nằm ở\b",
    r"\bbí mật nằm ở\b",
    r"\bchìa khóa nằm ở\b",
    r"\bmấu chốt nằm ở\b",
    r"\bđiều đáng sợ là\b",
    r"\bđiều thú vị là\b",
    r"\bđiều kỳ lạ là\b",
    r"\btin vui là\b",
    r"\btin buồn là\b",
    r"\bnhiều người lầm tưởng rằng\b",
    r"\bít ai biết rằng\b",
    r"\bthứ ít ai nói với bạn\b",
    r"\bnói cách khác là\b",
    r"\btóm lại là\b",
    r"\bhãy cùng tìm hiểu\b",
    r"\bhãy cùng khám phá\b",
    r"\bhôm nay chúng ta sẽ\b",
    r"\bthưa các bạn\b",
    r"\bnhư chúng ta đã biết\b",
    r"\bđể tìm câu trả lời\b",
    r"\bchào mừng các bạn\b",
    r"\btrong video hôm nay\b",
)

GENERIC_TEXTBOOK_ADJECTIVES: tuple[str, ...] = (
    "hùng tráng",
    "bi tráng",
    "oai phong",
    "ngàn chiến binh anh dũng",
)

TEXTBOOK_DATE_FIRST_PATTERNS: tuple[str, ...] = (
    r"^Năm\s+\d",
    r"^Vào\s+năm\s+\d",
    r"^Tháng\s+\d+\s+năm\s+\d",
    r"^Ngày\s+\d+\s+tháng\s+\d",
)

BANNED_CTA_TOKENS: tuple[str, ...] = (
    "like",
    "share",
    "subscribe",
    "đăng ký",
    "nhấn chuông",
    "bấm chuông",
    "theo dõi kênh",
    "ủng hộ kênh",
)

BANNED_SMOKE_AND_WHIP_TRANSITIONS: tuple[str, ...] = (
    "river_mist_map_dive",
    "dust_smoke_cloud",
    "smoke_wipe",
    "fog_wipe",
    "mist_wipe",
    "smoke",
    "fog",
    "mist",
    "horizontal_whip_slide",
    "whip_slide",
    "procedural_smoke_transition_veil",
)

BANNED_PROMPT_SMOKE_TOKENS: tuple[str, ...] = (
    "river_mist_map_dive",
    "dust_smoke_cloud",
    "river mist",
    "drifting gunsmoke fog",
    "dense battlefield mist",
    "procedural_smoke_transition_veil",
)

FORBIDDEN_TITLE_PREFIXES: tuple[str, ...] = (
    "P1:", "P2:", "P3:", "P1 ", "P2 ",
    "Tập 1", "Tập 2", "Phần 1", "Phần 2", "Tóm tắt:",
)

VALID_SHORT_TRANSITIONS: frozenset[str] = frozenset(
    {
        "hard_cut", "hard_cut_j_cut", "seam_chain_bridge", "map_camera_zoom_match",
        "optical_anamorphic_dissolve", "obsidian_act_fade", "match_cut", "j_cut",
        "luma_flash", "zoom_through", "black_dip", "hard_impact", "edge_pass",
        "dark_opening", "final_hold", "whip_blur",
    }
)
VALID_LONG_TRANSITIONS: frozenset[str] = frozenset(
    {
        "hard_cut", "hard_cut_j_cut", "seam_chain_bridge", "map_camera_zoom_match",
        "optical_anamorphic_dissolve", "obsidian_act_fade", "match_cut", "j_cut",
    }
)

CHRONICLE_MARKERS: tuple[str, ...] = (
    "đại việt sử ký toàn thư",
    "đại việt sử ký",
    "toàn thư",
    "khâm định việt sử",
    "khâm định",
    "việt sử lược",
    "an nam chí lược",
    "minh thực lục",
    "nguyên sử",
    "tống sử",
    "đại nam thực lục",
    "hoàng lê nhất thống chí",
    "lam sơn thực lục",
    "chính sử",
    "sử liệu",
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _strip_diacritics_lower(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


def _count_syllables(text: str) -> int:
    clean = re.sub(r"\[pause:[^\]]+\]", "", text or "").strip()
    if not clean:
        return 0
    if _cadence_count_syllables is not None:
        try:
            return int(_cadence_count_syllables(clean, lang="vi"))
        except Exception:
            pass
    return len([w for w in clean.split() if re.search(r"[0-9A-Za-zÀ-ỹ]", w)])


def _word_count(text: str) -> int:
    return len([w for w in (text or "").split() if w])


def _detect_format(spec: dict[str, Any]) -> str:
    fmt = str(spec.get("format_profile") or spec.get("aspect_ratio") or "").lower()
    if "short" in fmt or "9x16" in fmt or "9_16" in fmt or "9:16" in fmt:
        return "short"
    if "long" in fmt or "16x9" in fmt or "16_9" in fmt or "16:9" in fmt:
        return "long"
    if spec.get("chapters") and isinstance(spec.get("chapters"), list) and len(spec.get("chapters", [])) >= 1:
        return "long"
    return "short"


def _extract_all_narration(spec: dict[str, Any], fmt: str) -> list[dict[str, Any]]:
    """Extract ordered beat records from any Short or Long spec layout."""
    beats: list[dict[str, Any]] = []

    def _build_rec(b: dict[str, Any], bid: str, *, act: Any, ch_idx: int, is_co: bool, default_dur: float) -> dict[str, Any]:
        narr = str(
            b.get("tts_text") or b.get("narration") or b.get("text") or b.get("display_text") or ""
        ).strip()
        prompt = str(
            b.get("visual_prompt") or b.get("prompt") or b.get("image_prompt") or b.get("start_frame_prompt") or ""
        ).strip()
        dur_raw = b.get("duration_sec")
        if dur_raw is None and b.get("end_sec") is not None and b.get("start_sec") is not None:
            dur_raw = float(b["end_sec"]) - float(b["start_sec"])
        dur = float(dur_raw) if dur_raw is not None else default_dur
        return {
            "beat_id": bid,
            "narration": narr,
            "prompt": prompt,
            "role": str(b.get("role") or b.get("beat_role") or "").lower(),
            "act": b.get("act") if b.get("act") is not None else act,
            "camera_move": str(b.get("camera_motion") or b.get("camera_move") or "").lower(),
            "transition": str(
                b.get("transition_to_next") or b.get("transition_mode") or b.get("exit_seam") or ""
            ).lower(),
            "duration_sec": dur,
            "chapter_index": ch_idx,
            "is_cold_open": is_co,
            "commentary_mode": str(b.get("commentary_mode") or b.get("mode") or "").upper(),
            "delivery_mode": str(b.get("delivery_mode") or "").lower(),
            "shot_class": classify_beat_shot_class(b),
            "raw": b,
        }

    if fmt == "short":
        for idx, b in enumerate(spec.get("beats") or spec.get("scenes") or []):
            if not isinstance(b, dict):
                continue
            bid = str(b.get("beat_id") or b.get("id") or f"B{idx:02d}")
            beats.append(_build_rec(b, bid, act=b.get("act") or 1, ch_idx=0, is_co=(idx == 0), default_dur=3.8))
        return beats

    # Long format: cold_open + chapters, or top-level beats, or scenes
    co = spec.get("cold_open") or spec.get("cold_open_plan") or {}
    co_list = co.get("beats") if isinstance(co, dict) else (co if isinstance(co, list) else [])
    for idx, b in enumerate(co_list or []):
        if isinstance(b, dict):
            bid = str(b.get("beat_id") or b.get("id") or f"CO_{idx:02d}")
            beats.append(_build_rec(b, bid, act=0, ch_idx=0, is_co=True, default_dur=3.4))

    for ch_pos, ch in enumerate(spec.get("chapters") or [], start=1):
        if not isinstance(ch, dict):
            continue
        c_idx = int(ch.get("chapter_index") or ch_pos)
        for b_pos, b in enumerate(ch.get("beats") or []):
            if isinstance(b, dict):
                bid = str(b.get("beat_id") or b.get("id") or f"CH{c_idx:02d}_B{b_pos:02d}")
                beats.append(_build_rec(b, bid, act=c_idx, ch_idx=c_idx, is_co=False, default_dur=4.5))

    if not beats:
        for idx, b in enumerate(spec.get("beats") or []):
            if not isinstance(b, dict) or str(b.get("kind") or "").lower() == "chapter_card":
                continue
            bid = str(b.get("beat_id") or b.get("id") or f"B{idx:03d}")
            c_idx = int(b.get("chapter_index") or (0 if idx < 5 else 1))
            beats.append(_build_rec(b, bid, act=c_idx, ch_idx=c_idx, is_co=(c_idx == 0), default_dur=4.2))

    if not beats:
        for idx, s in enumerate(spec.get("scenes") or []):
            if not isinstance(s, dict):
                continue
            is_co = bool(s.get("cold_open_beat")) or int(s.get("chapter") or 0) == 0
            c_idx = 0 if is_co else max(1, int(s.get("chapter") or 1))
            bid = str(s.get("beat_id") or s.get("scene_id") or f"SC{idx:03d}")
            beats.append(_build_rec(s, bid, act=c_idx, ch_idx=c_idx, is_co=is_co, default_dur=4.2))

    return beats


# ---------------------------------------------------------------------------
# VN 7-Mode Commentary Classifier & 4-Linter Compliance Runner
# ---------------------------------------------------------------------------


def classify_vn_commentary_modes(beats: list[dict[str, Any]]) -> dict[str, Any]:
    """Classify each beat across the 7 V12 Vietnamese analytical commentary modes (M1..M7)."""
    per_beat: list[dict[str, Any]] = []
    mode_counts: dict[str, int] = {f"M{i}": 0 for i in range(1, 8)}
    generic_adj_hits: list[str] = []

    for b in beats:
        narr = b["narration"]
        low = narr.lower()
        detected: list[str] = []

        explicit_mode = b.get("commentary_mode", "")
        if explicit_mode in VN_COMMENTARY_MODES:
            detected.append(explicit_mode)

        for mid, meta in VN_COMMENTARY_MODES.items():
            if mid in detected:
                continue
            pats: tuple[str, ...] = meta["patterns"]
            if mid == "M4":
                if "?" in narr or any(p in low for p in pats):
                    detected.append(mid)
            elif any(p in low for p in pats):
                detected.append(mid)

        for adj in GENERIC_TEXTBOOK_ADJECTIVES:
            if adj in low:
                generic_adj_hits.append(f"{b['beat_id']}:{adj}")

        for mid in detected:
            mode_counts[mid] += 1
        per_beat.append({"beat_id": b["beat_id"], "modes": detected})

    modes_used = sorted(m for m, c in mode_counts.items() if c > 0)
    total = max(1, len(beats))
    return {
        "mode_counts": mode_counts,
        "modes_used": modes_used,
        "distinct_modes_count": len(modes_used),
        "m1_ratio": round(mode_counts["M1"] / total, 4),
        "m2_count": mode_counts["M2"],
        "m3_ratio": round(mode_counts["M3"] / total, 4),
        "m4_count": mode_counts["M4"],
        "m5_count": mode_counts["M5"],
        "m6_count": mode_counts["M6"],
        "m7_count": mode_counts["M7"],
        "generic_adjective_hits": generic_adj_hits,
        "per_beat": per_beat,
    }


def run_four_linter_checks(
    spec: dict[str, Any],
    beats: list[dict[str, Any]],
    fmt: str,
    *,
    fact_vault: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run integrated compliance checks across all 4 script linters."""
    scenes_for_linters = [
        {"scene_id": b["beat_id"], "text": b["narration"], "narration": b["narration"]}
        for b in beats
        if b["narration"]
    ]
    all_narr = " ".join(b["narration"] for b in beats)
    all_narr_low = all_narr.lower()

    # 1. fact_grounding_linter
    fact_issues: list[str] = []
    fact_report: dict[str, Any] = {"passed": True, "issues": fact_issues}
    if fact_vault is not None and _lint_fact_grounding_tool is not None:
        try:
            fg = _lint_fact_grounding_tool(spec, fact_vault, strict=True)
            fact_report = {
                "passed": bool(fg.get("passed", fg.get("valid", False))),
                "report_only_leakage": fg.get("report_only_leakage", []),
                "ungrounded_numbers": fg.get("ungrounded_numbers", []),
                "verified_facts_count": len(fact_vault.get("verified_facts") or []),
                "issues": list(fg.get("errors") or []),
            }
        except Exception as exc:
            fact_report = {"passed": False, "issues": [f"FACT_LINTER_ERROR:{exc}"]}
    else:
        verified_facts = spec.get("verified_facts") or []
        quarantined = spec.get("quarantined_folklore_report_only") or []
        numbers = re.findall(r"(?<![A-Za-zÀ-ỹ])\d+(?:[.,]\d+)?(?![A-Za-zÀ-ỹ])", all_narr)
        if len(numbers) < 2:
            fact_issues.append("INSUFFICIENT_GROUNDED_NUMBERS")
        if isinstance(quarantined, list) and quarantined:
            for q in quarantined:
                q_txt = str(q if isinstance(q, str) else q.get("claim", "")).strip().lower()
                if q_txt and len(q_txt) >= 12 and q_txt in all_narr_low:
                    fact_issues.append("REPORT_ONLY_LEAKAGE")
                    break
        fact_report = {
            "passed": len(fact_issues) == 0,
            "numbers_found": len(numbers),
            "verified_facts_count": len(verified_facts) if isinstance(verified_facts, list) else 0,
            "issues": fact_issues,
        }

    # 2. script_cadence_checker
    cadence_issues: list[str] = []
    first_narr = beats[0]["narration"] if beats else ""
    first_sent = re.split(r"[.!?…]", first_narr)[0].strip() if first_narr else ""
    hook_syllables = _count_syllables(first_sent)
    has_opening_pause = bool(re.search(r"\[pause:", first_narr, re.IGNORECASE))
    if _cadence_extract_pauses is not None and first_narr:
        try:
            _p_sec, p_list, _clean = _cadence_extract_pauses(first_narr)
            has_opening_pause = has_opening_pause or bool(p_list)
        except Exception:
            pass
    if has_opening_pause:
        cadence_issues.append("OPENING_SCENE_PAUSE_FORBIDDEN")
    if hook_syllables > 24:
        cadence_issues.append(f"OPENING_HOOK_TOO_LONG:{hook_syllables}syl")

    sentence_syls: list[int] = []
    overlong_sentences = 0
    for b in beats:
        clean_n = re.sub(r"\[pause:[^\]]+\]", "", b["narration"])
        for sent in re.split(r"[.!?…]+", clean_n):
            s = sent.strip()
            if not s:
                continue
            sc = _count_syllables(s)
            if sc > 0:
                sentence_syls.append(sc)
                if sc > 26:
                    overlong_sentences += 1
    if overlong_sentences > max(1, int(len(sentence_syls) * 0.25)):
        cadence_issues.append(f"OVERLONG_SENTENCES:{overlong_sentences}")

    cadence_report = {
        "passed": len(cadence_issues) == 0,
        "hook_syllables": hook_syllables,
        "opening_pause_found": has_opening_pause,
        "overlong_sentences": overlong_sentences,
        "sentence_count": len(sentence_syls),
        "issues": cadence_issues,
    }

    # 3. script_diversity_linter
    div_issues: list[str] = []
    cliches: list[str] = []
    if _diversity_check_cliches is not None and scenes_for_linters:
        try:
            for item in _diversity_check_cliches(scenes_for_linters):
                cliches.append(str(item.get("phrase") or item.get("match") or item))
        except Exception:
            pass
    for pat in AI_CLICHE_PATTERNS:
        for m in re.findall(pat, all_narr, re.IGNORECASE):
            if m.lower() not in [c.lower() for c in cliches]:
                cliches.append(m)
    if cliches:
        div_issues.append(f"AI_CLICHE_PHRASE:{len(cliches)}")

    opener_violations = [op for op in FORBIDDEN_OPENERS if op in first_narr.lower()]
    if opener_violations:
        div_issues.append(f"FORBIDDEN_OPENER:{opener_violations[0]}")

    rhythm_stddev = 0.0
    if _diversity_rhythm_metrics is not None and scenes_for_linters:
        try:
            rm = _diversity_rhythm_metrics(scenes_for_linters)
            rhythm_stddev = float(rm.get("stddev") or rm.get("sentence_length_stddev") or 0.0)
        except Exception:
            pass
    if rhythm_stddev == 0.0 and len(sentence_syls) >= 2:
        rhythm_stddev = round(float(statistics.pstdev(sentence_syls)), 3)
    if len(sentence_syls) >= 4 and rhythm_stddev < 1.8:
        div_issues.append(f"LOW_SENTENCE_RHYTHM_STDDEV:{rhythm_stddev:.2f}")

    intra_reps: list[Any] = []
    if _diversity_check_intra_rep is not None and len(scenes_for_linters) >= 3:
        try:
            intra_reps = list(_diversity_check_intra_rep(scenes_for_linters))
        except Exception:
            intra_reps = []
    if intra_reps:
        div_issues.append(f"INTRA_VIDEO_REPETITION:{len(intra_reps)}")

    diversity_report = {
        "passed": len(div_issues) == 0,
        "cliches_found": cliches,
        "forbidden_openers": opener_violations,
        "sentence_length_stddev": round(rhythm_stddev, 3),
        "intra_video_repetitions": len(intra_reps),
        "issues": div_issues,
    }

    # 4. cta_tone_linter
    cta_issues: list[str] = []
    cta_plan = spec.get("cta_plan") if isinstance(spec.get("cta_plan"), dict) else {}
    bridge_txt = str(cta_plan.get("bridge") or cta_plan.get("channel_bridge") or "").strip()
    close_txt = str(cta_plan.get("close") or "").strip()
    combined_cta_blob = f"{all_narr} {bridge_txt} {close_txt} {spec.get('pinned_comment', '')}"
    stripped_blob = _strip_diacritics_lower(combined_cta_blob)

    banned_cta_found: list[str] = []
    for tok in BANNED_CTA_TOKENS:
        t_norm = _strip_diacritics_lower(tok)
        if re.search(rf"(?<![a-z0-9]){re.escape(t_norm)}(?![a-z0-9])", stripped_blob):
            banned_cta_found.append(tok)
    if banned_cta_found:
        cta_issues.append(f"CTA_BANNED_PHRASE:{','.join(banned_cta_found)}")

    if _lint_cta_tool is not None and cta_plan:
        try:
            lr = _lint_cta_tool(spec)
            for err in lr.get("errors") or []:
                e_str = str(err)
                if e_str not in cta_issues:
                    cta_issues.append(e_str)
        except Exception:
            pass
    else:
        if bridge_txt and _count_syllables(bridge_txt) > 22:
            cta_issues.append("CTA_BRIDGE_EXCEEDS_22_TOKENS")
        if close_txt and _count_syllables(close_txt) > 24:
            cta_issues.append("CTA_CLOSE_EXCEEDS_24_TOKENS")
        if bridge_txt and close_txt and (_count_syllables(bridge_txt) + _count_syllables(close_txt)) > 38:
            cta_issues.append("CTA_COMBINED_EXCEEDS_38_TOKENS")
        if fmt == "short" and not spec.get("parent_long_id"):
            cta_issues.append("SHORT_MISSING_PARENT_LONG_ID")

    cta_report = {
        "passed": len(cta_issues) == 0,
        "banned_phrases_found": banned_cta_found,
        "has_parent_long_id": bool(spec.get("parent_long_id")),
        "bridge_tokens": _count_syllables(bridge_txt),
        "close_tokens": _count_syllables(close_txt),
        "issues": cta_issues,
    }

    all_passed = all(
        r["passed"] for r in (fact_report, cadence_report, diversity_report, cta_report)
    )
    return {
        "all_passed": all_passed,
        "fact_grounding_linter": fact_report,
        "script_cadence_checker": cadence_report,
        "script_diversity_linter": diversity_report,
        "cta_tone_linter": cta_report,
    }


# ---------------------------------------------------------------------------
# V12 5 Dimension Scorers (D1=30, D2=20, D3=20, D4=20, D5=10 -> Total 100)
# ---------------------------------------------------------------------------


def _score_d1_analytical_depth(
    spec: dict[str, Any],
    beats: list[dict[str, Any]],
    fmt: str,
    mode_report: dict[str, Any],
    linter_report: dict[str, Any],
) -> tuple[float, list[str], list[str], dict[str, float]]:
    """D1: Analytical Depth & Historical Mechanics (30 pts)."""
    prescriptions: list[str] = []
    weak_beats: list[str] = []
    if not beats:
        return 0.0, ["[D1] CRITICAL: No beats found in spec."], [], {"m1_mechanics": 0.0, "m2_m6_verdicts": 0.0, "retention_resets": 0.0}

    # Sub-criterion 1 (10 pts): Hidden Mechanics (M1) density
    m1_ratio = float(mode_report["m1_ratio"])
    if not linter_report["fact_grounding_linter"]["passed"] and "REPORT_ONLY_LEAKAGE" in linter_report["fact_grounding_linter"].get("issues", []):
        c1 = 0.0
        prescriptions.append("[D1] Fact grounding leakage detected — M1 hidden mechanics score zeroed.")
    elif m1_ratio >= 0.30:
        c1 = 10.0
    elif m1_ratio >= 0.20:
        c1 = 7.0
        prescriptions.append(f"[D1] M1 Hidden Mechanics ratio is {m1_ratio:.0%} (target >= 30%). Add Fact->Physics->Consequence dissection.")
    elif m1_ratio >= 0.10:
        c1 = 4.0
        prescriptions.append(f"[D1] Low M1 Hidden Mechanics ratio ({m1_ratio:.0%}). Explain physical/tactical causes instead of reciting dates.")
    else:
        c1 = 0.0
        prescriptions.append(f"[D1] M1 Hidden Mechanics ratio {m1_ratio:.0%} < 10%. Rewrite chronological beats into mechanism analysis.")

    # Sub-criterion 2 (10 pts): Sharp Opinionated Verdicts (M2 + M6) & non-textbook hook
    m2_cnt = int(mode_report["m2_count"])
    m6_cnt = int(mode_report["m6_count"])
    first_narr = beats[0]["narration"]
    textbook_open = any(re.match(pat, first_narr, re.IGNORECASE) for pat in TEXTBOOK_DATE_FIRST_PATTERNS)

    if m2_cnt >= 2 and m6_cnt >= 1:
        c2 = 10.0
    elif (m2_cnt >= 1 and m6_cnt >= 2) or (fmt == "short" and m2_cnt >= 1 and m6_cnt >= 1):
        c2 = 8.0 if fmt == "short" else 7.0
        prescriptions.append("[D1] Add a second sharp opinionated strategic verdict (M2) backed by chronicle evidence.")
    elif m2_cnt >= 1 or m6_cnt >= 1:
        c2 = 4.0
        prescriptions.append("[D1] Thesis is too soft. Add explicit M2 strategic verdict + M6 memorable historical closing verdict.")
    else:
        c2 = 0.0
        prescriptions.append("[D1] Zero opinionated analysis (M2/M6). Avoid neutral event summaries.")

    if textbook_open:
        c2 = max(0.0, c2 - 3.0)
        prescriptions.append(f"[D1] Beat {beats[0]['beat_id']} opens with textbook date-first formula; open with paradox/stakes.")
        weak_beats.append(beats[0]["beat_id"])

    # Sub-criterion 3 (10 pts): Retention Reset Quality (M4 counter-question <=16 syl -> Constraint -> Solution)
    # Count distinct retention reset sequences (M4 beat followed within 2 beats by M1/M2 physical/tactical resolution)
    per_beat = mode_report["per_beat"]
    reset_count = 0
    for idx, pb in enumerate(per_beat):
        if "M4" in pb["modes"]:
            window_modes = set()
            for j in range(idx, min(len(per_beat), idx + 3)):
                window_modes.update(per_beat[j]["modes"])
            if "M1" in window_modes or "M2" in window_modes:
                reset_count += 1

    target_resets = 3 if fmt == "long" else 2
    if reset_count >= target_resets:
        c3 = 10.0
    elif reset_count == target_resets - 1 and reset_count >= 1:
        c3 = 7.0
        prescriptions.append(
            f"[D1] Only {reset_count} WHY_NOT->CONSTRAINT->SOLUTION retention reset(s) (target >= {target_resets})."
        )
    elif reset_count >= 1:
        c3 = 4.0
        prescriptions.append(f"[D1] Only {reset_count} retention reset (target >= {target_resets}). Add sharp counter-questions.")
    else:
        c3 = 0.0
        prescriptions.append("[D1] Zero WHY_NOT->CONSTRAINT->SOLUTION retention resets detected. Add M4 counter-questions.")

    total = round(c1 + c2 + c3, 2)
    return total, prescriptions, list(dict.fromkeys(weak_beats)), {
        "m1_mechanics": c1,
        "m2_m6_verdicts": c2,
        "retention_resets": c3,
    }


def _score_d2_transition_pacing(
    spec: dict[str, Any],
    beats: list[dict[str, Any]],
    fmt: str,
) -> tuple[float, list[str], list[str], dict[str, float]]:
    """D2: Transition & Cinematic Pacing (20 pts)."""
    prescriptions: list[str] = []
    weak_beats: list[str] = []
    if len(beats) < 2:
        return 0.0, ["[D2] Too few beats to evaluate transitions and pacing."], [], {"transitions": 0.0, "pacing_arc": 0.0}

    # Sub-criterion 1 (10 pts): Transition diversity & zero-smoke / zero-whip-slide
    valid_palette = VALID_SHORT_TRANSITIONS if fmt == "short" else VALID_LONG_TRANSITIONS
    valid_used: set[str] = set()
    banned_hits: list[str] = []
    for b in beats:
        tr = b["transition"].strip().lower()
        if not tr or tr == "none":
            continue
        if any(bt in tr for bt in BANNED_SMOKE_AND_WHIP_TRANSITIONS):
            banned_hits.append(f"{b['beat_id']}:{tr}")
            weak_beats.append(b["beat_id"])
        elif tr in valid_palette:
            valid_used.add(tr)

    if banned_hits:
        c1 = 0.0
        prescriptions.append(
            f"[D2] Banned smoke/fog/whip-slide transition(s) detected: {banned_hits[:4]}. Replace with hard_cut_j_cut / seam_chain_bridge / map_camera_zoom_match."
        )
    elif len(valid_used) >= 4:
        c1 = 10.0
    elif len(valid_used) == 3:
        c1 = 7.0
        prescriptions.append(f"[D2] 3 transition types used ({sorted(valid_used)}); target >= 4 contextual transitions.")
    elif len(valid_used) == 2:
        c1 = 4.0
        prescriptions.append(f"[D2] Only 2 transition types used ({sorted(valid_used)}); add contextual variety.")
    else:
        c1 = 0.0
        prescriptions.append("[D2] Uniform/missing transitions. Specify >= 4 intentional transition modes.")

    # Sub-criterion 2 (10 pts): Shot duration arc & pacing
    durs = [b["duration_sec"] for b in beats if b["duration_sec"] > 0]
    if not durs:
        c2 = 0.0
        prescriptions.append("[D2] No valid beat durations found.")
    else:
        dur_std = float(statistics.pstdev(durs)) if len(durs) >= 2 else 0.0
        micro_cuts = [b["beat_id"] for b in beats if 0.0 < b["duration_sec"] < 1.8]
        # Check first 15s ASL on Long
        cursor = 0.0
        first15_durs: list[float] = []
        for b in beats:
            if cursor < 15.0:
                first15_durs.append(b["duration_sec"])
            cursor += b["duration_sec"]
        first15_asl = (sum(first15_durs) / len(first15_durs)) if first15_durs else 0.0

        c2 = 10.0
        if fmt == "long" and first15_asl > 3.8:
            c2 -= 4.0
            prescriptions.append(f"[D2] Long 0-15s ASL is {first15_asl:.2f}s (must be <= 3.8s).")
        if fmt == "short" and any(d > 6.8 for d in durs):
            c2 -= 3.0
            prescriptions.append("[D2] Short beat exceeds 6.8s visual pacing ceiling.")
        if dur_std < 0.25 and len(durs) >= 4:
            c2 -= 3.0
            prescriptions.append("[D2] Flat uniform pacing (duration stddev < 0.25s). Sculpt Hook->Setup->Climax->Aftermath arc.")
        if len(micro_cuts) > max(1, int(len(beats) * 0.2)):
            c2 -= 3.0
            prescriptions.append(f"[D2] Excessive micro-cuts (< 1.8s): {micro_cuts[:4]}.")
            weak_beats.extend(micro_cuts[:4])
        c2 = max(0.0, round(c2, 2))

    total = round(c1 + c2, 2)
    return total, prescriptions, list(dict.fromkeys(weak_beats)), {
        "transitions": c1,
        "pacing_arc": c2,
    }


def _score_d3_vn_commentary_linters(
    spec: dict[str, Any],
    beats: list[dict[str, Any]],
    fmt: str,
    mode_report: dict[str, Any],
    linter_report: dict[str, Any],
) -> tuple[float, list[str], list[str], dict[str, float]]:
    """D3: VN 7-Mode Commentary & 4-Linter Compliance (20 pts)."""
    prescriptions: list[str] = []
    weak_beats: list[str] = []
    if not beats:
        return 0.0, ["[D3] No narration beats found."], [], {"diversity_and_modes": 0.0, "cadence_and_cta": 0.0, "sensory_m3": 0.0}

    div = linter_report["script_diversity_linter"]
    cad = linter_report["script_cadence_checker"]
    cta = linter_report["cta_tone_linter"]

    # Sub-criterion 1 (8 pts): 7-Mode Rotation + script_diversity_linter
    distinct_modes = int(mode_report["distinct_modes_count"])
    stddev = float(div["sentence_length_stddev"])
    cliche_cnt = len(div["cliches_found"])
    opener_bad = bool(div["forbidden_openers"])
    intra_cnt = int(div["intra_video_repetitions"])

    if cliche_cnt == 0 and not opener_bad and intra_cnt == 0 and stddev >= 1.8 and distinct_modes >= 4:
        c1 = 8.0
    elif cliche_cnt <= 2 and not opener_bad and distinct_modes >= 3 and stddev >= 1.5:
        c1 = 5.0
        prescriptions.append(
            f"[D3] Diversity/mode gap: modes={distinct_modes}/7 (need >=4), stddev={stddev:.2f} (need >=1.8), cliches={cliche_cnt}."
        )
    elif cliche_cnt <= 4 and distinct_modes >= 2:
        c1 = 3.0
        prescriptions.append(f"[D3] Diversity linter warnings: {div['issues']}.")
    else:
        c1 = 0.0
        prescriptions.append(f"[D3] script_diversity_linter FAIL: {div['issues'] or ['<2 commentary modes']}.")

    # Sub-criterion 2 (7 pts): script_cadence_checker & cta_tone_linter
    c2 = 7.0
    if not cad["passed"]:
        if cad["opening_pause_found"] or cad["hook_syllables"] > 24:
            c2 -= 4.0
            weak_beats.append(beats[0]["beat_id"])
        if cad["overlong_sentences"] > 0:
            c2 -= 2.0
        prescriptions.append(f"[D3] script_cadence_checker issues: {cad['issues']}.")
    if not cta["passed"]:
        if cta["banned_phrases_found"]:
            c2 = 0.0
            prescriptions.append(f"[D3] Banned CTA phrase(s) detected: {cta['banned_phrases_found']}.")
        else:
            c2 = max(0.0, c2 - 2.0)
            prescriptions.append(f"[D3] cta_tone_linter issues: {cta['issues']}.")
    c2 = max(0.0, round(c2, 2))

    # Sub-criterion 3 (5 pts): M3 Sensory Micro-Detail Density
    m3_ratio = float(mode_report["m3_ratio"])
    gen_adj = mode_report["generic_adjective_hits"]
    if m3_ratio >= 0.15 and not gen_adj:
        c3 = 5.0
    elif m3_ratio >= 0.08:
        c3 = 3.0
        prescriptions.append(f"[D3] M3 sensory micro-detail ratio is {m3_ratio:.0%} (target >= 15%, 0 generic adjectives).")
    elif m3_ratio > 0.0:
        c3 = 1.0
        prescriptions.append("[D3] Low M3 sensory detail. Ground moments in sound, smell, temperature, mud, wood, torchlight.")
    else:
        c3 = 0.0
        prescriptions.append("[D3] Zero M3 sensory micro-details detected.")
    if gen_adj:
        c3 = max(0.0, c3 - 1.5)
        prescriptions.append(f"[D3] Remove generic textbook adjectives: {gen_adj[:4]}.")

    total = round(c1 + c2 + c3, 2)
    return total, prescriptions, list(dict.fromkeys(weak_beats)), {
        "diversity_and_modes": c1,
        "cadence_and_cta": c2,
        "sensory_m3": c3,
    }


def _score_d4_visual_coverage_quality(
    spec: dict[str, Any],
    beats: list[dict[str, Any]],
    fmt: str,
    gate_report: dict[str, Any],
) -> tuple[float, list[str], list[str], dict[str, float]]:
    """D4: Visual & Coverage Quality (20 pts)."""
    prescriptions: list[str] = []
    weak_beats: list[str] = []

    era_ctx = " ".join(
        str(spec.get(k) or "") for k in ("dynasty_era", "era", "job_id", "topic", "youtube_title")
    ).strip() or "tran_1288"

    # Sub-criterion 1 (8 pts): Zero-Box Typography & 35mm Anachronism-Free Cinema Purity
    gate_a = gate_report["gates"][V12_GATE_ZERO_BOX_HUD]
    if not gate_a["passed"]:
        c1 = 0.0
        prescriptions.append(f"[D4] ZERO_BOX_HUD_GATE failed: {gate_a['issues']}.")
    else:
        c1 = 8.0
        prompt_beats = [b for b in beats if b["prompt"]]
        if not prompt_beats:
            c1 = 2.0
            prescriptions.append("[D4] No visual prompts present in beats.")
        else:
            anach_beats: list[str] = []
            smoke_beats: list[str] = []
            no_35mm = 0
            for b in prompt_beats:
                pl = b["prompt"].lower()
                if not any(m in pl for m in ("35mm", "kodak", "anamorphic", "chiaroscuro", "cinema")):
                    no_35mm += 1
                if any(s in pl for s in BANNED_PROMPT_SMOKE_TOKENS):
                    smoke_beats.append(b["beat_id"])
                pa = audit_and_sanitize_historical_prompt(b["prompt"], era_ctx, is_thumbnail=False)
                if not pa["passed"]:
                    anach_beats.append(b["beat_id"])
            if anach_beats:
                c1 -= min(4.0, len(anach_beats) * 1.5)
                prescriptions.append(f"[D4] Historical prompt violations in beats: {anach_beats[:4]}.")
                weak_beats.extend(anach_beats[:4])
            if smoke_beats:
                c1 -= min(3.0, len(smoke_beats) * 1.5)
                prescriptions.append(f"[D4] Banned smoke/fog tokens in prompts: {smoke_beats[:4]}.")
                weak_beats.extend(smoke_beats[:4])
            if no_35mm > len(prompt_beats) * 0.3:
                c1 -= 1.5
                prescriptions.append("[D4] Upgrade visual prompts with 35mm Kodak Vision3 500T optical clarity anchors.")
        c1 = max(0.0, round(c1, 2))

    # Sub-criterion 2 (7 pts): Camera Rotation & Tactile Insert Coverage
    gate_d = gate_report["gates"][V12_GATE_LIVE_COVERAGE]
    if not gate_d["passed"]:
        c2 = 0.0
        prescriptions.append(f"[D4] LIVE_COVERAGE_DIVERSITY_GATE failed: {gate_d['issues']}.")
    else:
        shot_counts = gate_d.get("shot_class_counts") or {}
        distinct_non_portrait = sum(1 for k, v in shot_counts.items() if k in NON_PORTRAIT_SHOT_CLASSES and v > 0)
        camera_moves = {b["camera_move"] for b in beats if b["camera_move"] and b["camera_move"] != "none"}
        c2 = 7.0
        if distinct_non_portrait < 3:
            c2 -= 2.0
            prescriptions.append(
                f"[D4] Only {distinct_non_portrait} distinct non-portrait shot classes used; expand across MACRO_PROP/OTS_DIRTY/GROUND_MUD/GODS_EYE/ENV_SENSORY."
            )
        if len(camera_moves) < 3:
            c2 -= 1.5
            prescriptions.append(f"[D4] Only {len(camera_moves)} camera moves; add push_in/pull_back/crane_up/orbit/tracking_alongside.")
        c2 = max(0.0, round(c2, 2))

    # Sub-criterion 3 (5 pts): Color Grade, Film Grain, Packaging & V9 Map Coherence
    c3 = 5.0
    all_prompts_low = " ".join(b["prompt"].lower() for b in beats)
    style_blob = f"{spec.get('visual_style_lock', '')} {spec.get('color_grade', '')} {all_prompts_low}".lower()
    if "kodak" not in style_blob and "500t" not in style_blob and "35mm" not in style_blob:
        c3 -= 1.5
        prescriptions.append("[D4] Lock unified Kodak Vision3 500T LUT + film grain across live clips & maps.")

    yt_title = str(spec.get("youtube_title") or "").strip()
    if not yt_title or len(yt_title) > 55 or any(yt_title.startswith(p) for p in FORBIDDEN_TITLE_PREFIXES):
        c3 -= 1.5
        prescriptions.append("[D4] Ensure youtube_title is <= 55 chars with no P1/Tập/Phần prefix.")

    thumb = spec.get("thumbnail_spec")
    if isinstance(thumb, dict):
        t_txt = str(thumb.get("text_prompt") or thumb.get("hook_text_vi") or "").strip()
        wc = _word_count(t_txt)
        if wc < 2 or wc > 4:
            c3 -= 1.0
            prescriptions.append(f"[D4] Thumbnail Flow-native text should be 2-4 uppercase words (got '{t_txt}').")
    else:
        c3 -= 1.0
        prescriptions.append("[D4] Missing Flow-native thumbnail_spec (2-4 uppercase words).")

    gate_b = gate_report["gates"][V12_GATE_SLOW_GIANT_MAP]
    if not gate_b["passed"]:
        c3 = max(0.0, c3 - 2.0)
        prescriptions.append(f"[D4] SLOW_GIANT_MAP_V9_GATE failed: {gate_b['issues']}.")
    c3 = max(0.0, round(c3, 2))

    total = round(c1 + c2 + c3, 2)
    return total, prescriptions, list(dict.fromkeys(weak_beats)), {
        "zero_box_and_35mm": c1,
        "coverage_and_rotation": c2,
        "grade_and_packaging": c3,
    }


def _score_d5_historical_grounding(
    spec: dict[str, Any],
    beats: list[dict[str, Any]],
    fmt: str,
    mode_report: dict[str, Any],
    linter_report: dict[str, Any],
) -> tuple[float, list[str], list[str], dict[str, float]]:
    """D5: Historical Grounding & Source Authority (10 pts)."""
    prescriptions: list[str] = []
    weak_beats: list[str] = []
    fg = linter_report["fact_grounding_linter"]
    all_narr_low = " ".join(b["narration"] for b in beats).lower()

    # Sub-criterion 1 (7 pts): Fact Vault Depth & Zero Leakage
    numbers = re.findall(r"(?<![A-Za-zÀ-ỹ])\d+(?:[.,]\d+)?(?![A-Za-zÀ-ỹ])", all_narr_low)
    verified_cnt = int(fg.get("verified_facts_count") or 0)
    primary_sources = spec.get("primary_sources") or []
    m5_cnt = int(mode_report["m5_count"])

    if not fg["passed"]:
        c1 = 0.0
        prescriptions.append(f"[D5] fact_grounding_linter FAIL: {fg['issues']}.")
    else:
        c1 = 7.0
        if len(numbers) < 3:
            c1 -= 2.0
            prescriptions.append(f"[D5] Only {len(numbers)} concrete historical numbers in narration (target >= 3).")
        if verified_cnt == 0 and not primary_sources:
            c1 -= 2.0
            prescriptions.append("[D5] Add primary_sources / verified_facts grounding metadata.")
        if m5_cnt == 0 and fmt == "long":
            c1 -= 1.0
            prescriptions.append("[D5] Add at least 1 M5 Vietnam micro-bridge converting historical scale into modern km/kg/hours.")
        c1 = max(0.0, round(c1, 2))

    # Sub-criterion 2 (3 pts): Primary Chronicle Authority Display (Tier-A chronicles & Dó-paper plates)
    quotes = spec.get("chronicle_quotes") or spec.get("primary_chronicle_quotes") or []
    sources_blob = " ".join(str(s) for s in primary_sources).lower() if isinstance(primary_sources, list) else ""
    quotes_blob = " ".join(
        f"{q.get('source', '')} {q.get('quote_vi', '')} {q.get('style', '')}"
        for q in quotes
        if isinstance(q, dict)
    ).lower()
    combined_chronicle = f"{all_narr_low} {sources_blob} {quotes_blob}"
    has_tier_a = any(cm in combined_chronicle for cm in CHRONICLE_MARKERS)

    if has_tier_a and (len(quotes) >= 1 or fmt == "short"):
        c2 = 3.0
    elif has_tier_a:
        c2 = 2.0
        prescriptions.append("[D5] Add >= 1 aged Dó-paper primary chronicle quote plate (chronicle_quotes) on Long episodes.")
    elif len(quotes) >= 1:
        c2 = 1.5
        prescriptions.append("[D5] Cite named Tier-A chronicle (e.g. 'Đại Việt Sử Ký Toàn Thư', 'Minh Thực Lục').")
    else:
        c2 = 0.0
        prescriptions.append("[D5] Zero primary chronicle authority citations or provenance plates found.")

    total = round(c1 + c2, 2)
    return total, prescriptions, weak_beats, {
        "fact_vault_grounding": c1,
        "chronicle_authority": c2,
    }


# ---------------------------------------------------------------------------
# Channel Benchmark Comparison
# ---------------------------------------------------------------------------


def compare_against_channel_benchmarks(
    dimension_scores: dict[str, dict[str, Any]],
    effective_total: float,
    raw_total: float,
) -> dict[str, Any]:
    """Compare episode V12 scores against Fern, Operations Room, Johnny Harris, Epic History TV, CLD Studio, Battlecry."""
    comparisons: dict[str, dict[str, Any]] = {}
    channels_beaten: list[str] = []
    channels_ahead: list[str] = []

    for name, bench in CHANNEL_BENCHMARKS.items():
        dim_deltas: dict[str, float] = {}
        for dim_key, bench_pts in bench["scores"].items():
            ep_pts = float(dimension_scores.get(dim_key, {}).get("score", 0.0))
            dim_deltas[dim_key] = round(ep_pts - float(bench_pts), 2)
        delta_effective = round(effective_total - float(bench["total"]), 2)
        delta_raw = round(raw_total - float(bench["total"]), 2)
        beats_channel = effective_total >= float(bench["total"])
        if beats_channel:
            channels_beaten.append(name)
        else:
            channels_ahead.append(name)
        comparisons[name] = {
            "channel": name,
            "tier": bench["tier"],
            "benchmark_total": bench["total"],
            "episode_effective_total": effective_total,
            "episode_raw_total": raw_total,
            "delta_vs_benchmark": delta_effective,
            "raw_delta_vs_benchmark": delta_raw,
            "beats_channel": beats_channel,
            "dimension_deltas": dim_deltas,
            "signature_strengths": bench["signature_strengths"],
            "v12_edge_target": bench["v12_edge_target"],
        }

    closest = min(
        CHANNEL_BENCHMARKS.items(),
        key=lambda kv: abs(float(kv[1]["total"]) - effective_total),
    )[0]

    return {
        "channels_evaluated": list(CHANNEL_BENCHMARKS.keys()),
        "channels_beaten": channels_beaten,
        "channels_ahead": channels_ahead,
        "closest_benchmark": closest,
        "v12_masterpiece_gap": round(max(0.0, GRADE_MASTERPIECE - effective_total), 2),
        "per_channel": comparisons,
    }


def _resolve_grade(total: float, *, auto_fail_triggered: bool) -> tuple[str, str]:
    if auto_fail_triggered:
        return "AUTO_FAIL", "Return to production immediately. One or more V12 Hard Auto-Fail Gates triggered (0/100)."
    for floor, grade_name, action in GRADE_TABLE:
        if total >= floor:
            return grade_name, action
    return "REJECT_FAIL", "Return to production."


# ---------------------------------------------------------------------------
# Main Evaluator API
# ---------------------------------------------------------------------------


def evaluate_spec(
    spec: dict[str, Any],
    *,
    spec_path: str | Path | None = None,
    video_path: str | Path | None = None,
    frame_paths: list[str | Path] | None = None,
    map_video_paths: list[str | Path] | None = None,
    map_frame_paths: list[str | Path] | None = None,
    fact_vault: dict[str, Any] | None = None,
    enforce_auto_fail: bool = True,
) -> dict[str, Any]:
    """Evaluate a Short or Long spec (plus optional rendered media) against the V12 100-Point Rubric."""
    fmt = _detect_format(spec)
    format_profile = "long_16x9" if fmt == "long" else "short_9x16"
    beats = _extract_all_narration(spec, fmt)
    job_id = str(spec.get("job_id") or spec.get("topic") or "unknown")

    # Step 1: Run all 4 V12 Hard Auto-Fail Gates FIRST
    gate_report = audit_v12_hard_gates(
        spec=spec,
        format_profile=format_profile,
        frame_paths=list(frame_paths) if frame_paths else None,
        video_path=video_path,
        map_video_paths=list(map_video_paths) if map_video_paths else None,
        map_frame_paths=list(map_frame_paths) if map_frame_paths else None,
    )
    auto_fail_triggered = bool(enforce_auto_fail and gate_report["auto_fail_triggered"])

    # Step 2: Classify 7 VN Commentary Modes & run 4-Linter compliance checks
    mode_report = classify_vn_commentary_modes(beats)
    linter_report = run_four_linter_checks(spec, beats, fmt, fact_vault=fact_vault)

    # Step 3: Score all 5 V12 Rubric Dimensions (D1..D5 = 100 pts)
    d1_score, d1_rx, d1_weak, d1_sub = _score_d1_analytical_depth(spec, beats, fmt, mode_report, linter_report)
    d2_score, d2_rx, d2_weak, d2_sub = _score_d2_transition_pacing(spec, beats, fmt)
    d3_score, d3_rx, d3_weak, d3_sub = _score_d3_vn_commentary_linters(spec, beats, fmt, mode_report, linter_report)
    d4_score, d4_rx, d4_weak, d4_sub = _score_d4_visual_coverage_quality(spec, beats, fmt, gate_report)
    d5_score, d5_rx, d5_weak, d5_sub = _score_d5_historical_grounding(spec, beats, fmt, mode_report, linter_report)

    raw_dims = (
        ("D1_analytical_depth", d1_score, d1_rx, d1_weak, d1_sub),
        ("D2_transition_pacing", d2_score, d2_rx, d2_weak, d2_sub),
        ("D3_vn_commentary_linters", d3_score, d3_rx, d3_weak, d3_sub),
        ("D4_visual_coverage_quality", d4_score, d4_rx, d4_weak, d4_sub),
        ("D5_historical_grounding", d5_score, d5_rx, d5_weak, d5_sub),
    )

    dimension_scores: dict[str, dict[str, Any]] = {}
    all_prescriptions: list[str] = []
    all_weak_beats: list[str] = []
    raw_total = 0.0

    if auto_fail_triggered:
        for gid in gate_report["failed_gates"]:
            g_issues = gate_report["gates"][gid].get("issues", [])
            all_prescriptions.append(f"[AUTO-FAIL 0/100] {gid} failed: {', '.join(g_issues)}")

    for dim_key, score_val, rx_list, weak_list, sub_scores in raw_dims:
        meta = RUBRIC_DIMENSIONS[dim_key]
        clamped = round(max(0.0, min(float(meta["max"]), float(score_val))), 2)
        raw_total += clamped
        dimension_scores[dim_key] = {
            "code": meta["code"],
            "score": clamped,
            "max": meta["max"],
            "label": meta["label"],
            "sub_scores": sub_scores,
            "prescriptions": rx_list,
            "weak_beat_ids": weak_list,
        }
        all_prescriptions.extend(rx_list)
        all_weak_beats.extend(weak_list)

    raw_total = round(raw_total, 2)
    effective_total = 0.0 if auto_fail_triggered else raw_total
    grade, grade_action = _resolve_grade(effective_total, auto_fail_triggered=auto_fail_triggered)

    channel_comparison = compare_against_channel_benchmarks(dimension_scores, effective_total, raw_total)

    dedup_weak = list(dict.fromkeys(all_weak_beats))
    return {
        "rubric_version": RUBRIC_VERSION,
        "spec_path": str(spec_path) if spec_path else None,
        "video_path": str(video_path) if video_path else None,
        "job_id": job_id,
        "format": fmt,
        "format_profile": format_profile,
        "youtube_title": str(spec.get("youtube_title") or ""),
        "beat_count": len(beats),
        "auto_fail_triggered": auto_fail_triggered,
        "failed_auto_fail_gates": gate_report["failed_gates"],
        "auto_fail_gates": gate_report["gates"],
        "raw_pre_gate_score": raw_total,
        "total_score": effective_total,
        "grade": grade,
        "grade_action": grade_action,
        "dimension_scores": dimension_scores,
        "vn_commentary_modes": mode_report,
        "linter_compliance": linter_report,
        "channel_benchmarks": channel_comparison,
        "prescriptions": all_prescriptions,
        "weak_beat_ids": dedup_weak,
    }


def evaluate_spec_file(
    path: str | Path,
    *,
    video_path: str | Path | None = None,
    frame_paths: list[str | Path] | None = None,
    map_video_paths: list[str | Path] | None = None,
    map_frame_paths: list[str | Path] | None = None,
    fact_vault_path: str | Path | None = None,
    enforce_auto_fail: bool = True,
) -> dict[str, Any]:
    """Load and evaluate a spec JSON file (auto-discovering sibling fact_vault.json if present)."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Spec file not found: {p}")
    spec = json.loads(p.read_text(encoding="utf-8"))

    vault: dict[str, Any] | None = None
    if fact_vault_path is not None:
        vp = Path(fact_vault_path)
        if vp.is_file():
            vault = json.loads(vp.read_text(encoding="utf-8"))
    elif (p.parent / "fact_vault.json").is_file():
        vault = json.loads((p.parent / "fact_vault.json").read_text(encoding="utf-8"))

    return evaluate_spec(
        spec,
        spec_path=p,
        video_path=video_path,
        frame_paths=frame_paths,
        map_video_paths=map_video_paths,
        map_frame_paths=map_frame_paths,
        fact_vault=vault,
        enforce_auto_fail=enforce_auto_fail,
    )


# ---------------------------------------------------------------------------
# Audit: Discover and evaluate all specs under sys/runs/
# ---------------------------------------------------------------------------


def discover_all_specs(runs_dir: Path | None = None) -> list[Path]:
    """Find all short_spec.json and long_spec.json files under sys/runs/."""
    if runs_dir is None:
        runs_dir = SYS_DIR / "runs"
    specs: list[Path] = []
    if not runs_dir.is_dir():
        return specs
    for dirpath in sorted(runs_dir.iterdir()):
        if not dirpath.is_dir():
            continue
        for name in ("short_spec.json", "long_spec.json"):
            candidate = dirpath / name
            if candidate.is_file():
                specs.append(candidate)
    return specs


def run_baseline_audit(
    runs_dir: Path | None = None,
    output_path: Path | None = None,
) -> dict[str, Any]:
    """Evaluate all discovered specs under V12 rubric and save audit report JSON."""
    specs = discover_all_specs(runs_dir)
    results: list[dict[str, Any]] = []
    total_sum = 0.0

    for sp in specs:
        try:
            result = evaluate_spec_file(sp)
            results.append(result)
            total_sum += float(result["total_score"])
        except Exception as exc:
            results.append(
                {
                    "spec_path": str(sp),
                    "job_id": "ERROR",
                    "format": "unknown",
                    "youtube_title": "",
                    "beat_count": 0,
                    "total_score": 0.0,
                    "grade": "ERROR",
                    "error": str(exc),
                    "dimension_scores": {},
                    "prescriptions": [f"ERROR: {exc}"],
                    "weak_beat_ids": [],
                }
            )

    avg_score = round(total_sum / max(1, len(results)), 2)
    grade_dist: dict[str, int] = {}
    for r in results:
        g = str(r.get("grade") or "UNKNOWN")
        grade_dist[g] = grade_dist.get(g, 0) + 1

    summary = {
        "engine_version": "V12_MASTERPIECE_RUBRIC_EVALUATOR",
        "rubric_version": RUBRIC_VERSION,
        "total_specs_evaluated": len(results),
        "average_score": avg_score,
        "auto_fail_count": sum(1 for r in results if r.get("auto_fail_triggered")),
        "grade_distribution": grade_dist,
        "results": results,
    }

    if output_path is None:
        output_path = SYS_DIR / "channels" / "su_ke_lai" / "v12_cinema_research" / "v12_rubric_audit.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _print_result(result: dict[str, Any]) -> None:
    emoji = {
        "V12_MASTERPIECE": "🏆",
        "PRESTIGE": "🥇",
        "SOLID": "✅",
        "PASSABLE": "⚠️",
        "REWORK": "🔧",
        "REJECT_FAIL": "❌",
        "AUTO_FAIL": "🚫",
    }.get(result["grade"], "❌")
    print(f"\n{'=' * 76}")
    print(
        f"  {emoji} {result['grade']}  |  Score: {result['total_score']}/100 "
        f"(raw: {result.get('raw_pre_gate_score', result['total_score'])})  |  Format: {result['format']}"
    )
    if result.get("youtube_title"):
        print(f"  Title: {result['youtube_title']}")
    if result.get("auto_fail_triggered"):
        print(f"  AUTO-FAIL GATES: {', '.join(result['failed_auto_fail_gates'])}")
    print(f"{'=' * 76}")

    for _dim_key, dim in result.get("dimension_scores", {}).items():
        bar_len = 20
        filled = round(dim["score"] / max(1, dim["max"]) * bar_len)
        bar = "█" * filled + "░" * (bar_len - filled)
        print(f"  [{dim['code']}] {bar} {dim['score']:5.1f}/{dim['max']:2d}  {dim['label']}")
        for rx in dim.get("prescriptions", []):
            print(f"       ↳ {rx}")

    cb = result.get("channel_benchmarks") or {}
    if cb.get("per_channel"):
        print("\n  Channel Benchmark Comparison:")
        for cname, cdata in cb["per_channel"].items():
            sign = "+" if cdata["delta_vs_benchmark"] >= 0 else ""
            status = "BEAT" if cdata["beats_channel"] else "LAG "
            print(
                f"    - {cname:16s} ({cdata['benchmark_total']:4.1f}/100): "
                f"{status} ({sign}{cdata['delta_vs_benchmark']:.1f})"
            )
    print()


def main() -> None:
    parser = argparse.ArgumentParser(description="V12 Masterpiece Benchmark Rubric Evaluator (100pt + 4 Auto-Fail Gates)")
    parser.add_argument("--spec", type=str, help="Path to spec JSON file")
    parser.add_argument("--video", type=str, default=None, help="Optional rendered MP4 path for Gate A/C inspection")
    parser.add_argument("--frames", nargs="*", default=None, help="Optional rendered frame PNG/JPG paths")
    parser.add_argument("--fact-vault", type=str, default=None, help="Optional fact_vault.json path")
    parser.add_argument("--audit-all", action="store_true", help="Audit all discovered specs under sys/runs/")
    parser.add_argument("--json", action="store_true", help="Output raw JSON")
    parser.add_argument("--output", type=str, default=None, help="Output JSON path for --audit-all")
    args = parser.parse_args()

    if args.spec:
        result = evaluate_spec_file(
            args.spec,
            video_path=args.video,
            frame_paths=args.frames,
            fact_vault_path=args.fact_vault,
        )
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            _print_result(result)
    elif args.audit_all:
        summary = run_baseline_audit(output_path=Path(args.output) if args.output else None)
        if args.json:
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        else:
            print(
                f"\nV12 AUDIT: {summary['total_specs_evaluated']} specs | "
                f"Avg: {summary['average_score']}/100 | Auto-Fails: {summary['auto_fail_count']}"
            )
            for r in summary["results"]:
                _print_result(r)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
