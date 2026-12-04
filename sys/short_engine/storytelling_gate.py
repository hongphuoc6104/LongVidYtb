"""Anti-Monotone Storytelling Cadence Gate for Short Specs (`sys/short_engine/storytelling_gate.py`).

Enforces 4 international documentary storytelling laws to prevent flat, textbook-like AI narration:
1. No dry chronological/textbook opener at B00 ("Vào năm ...", "Trong lịch sử ...").
2. Sawtooth Sentence Music (Gary Provost): non-uniform beat/clause lengths (`stddev >= 2.8`
   or at least 1 crisp <=7-word punch sentence/clause).
3. But/Therefore causal pivot (Trey Parker): forbids flat additive chains (`Sau đó / Tiếp theo / Và rồi`)
   and requires strong causal/reversal pivots (`Nhưng / Thế nhưng / Chính vì vậy / But / Yet / Therefore`).
4. Expressive prosody diversity: at least 3 distinct `delivery_mode` values across the Short.
"""
from __future__ import annotations

import math
import re
from typing import Any

_TEXTBOOK_OPEN_RE = re.compile(
    r"^\s*(?:vào\s+năm\s+\d+|năm\s+(?:1?\d{3}|\d{3})\b|trong\s+lịch\s+sử\b|"
    r"in\s+the\s+year\s+\d{3,4}\b|throughout\s+history\b)",
    re.IGNORECASE,
)

_ADDITIVE_CHAIN_RE = re.compile(
    r"^(?:sau\s+đó|tiếp\s+theo|kế\s+tiếp|và\s+rồi|then|next|after\s+that)\b",
    re.IGNORECASE,
)

_PIVOT_TOKEN_RE = re.compile(
    r"\b(?:nhưng|thế\s+nhưng|trớ\s+trêu|chỉ\s+cần|đó\s+là\s+lúc|chính\s+vì\s+vậy|"
    r"vì\s+vậy|ngược\s+lại|tuy\s+nhiên|sai\s+lầm|trật\s+nhịp|"
    r"but|yet|however|instead|therefore|because|meanwhile)\b",
    re.IGNORECASE,
)


def _strip_pause_tags(text: str) -> str:
    return re.sub(r"\[pause:[^\]]+\]", " ", str(text or "")).strip()


def _split_sentences_and_clauses(text: str) -> list[str]:
    cleaned = _strip_pause_tags(text)
    parts = [p.strip() for p in re.split(r"[.!?…—–]+", cleaned) if p.strip()]
    return parts


def audit_short_storytelling_cadence(
    short_spec: dict[str, Any],
    *,
    min_delivery_modes: int = 3,
    min_stddev_words: float = 2.6,
) -> dict[str, Any]:
    """Audit a Short spec against anti-monotone storytelling cadence rules."""
    beats = list(short_spec.get("beats") or [])
    errors: list[str] = []
    warnings: list[str] = []
    if not beats:
        return {"passed": False, "errors": ["EMPTY_BEATS"], "warnings": [], "metrics": {}}

    b0_text = _strip_pause_tags(str(beats[0].get("tts_text") or beats[0].get("display_text") or ""))
    if _TEXTBOOK_OPEN_RE.search(b0_text):
        errors.append(f"TEXTBOOK_CHRONICLE_OPENER_AT_B00: {b0_text[:60]!r}")

    sentence_word_counts: list[int] = []
    additive_starts = 0
    pivot_hits = 0
    delivery_modes: set[str] = set()

    for b in beats:
        dmode = str(b.get("delivery_mode") or "").strip()
        if dmode:
            delivery_modes.add(dmode)
        raw_txt = str(b.get("tts_text") or b.get("display_text") or "")
        for sent in _split_sentences_and_clauses(raw_txt):
            wc = len(sent.split())
            if wc > 0:
                sentence_word_counts.append(wc)
            if _ADDITIVE_CHAIN_RE.search(sent):
                additive_starts += 1
            if _PIVOT_TOKEN_RE.search(sent):
                pivot_hits += 1

    short_punch_count = sum(1 for c in sentence_word_counts if c <= 7)
    if sentence_word_counts:
        mean_wc = sum(sentence_word_counts) / float(len(sentence_word_counts))
        var_wc = sum((c - mean_wc) ** 2 for c in sentence_word_counts) / float(len(sentence_word_counts))
        std_wc = math.sqrt(var_wc)
    else:
        mean_wc = 0.0
        std_wc = 0.0

    if std_wc < min_stddev_words and short_punch_count < 1:
        errors.append(
            f"MONOTONE_SENTENCE_LENGTH: std={std_wc:.2f}<{min_stddev_words:.2f}, short_punch_sentences={short_punch_count}"
        )

    if additive_starts >= 2:
        errors.append(f"ADDITIVE_TEXTBOOK_CHAIN: {additive_starts} sentences start with 'Sau đó/Tiếp theo/Then'")

    if len(beats) >= 6 and pivot_hits < 1:
        errors.append("MISSING_CAUSAL_BUT_THEREFORE_PIVOT: zero 'Nhưng/Vì vậy/But/Therefore' tension turns")

    if len(beats) >= 6 and len(delivery_modes) < min_delivery_modes:
        errors.append(
            f"FLAT_DELIVERY_PROSODY: only {len(delivery_modes)} distinct delivery_modes (need >= {min_delivery_modes})"
        )

    if short_punch_count == 0 and len(beats) >= 8:
        warnings.append("NO_ULTRA_SHORT_PUNCH_SENTENCE_LE_7_WORDS")

    return {
        "passed": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "metrics": {
            "sentence_count": len(sentence_word_counts),
            "mean_words": round(mean_wc, 2),
            "stddev_words": round(std_wc, 2),
            "short_punch_count": short_punch_count,
            "additive_starts": additive_starts,
            "pivot_hits": pivot_hits,
            "distinct_delivery_modes": sorted(delivery_modes),
        },
    }
