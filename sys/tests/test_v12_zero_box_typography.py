"""Pixel-level Zero-Box Cinema Typography, Spoken-VN Numeral Normalizer & Map Safe-Zone Subtitle tests."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw
from scipy.ndimage import binary_dilation
from short_engine import SYS_DIR
from short_engine.audio_epic import _parse_ass_ts, slice_ass_for_window
from short_engine.render_single_pass import (
    ZERO_BOX_GOLD_RGBA,
    ZERO_BOX_WHITE_RGBA,
    _trim_dateline_words,
    build_hud_stamps,
    has_dark_box_background,
    is_subtitle_muted_beat,
    render_ai_disclosure_pill_png,
    render_chronicle_stamp_png,
    render_heroic_banner_png,
    render_prestige_dateline_png,
    render_v7_hook_headline_png,
    render_v7_stat_versus_png,
    resolve_subtitle_mute_windows,
    sanitize_v12_ass_subtitles,
)
from short_engine.vn_phrase_grouper import (
    MAX_V12_SUBTITLE_WORDS,
    V12_ASS_GOLD_TAG,
    V12_ASS_WHITE_TAG,
    group_words_into_vn_phrases,
    normalize_spoken_vn_numbers,
    normalize_word_tokens_vn_numbers,
    write_v12_clean_cinema_ass_2k,
)


def _assert_pixel_level_zero_box_alpha(img: Image.Image, label: str) -> None:
    """Prove RGBA overlay has 100% transparent borders, zero dark slab background, and alpha confined to glyphs + Gaussian halo."""
    assert img.mode == "RGBA", f"{label}: expected RGBA"
    rgba = np.asarray(img, dtype=np.float32)
    alpha = rgba[:, :, 3]
    luma = 0.2126 * rgba[:, :, 0] + 0.7152 * rgba[:, :, 1] + 0.0722 * rgba[:, :, 2]

    # 1. Zero filled bounding-box corners & outer perimeter
    assert float(alpha[0, 0]) == 0.0 and float(alpha[0, -1]) == 0.0, f"{label}: non-zero top corner alpha"
    assert float(alpha[-1, 0]) == 0.0 and float(alpha[-1, -1]) == 0.0, f"{label}: non-zero bottom corner alpha"
    border_alpha = np.concatenate([alpha[0, :], alpha[-1, :], alpha[:, 0], alpha[:, -1]])
    assert float(np.percentile(border_alpha, 98)) <= 2.0, f"{label}: outer border not transparent"

    # 2. Zero dark semi-opaque card slab
    assert has_dark_box_background(img) is False, f"{label}: detected dark rectangular/pill background"

    # 3. Every visible pixel (`alpha > 16`) must lie within optical Gaussian blur radius (`<= 28px`) of bright glyph/hairline strokes
    bright_strokes = (alpha > 96.0) & (luma >= 145.0)
    assert int(np.sum(bright_strokes)) > 50, f"{label}: missing bright #F8FAFC / #FFE066 glyph strokes"
    halo_zone = binary_dilation(bright_strokes, structure=np.ones((3, 3), dtype=bool), iterations=28)
    outside_halo_alpha = alpha[~halo_zone]
    if outside_halo_alpha.size > 0:
        assert float(np.max(outside_halo_alpha)) <= 10.0, (
            f"{label}: found non-glyph background fill outside Gaussian shadow halo "
            f"(max_alpha={float(np.max(outside_halo_alpha)):.1f})"
        )


def test_source_code_contains_zero_rectangle_calls_in_render_single_pass() -> None:
    src = (SYS_DIR / "short_engine" / "render_single_pass.py").read_text(encoding="utf-8")
    assert "rounded_rectangle" not in src
    assert ".rectangle(" not in src
    assert "build_bespoke_topic_hud_patch" not in src


def test_dark_box_detector_catches_legacy_defects_and_passes_all_v12_stamps() -> None:
    # Synthetic reproduction of the hated dark obsidian pill defect (`fill=(10, 14, 20, 178)`)
    legacy_pill = Image.new("RGBA", (920, 84), (0, 0, 0, 0))
    d = ImageDraw.Draw(legacy_pill, "RGBA")
    d.rounded_rectangle([0, 0, 919, 83], radius=8, fill=(10, 14, 20, 178))
    d.rectangle([0, 6, 4, 77], fill=(226, 188, 96, 235))
    assert has_dark_box_background(legacy_pill) is True

    # 1. Prestige dateline: exact defect strings auto-trimmed <= 5 words & 100% zero-box
    for raw_defect, expected_max_words in (
        ("NỬA ĐÊM 06/08/1442 | 48 GIỜ BƯNG BÍT TIN DỮ", 5),
        ("THÁNG 07/1464 · QUANG THUẬN 5 | 22 NĂM RỬA OAN", 5),
        ("MÙA ĐÔNG NĂM MỘT NGHÌN BỐN TRĂM HAI MƯƠI BẢY ĐẠI QUÂN MINH TIẾN VÀO", 5),
    ):
        trimmed = _trim_dateline_words(raw_defect, max_words=5)
        assert 1 <= len(trimmed.split()) <= expected_max_words, f"Bad trim: {trimmed!r}"
        assert "|" not in trimmed
        dl_img, dl_sz = render_prestige_dateline_png({"headline": raw_defect})
        assert dl_sz >= 36
        _assert_pixel_level_zero_box_alpha(dl_img, f"prestige_dateline({raw_defect[:18]})")

    assert _trim_dateline_words("NỬA ĐÊM 06/08/1442 | 48 GIỜ BƯNG BÍT TIN DỮ") == "NỬA ĐÊM 06/08/1442"
    assert _trim_dateline_words("THÁNG 07/1464 · QUANG THUẬN 5 | 22 NĂM RỬA OAN") == "THÁNG 07/1464"

    # 2. Giant 1-3 word Hook Headline (`128..156px` on `1440px` width, zero background fill)
    hook_img, hook_sz = render_v7_hook_headline_png({
        "kicker": "06/08/1442 • LỆ CHI VIÊN",
        "headline": "48 GIỜ KÍN",
    })
    assert 128 <= hook_sz <= 156
    _assert_pixel_level_zero_box_alpha(hook_img, "v7_hook_headline")

    with pytest.raises(ValueError, match="1..3 words"):
        render_v7_hook_headline_png({"headline": "TẠI SAO SÁU TRĂM CHIẾN THUYỀN CHÁY"})

    # Auto-trim mode for legacy specs on disk condenses cleanly to <= 3 words
    auto_hook_img, auto_hook_sz = render_v7_hook_headline_png({
        "headline": "TẠI SAO 645 CHIẾN THUYỀN BỊ HỦY DIỆT?",
        "auto_trim": True,
    })
    assert 128 <= auto_hook_sz <= 156
    _assert_pixel_level_zero_box_alpha(auto_hook_img, "v7_hook_headline_autotrim")

    # 3. Stat Versus: exact hated VS card defect (`ĐÚNG 10 NGÀY` vs `TRU DI 3 HỌ`) -> ZERO box, ZERO red VS badge!
    vs_img, vs_sz = render_v7_stat_versus_png({
        "headline": "TỐC ĐỘ KẾT ÁN 1442 VS LỊCH SỬ",
        "left_label": "TỪ LÚC PHÁT TANG",
        "left_stat": "ĐÚNG 10 NGÀY",
        "right_label": "BẢN ÁN 16/08",
        "right_stat": "TRU DI 3 HỌ",
    })
    assert vs_sz >= 64
    _assert_pixel_level_zero_box_alpha(vs_img, "v7_stat_versus_contrast")

    rgba_vs = np.asarray(vs_img, dtype=np.int16)
    # Zero red VS badge pixels anywhere in image
    red_badge_px = int(
        np.sum(
            (rgba_vs[:, :, 0] > 160)
            & (rgba_vs[:, :, 1] < 90)
            & (rgba_vs[:, :, 2] < 85)
            & (rgba_vs[:, :, 3] > 80)
        )
    )
    assert red_badge_px == 0, f"Found {red_badge_px} crimson/red VS plaque pixels!"
    # Verify both #FFE066 gold and #F8FAFC crisp white glyphs exist
    gold_px = int(
        np.sum(
            (np.abs(rgba_vs[:, :, 0] - ZERO_BOX_GOLD_RGBA[0]) <= 12)
            & (np.abs(rgba_vs[:, :, 1] - ZERO_BOX_GOLD_RGBA[1]) <= 12)
            & (np.abs(rgba_vs[:, :, 2] - ZERO_BOX_GOLD_RGBA[2]) <= 16)
            & (rgba_vs[:, :, 3] >= 220)
        )
    )
    white_px = int(
        np.sum(
            (np.abs(rgba_vs[:, :, 0] - ZERO_BOX_WHITE_RGBA[0]) <= 12)
            & (np.abs(rgba_vs[:, :, 1] - ZERO_BOX_WHITE_RGBA[1]) <= 12)
            & (np.abs(rgba_vs[:, :, 2] - ZERO_BOX_WHITE_RGBA[2]) <= 12)
            & (rgba_vs[:, :, 3] >= 220)
        )
    )
    assert gold_px > 200 and white_px > 200

    # Single-figure evidence callout mode
    single_vs, _ = render_v7_stat_versus_png({
        "kicker": "CHÍNH SỬ GHI NHẬN",
        "headline": "22 NĂM RỬA OAN",
        "subline": "THÁNG 07/1464",
    })
    _assert_pixel_level_zero_box_alpha(single_vs, "v7_stat_versus_single")

    # 4. Heroic Banner, Chronicle Stamp & AI Disclosure: 100% zero-box (no underline pill bars!)
    hb_img, hb_sz = render_heroic_banner_png({"headline": "BẪY MÃ YÊN", "font_size": 140})
    assert hb_sz == 140
    _assert_pixel_level_zero_box_alpha(hb_img, "heroic_banner")

    ch_img, _ = render_chronicle_stamp_png({"headline": "ĐẠI VIỆT SỬ KÝ TOÀN THƯ • 1427"})
    _assert_pixel_level_zero_box_alpha(ch_img, "chronicle_stamp")

    ai_img, _ = render_ai_disclosure_pill_png({"headline": "PHỤC DỰNG MINH HỌA LỊCH SỬ"})
    _assert_pixel_level_zero_box_alpha(ai_img, "ai_disclosure_pill")


def test_build_hud_stamps_blocks_boxed_external_kinds_and_skips_map_beats(tmp_path: Path) -> None:
    spec = {
        "job_id": "v12_guard_test",
        "channel_id": "su_ke_lai",
        "viral_v7": True,
        "beats": [
            {"beat_id": "B00", "scene_type": "live_action"},
            {"beat_id": "B01", "scene_type": "tactical_battle_map_v9"},
            {"beat_id": "B02", "scene_type": "live_action"},
        ],
        "hud_stamps": [
            {"beat_id": "B00", "kind": "pov_survival_gauge", "headline": "NỬA ĐÊM 1442 | CẤM CUNG"},
            {"beat_id": "B01", "kind": "prestige_dateline", "headline": "ẢI CHI LĂNG 1427"},
            {"beat_id": "B02", "kind": "telemetry_card", "left_stat": "10 VẠN", "right_stat": "1 VẠN"},
        ],
    }
    timings = {
        "total_duration_sec": 15.0,
        "beats": [
            {"beat_id": "B00", "start_sec": 0.0, "end_sec": 5.0, "duration_sec": 5.0},
            {"beat_id": "B01", "start_sec": 5.0, "end_sec": 10.0, "duration_sec": 5.0},
            {"beat_id": "B02", "start_sec": 10.0, "end_sec": 15.0, "duration_sec": 5.0},
        ],
    }
    huds = build_hud_stamps(spec, timings, tmp_path / "hud", tmp_path / "preview.png")
    # B01 map beat HUD automatically skipped; B00 & B02 boxed kinds automatically converted to Zero-Box!
    assert [h["beat_id"] for h in huds] == ["B00", "B02"]
    for h in huds:
        im = Image.open(h["local_path"]).convert("RGBA")
        _assert_pixel_level_zero_box_alpha(im, f"converted_{h['kind']}")


def test_spoken_vn_to_digits_display_normalizer_preserves_diacritics_and_idioms() -> None:
    cases = [
        ("một nghìn bốn trăm hai mươi bảy", "1427"),
        ("Cuối năm một nghìn bốn trăm hai mươi bảy, đại quân tiến vào.", "Cuối năm 1427, đại quân tiến vào."),
        ("bốn mươi tám giờ bưng bít tin dữ", "48 giờ bưng bít tin dữ"),
        ("Đúng mười ngày sau, tru di ba họ!", "Đúng 10 ngày sau, tru di 3 họ!"),
        ("Hai mươi hai năm rửa oan tại Thăng Long", "22 năm rửa oan tại Thăng Long"),
        ("Hai mươi năm kháng chiến trường kỳ", "20 năm kháng chiến trường kỳ"),
        ("Hai mươi lăm năm sau", "25 năm sau"),
        ("Sáu trăm bốn mươi lăm chiến thuyền bốc cháy", "645 chiến thuyền bốc cháy"),
        ("mười vạn quân Minh lọt vào ải Chi Lăng", "10 vạn quân Minh lọt vào ải Chi Lăng"),
        ("Tháng bảy năm một nghìn bốn trăm sáu mươi tư", "Tháng 7 năm 1464"),
        ("một nghìn không trăm bảy mươi lăm", "1075"),
        ("chín trăm ba mươi tám trên sông Bạch Đằng", "938 trên sông Bạch Đằng"),
    ]
    for spoken, expected in cases:
        assert normalize_spoken_vn_numbers(spoken) == expected

    # Idioms, negation, nouns ("năm"="year", "tư lệnh", "chín chắn", "một mình", "nghìn năm") MUST NOT corrupt!
    untouched = (
        "Không một ai ngờ vị tư lệnh chín chắn ấy một mình giữ thành suốt năm tháng, "
        "nghìn năm văn hiến, trăm năm bia đá."
    )
    assert normalize_spoken_vn_numbers(untouched) == untouched

    # Word-token timing collapsing check
    raw_words = [
        {"beat_id": "B00", "seg_idx": 0, "word": "Năm", "start": 0.00, "end": 0.22},
        {"beat_id": "B00", "seg_idx": 0, "word": "một", "start": 0.22, "end": 0.36},
        {"beat_id": "B00", "seg_idx": 0, "word": "nghìn", "start": 0.36, "end": 0.54},
        {"beat_id": "B00", "seg_idx": 0, "word": "bốn", "start": 0.54, "end": 0.68},
        {"beat_id": "B00", "seg_idx": 0, "word": "trăm", "start": 0.68, "end": 0.84},
        {"beat_id": "B00", "seg_idx": 0, "word": "hai", "start": 0.84, "end": 0.98},
        {"beat_id": "B00", "seg_idx": 0, "word": "mươi", "start": 0.98, "end": 1.12},
        {"beat_id": "B00", "seg_idx": 0, "word": "bảy,", "start": 1.12, "end": 1.35},
        {"beat_id": "B00", "seg_idx": 0, "word": "bốn", "start": 1.40, "end": 1.56},
        {"beat_id": "B00", "seg_idx": 0, "word": "mươi", "start": 1.56, "end": 1.72},
        {"beat_id": "B00", "seg_idx": 0, "word": "tám", "start": 1.72, "end": 1.90},
        {"beat_id": "B00", "seg_idx": 0, "word": "giờ.", "start": 1.90, "end": 2.18},
    ]
    norm_tokens = normalize_word_tokens_vn_numbers(raw_words)
    assert [t["word"] for t in norm_tokens] == ["Năm", "1427,", "48", "giờ."]
    assert norm_tokens[1]["start"] == pytest.approx(0.22) and norm_tokens[1]["end"] == pytest.approx(1.35)

    phrases = group_words_into_vn_phrases(raw_words, min_duration_sec=0.40)
    assert [p["text"] for p in phrases] == ["Năm 1427", "48 giờ"]
    assert all(1 <= len(p["text"].split()) <= MAX_V12_SUBTITLE_WORDS for p in phrases)


def test_subtitle_1_to_3_words_dark_red_ban_and_automatic_map_beat_muting(tmp_path: Path) -> None:
    assert is_subtitle_muted_beat({"scene_type": "tactical_battle_map_v9"}) is True
    assert is_subtitle_muted_beat({"map_engine": "tactical_battle_map_v9"}) is True
    assert is_subtitle_muted_beat({"shot_class": "CUTAWAY_SILK_MAP"}) is True
    assert is_subtitle_muted_beat({"modality": "map_cutaway"}) is True
    assert is_subtitle_muted_beat({"mute_subtitles": True}) is True
    assert is_subtitle_muted_beat({"scene_type": "live_action"}) is False

    short_spec = {
        "job_id": "v12_sub_safezone",
        "channel_id": "su_ke_lai",
        "beats": [
            {"beat_id": "B00", "scene_type": "live_action"},
            {"beat_id": "B01", "scene_type": "tactical_battle_map_v9"},
            {"beat_id": "B02", "scene_type": "live_action", "mute_subtitles": True},
            {"beat_id": "B03", "scene_type": "live_action"},
        ],
    }
    timings = {
        "total_duration_sec": 12.0,
        "beats": [
            {"beat_id": "B00", "start_sec": 0.0, "end_sec": 3.0, "duration_sec": 3.0},
            {"beat_id": "B01", "start_sec": 3.0, "end_sec": 8.0, "duration_sec": 5.0},
            {"beat_id": "B02", "start_sec": 8.0, "end_sec": 9.5, "duration_sec": 1.5},
            {"beat_id": "B03", "start_sec": 9.5, "end_sec": 12.0, "duration_sec": 2.5},
        ],
    }
    mute_wins, _ = resolve_subtitle_mute_windows(short_spec, timings)
    assert mute_wins == [(3.0, 9.5)]

    # Build legacy defective ASS: dark-red KineticRed, 5-word card on map beat ("hẻm núi đá vôi dài"), spelled-out 1427
    legacy_ass = tmp_path / "legacy_defective.ass"
    legacy_ass.write_text(
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1440\nPlayResY: 2560\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: KineticRed,Be Vietnam Pro ExtraBold,118,&H00303BFF,&H00303BFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,3,8,5,2,60,60,540,1\n"
        "Style: KineticYellow,Be Vietnam Pro ExtraBold,118,&H0000E6FF,&H0000E6FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,8,5,2,60,60,540,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        "Dialogue: 0,0:00:00.20,0:00:02.60,KineticRed,,0,0,0,,Cuối năm một nghìn bốn trăm hai mươi bảy\n"
        "Dialogue: 0,0:00:04.00,0:00:07.20,KineticYellow,,0,0,0,,hẻm núi đá vôi dài\n"
        "Dialogue: 0,0:00:08.20,0:00:09.20,KineticRed,,0,0,0,,ẩn mình phục kích\n"
        "Dialogue: 0,0:00:09.70,0:00:11.80,KineticRed,,0,0,0,,bốn mươi tám giờ quyết định sinh tử!\n",
        encoding="utf-8",
    )

    clean_ass = tmp_path / "v12_clean.ass"
    report = sanitize_v12_ass_subtitles(
        legacy_ass,
        clean_ass,
        short_spec=short_spec,
        timings=timings,
    )
    assert report["muted_events"] == 2  # Both B01 (tactical_battle_map_v9) & B02 (mute_subtitles=True) suppressed!

    clean_txt = clean_ass.read_text(encoding="utf-8")
    assert "&H00303BFF" not in clean_txt
    assert ",3,8,5," not in clean_txt  # BorderStyle=3 opaque box upgraded to BorderStyle=1
    assert "hẻm núi đá vôi dài" not in clean_txt
    assert "1427" in clean_txt
    assert "48" in clean_txt
    assert V12_ASS_GOLD_TAG in clean_txt
    assert V12_ASS_WHITE_TAG in clean_txt

    dialogues = [ln for ln in clean_txt.splitlines() if ln.startswith("Dialogue:")]
    assert len(dialogues) >= 3
    for d in dialogues:
        parts = d.split(",", 9)
        ev_s, ev_e = _parse_ass_ts(parts[1]), _parse_ass_ts(parts[2])
        # Zero overlap with [3.0, 9.5] map + muted window
        assert ev_e <= 3.0 + 1e-3 or ev_s >= 9.5 - 1e-3
        plain = re.sub(r"\{[^}]*\}", "", parts[9]).strip()
        assert 1 <= len(plain.split()) <= 3, f"Card exceeded 3 words: {plain!r}"

    # Verify chunk slicing & real FFmpeg libass render at t=5.0s (map beat -> 0 pixels!) vs t=1.0s (live beat -> crisp glyphs!)
    fonts_dir = SYS_DIR / "assets" / "fonts" / "su_ke_lai"
    f_live = tmp_path / "live_t1.png"
    f_map = tmp_path / "map_t5.png"
    for ts, out_png in (("1.00", f_live), ("5.00", f_map)):
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=1440x2560:d=12.0:r=10",
                "-ss", ts, "-vf", f"ass=filename='{clean_ass.as_posix()}':fontsdir='{fonts_dir.as_posix()}'",
                "-frames:v", "1", str(out_png),
            ],
            check=True,
            capture_output=True,
        )
    assert int(np.asarray(Image.open(f_live).convert("RGB")).max()) >= 230
    assert int(np.asarray(Image.open(f_map).convert("RGB")).max()) == 0  # 100% clean map frame!

    # Direct V12 ASS writer check
    direct_ass = tmp_path / "direct_v12.ass"
    write_v12_clean_cinema_ass_2k(
        [
            {"beat_id": "B00", "seg_idx": 0, "word": "Năm", "start": 0.1, "end": 0.3},
            {"beat_id": "B00", "seg_idx": 0, "word": "một", "start": 0.3, "end": 0.45},
            {"beat_id": "B00", "seg_idx": 0, "word": "nghìn", "start": 0.45, "end": 0.6},
            {"beat_id": "B00", "seg_idx": 0, "word": "bốn", "start": 0.6, "end": 0.75},
            {"beat_id": "B00", "seg_idx": 0, "word": "trăm", "start": 0.75, "end": 0.9},
            {"beat_id": "B00", "seg_idx": 0, "word": "hai", "start": 0.9, "end": 1.05},
            {"beat_id": "B00", "seg_idx": 0, "word": "mươi", "start": 1.05, "end": 1.2},
            {"beat_id": "B00", "seg_idx": 0, "word": "bảy", "start": 1.2, "end": 1.4},
            {"beat_id": "B01", "seg_idx": 0, "word": "Chi", "start": 3.5, "end": 3.9},
            {"beat_id": "B01", "seg_idx": 0, "word": "Lăng", "start": 3.9, "end": 4.4},
        ],
        total_duration=6.0,
        out_ass=direct_ass,
        muted_beat_ids={"B01"},
    )
    sliced_map = tmp_path / "sliced_map.ass"
    slice_ass_for_window(direct_ass, 3.0, 6.0, sliced_map)
    assert not any(ln.startswith("Dialogue:") for ln in sliced_map.read_text(encoding="utf-8").splitlines())


def test_rendered_v12_stamps_pass_historical_visual_qc_zero_box_hud_gate(tmp_path: Path) -> None:
    from fx_warehouse.historical_visual_qc import audit_zero_box_hud_gate

    backdrop = Image.new("RGBA", (1440, 2560), (28, 24, 22, 255))
    dl, _ = render_prestige_dateline_png({"headline": "NỬA ĐÊM 06/08/1442 | 48 GIỜ BƯNG BÍT TIN DỮ"})
    hk, _ = render_v7_hook_headline_png({"headline": "48 GIỜ KÍN"})
    vs, _ = render_v7_stat_versus_png({
        "left_label": "TỪ LÚC PHÁT TANG",
        "left_stat": "ĐÚNG 10 NGÀY",
        "right_label": "BẢN ÁN 16/08",
        "right_stat": "TRU DI 3 HỌ",
    })
    backdrop.alpha_composite(dl, dest=((1440 - dl.width) // 2, 132))
    backdrop.alpha_composite(hk, dest=((1440 - hk.width) // 2, 260))
    backdrop.alpha_composite(vs, dest=((1440 - vs.width) // 2, 680))
    frame_path = tmp_path / "v12_composited_frame.png"
    backdrop.convert("RGB").save(frame_path, format="PNG")

    res = audit_zero_box_hud_gate(
        {"channel_id": "su_ke_lai", "hud_stamps": []},
        frame_paths=[frame_path],
    )
    assert res["passed"] is True, res


def test_s01_split_spoken_numbers_merge_across_word_stream_and_ass_cards(tmp_path: Path) -> None:
    """Regression test for live S01 bug: multi-word VN numbers split across seg_idx/ASS cards must collapse cleanly."""
    # 1. Word-timing stream collapsing even when seg_idx changes mid-number (gap < 0.35s)
    split_seg_words = [
        {"beat_id": "B04", "seg_idx": 0, "word": "Suốt", "start": 9.01, "end": 9.30},
        {"beat_id": "B04", "seg_idx": 0, "word": "bốn", "start": 9.30, "end": 9.48},
        {"beat_id": "B04", "seg_idx": 0, "word": "mươi", "start": 9.48, "end": 9.75},
        {"beat_id": "B04", "seg_idx": 1, "word": "tám", "start": 9.75, "end": 9.95},
        {"beat_id": "B04", "seg_idx": 1, "word": "giờ", "start": 9.95, "end": 10.11},
        {"beat_id": "B04", "seg_idx": 1, "word": "liền,", "start": 10.11, "end": 10.53},
        {"beat_id": "B12", "seg_idx": 0, "word": "đã", "start": 35.45, "end": 35.62},
        {"beat_id": "B12", "seg_idx": 0, "word": "sáu", "start": 35.62, "end": 35.74},
        {"beat_id": "B12", "seg_idx": 0, "word": "mươi", "start": 35.74, "end": 36.00},
        {"beat_id": "B12", "seg_idx": 1, "word": "hai", "start": 36.00, "end": 36.15},
        {"beat_id": "B12", "seg_idx": 1, "word": "tuổi.", "start": 36.15, "end": 36.60},
        {"beat_id": "B16", "seg_idx": 0, "word": "Năm", "start": 44.16, "end": 44.34},
        {"beat_id": "B16", "seg_idx": 0, "word": "một", "start": 44.34, "end": 44.53},
        {"beat_id": "B16", "seg_idx": 0, "word": "nghìn", "start": 44.53, "end": 44.82},
        {"beat_id": "B16", "seg_idx": 1, "word": "bốn", "start": 44.82, "end": 45.01},
        {"beat_id": "B16", "seg_idx": 1, "word": "trăm", "start": 45.01, "end": 45.26},
        {"beat_id": "B16", "seg_idx": 1, "word": "sáu", "start": 45.26, "end": 45.45},
        {"beat_id": "B16", "seg_idx": 2, "word": "mươi", "start": 45.45, "end": 45.64},
        {"beat_id": "B16", "seg_idx": 2, "word": "tư.", "start": 45.64, "end": 45.90},
        {"beat_id": "B19", "seg_idx": 0, "word": "một", "start": 53.35, "end": 53.54},
        {"beat_id": "B19", "seg_idx": 0, "word": "nghìn", "start": 53.54, "end": 53.92},
        {"beat_id": "B19", "seg_idx": 0, "word": "bốn", "start": 53.92, "end": 54.17},
        {"beat_id": "B19", "seg_idx": 1, "word": "trăm", "start": 54.17, "end": 54.47},
        {"beat_id": "B19", "seg_idx": 1, "word": "bốn", "start": 54.47, "end": 54.68},
        {"beat_id": "B19", "seg_idx": 1, "word": "mươi", "start": 54.68, "end": 54.97},
        {"beat_id": "B19", "seg_idx": 2, "word": "hai", "start": 54.97, "end": 55.21},
    ]
    norm_tokens = normalize_word_tokens_vn_numbers(split_seg_words)
    assert [t["word"] for t in norm_tokens] == [
        "Suốt", "48", "giờ", "liền,",
        "đã", "62", "tuổi.",
        "Năm", "1464.",
        "1442",
    ]
    assert norm_tokens[1]["start"] == pytest.approx(9.30) and norm_tokens[1]["end"] == pytest.approx(9.95)
    assert norm_tokens[5]["start"] == pytest.approx(35.62) and norm_tokens[5]["end"] == pytest.approx(36.15)
    assert norm_tokens[8]["start"] == pytest.approx(44.34) and norm_tokens[8]["end"] == pytest.approx(45.90)
    assert norm_tokens[9]["start"] == pytest.approx(53.35) and norm_tokens[9]["end"] == pytest.approx(55.21)

    phrases = group_words_into_vn_phrases(split_seg_words, min_duration_sec=0.40)
    phrase_texts = [p["text"] for p in phrases]
    assert "Suốt 48 giờ" in phrase_texts
    assert "đã 62 tuổi" in phrase_texts
    assert "Năm 1464" in phrase_texts
    assert "1442" in phrase_texts
    assert all(1 <= len(p["text"].split()) <= MAX_V12_SUBTITLE_WORDS for p in phrases)

    # 2. Already-generated pre-split ASS Dialogue cards (exact S01 bug patterns, separated by gap < 0.35s)
    presplit_ass = tmp_path / "s01_presplit.ass"
    presplit_ass.write_text(
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1440\nPlayResY: 2560\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: KineticYellow,Noto Sans,132,&H0000E6FF,&H0000E6FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,8,5,2,60,60,470,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        "Dialogue: 0,0:00:09.01,0:00:09.75,KineticYellow,,0,0,0,,Suốt bốn mươi\n"
        "Dialogue: 0,0:00:09.75,0:00:10.53,KineticYellow,,0,0,0,,tám giờ\n"
        "Dialogue: 0,0:00:35.45,0:00:36.00,KineticYellow,,0,0,0,,đã sáu mươi\n"
        "Dialogue: 0,0:00:36.00,0:00:36.60,KineticYellow,,0,0,0,,hai tuổi\n"
        "Dialogue: 0,0:00:44.16,0:00:44.82,KineticYellow,,0,0,0,,Năm một nghìn\n"
        "Dialogue: 0,0:00:44.82,0:00:45.45,KineticYellow,,0,0,0,,bốn trăm sáu\n"
        "Dialogue: 0,0:00:45.45,0:00:45.90,KineticYellow,,0,0,0,,mươi tư\n"
        "Dialogue: 0,0:00:53.35,0:00:54.17,KineticYellow,,0,0,0,,một nghìn bốn\n"
        "Dialogue: 0,0:00:54.17,0:00:54.97,KineticYellow,,0,0,0,,trăm bốn mươi\n"
        "Dialogue: 0,0:00:54.97,0:00:55.61,KineticYellow,,0,0,0,,hai\n",
        encoding="utf-8",
    )
    sanitized_ass = tmp_path / "s01_sanitized.ass"
    sanitize_v12_ass_subtitles(presplit_ass, sanitized_ass)
    cards = [
        re.sub(r"\{[^}]*\}", "", ln.split(",", 9)[9]).strip()
        for ln in sanitized_ass.read_text(encoding="utf-8").splitlines()
        if ln.startswith("Dialogue:")
    ]
    assert cards == ["Suốt 48 giờ", "đã 62 tuổi", "Năm 1464", "1442"]
    for bad in ("Suốt 40", "8 giờ", "đã 60", "2 tuổi", "Năm 1000", "mươi tư", "1000 bốn", "trăm 40"):
        assert not any(re.search(rf"(?<!\d){re.escape(bad)}", c) for c in cards), (
            f"Found split numeral defect {bad!r} in {cards}"
        )


