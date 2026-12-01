"""Tests for Subtle Organic CTA & Channel-Soul Rotation Engine."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from content.subtle_cta_rotator import (
    CTA_CATEGORIES,
    DEFAULT_MIN_GAP,
    LONG_CLOSE_MAX_SYLLABLES,
    LONG_CLOSE_MIN_SYLLABLES,
    LONG_CLOSE_VARIANTS,
    LONG_MID_MAX_SYLLABLES,
    LONG_MID_MIN_SYLLABLES,
    LONG_MID_VARIANTS,
    SHORT_PAIR_VARIANTS,
    select_cta,
    validate_cta_selection,
    validate_variant_bank,
)
from tools.cta_tone_linter import (
    DEFAULT_BANNED_CTA_PHRASES,
    MAX_BRIDGE_SYLLABLES,
    MAX_CLOSE_SYLLABLES,
    MAX_SHORT_OUTRO_SYLLABLES,
    count_syllables_whitespace,
    lint_cta,
)
from tools.script_cadence_checker import SceneCadenceReport


def test_variant_bank_minimum_counts_and_uniqueness():
    assert len(LONG_CLOSE_VARIANTS) >= 40
    assert len(LONG_MID_VARIANTS) >= 20
    assert len(SHORT_PAIR_VARIANTS) >= 40

    assert len({v.variant_id for v in LONG_CLOSE_VARIANTS}) == len(LONG_CLOSE_VARIANTS)
    assert len({v.variant_id for v in LONG_MID_VARIANTS}) == len(LONG_MID_VARIANTS)
    assert len({v.variant_id for v in SHORT_PAIR_VARIANTS}) == len(SHORT_PAIR_VARIANTS)

    assert len({v.close.strip().lower() for v in LONG_CLOSE_VARIANTS}) == len(LONG_CLOSE_VARIANTS)
    assert len({v.mid_cta.strip().lower() for v in LONG_MID_VARIANTS}) == len(LONG_MID_VARIANTS)
    assert len({(v.bridge.strip().lower(), v.close.strip().lower()) for v in SHORT_PAIR_VARIANTS}) == len(
        SHORT_PAIR_VARIANTS
    )


def test_all_variants_pass_lint_syllables_tts_and_cadence():
    errors = validate_variant_bank()
    assert errors == [], f"Variant bank validation failed: {errors}"

    for v in LONG_CLOSE_VARIANTS:
        syl = count_syllables_whitespace(v.close)
        assert LONG_CLOSE_MIN_SYLLABLES <= syl <= LONG_CLOSE_MAX_SYLLABLES, f"{v.variant_id}: {syl} syl"
        assert not re.search(r"[\d%/]", v.close)
        rep = SceneCadenceReport(
            "SC99", duration=syl / 4.0 + 1.0, narration=v.close, is_last=False, lang="vi", max_clause_syllables=18
        )
        assert not [w for w in rep.warnings if "BREATHLESS" in w or "UNNATURAL" in w], rep.warnings

    for v in LONG_MID_VARIANTS:
        syl = count_syllables_whitespace(v.mid_cta)
        assert LONG_MID_MIN_SYLLABLES <= syl <= LONG_MID_MAX_SYLLABLES, f"{v.variant_id}: {syl} syl"
        assert not re.search(r"[\d%/]", v.mid_cta)

    for v in SHORT_PAIR_VARIANTS:
        b_syl = count_syllables_whitespace(v.bridge)
        c_syl = count_syllables_whitespace(v.close)
        assert b_syl <= MAX_BRIDGE_SYLLABLES, f"{v.variant_id} bridge={b_syl}"
        assert c_syl <= MAX_CLOSE_SYLLABLES, f"{v.variant_id} close={c_syl}"
        assert b_syl + c_syl <= MAX_SHORT_OUTRO_SYLLABLES, f"{v.variant_id} sum={b_syl + c_syl}"
        assert not re.search(r"[\d%/]", f"{v.bridge} {v.close}")


@pytest.mark.parametrize(
    ("channel_id", "format_profile"),
    [
        ("su_ke_lai", "short_9x16"),
        ("su_ke_lai", "long_16x9"),
        ("ban_do_quyen_luc", "short_9x16"),
        ("ban_do_quyen_luc", "long_16x9"),
        ("nao_luoi", "short_9x16"),
        ("nao_luoi", "long_16x9"),
    ],
)
def test_rotation_36_plus_episodes_zero_repeats_and_alternating_categories(
    tmp_path: Path, channel_id: str, format_profile: str
):
    ledger_path = tmp_path / "cta_rotation_ledger.json"
    selections = []
    for idx in range(DEFAULT_MIN_GAP + 2):
        sel = select_cta(
            channel_id=channel_id,
            format_profile=format_profile,
            episode_id=f"{channel_id}_{format_profile}_{idx:02d}",
            ledger_path=ledger_path,
            min_gap=DEFAULT_MIN_GAP,
        )
        selections.append(sel)

    # First 36 consecutive episodes must have zero repeated variants and zero repeated close texts
    window_36 = selections[:DEFAULT_MIN_GAP]
    assert len({s["variant_id"] for s in window_36}) == DEFAULT_MIN_GAP
    assert len({s["close"] for s in window_36}) == DEFAULT_MIN_GAP

    # Zero adjacent category repeats across all 38 episodes, and all 5 categories exercised
    categories = [s["category"] for s in selections]
    for prev, curr in zip(categories, categories[1:], strict=False):
        assert prev != curr
    assert set(categories) == set(CTA_CATEGORIES)

    # Check every selection passes lint_cta directly
    for sel in selections:
        assert validate_cta_selection(sel) == []
        if format_profile == "short_9x16":
            brief = {
                "format_profile": "short_9x16",
                "parent_long_id": "parent-long-01",
                "cta_plan": sel["cta_plan"],
            }
            content = {
                "scenes": [
                    {"id": "SC01", "narration": "Mở đầu ngắn gọn."},
                    {"id": "SC02", "narration": f"Kết lại vấn đề. {sel['close']} {sel['bridge']}"},
                ]
            }
            assert lint_cta(brief, content, timings={"total_duration": 54.0, "close_start": 47.0, "bridge_start": 50.0}) == []
        else:
            brief = {"format_profile": "long_16x9", "cta_plan": sel["cta_plan"]}
            content = {
                "scenes": [
                    {"id": "SC01", "narration": "Mở đầu bằng bối cảnh rõ ràng."},
                    {"id": "SC02", "narration": f"Điểm chuyển mạch quan trọng. {sel['mid_cta']}"},
                    {"id": "SC03", "narration": f"{sel['close']} Câu hỏi mở cho tập sau."},
                ]
            }
            assert lint_cta(
                brief, content, timings={"total_duration": 900.0, "mid_cta_start": 370.0, "close_start": 880.0}
            ) == []

    # Verify ledger persisted cleanly on disk & idempotent lookup works
    persisted = json.loads(ledger_path.read_text(encoding="utf-8"))
    assert len(persisted["entries"]) == DEFAULT_MIN_GAP + 2
    again = select_cta(
        channel_id=channel_id,
        format_profile=format_profile,
        episode_id=f"{channel_id}_{format_profile}_00",
        ledger_path=ledger_path,
    )
    assert again["variant_id"] == selections[0]["variant_id"]
    assert len(json.loads(ledger_path.read_text(encoding="utf-8"))["entries"]) == DEFAULT_MIN_GAP + 2


def test_validation_rejects_banned_phrases_and_digits():
    for phrase in (*DEFAULT_BANNED_CTA_PHRASES, "video đến đây là hết"):
        bad = {
            "format_profile": "long_16x9",
            "category": "WARM_APPRECIATION",
            "close": f"Cảm ơn bạn rất nhiều, {phrase} nhé các bạn ơi.",
            "close_tts": f"Cảm ơn bạn rất nhiều, {phrase} nhé các bạn ơi.",
            "mid_cta": None,
        }
        errs = validate_cta_selection(bad)
        assert errs, f"Expected banned phrase rejection for {phrase!r}"

    digit_bad = {
        "format_profile": "short_9x16",
        "category": "SAVE_BOOKMARK",
        "bridge": "Xem bản đầy đủ trên Sử Kể Lại.",
        "bridge_tts": "Xem bản đầy đủ trên Sử Kể Lại.",
        "close": "Lưu lại 100% chi tiết này nhé bạn.",
        "close_tts": "Lưu lại 100% chi tiết này nhé bạn.",
        "mid_cta": None,
    }
    errs = validate_cta_selection(digit_bad)
    assert any("digits or forbidden symbol" in e for e in errs)
