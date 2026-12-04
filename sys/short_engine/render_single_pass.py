"""Single-Pass 4-GPU Colab T4 Renderer, Lossless Concat & Giant >=132px Heroic Banner Compositor."""
from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
import tempfile
import threading
import time
import wave
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from colab_bridge.client import Client
from colab_bridge.pool_manager import ColabPoolDispatcher, ColabPoolManager
from flow_cdp.resource_locks import GlobalRenderIoLock
from fx_warehouse.history_styles_10x10 import render_style_signature_hud_png
from fx_warehouse.kodak_2383_lut import build_kodak_2383_ffmpeg_grade, generate_kodak_2383_cube_lut
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy.ndimage import maximum_filter1d
from tools.produce_vn_dual_mode import (
    _compute_bottom_right_delogo_filter,
    make_rounded_watermark,
    resolve_channel_logo_source,
)

from short_engine import (
    FPS,
    HEIGHT,
    HUD_MAX_WIDTH,
    MAX_OVERLAY_WORDS,
    MIN_OVERLAY_FONT_SIZE,
    POSTER_FRAMES,
    SCALE_H,
    SCALE_W,
    SYS_DIR,
    WIDTH,
    ffprobe_json,
    is_viral_v7_spec,
    logger,
    measure_ebur128,
    select_idle_colab_accounts,
    text_tail,
)
from short_engine.audio_epic import (
    _fmt_ass_ts,
    _parse_ass_ts,
    remix_v5_soundstage_with_veo_ambience,
    slice_ass_for_window,
)
from short_engine.flow_stage import classify_hybrid_beats
from short_engine.vn_phrase_grouper import (
    MAX_V12_SUBTITLE_WORDS,
    V12_ASS_GOLD_TAG,
    V12_ASS_WHITE,
    V12_ASS_WHITE_TAG,
    V12_SUBTITLE_GOLD_RGBA,
    V12_SUBTITLE_WHITE_RGBA,
    group_words_into_vn_phrases,
    normalize_spoken_vn_numbers,
    normalize_word_tokens_vn_numbers,
)

ZERO_BOX_WHITE_RGBA = V12_SUBTITLE_WHITE_RGBA  # #F8FAFC
ZERO_BOX_GOLD_RGBA = V12_SUBTITLE_GOLD_RGBA    # #FFE066

MAP_SUBTITLE_MUTE_TOKENS: frozenset[str] = frozenset({
    "tactical_battle_map_v9",
    "tactical_battle_map_v8",
    "tactical_battle_map",
    "tactical_map",
    "battle_map",
    "campaign_map",
    "gis_map",
    "map_cutaway",
    "slow_giant_text_map",
})

VALID_NVENC_PRESETS = ("p4", "p5", "p6")
VALID_RENDER_MODES = ("single_pass", "two_pass")
VALID_CINEMATIC_XFADES = ("fade", "fadeblack", "smoothleft", "smoothright", "dissolve", "circleopen")
VALID_V7_TRANSITIONS = ("whip_blur", "luma_flash", "zoom_through", "black_dip", "hard_impact")

V5_ACT_COLOR_FILTERS: dict[int, str] = {
    1: "eq=contrast=1.08:saturation=1.04:gamma=0.94,colorbalance=bs=0.05:bm=0.02:rh=0.04",
    2: "eq=contrast=1.09:saturation=1.10:gamma=0.93",
    3: "eq=contrast=1.10:saturation=1.12:gamma=0.92",
    4: "eq=contrast=1.12:saturation=1.16:gamma=0.92,colorbalance=rs=0.04:rh=0.06:bh=-0.03",
    5: "eq=contrast=1.06:saturation=1.12:gamma=0.96,colorbalance=rh=0.05:gh=0.02",
}


def resolve_beat_xfade_transition(
    beat: dict[str, Any],
    index: int = 0,
    *,
    cinematic_v5: bool = False,
    viral_v7: bool = False,
    cinema_clean_transitions: bool = False,
) -> str:
    """Resolve a beat-matched cinematic FFmpeg xfade or V7 cinema transition."""
    if viral_v7:
        explicit = str(
            beat.get("v7_transition") or beat.get("xfade_transition") or beat.get("transition") or ""
        ).strip().lower()
        v7_alias_map = {
            "whip_blur": "whip_blur",
            "hblur": "whip_blur",
            "smoothleft": "whip_blur",
            "smoothright": "whip_blur",
            "luma_flash": "luma_flash",
            "fadewhite": "luma_flash",
            "dissolve": "luma_flash",
            "white_flash": "luma_flash",
            "zoom_through": "zoom_through",
            "zoomin": "zoom_through",
            "circleopen": "zoom_through",
            "black_dip": "black_dip",
            "fadeblack": "black_dip",
            "hard_impact": "hard_impact",
            "fade": "hard_impact",
        }
        if explicit in v7_alias_map:
            return v7_alias_map[explicit]

        role = str(beat.get("role") or beat.get("beat_role") or "").strip().lower()
        is_reset = bool(beat.get("act_reset") or beat.get("chronicle_reset")) or role in (
            "chronicle_reset",
            "act_reset",
            "silence_vacuum",
        )
        if is_reset:
            return "black_dip"

        if cinema_clean_transitions:
            return "hard_impact"

        if str(beat.get("transition_mode") or "").strip().lower() == "frame_link":
            return "hard_impact"

        exit_seam = str(beat.get("exit_seam") or "").strip().lower()
        camera_move = str(beat.get("camera_move") or "push_in").strip().lower()
        if exit_seam in ("edge_pass", "leaves_wipe") or camera_move in ("truck_lateral", "tracking_alongside"):
            return "whip_blur"
        if exit_seam == "white_flash":
            return "luma_flash"
        if camera_move in ("crane_up", "orbit", "push_in"):
            return "zoom_through" if (index % 2 == 0) else "whip_blur"
        return ("whip_blur", "luma_flash", "zoom_through", "hard_impact")[index % 4]

    explicit = str(beat.get("xfade_transition") or beat.get("transition") or "").strip().lower()
    if explicit in VALID_CINEMATIC_XFADES:
        if cinematic_v5 and explicit == "circleopen":
            return "fade"
        return explicit

    if str(beat.get("transition_mode") or "").strip().lower() == "frame_link":
        return "fade"

    exit_seam = str(beat.get("exit_seam") or "").strip().lower()
    camera_move = str(beat.get("camera_move") or "push_in").strip().lower()

    if exit_seam == "dark_opening":
        return "fadeblack"
    if exit_seam == "edge_pass" or camera_move in ("truck_lateral", "tracking_alongside"):
        return "smoothleft" if (index % 2 == 0) else "smoothright"
    if exit_seam == "leaves_wipe":
        return "smoothright" if (index % 2 == 0) else "smoothleft"
    if exit_seam == "white_flash" or camera_move == "crane_up":
        if cinematic_v5:
            return "fade"
        return "circleopen" if (index % 2 == 0) else "dissolve"
    if exit_seam == "dust_smoke_cloud":
        return "dissolve"
    if cinematic_v5:
        return "fade"
    return "dissolve" if (index % 2 == 0) else "fade"


def probe_ffmpeg_xfade_transitions(ffmpeg_bin: str = "ffmpeg") -> set[str]:
    """Probe supported FFmpeg `xfade` transition names at runtime so older binaries never crash."""
    res = subprocess.run([ffmpeg_bin, "-h", "filter=xfade"], capture_output=True, text=True)
    txt = (res.stdout or "") + "\n" + (res.stderr or "")
    supported: set[str] = set()
    in_tr = False
    for line in txt.splitlines():
        s = line.strip()
        if s.startswith("transition "):
            in_tr = True
            continue
        if in_tr:
            if not s or not line.startswith("     "):
                if supported:
                    break
                continue
            tok = s.split()[0].strip().lower()
            if tok and tok != "custom":
                supported.add(tok)
    return supported


def resolve_v7_xfade_filter(
    v7_transition: str,
    supported_xfades: set[str],
    *,
    outgoing_frames: int,
    overlap_frames: int,
) -> dict[str, str]:
    """Resolve safe FFmpeg xfade + optional native edge blur/flash fallback for any FFmpeg build."""
    tr = str(v7_transition or "hard_impact").strip().lower()
    ov = max(1, int(overlap_frames))
    rf = max(ov + 1, int(outgoing_frames))
    tail_a = max(0, rf - max(2, ov))
    tail_b = rf - 1
    head_end = max(1, ov - 1)

    if tr == "whip_blur":
        if "hblur" in supported_xfades:
            return {"xfade_name": "hblur", "out_edge_filter": "", "in_edge_filter": ""}
        return {
            "xfade_name": "fade",
            "out_edge_filter": f"boxblur=lr=24:lp=2:cr=8:cp=1:enable='between(n,{tail_a},{tail_b})'",
            "in_edge_filter": f"boxblur=lr=24:lp=2:cr=8:cp=1:enable='between(n,0,{head_end})'",
        }
    if tr == "luma_flash":
        xf = "fadewhite" if "fadewhite" in supported_xfades else ("dissolve" if "dissolve" in supported_xfades else "fade")
        return {
            "xfade_name": xf,
            "out_edge_filter": f"eq=brightness=0.22:saturation=1.18:enable='between(n,{max(0, rf - 2)},{tail_b})'",
            "in_edge_filter": "eq=brightness=0.22:saturation=1.18:enable='between(n,0,1)'",
        }
    if tr == "zoom_through":
        if "zoomin" in supported_xfades:
            return {"xfade_name": "zoomin", "out_edge_filter": "", "in_edge_filter": ""}
        return {
            "xfade_name": "fade",
            "out_edge_filter": f"eq=brightness=0.08:contrast=1.08:enable='between(n,{max(0, rf - 2)},{tail_b})'",
            "in_edge_filter": "eq=brightness=0.10:contrast=1.10:enable='between(n,0,2)',boxblur=lr=10:lp=1:cr=4:cp=1:enable='between(n,0,1)'",
        }
    if tr == "black_dip":
        xf = "fadeblack" if ("fadeblack" in supported_xfades or not supported_xfades) else "fade"
        return {"xfade_name": xf, "out_edge_filter": "", "in_edge_filter": ""}
    return {"xfade_name": "fade", "out_edge_filter": "", "in_edge_filter": ""}


def _parse_rate(rate_str: str | None, default: float = 24.0) -> float:
    if not rate_str or "/" not in rate_str:
        return default
    num_s, den_s = rate_str.split("/", 1)
    try:
        num, den = float(num_s), float(den_s)
        return (num / den) if den > 0 else default
    except ValueError:
        return default


def build_kenburns_filter(
    camera_move: str,
    render_frames: int,
    *,
    width: int = WIDTH,
    height: int = HEIGHT,
    fps: int = FPS,
) -> str:
    """Build smooth 1.0 -> 1.12 cinematic 2.5D Ken Burns pan/zoom FFmpeg filter for 2K PNG inputs."""
    n = max(1, int(render_frames) - 1)
    move = (camera_move or "push_in").strip().lower()
    if move == "pull_back":
        zp = f"z='1.12-0.12*(on/{n})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
    elif move == "truck_lateral":
        zp = f"z='1.12':x='(iw-iw/zoom)*(on/{n})':y='ih/2-(ih/zoom/2)'"
    elif move == "tracking_alongside":
        zp = f"z='1.12':x='(iw-iw/zoom)*(1.0-on/{n})':y='ih/2-(ih/zoom/2)'"
    elif move == "crane_up":
        zp = f"z='1.12':x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*(1.0-on/{n})'"
    elif move == "orbit":
        zp = f"z='1.04+0.08*(on/{n})':x='(iw-iw/zoom)*(0.15+0.7*(on/{n}))':y='ih/2-(ih/zoom/2)'"
    else:
        zp = f"z='1.0+0.12*(on/{n})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
    up_w, up_h = (int(round(width * 1.18)) // 2) * 2, (int(round(height * 1.18)) // 2) * 2
    return (
        f"scale={up_w}:{up_h}:flags=bicubic:force_original_aspect_ratio=increase,"
        f"crop={up_w}:{up_h},setsar=1,"
        f"zoompan={zp}:d={int(render_frames)}:s={width}x{height}:fps={fps},setsar=1"
    )


def _load_bold_font(size: int, mono: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    su_ke_lai_bvp = SYS_DIR / "assets" / "fonts" / "su_ke_lai" / "BeVietnamPro-ExtraBold.ttf"
    candidates = (
        ("/usr/share/fonts/truetype/noto/NotoMono-Regular.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf")
        if mono
        else (
            str(su_ke_lai_bvp),
            "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        )
    )
    for fp in candidates:
        if Path(fp).is_file():
            return ImageFont.truetype(fp, size)
    return ImageFont.load_default()


def _composite_optical_shadow_from_glyph_layer(
    canvas: Image.Image,
    glyph: Image.Image,
    *,
    ambient_blur: float = 8.0,
    contact_blur: float = 2.8,
) -> None:
    """Build multi-pass optical Gaussian drop-shadow directly from `glyph` alpha (0.0px kerning drift, 0 box fill)."""
    alpha_arr = np.asarray(glyph.getchannel("A"), dtype=np.float32)

    amb_mask = Image.fromarray(np.clip(alpha_arr * 0.62, 0.0, 255.0).astype(np.uint8), mode="L")
    amb_shifted = Image.new("L", canvas.size, 0)
    amb_shifted.paste(amb_mask, (0, 4))
    amb_shifted = amb_shifted.filter(ImageFilter.GaussianBlur(radius=ambient_blur))
    amb_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    amb_layer.putalpha(amb_shifted)
    canvas.alpha_composite(amb_layer)

    cnt_mask = Image.fromarray(np.clip(alpha_arr * 0.82, 0.0, 255.0).astype(np.uint8), mode="L")
    cnt_shifted = Image.new("L", canvas.size, 0)
    cnt_shifted.paste(cnt_mask, (3, 5))
    cnt_shifted = cnt_shifted.filter(ImageFilter.GaussianBlur(radius=contact_blur))
    cnt_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    cnt_layer.putalpha(cnt_shifted)
    canvas.alpha_composite(cnt_layer)

    canvas.alpha_composite(glyph)


def _draw_zero_box_shadow_text(
    canvas: Image.Image,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    *,
    fill: tuple[int, int, int, int] = ZERO_BOX_WHITE_RGBA,
    stroke_width: int = 3,
    stroke_fill: tuple[int, int, int, int] = (8, 10, 14, 228),
    ambient_blur: float = 8.0,
    contact_blur: float = 2.8,
) -> None:
    """Render bare cinema typography with soft multi-pass Gaussian drop-shadow ONLY on transparent RGBA."""
    if not text:
        return
    glyph = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glyph, "RGBA")
    gdraw.text(
        xy,
        text,
        font=font,
        fill=fill,
        stroke_width=stroke_width,
        stroke_fill=stroke_fill,
    )
    _composite_optical_shadow_from_glyph_layer(
        canvas,
        glyph,
        ambient_blur=ambient_blur,
        contact_blur=contact_blur,
    )


def _draw_zero_box_colored_tokens(
    canvas: Image.Image,
    center_x: int,
    top_y: int,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    *,
    primary_fill: tuple[int, int, int, int] = ZERO_BOX_WHITE_RGBA,
    accent_fill: tuple[int, int, int, int] = ZERO_BOX_GOLD_RGBA,
    stroke_width: int = 3,
    ambient_blur: float = 8.0,
    contact_blur: float = 2.8,
) -> None:
    """Render a centered uppercase line highlighting numeric/year tokens in `#FFE066` gold and words in `#F8FAFC`."""
    tokens = [t for t in text.split() if t]
    if not tokens:
        return
    probe = ImageDraw.Draw(Image.new("RGBA", (16, 16), (0, 0, 0, 0)))
    full_bb = probe.textbbox((0, 0), " ".join(tokens), font=font, stroke_width=stroke_width)
    full_w = full_bb[2] - full_bb[0]
    start_x = center_x - full_w // 2 - full_bb[0]
    draw_y = top_y - full_bb[1]

    glyph = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glyph, "RGBA")
    prefix = ""
    for tok in tokens:
        adv = probe.textlength(prefix, font=font) if prefix else 0.0
        has_digit = bool(re.search(r"\d", tok))
        tok_fill = accent_fill if has_digit else primary_fill
        gdraw.text(
            (int(round(start_x + adv)), draw_y),
            tok,
            font=font,
            fill=tok_fill,
            stroke_width=stroke_width,
            stroke_fill=(8, 10, 14, 228),
        )
        prefix = f"{prefix}{tok} "

    _composite_optical_shadow_from_glyph_layer(
        canvas,
        glyph,
        ambient_blur=ambient_blur,
        contact_blur=contact_blur,
    )


def has_dark_box_background(img: Image.Image) -> bool:
    """Return True if an RGBA overlay contains a semi-opaque dark rectangular/pill slab background."""
    rgba = np.asarray(img.convert("RGBA"), dtype=np.float32)
    if rgba.size == 0:
        return False
    alpha = rgba[:, :, 3]
    luma = 0.2126 * rgba[:, :, 0] + 0.7152 * rgba[:, :, 1] + 0.0722 * rgba[:, :, 2]

    # 1. Dark opaque slab coverage (`alpha >= 135` and `luma < 52`)
    dark_slab_ratio = float(np.mean((alpha >= 135.0) & (luma < 52.0)))
    high_alpha_ratio = float(np.mean(alpha >= 135.0))
    if dark_slab_ratio >= 0.30 or high_alpha_ratio >= 0.58:
        return True

    # 2. Horizontal pill band check across central rows
    h, w = alpha.shape
    if h >= 24 and w >= 80:
        mid_slice = (alpha[h // 4 : (3 * h) // 4, w // 8 : (7 * w) // 8] >= 135.0) & (
            luma[h // 4 : (3 * h) // 4, w // 8 : (7 * w) // 8] < 52.0
        )
        row_fill = np.mean(mid_slice, axis=1)
        if float(np.max(row_fill)) >= 0.72 and float(np.mean(row_fill >= 0.60)) >= 0.45:
            return True

    return False


_STANDALONE_SEPARATORS: frozenset[str] = frozenset({"|", "·", "•", "-", "–", "—", ":"})


def _trim_dateline_words(raw_text: str, max_words: int = 5) -> str:
    """Cleanly trim dateline text to `1..max_words` uppercase tokens without dangling separators."""
    norm = normalize_spoken_vn_numbers(str(raw_text or "").strip()).upper()
    if not norm:
        return ""
    primary = norm.split("|", 1)[0].strip()
    if not primary:
        primary = norm.replace("|", " ").strip()

    tokens = [t for t in primary.split() if t]
    if len(tokens) > max_words and re.search(r"[·•—–]", primary):
        first_seg = re.split(r"[·•—–]", primary, maxsplit=1)[0].strip()
        seg_tokens = [t for t in first_seg.split() if t and t not in _STANDALONE_SEPARATORS]
        if 1 <= len(seg_tokens) <= max_words:
            return " ".join(seg_tokens)

    cleaned = [
        re.sub(r"^[,.;:|·•–—-]+|[,.;:|·•–—-]+$", "", t)
        for t in tokens
        if t not in _STANDALONE_SEPARATORS
    ]
    cleaned = [t for t in cleaned if t]
    if not cleaned:
        cleaned = [t for t in re.split(r"\s+", re.sub(r"[|·•—–]+", " ", norm)) if t]
    return " ".join(cleaned[: max(1, int(max_words))])


def _condense_to_max_words(raw_text: str, max_words: int = 3) -> list[str]:
    """Condense a longer uppercase phrase down to `1..max_words` high-impact tokens."""
    norm = normalize_spoken_vn_numbers(str(raw_text or "").strip()).upper()
    norm = re.sub(r"\b(?:VS\.?|VERSUS)\b", " ", norm)
    raw_tokens = [
        re.sub(r"^[,.;:|·•–—?!\"'“”()\[\]]+|[,.;:|·•–—?!\"'“”()\[\]]+$", "", t)
        for t in norm.split()
    ]
    tokens = [t for t in raw_tokens if t and t not in _STANDALONE_SEPARATORS]
    if len(tokens) <= max_words:
        return tokens
    # Prefer window anchored at first numeric figure when present (e.g. "TẠI SAO 645 CHIẾN THUYỀN..." -> "645 CHIẾN THUYỀN")
    for idx, tok in enumerate(tokens):
        if re.search(r"\d", tok):
            end_i = min(len(tokens), idx + max_words)
            cand = tokens[idx:end_i]
            if len(cand) >= 2 or idx == len(tokens) - 1:
                return cand[:max_words]
    lead_fillers = {"TẠI", "SAO", "VÌ", "LÀM", "THẾ", "NÀO", "KHI", "SỰ", "THẬT", "VỀ"}
    trimmed = list(tokens)
    while len(trimmed) > max_words and trimmed[0] in lead_fillers:
        trimmed.pop(0)
    return trimmed[:max_words]


def _fit_bold_font(
    text: str,
    max_text_w: int,
    target_px: int,
    min_px: int,
    *,
    stroke_w: int = 3,
    mono: bool = False,
) -> tuple[ImageFont.FreeTypeFont | ImageFont.ImageFont, int]:
    probe = ImageDraw.Draw(Image.new("RGBA", (16, 16), (0, 0, 0, 0)))
    sz = max(min_px, int(target_px))
    while sz > min_px:
        f = _load_bold_font(sz, mono=mono)
        bb = probe.textbbox((0, 0), text, font=f, stroke_width=stroke_w)
        if (bb[2] - bb[0]) <= max_text_w:
            return f, sz
        sz -= 2
    return _load_bold_font(min_px, mono=mono), min_px


def render_chronicle_stamp_png(
    stamp_spec: dict[str, Any],
    width: int = WIDTH,
) -> tuple[Image.Image, int]:
    """Render boxless `#FFE066`/`#F8FAFC` primary-chronicle provenance stamp with optical shadow only."""
    raw = str(stamp_spec.get("headline") or stamp_spec.get("text") or "").strip()
    if not raw:
        raise ValueError("chronicle_stamp requires non-empty text")
    text = normalize_spoken_vn_numbers(raw).upper()
    target_sz = int(stamp_spec.get("font_size") or 42)
    pad_x, pad_y, stroke_w = 34, 24, 3
    font, font_size = _fit_bold_font(text, max(160, width - 80 - pad_x * 2), target_sz, min(28, target_sz), stroke_w=stroke_w)
    probe = ImageDraw.Draw(Image.new("RGBA", (16, 16), (0, 0, 0, 0)))
    bb = probe.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    cw = min(width - 80, tw + pad_x * 2)
    ch = th + pad_y * 2
    img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    x = max(pad_x // 2, (cw - tw) // 2 - bb[0])
    y = pad_y - bb[1]
    _draw_zero_box_shadow_text(
        img,
        (x, y),
        text,
        font,
        fill=ZERO_BOX_GOLD_RGBA,
        stroke_width=stroke_w,
        ambient_blur=7.5,
        contact_blur=2.8,
    )
    return img, font_size


def render_ai_disclosure_pill_png(
    stamp_spec: dict[str, Any],
    width: int = WIDTH,
) -> tuple[Image.Image, int]:
    """Render subtle top-right historical reconstruction transparency label (zero box)."""
    del width
    text = str(stamp_spec.get("headline") or stamp_spec.get("text") or "PHỤC DỰNG MINH HỌA LỊCH SỬ").strip().upper()
    font_size = int(stamp_spec.get("font_size") or 24)
    font = _load_bold_font(font_size, mono=False)
    probe = ImageDraw.Draw(Image.new("RGBA", (16, 16), (0, 0, 0, 0)))
    bb = probe.textbbox((0, 0), text, font=font, stroke_width=2)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    pad_x, pad_y = 20, 16
    img = Image.new("RGBA", (tw + pad_x * 2, th + pad_y * 2), (0, 0, 0, 0))
    x, y = pad_x - bb[0], pad_y - bb[1]
    _draw_zero_box_shadow_text(
        img,
        (x, y),
        text,
        font,
        fill=(248, 250, 252, 168),
        stroke_width=2,
        stroke_fill=(8, 10, 14, 156),
        ambient_blur=4.5,
        contact_blur=1.8,
    )
    return img, font_size


def render_prestige_dateline_png(
    stamp_spec: dict[str, Any],
    width: int = WIDTH,
) -> tuple[Image.Image, int]:
    """Render clean floating Zero-Box cinema dateline (`<= 5` words, `#F8FAFC`/`#FFE066`, optical shadow ONLY)."""
    raw = str(stamp_spec.get("headline") or stamp_spec.get("text") or "").strip()
    if not raw:
        raise ValueError("prestige_dateline requires non-empty headline text")
    text = _trim_dateline_words(raw, max_words=5)
    if not text:
        raise ValueError("prestige_dateline requires non-empty headline text")

    pad_x, pad_y, stroke_w = 36, 26, 3
    target_sz = max(42, int(stamp_spec.get("font_size") or 50))
    max_text_w = max(180, width - 96 - pad_x * 2)
    font, font_size = _fit_bold_font(text, max_text_w, target_sz, 36, stroke_w=stroke_w)

    probe = ImageDraw.Draw(Image.new("RGBA", (16, 16), (0, 0, 0, 0)))
    bb = probe.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    cw = min(width - 96, tw + pad_x * 2)
    ch = th + pad_y * 2
    img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))

    primary_col = (
        ZERO_BOX_GOLD_RGBA
        if str(stamp_spec.get("text_color") or "").lower() == "gold"
        else ZERO_BOX_WHITE_RGBA
    )
    _draw_zero_box_colored_tokens(
        img,
        cw // 2,
        pad_y,
        text,
        font,
        primary_fill=primary_col,
        accent_fill=ZERO_BOX_GOLD_RGBA,
        stroke_width=stroke_w,
        ambient_blur=8.0,
        contact_blur=2.8,
    )
    return img, font_size


def render_heroic_banner_png(
    stamp_spec: dict[str, Any],
    width: int = WIDTH,
    height: int = HEIGHT,
) -> tuple[Image.Image, int]:
    """Render giant Zero-Box uppercase banner (`>= 132px`, `<= 4` words, zero pills/bars/boxes)."""
    del height
    text = str(stamp_spec.get("headline") or stamp_spec.get("text") or "").strip().upper()
    words = text.split()
    if not (1 <= len(words) <= MAX_OVERLAY_WORDS):
        raise ValueError(
            f"Heroic banner requires 1..{MAX_OVERLAY_WORDS} words, got {len(words)}: {text!r}"
        )

    font_size = max(MIN_OVERLAY_FONT_SIZE, int(stamp_spec.get("font_size") or 136))
    font = _load_bold_font(font_size, mono=False)
    stroke_w = 6
    max_line_w = min(width - 140, 1260)
    lines = _split_balanced_lines(words, font, max_line_w=max_line_w, stroke_w=stroke_w)

    probe = ImageDraw.Draw(Image.new("RGBA", (16, 16), (0, 0, 0, 0)))
    line_boxes = [probe.textbbox((0, 0), ln, font=font, stroke_width=stroke_w) for ln in lines]
    line_ws = [b[2] - b[0] for b in line_boxes]
    line_hs = [b[3] - b[1] for b in line_boxes]
    line_gap = 18
    pad_x, pad_top, pad_bot = 40, 32, 34

    canvas_w = min(width - 40, max(line_ws) + pad_x * 2 + 24)
    text_block_h = sum(line_hs) + line_gap * (len(lines) - 1)
    canvas_h = max(184, pad_top + text_block_h + pad_bot)

    banner = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    primary_color = (
        ZERO_BOX_WHITE_RGBA
        if str(stamp_spec.get("text_color") or "").lower() in ("ivory", "white")
        else ZERO_BOX_GOLD_RGBA
    )
    cur_y = (canvas_h - text_block_h) // 2
    for ln, lh in zip(lines, line_hs, strict=True):
        _draw_zero_box_colored_tokens(
            banner,
            canvas_w // 2,
            cur_y,
            ln,
            font,
            primary_fill=primary_color,
            accent_fill=ZERO_BOX_GOLD_RGBA,
            stroke_width=stroke_w,
            ambient_blur=10.0,
            contact_blur=3.6,
        )
        cur_y += lh + line_gap

    return banner, font_size


def _split_balanced_lines(
    words: list[str],
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_line_w: int,
    stroke_w: int = 4,
) -> list[str]:
    text = " ".join(words)
    probe = ImageDraw.Draw(Image.new("RGBA", (16, 16), (0, 0, 0, 0)))
    single_bb = probe.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
    if (single_bb[2] - single_bb[0]) <= max_line_w or len(words) <= 1:
        return [text]
    best_split = max(1, len(words) // 2)
    best_diff = 10**9
    for cut in range(1, len(words)):
        l1, l2 = " ".join(words[:cut]), " ".join(words[cut:])
        w1 = probe.textbbox((0, 0), l1, font=font, stroke_width=stroke_w)[2]
        w2 = probe.textbbox((0, 0), l2, font=font, stroke_width=stroke_w)[2]
        diff = abs(w1 - w2) + (5000 if max(w1, w2) > max_line_w else 0)
        if diff < best_diff:
            best_diff = diff
            best_split = cut
    return [" ".join(words[:best_split]), " ".join(words[best_split:])]


def render_v7_hook_headline_png(
    stamp_spec: dict[str, Any],
    width: int = WIDTH,
) -> tuple[Image.Image, int]:
    """Render giant `1-3` word Zero-Box cinema display title (`128-156px` on `1440px` width, `0` box fill)."""
    raw_text = str(stamp_spec.get("headline") or stamp_spec.get("text") or "").strip()
    norm_text = normalize_spoken_vn_numbers(raw_text).upper()
    raw_words = [w for w in norm_text.split() if w and w not in _STANDALONE_SEPARATORS]
    if not raw_words:
        raise ValueError(f"v7_hook_headline requires 1..3 words, got 0: {raw_text!r}")
    if len(raw_words) > 3:
        if stamp_spec.get("auto_trim"):
            words = _condense_to_max_words(norm_text, max_words=3)
        else:
            raise ValueError(f"v7_hook_headline requires 1..3 words, got {len(raw_words)}: {raw_text!r}")
    else:
        words = raw_words

    w_scale = width / float(WIDTH)
    min_px = max(64, int(round(128 * w_scale)))
    max_px = max(min_px, int(round(156 * w_scale)))
    default_px = int(round(140 * w_scale))
    req_size = int(stamp_spec.get("font_size") or default_px)
    font_size = max(min_px, min(max_px, req_size))

    stroke_w = max(3, int(round(5 * w_scale)))
    max_line_w = min(width - 136, int(round(1224 * w_scale)))
    font = _load_bold_font(font_size, mono=False)
    lines = _split_balanced_lines(words, font, max_line_w=max_line_w, stroke_w=stroke_w)

    probe = ImageDraw.Draw(Image.new("RGBA", (16, 16), (0, 0, 0, 0)))
    while max((probe.textbbox((0, 0), ln, font=font, stroke_width=stroke_w)[2] - probe.textbbox((0, 0), ln, font=font, stroke_width=stroke_w)[0]) for ln in lines) > max_line_w and font_size > min_px:
        font_size -= 2
        font = _load_bold_font(font_size, mono=False)
        lines = _split_balanced_lines(words, font, max_line_w=max_line_w, stroke_w=stroke_w)

    line_boxes = [probe.textbbox((0, 0), ln, font=font, stroke_width=stroke_w) for ln in lines]
    line_ws = [b[2] - b[0] for b in line_boxes]
    line_hs = [b[3] - b[1] for b in line_boxes]

    raw_kicker = str(stamp_spec.get("kicker") or "").strip()
    kicker = _trim_dateline_words(raw_kicker, max_words=4) if raw_kicker else ""
    kicker_sz = max(22, int(round(32 * w_scale)))
    kicker_font = _load_bold_font(kicker_sz, mono=False)
    kicker_bb = probe.textbbox((0, 0), kicker, font=kicker_font, stroke_width=2) if kicker else (0, 0, 0, 0)
    kicker_w = (kicker_bb[2] - kicker_bb[0]) if kicker else 0
    kicker_h = (kicker_bb[3] - kicker_bb[1] + 16) if kicker else 0

    pad_x = max(28, int(round(44 * w_scale)))
    pad_top = max(22, int(round(30 * w_scale)))
    pad_bot = max(24, int(round(34 * w_scale)))
    line_gap = max(10, int(round(16 * w_scale)))

    canvas_w = min(width - 60, max(max(line_ws), kicker_w + 24) + pad_x * 2)
    text_block_h = sum(line_hs) + line_gap * (len(lines) - 1)
    canvas_h = pad_top + kicker_h + text_block_h + pad_bot

    img = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    cur_y = pad_top
    if kicker:
        kx = (canvas_w - kicker_w) // 2 - kicker_bb[0]
        ky = cur_y - kicker_bb[1]
        _draw_zero_box_shadow_text(
            img,
            (kx, ky),
            kicker,
            kicker_font,
            fill=ZERO_BOX_GOLD_RGBA,
            stroke_width=2,
            ambient_blur=6.0,
            contact_blur=2.2,
        )
        cur_y += kicker_h

    primary_col = (
        ZERO_BOX_GOLD_RGBA
        if str(stamp_spec.get("text_color") or "").lower() == "gold"
        else ZERO_BOX_WHITE_RGBA
    )
    for ln, lh in zip(lines, line_hs, strict=True):
        _draw_zero_box_colored_tokens(
            img,
            canvas_w // 2,
            cur_y,
            ln,
            font,
            primary_fill=primary_col,
            accent_fill=ZERO_BOX_GOLD_RGBA,
            stroke_width=stroke_w,
            ambient_blur=10.5,
            contact_blur=3.6,
        )
        cur_y += lh + line_gap

    return img, font_size


def _strip_vs_tokens(text: str) -> str:
    cleaned = re.sub(r"\b(?:VS\.?|VERSUS)\b", " ", str(text or ""), flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", cleaned).strip()


def render_v7_stat_versus_png(
    stamp_spec: dict[str, Any],
    width: int = WIDTH,
) -> tuple[Image.Image, int]:
    """Render clean Zero-Box giant contrast typography (`#FFE066` & `#F8FAFC`, <=2px hairline, ZERO dark box, ZERO `VS` pill)."""
    raw_headline = _strip_vs_tokens(str(stamp_spec.get("headline") or stamp_spec.get("text") or ""))
    raw_subline = _strip_vs_tokens(str(stamp_spec.get("subline") or ""))
    raw_kicker = _strip_vs_tokens(str(stamp_spec.get("kicker") or ""))
    raw_left_lbl = _strip_vs_tokens(str(stamp_spec.get("left_label") or stamp_spec.get("left_title") or ""))
    raw_right_lbl = _strip_vs_tokens(str(stamp_spec.get("right_label") or stamp_spec.get("right_title") or ""))
    raw_left_stat = _strip_vs_tokens(str(stamp_spec.get("left_stat") or stamp_spec.get("left_value") or ""))
    raw_right_stat = _strip_vs_tokens(str(stamp_spec.get("right_stat") or stamp_spec.get("right_value") or ""))

    headline = normalize_spoken_vn_numbers(raw_headline).upper()
    subline = normalize_spoken_vn_numbers(raw_subline).upper()
    kicker = _trim_dateline_words(raw_kicker, max_words=4) if raw_kicker else ""
    left_label = _trim_dateline_words(raw_left_lbl, max_words=4) if raw_left_lbl else ""
    right_label = _trim_dateline_words(raw_right_lbl, max_words=4) if raw_right_lbl else ""
    left_stat = " ".join(_condense_to_max_words(raw_left_stat, max_words=4)) if raw_left_stat else ""
    right_stat = " ".join(_condense_to_max_words(raw_right_stat, max_words=4)) if raw_right_stat else ""

    is_versus = bool(left_stat and right_stat)
    if not is_versus and not headline:
        raise ValueError("v7_stat_versus requires headline or left_stat + right_stat")

    w_scale = width / float(WIDTH)
    probe = ImageDraw.Draw(Image.new("RGBA", (16, 16), (0, 0, 0, 0)))

    if is_versus:
        cw = min(width - 80, int(round(1200 * w_scale)))
        mid_x = cw // 2
        col_pad = max(24, int(round(40 * w_scale)))
        col_w = max(140, mid_x - col_pad * 2)

        target_stat_sz = max(72, min(116, int(stamp_spec.get("font_size") or int(round(92 * w_scale)))))
        min_stat_sz = max(48, int(round(64 * w_scale)))
        _, sz_l = _fit_bold_font(left_stat, col_w, target_stat_sz, min_stat_sz, stroke_w=4)
        _, sz_r = _fit_bold_font(right_stat, col_w, target_stat_sz, min_stat_sz, stroke_w=4)
        font_size = min(sz_l, sz_r)
        f_stat = _load_bold_font(font_size, mono=False)

        lbl_sz = max(22, int(round(30 * w_scale)))
        f_lbl = _load_bold_font(lbl_sz, mono=False)
        eyebrow = _trim_dateline_words(headline or kicker, max_words=4) if (headline or kicker) else ""
        f_eye = _load_bold_font(max(22, int(round(28 * w_scale))), mono=False)

        sb_l = probe.textbbox((0, 0), left_stat, font=f_stat, stroke_width=4)
        sb_r = probe.textbbox((0, 0), right_stat, font=f_stat, stroke_width=4)
        stat_h = max(sb_l[3] - sb_l[1], sb_r[3] - sb_r[1])
        has_labels = bool(left_label or right_label)
        lbl_h = (probe.textbbox((0, 0), left_label or right_label, font=f_lbl, stroke_width=2)[3] + 14) if has_labels else 0
        eye_bb = probe.textbbox((0, 0), eyebrow, font=f_eye, stroke_width=2) if eyebrow else (0, 0, 0, 0)
        eye_h = (eye_bb[3] - eye_bb[1] + 18) if eyebrow else 0

        pad_top, pad_bot = 28, 32
        ch = max(180, pad_top + eye_h + lbl_h + stat_h + pad_bot)
        img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))

        cur_y = pad_top
        if eyebrow:
            ew = eye_bb[2] - eye_bb[0]
            _draw_zero_box_shadow_text(
                img,
                ((cw - ew) // 2 - eye_bb[0], cur_y - eye_bb[1]),
                eyebrow,
                f_eye,
                fill=(248, 250, 252, 224),
                stroke_width=2,
                ambient_blur=6.0,
                contact_blur=2.2,
            )
            cur_y += eye_h

        # Minimalist 2px vertical hairline ONLY (zero box, zero red VS pill!)
        hair_top = cur_y + 4
        hair_bot = cur_y + lbl_h + stat_h - 4
        if hair_bot > hair_top + 12:
            ImageDraw.Draw(img, "RGBA").line(
                [(mid_x, hair_top), (mid_x, hair_bot)],
                fill=(248, 250, 252, 118),
                width=2,
            )

        left_cx = mid_x // 2
        right_cx = mid_x + (cw - mid_x) // 2
        if has_labels:
            for lbl_txt, cx_col in ((left_label, left_cx), (right_label, right_cx)):
                if not lbl_txt:
                    continue
                lb = probe.textbbox((0, 0), lbl_txt, font=f_lbl, stroke_width=2)
                lw = lb[2] - lb[0]
                _draw_zero_box_shadow_text(
                    img,
                    (cx_col - lw // 2 - lb[0], cur_y - lb[1]),
                    lbl_txt,
                    f_lbl,
                    fill=ZERO_BOX_WHITE_RGBA,
                    stroke_width=2,
                    ambient_blur=6.0,
                    contact_blur=2.2,
                )
            cur_y += lbl_h

        for stat_txt, cx_col, st_col, sbb in (
            (left_stat, left_cx, ZERO_BOX_GOLD_RGBA, sb_l),
            (right_stat, right_cx, ZERO_BOX_WHITE_RGBA, sb_r),
        ):
            sw_px = sbb[2] - sbb[0]
            _draw_zero_box_shadow_text(
                img,
                (cx_col - sw_px // 2 - sbb[0], cur_y - sbb[1]),
                stat_txt,
                f_stat,
                fill=st_col,
                stroke_width=4,
                ambient_blur=9.5,
                contact_blur=3.2,
            )
        return img, font_size

    # Single Zero-Box tactical figure / evidence callout
    clean_head_words = _condense_to_max_words(headline, max_words=5)
    target_head_sz = max(68, min(108, int(stamp_spec.get("font_size") or int(round(84 * w_scale)))))
    f_head = _load_bold_font(target_head_sz, mono=False)
    font_size = target_head_sz
    max_line_w = min(width - 140, int(round(1120 * w_scale)))
    lines = _split_balanced_lines(clean_head_words, f_head, max_line_w=max_line_w, stroke_w=4)
    l_boxes = [probe.textbbox((0, 0), ln, font=f_head, stroke_width=4) for ln in lines]

    f_kick = _load_bold_font(max(22, int(round(28 * w_scale))), mono=False)
    f_sub = _load_bold_font(max(26, int(round(36 * w_scale))), mono=False)
    clean_sub = _trim_dateline_words(subline, max_words=4) if subline else ""

    kb = probe.textbbox((0, 0), kicker, font=f_kick, stroke_width=2) if kicker else (0, 0, 0, 0)
    sb = probe.textbbox((0, 0), clean_sub, font=f_sub, stroke_width=3) if clean_sub else (0, 0, 0, 0)
    max_lw = max(b[2] - b[0] for b in l_boxes)
    pad_x, pad_top, pad_bot = 40, 28, 32
    cw = min(width - 80, max(max_lw, kb[2] - kb[0], sb[2] - sb[0]) + pad_x * 2)
    text_h = sum(b[3] - b[1] for b in l_boxes) + 14 * (len(lines) - 1)
    kick_h = ((kb[3] - kb[1]) + 14) if kicker else 0
    sub_h = ((sb[3] - sb[1]) + 16) if clean_sub else 0
    ch = max(164, pad_top + kick_h + text_h + sub_h + pad_bot)

    img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    cur_y = (ch - (kick_h + text_h + sub_h)) // 2
    if kicker:
        kw = kb[2] - kb[0]
        _draw_zero_box_shadow_text(
            img,
            ((cw - kw) // 2 - kb[0], cur_y - kb[1]),
            kicker,
            f_kick,
            fill=ZERO_BOX_GOLD_RGBA,
            stroke_width=2,
            ambient_blur=6.0,
            contact_blur=2.2,
        )
        cur_y += kick_h

    for ln, bb in zip(lines, l_boxes, strict=True):
        _draw_zero_box_colored_tokens(
            img,
            cw // 2,
            cur_y,
            ln,
            f_head,
            primary_fill=ZERO_BOX_WHITE_RGBA,
            accent_fill=ZERO_BOX_GOLD_RGBA,
            stroke_width=4,
            ambient_blur=9.5,
            contact_blur=3.2,
        )
        cur_y += (bb[3] - bb[1]) + 14

    if clean_sub:
        _draw_zero_box_colored_tokens(
            img,
            cw // 2,
            cur_y + 2,
            clean_sub,
            f_sub,
            primary_fill=ZERO_BOX_WHITE_RGBA,
            accent_fill=ZERO_BOX_GOLD_RGBA,
            stroke_width=3,
            ambient_blur=7.0,
            contact_blur=2.5,
        )
    return img, font_size


def is_subtitle_muted_beat(beat: dict[str, Any]) -> bool:
    """Return True when burned-in subtitles must be suppressed to protect battle maps / cutaways."""
    if beat.get("mute_subtitles") is False:
        return False
    if bool(beat.get("mute_subtitles")) or bool(beat.get("suppress_subtitles")):
        return True
    sub_mode = str(beat.get("subtitle_mode") or "").strip().lower()
    if sub_mode in ("mute", "none", "off", "suppress"):
        return True

    if beat.get("tactical_map_spec") or beat.get("map_preset") or beat.get("battle_map_preset"):
        return True

    for field in (
        "scene_type",
        "map_engine",
        "shot_class",
        "modality",
        "visual_modality",
        "cutaway_kind",
        "fx_kind",
        "rig_id",
        "asset_mode",
        "asset_mode_override",
        "role",
    ):
        val = str(beat.get(field) or "").strip().lower()
        if not val:
            continue
        if (
            val in MAP_SUBTITLE_MUTE_TOKENS
            or val.startswith("tactical_battle_map")
            or val.startswith("map_cutaway")
            or val == "cutaway_silk_map"
        ):
            return True
    return False


def resolve_subtitle_mute_windows(
    short_spec: dict[str, Any] | None,
    timings: dict[str, Any] | None,
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """Return `(mute_windows, top_shift_windows)` in seconds from `short_spec` and `timings`."""
    if not isinstance(short_spec, dict) or not isinstance(timings, dict):
        return [], []
    spec_beats = list(short_spec.get("beats") or [])
    timing_beats = list(timings.get("beats") or [])
    if not spec_beats or not timing_beats:
        return [], []

    timing_by_id = {str(tb.get("beat_id")): tb for tb in timing_beats if tb.get("beat_id") is not None}
    raw_mute: list[tuple[float, float]] = []
    raw_top: list[tuple[float, float]] = []

    for idx, sb in enumerate(spec_beats):
        bid = str(sb.get("beat_id") or "")
        tb = timing_by_id.get(bid) or (timing_beats[idx] if idx < len(timing_beats) else None)
        if tb is None:
            continue
        s_sec = float(tb.get("start_sec", 0.0))
        e_sec = float(tb.get("end_sec", s_sec))
        if e_sec <= s_sec:
            continue
        if is_subtitle_muted_beat(sb):
            raw_mute.append((s_sec, e_sec))
        elif (
            bool(sb.get("shift_subtitles_top"))
            or str(sb.get("subtitle_safe_zone") or "").strip().lower() == "top"
        ):
            raw_top.append((s_sec, e_sec))

    def _merge(intervals: list[tuple[float, float]]) -> list[tuple[float, float]]:
        if not intervals:
            return []
        ordered = sorted(intervals)
        merged = [ordered[0]]
        for s0, e0 in ordered[1:]:
            if s0 <= merged[-1][1] + 0.02:
                merged[-1] = (merged[-1][0], max(merged[-1][1], e0))
            else:
                merged.append((s0, e0))
        return merged

    return _merge(raw_mute), _merge(raw_top)


def _subtract_intervals(
    seg: tuple[float, float],
    mutes: list[tuple[float, float]],
    *,
    min_keep_sec: float = 0.24,
) -> list[tuple[float, float]]:
    pieces = [seg]
    for ms, me in mutes:
        nxt: list[tuple[float, float]] = []
        for s0, e0 in pieces:
            if me <= s0 or ms >= e0:
                nxt.append((s0, e0))
                continue
            if ms > s0:
                nxt.append((s0, ms))
            if me < e0:
                nxt.append((me, e0))
        pieces = nxt
    return [(s0, e0) for s0, e0 in pieces if (e0 - s0) >= min_keep_sec]


_ASS_TAG_RE = re.compile(r"\{[^}]*\}")
_ASS_COLOR_TAG_RE = re.compile(r"(\\(?:1?c))&H([0-9A-Fa-f]{6,8})&?")


def _remap_ass_inline_color(match: re.Match[str]) -> str:
    prefix, hex_bgr = match.group(1), match.group(2)
    core = hex_bgr[-6:]
    b = int(core[0:2], 16)
    g = int(core[2:4], 16)
    r = int(core[4:6], 16)
    # Any gold/amber/crimson/red highlight maps to luminous warm gold #FFE066; neutral white/ivory maps to #F8FAFC
    is_neutral_white = (r >= 225 and g >= 225 and b >= 210 and (max(r, g, b) - min(r, g, b)) <= 48)
    target = V12_ASS_WHITE_TAG if is_neutral_white else V12_ASS_GOLD_TAG
    return f"{prefix}{target}"


def _format_v12_ass_card_tokens(
    words: list[str],
    *,
    top_shifted: bool = False,
    emphatic: bool = False,
) -> str:
    pos_tag = r"\an8\pos(720,380)" if top_shifted else ""
    head = f"{{{pos_tag}\\fscx105\\fscy105\\t(0,70,\\fscx100\\fscy100)}}"
    parts = [head]
    for idx, tok in enumerate(words):
        sep = " " if idx < len(words) - 1 else ""
        is_gold = bool(re.search(r"\d|[!?]", tok)) or (emphatic and idx == len(words) - 1)
        col = V12_ASS_GOLD_TAG if is_gold else V12_ASS_WHITE_TAG
        parts.append(f"{{\\c{col}}}{tok}{sep}")
    return "".join(parts)


def _resolve_beat_id_for_time(t_sec: float, timings: dict[str, Any] | None) -> str:
    if not timings:
        return ""
    for tb in timings.get("beats") or []:
        s_sec = float(tb.get("start_sec", 0.0))
        e_sec = float(tb.get("end_sec", s_sec))
        if (s_sec - 0.02) <= t_sec <= (e_sec + 0.02):
            return str(tb.get("beat_id", ""))
    return ""


def sanitize_v12_ass_subtitles(
    ass_path: Path,
    out_ass: Path,
    *,
    short_spec: dict[str, Any] | None = None,
    timings: dict[str, Any] | None = None,
    max_words_per_card: int = MAX_V12_SUBTITLE_WORDS,
) -> dict[str, Any]:
    """Enforce V12 Clean Subtitle Contract on an ASS file before FFmpeg burn-in:
    1. Flatten non-muted ASS Dialogue cards across adjacent cards in the same sentence/beat (`gap < 0.35s`)
       and collapse spoken Vietnamese numbers across the continuous word stream (`"1442"`, `"48 giờ"`, `"62 tuổi"`).
    2. Re-chunk cleanly into compound-safe `1..3` word cards (`max_words_per_card=3`).
    3. Enforce high-contrast `#F8FAFC` + `#FFE066` gold emphasis (ban dark-red fills & `BorderStyle=3` boxes).
    4. Automatically mute/suppress burned-in subtitles during `tactical_battle_map_v9` / `map_cutaway` / `mute_subtitles: true` beats.
    """
    mute_windows, top_windows = resolve_subtitle_mute_windows(short_spec, timings)
    eff_max_words = max(1, int(max_words_per_card))
    raw_lines = ass_path.read_text(encoding="utf-8").splitlines()

    header_lines: list[str] = []
    dialogue_lines: list[str] = []
    in_events = False
    in_styles = False
    muted_count = 0
    non_muted_input_events = 0
    normalized_events = 0
    non_muted_cards: list[dict[str, Any]] = []

    for line in raw_lines:
        s = line.strip()
        if s.startswith("["):
            in_events = s.lower() == "[events]"
            in_styles = s.lower() == "[v4+ styles]"
            header_lines.append(line)
            continue

        if in_styles and s.startswith("Style:"):
            st_parts = line[len("Style:") :].split(",")
            if len(st_parts) >= 23:
                st_name = st_parts[0].strip().lower()
                # Ban dark-red PrimaryColour/SecondaryColour and enforce BorderStyle=1 (zero box!)
                prim = "&H0066E0FF" if ("yellow" in st_name or "gold" in st_name) else V12_ASS_WHITE
                st_parts[3] = prim
                st_parts[4] = prim
                st_parts[15] = "1"
                header_lines.append("Style:" + ",".join(st_parts))
                continue

        if not in_events:
            header_lines.append(line)
            continue

        if not s.startswith("Dialogue:"):
            header_lines.append(line)
            continue

        parts = s[len("Dialogue:") :].lstrip().split(",", 9)
        if len(parts) < 10:
            continue
        ev_s = _parse_ass_ts(parts[1])
        ev_e = _parse_ass_ts(parts[2])
        if ev_e <= ev_s:
            continue

        kept_spans = _subtract_intervals((ev_s, ev_e), mute_windows)
        if not kept_spans:
            muted_count += 1
            continue

        raw_txt = parts[9]
        plain_txt = re.sub(r"\s+", " ", _ASS_TAG_RE.sub("", raw_txt)).strip()
        if not plain_txt:
            continue
        raw_tokens = [w for w in plain_txt.split() if w]
        if not raw_tokens:
            continue

        non_muted_input_events += 1
        is_emphatic_style = "red" in parts[3].strip().lower()
        if is_emphatic_style:
            parts[3] = "KineticYellow" if any("Style: KineticYellow" in h for h in header_lines) else parts[3]

        weights = [max(1, len(re.sub(r"[^A-Za-zÀ-ỹ0-9]", "", w)) or len(w)) for w in raw_tokens]
        tot_weight = float(sum(weights))

        for sp_s, sp_e in kept_spans:
            mid_t = 0.5 * (sp_s + sp_e)
            is_top = any(ts <= mid_t <= te for ts, te in top_windows)
            beat_id = _resolve_beat_id_for_time(mid_t, timings)
            span_dur = sp_e - sp_s
            acc_w = 0.0
            card_words: list[dict[str, Any]] = []
            for tok, cw in zip(raw_tokens, weights, strict=True):
                w_s = sp_s + span_dur * (acc_w / tot_weight)
                acc_w += cw
                w_e = sp_s + span_dur * (acc_w / tot_weight)
                card_words.append({
                    "word": tok,
                    "start": w_s,
                    "end": w_e,
                    "beat_id": beat_id,
                    "_ass_parts": list(parts[:9]),
                    "_is_top": is_top,
                    "_emphatic_style": is_emphatic_style,
                })
            ends_sentence = is_emphatic_style or bool(re.search(r"[.!?…][\"'”’)\]]*$", plain_txt))
            non_muted_cards.append({
                "start": sp_s,
                "end": sp_e,
                "beat_id": beat_id,
                "is_top": is_top,
                "ends_sentence": ends_sentence,
                "words": card_words,
            })

    # Group adjacent non-muted cards within the same sentence/beat (gap < 0.35s) into continuous word streams
    streams: list[list[dict[str, Any]]] = []
    for card in non_muted_cards:
        if not streams:
            streams.append([card])
            continue
        prev = streams[-1][-1]
        gap = float(card["start"]) - float(prev["end"])
        same_beat = card["beat_id"] == prev["beat_id"]
        same_zone = card["is_top"] == prev["is_top"]
        if gap < 0.35 and same_beat and same_zone and not prev["ends_sentence"]:
            streams[-1].append(card)
        else:
            streams.append([card])

    for s_idx, stream in enumerate(streams):
        stream_start = float(stream[0]["start"])
        stream_end = float(stream[-1]["end"])
        flat_words: list[dict[str, Any]] = []
        for card in stream:
            for w in card["words"]:
                item = dict(w)
                item["seg_idx"] = s_idx
                item["seg_end"] = stream_end
                flat_words.append(item)

        norm_words = normalize_word_tokens_vn_numbers(flat_words, max_gap_sec=0.35)
        if len(norm_words) != len(flat_words) or [x["word"] for x in norm_words] != [x["word"] for x in flat_words]:
            normalized_events += 1

        phrases = group_words_into_vn_phrases(
            norm_words,
            min_duration_sec=0.40,
            normalize_numbers=False,
            max_words=eff_max_words,
        )
        for p_idx, ph in enumerate(phrases):
            ws = max(stream_start, float(ph["start"]))
            we = min(stream_end, float(ph["end"]))
            if p_idx + 1 < len(phrases):
                next_ws = float(phrases[p_idx + 1]["start"])
                we = min(we, next_ws)
                if (we - ws) < 0.40 and (next_ws - ws) >= 0.40:
                    we = min(stream_end, next_ws, ws + 0.40)
            elif (we - ws) < 0.40 and (stream_end - ws) >= 0.40:
                we = min(stream_end, ws + 0.40)
            if (we - ws) < 0.04:
                continue

            ph_words = ph.get("words") or []
            tok_texts = [str(w.get("_clean") or w.get("word") or "").strip() for w in ph_words]
            tok_texts = [t for t in tok_texts if t]
            if not tok_texts:
                continue
            first_w = ph_words[0]
            base_parts = list(first_w.get("_ass_parts") or ["0", "0:00:00.00", "0:00:00.00", "V12Clean", "", "0", "0", "0", ""])
            is_top = bool(first_w.get("_is_top", False))
            is_emphatic = bool(ph.get("emphatic")) or any(bool(w.get("_emphatic_style")) for w in ph_words)
            base_parts[1] = _fmt_ass_ts(ws)
            base_parts[2] = _fmt_ass_ts(we)
            dialogue_lines.append(
                "Dialogue: "
                + ",".join(base_parts)
                + ","
                + _format_v12_ass_card_tokens(tok_texts, top_shifted=is_top, emphatic=is_emphatic)
            )

    split_cards_added = max(0, len(dialogue_lines) - non_muted_input_events)
    out_ass.parent.mkdir(parents=True, exist_ok=True)
    out_ass.write_text("\n".join(header_lines + dialogue_lines) + "\n", encoding="utf-8")
    return {
        "out_ass": str(out_ass),
        "mute_windows": mute_windows,
        "top_shift_windows": top_windows,
        "muted_events": muted_count,
        "normalized_events": normalized_events,
        "split_cards_added": split_cards_added,
        "dialogue_count": len(dialogue_lines),
    }


def build_hud_stamps(
    short_spec: dict[str, Any],
    timings: dict[str, Any],
    hud_out_dir: Path,
    preview_path: Path,
    bundle_hud_dir: Path | None = None,
    width: int = WIDTH,
    height: int = HEIGHT,
) -> list[dict[str, Any]]:
    """Render Zero-Box typography stamp PNGs mapped cleanly to measured `audio_timings.json` windows."""
    overlay_mode = str(
        short_spec.get("overlay_mode") or short_spec.get("cinema_typography_mode") or ""
    ).strip().lower()
    stamps_spec = list(short_spec.get("hud_stamps") or [])
    if overlay_mode in ("pure_cinema", "pure_no_overlay", "none"):
        stamps_spec = [s for s in stamps_spec if str(s.get("kind") or "") == "ai_disclosure_pill"]
    if not stamps_spec:
        return []

    is_v7 = is_viral_v7_spec(short_spec)
    beat_by_id = {str(b["beat_id"]): b for b in timings["beats"]}
    spec_beat_by_id = {str(b.get("beat_id")): b for b in (short_spec.get("beats") or []) if b.get("beat_id") is not None}
    total_dur = float(timings["total_duration_sec"])
    hud_out_dir.mkdir(parents=True, exist_ok=True)
    if bundle_hud_dir is not None:
        bundle_hud_dir.mkdir(parents=True, exist_ok=True)

    rendered_cards: list[tuple[dict[str, Any], Image.Image]] = []
    hud_entries: list[dict[str, Any]] = []

    for idx_s, stamp_spec in enumerate(stamps_spec):
        beat_id = str(stamp_spec["beat_id"])
        if beat_id not in beat_by_id:
            raise KeyError(f"HUD stamp beat_id {beat_id!r} not found in audio_timings.json")
        sb_ref = spec_beat_by_id.get(beat_id)
        kind = str(stamp_spec.get("kind") or "heroic_banner")
        if sb_ref is not None and is_subtitle_muted_beat(sb_ref) and kind != "ai_disclosure_pill" and not stamp_spec.get("allow_on_map"):
            continue

        tb = beat_by_id[beat_id]
        end_beat_id = str(stamp_spec.get("end_beat_id") or "").strip()
        tb_end = beat_by_id.get(end_beat_id, tb) if end_beat_id else tb
        b_start, b_end = float(tb["start_sec"]), float(tb_end["end_sec"])

        if kind == "v7_hook_headline":
            hud_start = float(stamp_spec.get("hud_start") if stamp_spec.get("hud_start") is not None else max(0.08, b_start + 0.05))
            default_end = min(total_dur - 0.12, b_end - 0.10)
            if not end_beat_id and b_start < 0.5:
                default_end = min(default_end, max(hud_start + 2.4, 3.05))
            hud_end = float(stamp_spec.get("hud_end") if stamp_spec.get("hud_end") is not None else default_end)
        else:
            hud_start = float(stamp_spec.get("hud_start") if stamp_spec.get("hud_start") is not None else max(0.15 if end_beat_id else 0.22, b_start + (0.05 if end_beat_id else 0.15)))
            hud_end = float(stamp_spec.get("hud_end") if stamp_spec.get("hud_end") is not None else min(total_dur - 0.15, b_end - 0.12))
        hud_dur = max(1.2, hud_end - hud_start)
        if hud_end <= hud_start:
            raise RuntimeError(f"Invalid HUD window for {beat_id}: {hud_start:.3f}..{hud_end:.3f}")

        if kind == "heroic_banner":
            patch, font_size = render_heroic_banner_png(dict(stamp_spec), width=width, height=height)
            anchor_y = int(stamp_spec.get("anchor_y", 150))
        elif kind == "v7_hook_headline":
            eff_hook = dict(stamp_spec)
            eff_hook.setdefault("auto_trim", True)
            patch, font_size = render_v7_hook_headline_png(eff_hook, width=width)
            anchor_y = int(stamp_spec.get("anchor_y", 205))
        elif kind == "v7_stat_versus":
            patch, font_size = render_v7_stat_versus_png(stamp_spec, width=width)
            anchor_y = int(stamp_spec.get("anchor_y", 235))
        elif kind == "chronicle_stamp":
            patch, font_size = render_chronicle_stamp_png(stamp_spec, width=width)
            anchor_y = int(stamp_spec.get("anchor_y", 2140))
        elif kind == "prestige_dateline":
            patch, font_size = render_prestige_dateline_png(stamp_spec, width=width)
            anchor_y = int(stamp_spec.get("anchor_y", 132))
        elif kind == "ai_disclosure_pill":
            patch, font_size = render_ai_disclosure_pill_png(stamp_spec, width=width)
            anchor_y = int(stamp_spec.get("anchor_y", 48))
        elif kind in (
            "style_signature_hud",
            "pov_survival_gauge",
            "tactical_map_blitz_card",
            "forensic_evidence_stamp",
            "myth_vs_chronicle_split",
            "weapon_engineering_spec",
            "commander_duel_1v1",
            "eyewitness_micro_card",
            "counterfactual_branch_stamp",
            "eastern_ink_legend_card",
        ):
            style_for_hud = str(
                stamp_spec.get("style_id")
                or short_spec.get("history_style_id")
                or "S01_PRESTIGE_BATTLE_CINEMA"
            )
            cand_patch = render_style_signature_hud_png(
                style_for_hud,
                payload=stamp_spec,
                width=width,
                height=height,
                crop_to_content=True,
            ).convert("RGBA")
            # Zero-Box hard guard: never allow an external style helper to paste a dark rectangular card over video
            if has_dark_box_background(cand_patch):
                if stamp_spec.get("left_stat") and stamp_spec.get("right_stat"):
                    patch, font_size = render_v7_stat_versus_png(stamp_spec, width=width)
                else:
                    fb_spec = dict(stamp_spec)
                    fb_spec.setdefault("headline", fb_spec.get("title") or fb_spec.get("kicker") or style_for_hud)
                    patch, font_size = render_prestige_dateline_png(fb_spec, width=width)
            else:
                patch = cand_patch
                max_sig_w = max(HUD_MAX_WIDTH, width - 80)
                if patch.width > max_sig_w:
                    patch = patch.resize(
                        (max_sig_w, max(1, int(round(patch.height * (max_sig_w / float(patch.width)))))),
                        Image.Resampling.LANCZOS,
                    )
                font_size = int(stamp_spec.get("font_size") or 44)
            anchor_y = int(stamp_spec.get("anchor_y", 225))
        else:
            # Replace legacy boxed topic-widget fallback with 100% Zero-Box Cinema Typography
            if stamp_spec.get("left_stat") and stamp_spec.get("right_stat"):
                patch, font_size = render_v7_stat_versus_png(stamp_spec, width=width)
            else:
                fb_spec = dict(stamp_spec)
                fb_spec.setdefault("headline", fb_spec.get("title") or fb_spec.get("text") or kind)
                patch, font_size = render_prestige_dateline_png(fb_spec, width=width)
            anchor_y = int(stamp_spec.get("anchor_y", 132))

        png_name = f"hud_{idx_s:02d}_{beat_id}_{kind}.png"
        png_path = hud_out_dir / png_name
        patch.save(png_path, format="PNG")
        if bundle_hud_dir is not None:
            shutil.copy2(png_path, bundle_hud_dir / png_name)

        centered_x = (width - patch.width) // 2
        anchor_x = stamp_spec.get("anchor_x")
        explicit_ax_expr = str(stamp_spec.get("anchor_x_expr") or "").strip()
        if explicit_ax_expr:
            ax_expr = explicit_ax_expr
        elif anchor_x is not None:
            ax_expr = str(int(anchor_x))
        else:
            ax_expr = "(W-w)/2"
        default_motion = (
            "pop_y"
            if (kind in ("v7_hook_headline", "v7_stat_versus") or (is_v7 and kind in ("prestige_dateline", "chronicle_stamp", "heroic_banner")))
            else "static"
        )
        motion_style = str(stamp_spec.get("motion_style") or default_motion).strip().lower()
        entry = {
            "beat_id": beat_id,
            "kind": kind,
            "headline": str(stamp_spec.get("headline", "")),
            "font_size": font_size,
            "arcname": f"hud_stamps/{png_name}",
            "local_path": str(png_path),
            "width": patch.width,
            "height": patch.height,
            "centered_x": int(anchor_x) if anchor_x is not None else centered_x,
            "anchor_x_expr": ax_expr,
            "anchor_y": anchor_y,
            "motion_style": motion_style,
            "hud_start": round(hud_start, 6),
            "hud_end": round(hud_end, 6),
            "hud_dur": round(hud_dur, 6),
            "beat_start_sec": round(b_start, 6),
            "beat_end_sec": round(b_end, 6),
        }
        hud_entries.append(entry)
        rendered_cards.append((entry, patch))

    if not rendered_cards:
        return []

    header_h, label_h, row_gap, footer_pad = 104, 38, 28, 36
    total_h = header_h + footer_pad + sum(label_h + card.height + row_gap for _, card in rendered_cards)
    preview = Image.new("RGBA", (width, total_h), (14, 16, 21, 255))
    draw = ImageDraw.Draw(preview, "RGBA")
    draw.line([(90, header_h - 12), (90, total_h - 16)], fill=(54, 62, 82, 180), width=2)
    draw.line([(width - 90, header_h - 12), (width - 90, total_h - 16)], fill=(54, 62, 82, 180), width=2)

    f_title, f_lbl = _load_bold_font(30), _load_bold_font(22, mono=True)
    draw.text((48, 24), f"{short_spec.get('job_id', 'SHORT')} — ZERO-BOX CINEMA OVERLAY PREVIEW", font=f_title, fill=(246, 232, 198, 255))
    cur_y = header_h
    for entry, card in rendered_cards:
        lbl = f"{entry['beat_id']} | {entry['hud_start']:.2f}s->{entry['hud_end']:.2f}s | {entry['width']}x{entry['height']} | font={entry['font_size']}px"
        draw.text((90, cur_y), lbl, font=f_lbl, fill=(212, 168, 72, 255))
        card_y = cur_y + label_h
        preview.alpha_composite(card, dest=(entry["centered_x"], card_y))
        cur_y = card_y + card.height + row_gap

    preview_path.parent.mkdir(parents=True, exist_ok=True)
    preview.convert("RGB").save(preview_path, format="PNG")
    return hud_entries


def plan_chunked_render_timeline(
    short_spec: dict[str, Any],
    timings: dict[str, Any],
    *,
    visual_mode: str = "hybrid_2k",
    render_mode: str = "single_pass",
    clips_dir: Path | None = None,
    frames_dir: Path | None = None,
    fps: int = FPS,
    poster_frames: int = POSTER_FRAMES,
    width: int = WIDTH,
    height: int = HEIGHT,
    require_media: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Build exact frame-accurate 4-chunk render plan (`single_pass` 0 overhang or `two_pass`)."""
    if render_mode not in VALID_RENDER_MODES:
        raise ValueError(f"Unsupported render_mode={render_mode!r}; expected {VALID_RENDER_MODES}")

    classified_beats = classify_hybrid_beats(short_spec, visual_mode=visual_mode)
    t_beats = list(timings.get("beats") or [])
    if not classified_beats or len(t_beats) != len(classified_beats):
        raise RuntimeError(f"Beat count mismatch: timings={len(t_beats)} spec={len(classified_beats)}")
    for tb, sb in zip(t_beats, classified_beats, strict=True):
        if str(tb["beat_id"]) != str(sb["beat_id"]):
            raise RuntimeError(f"Beat ID mismatch: timings={tb['beat_id']} spec={sb['beat_id']}")

    total_frames = int(round(float(timings["total_duration_sec"]) * fps))
    cum_frames = int(poster_frames)
    base_list: list[int] = []
    for idx_b, tb in enumerate(t_beats):
        cum_end = total_frames if idx_b == len(t_beats) - 1 else int(round(float(tb["end_sec"]) * fps))
        bf = max(12, cum_end - cum_frames)
        cum_frames = cum_end
        base_list.append(bf)
    base_list[-1] += (total_frames - int(poster_frames)) - sum(base_list)
    assert int(poster_frames) + sum(base_list) == total_frames

    n_beats = len(classified_beats)
    num_chunks = 4 if n_beats >= 12 else min(4, max(1, n_beats // 3))
    q, r = divmod(n_beats, num_chunks)
    chunk_sizes = [q + (1 if c < r else 0) for c in range(num_chunks)]

    chunk_ends: set[int] = set()
    cur = 0
    for c_len in chunk_sizes:
        cur += c_len
        chunk_ends.add(cur - 1)

    is_v7 = is_viral_v7_spec(short_spec)
    is_v5 = bool(short_spec.get("cinematic_v5")) or is_v7
    cinema_clean = bool(short_spec.get("cinema_clean_transitions"))
    default_scr = short_spec.get("default_sub_cut_ratio")
    use_kodak_lut3d = str(short_spec.get("color_grade_mode") or "").strip().lower() == "kodak_2383_lut3d"
    kodak_lut_grade = build_kodak_2383_ffmpeg_grade("kodak_2383.cube", deflicker=True, grain_strength=4) if use_kodak_lut3d else ""
    natural_realtime_seam = bool(short_spec.get("natural_realtime_seam"))
    manifest_items: list[dict[str, Any]] = []
    for i, (sb, bf) in enumerate(zip(classified_beats, base_list, strict=True)):
        asset_mode = str(sb["asset_mode"])
        t_mode = str(sb.get("transition_mode") or "seam")
        prev_t_mode = str(classified_beats[i - 1].get("transition_mode") or "seam") if i > 0 else "none"
        prev_asset_mode = str(classified_beats[i - 1]["asset_mode"]) if i > 0 else "none"
        xf_tr = resolve_beat_xfade_transition(
            sb,
            i,
            cinematic_v5=is_v5,
            viral_v7=is_v7,
            cinema_clean_transitions=cinema_clean,
        )

        is_last_global = i == n_beats - 1
        is_single_boundary = render_mode == "single_pass" and (i in chunk_ends)
        if is_last_global or is_single_boundary:
            overlap_frames = 0
        elif asset_mode == "flow_video" and t_mode == "frame_link":
            overlap_frames = 2
        elif is_v7:
            if xf_tr == "black_dip":
                overlap_frames = 6
            elif xf_tr == "hard_impact":
                overlap_frames = 2
            else:
                overlap_frames = 4
        else:
            overlap_frames = 4 if is_v5 else 5

        render_frames = bf + overlap_frames
        trim_lead = asset_mode == "flow_video" and i > 0 and prev_asset_mode == "flow_video" and prev_t_mode == "frame_link" and ((i - 1) not in chunk_ends or render_mode == "two_pass")
        act_num = int(sb.get("act") or 2)
        if use_kodak_lut3d and not str(sb.get("color_grade_filter") or "").strip():
            v5_grade = kodak_lut_grade
        else:
            v5_grade = str(sb.get("color_grade_filter") or V5_ACT_COLOR_FILTERS.get(act_num, "")) if is_v5 else ""

        if asset_mode == "2k_native_kenburns":
            local_src = (frames_dir / f"beat_{i:02d}.png") if frames_dir is not None else None
            if require_media and (local_src is None or not local_src.is_file()):
                raise FileNotFoundError(f"Missing 2K Ken Burns frame: {local_src}")
            cam_move = str(sb.get("camera_move") or "push_in")
            manifest_items.append({
                "index": i, "beat_id": str(sb["beat_id"]), "asset_mode": asset_mode,
                "scene_type": str(sb.get("scene_type") or "live_action"), "transition_mode": t_mode,
                "exit_seam": str(sb.get("exit_seam") or "dark_opening"),
                "xfade_transition": xf_tr,
                "camera_move": cam_move, "kenburns_filter": build_kenburns_filter(cam_move, render_frames, width=width, height=height, fps=fps),
                "arcname": f"frames/beat_{i:02d}.png", "local_path": str(local_src) if local_src is not None else "",
                "raw_dur": round(render_frames / float(fps), 6), "raw_fps": float(fps),
                "base_frames": bf, "overlap_frames": overlap_frames, "render_frames": render_frames, "trim_lead_frame": False,
                "cinematic_v5": is_v5, "viral_v7": is_v7, "color_grade_filter": v5_grade,
            })
        else:
            local_src = (clips_dir / f"clip_{i:02d}.mp4") if clips_dir is not None else None
            if local_src is not None and local_src.is_file():
                rp = ffprobe_json(local_src)
                raw_dur = float(rp["format"]["duration"])
                vs = next(s for s in rp["streams"] if s.get("codec_type") == "video")
                raw_fps = _parse_rate(vs.get("r_frame_rate"), default=24.0)
                max_slowmo_stretch = float(sb.get("max_slowmo_stretch") or short_spec.get("max_slowmo_stretch") or 1.65)
                target_sec = render_frames / float(fps)
                if target_sec > raw_dur * max_slowmo_stretch:
                    raise RuntimeError(
                        f"Clip {i} ({sb['beat_id']}) render_frames={render_frames} ({target_sec:.3f}s) "
                        f"exceeds {max_slowmo_stretch:.2f}x of raw_dur={raw_dur:.4f}s"
                    )
                if target_sec > raw_dur:
                    logger.warning(
                        "Clip %d (%s) target %.3fs > raw_dur %.3fs (%.2fx slow-mo stretch <= %.2fx)",
                        i, sb["beat_id"], target_sec, raw_dur, target_sec / max(0.1, raw_dur), max_slowmo_stretch,
                    )
                if trim_lead and target_sec > (raw_dur - 1.0 / raw_fps) * max_slowmo_stretch:
                    raise RuntimeError(f"Clip {i} ({sb['beat_id']}) trim_lead exceeds {max_slowmo_stretch:.2f}x of raw_dur - 1 frame")
            else:
                if require_media:
                    raise FileNotFoundError(f"Missing Flow clip: {local_src}")
                raw_dur, raw_fps = float(sb.get("clip_duration_seconds") or 6.0), 24.0
            usable_raw_dur = None
            target_vis_dur = render_frames / float(fps)
            if natural_realtime_seam and t_mode != "frame_link":
                max_speed = float(sb.get("max_clip_speed") or 1.12)
                usable_raw_dur = min(raw_dur, target_vis_dur * max_speed)
                if trim_lead:
                    usable_raw_dur = max(usable_raw_dur, target_vis_dur + (1.0 / raw_fps))

            raw_scr = sb.get("sub_cut_ratio")
            if raw_scr is None and default_scr is not None:
                raw_scr = default_scr
            if is_v7:
                if raw_scr is not None:
                    sub_cut_ratio = None if float(raw_scr) <= 0.0 else float(raw_scr)
                elif render_frames >= int(3.4 * fps):
                    sub_cut_ratio = 0.48
                else:
                    sub_cut_ratio = None
                default_fz = (1.30, 1.34, 1.32, 1.35)[i % 4]
                focus_zoom = float(sb.get("focus_zoom") or default_fz)
                raw_fcx = float(sb["focus_cx"]) if sb.get("focus_cx") is not None else (0.38, 0.62, 0.44, 0.56)[i % 4]
                raw_fcy = float(sb["focus_cy"]) if sb.get("focus_cy") is not None else (0.22, 0.28, 0.24, 0.30)[i % 4]
                focus_cx = max(0.22, min(0.78, raw_fcx))
                focus_cy = max(0.20, min(0.38, raw_fcy))
                sub_cut_luma_flash = float(sb["sub_cut_luma_flash"]) if sb.get("sub_cut_luma_flash") is not None else 0.14
                push_in_scale = float(sb.get("push_in_scale") or 1.07)
                time_warp_tail = (
                    bool(sb.get("time_warp_tail"))
                    if sb.get("time_warp_tail") is not None
                    else (raw_dur >= 6.8 and t_mode != "frame_link")
                )
                tail_sample_start_sec = None
                tail_sample_end_sec = None
                if time_warp_tail and sub_cut_ratio is not None and not trim_lead:
                    f_a_est = int(round(render_frames * float(sub_cut_ratio)))
                    tail_vis_dur = max(0.8, (render_frames - f_a_est) / float(fps))
                    tail_need = min(raw_dur * 0.55, tail_vis_dur * 1.12)
                    t_start = max(2.2, min(4.5, raw_dur - tail_need))
                    t_end = min(raw_dur, t_start + tail_need)
                    if t_end - t_start >= max(0.8, tail_vis_dur * 0.85):
                        tail_sample_start_sec = round(t_start, 6)
                        tail_sample_end_sec = round(t_end, 6)
            else:
                sub_cut_ratio = raw_scr if is_v5 else None
                focus_zoom = float(sb.get("focus_zoom") or 1.26) if is_v5 else 1.0
                focus_cx = float(sb.get("focus_cx") if sb.get("focus_cx") is not None else 0.50)
                focus_cy = float(sb.get("focus_cy") if sb.get("focus_cy") is not None else 0.34)
                sub_cut_luma_flash = 0.0
                push_in_scale = 1.0
                time_warp_tail = False
                tail_sample_start_sec = None
                tail_sample_end_sec = None

            manifest_items.append({
                "index": i, "beat_id": str(sb["beat_id"]), "asset_mode": asset_mode,
                "scene_type": str(sb.get("scene_type") or "live_action"), "transition_mode": t_mode,
                "exit_seam": str(sb.get("exit_seam") or "dark_opening"),
                "xfade_transition": xf_tr,
                "camera_move": str(sb.get("camera_move") or "push_in"), "arcname": f"clips/clip_{i:02d}.mp4",
                "local_path": str(local_src) if local_src is not None else "",
                "raw_dur": round(raw_dur, 6), "raw_fps": round(raw_fps, 4),
                "usable_raw_dur": round(usable_raw_dur, 6) if usable_raw_dur is not None else None,
                "base_frames": bf, "overlap_frames": overlap_frames, "render_frames": render_frames, "trim_lead_frame": trim_lead,
                "cinematic_v5": is_v5, "viral_v7": is_v7,
                "overscan_scale": float(sb.get("overscan_scale") or 1.09) if is_v5 else 1.0667,
                "sub_cut_ratio": sub_cut_ratio,
                "focus_zoom": focus_zoom,
                "focus_cx": focus_cx,
                "focus_cy": focus_cy,
                "sub_cut_luma_flash": sub_cut_luma_flash,
                "push_in_scale": push_in_scale,
                "time_warp_tail": time_warp_tail,
                "tail_sample_start_sec": tail_sample_start_sec,
                "tail_sample_end_sec": tail_sample_end_sec,
                "color_grade_filter": v5_grade,
            })

    chunks_plan: list[dict[str, Any]] = []
    cursor = cum_boundary = 0
    for c_idx, c_len in enumerate(chunk_sizes):
        indices = list(range(cursor, cursor + c_len))
        cursor += c_len
        has_poster = c_idx == 0 and int(poster_frames) > 0
        chunk_base = (int(poster_frames) if has_poster else 0) + sum(manifest_items[k]["base_frames"] for k in indices)
        overhang = manifest_items[indices[-1]]["overlap_frames"]
        chk_start_frame = cum_boundary
        cum_boundary += chunk_base
        chunks_plan.append({
            "chunk_index": c_idx,
            "clip_indices": indices,
            "beat_range": f"{manifest_items[indices[0]]['beat_id']}..{manifest_items[indices[-1]]['beat_id']}",
            "has_poster": has_poster,
            "chunk_start_frame": chk_start_frame,
            "chunk_start_sec": round(chk_start_frame / float(fps), 6),
            "chunk_end_sec": round(cum_boundary / float(fps), 6),
            "chunk_base_frames": chunk_base,
            "overhang_frames": overhang,
            "expected_frames": chunk_base + overhang,
            "pass2_xfade_offset_frames": cum_boundary if (render_mode == "two_pass" and c_idx < num_chunks - 1) else None,
        })

    assert sum(chk["chunk_base_frames"] for chk in chunks_plan) == total_frames
    if render_mode == "single_pass":
        assert all(chk["overhang_frames"] == 0 for chk in chunks_plan)
        assert sum(chk["expected_frames"] for chk in chunks_plan) == total_frames
    return manifest_items, chunks_plan, total_frames


REMOTE_SINGLE_PASS_CHUNK_SCRIPT = r"""import json, shutil, subprocess, time
from pathlib import Path

work = Path(__file__).resolve().parent
t0 = time.time()
gpu_out = subprocess.check_output(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], text=True).strip()
if "T4" not in gpu_out:
    raise RuntimeError(f"Tesla T4 GPU required, got: {gpu_out}")

manifest = json.loads((work / "chunk_manifest.json").read_text(encoding="utf-8"))
pref = str(manifest.get("nvenc_preset", "p4"))
nvenc_args = None
for preset in [pref] + [p for p in ("p4", "p5", "p6") if p != pref]:
    args = [
        "-c:v", "h264_nvenc", "-profile:v", "high", "-level:v", "5.1", "-preset", preset,
        "-rc", "vbr", "-cq", "17", "-b:v", "10M", "-maxrate", "16M", "-bufsize", "24M",
        "-g", "30", "-bf", "0", "-pix_fmt", "yuv420p",
    ]
    pr = subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.08:r=30", *args, "-f", "null", "-"], capture_output=True, text=True)
    if pr.returncode == 0:
        nvenc_args = args
        break
if nvenc_args is None:
    raise RuntimeError("COLAB_NVENC_UNAVAILABLE")


def _probe_xfades():
    pr_x = subprocess.run(["ffmpeg", "-h", "filter=xfade"], capture_output=True, text=True)
    txt = (pr_x.stdout or "") + "\n" + (pr_x.stderr or "")
    out, in_tr = set(), False
    for ln in txt.splitlines():
        s = ln.strip()
        if s.startswith("transition "):
            in_tr = True
            continue
        if in_tr:
            if not s or not ln.startswith("     "):
                if out:
                    break
                continue
            tok = s.split()[0].strip().lower()
            if tok and tok != "custom":
                out.add(tok)
    return out


def _resolve_v7_xfade(tr_name, supported, out_rf, ov):
    tr_s = str(tr_name or "hard_impact").strip().lower()
    ov_i = max(1, int(ov))
    rf_i = max(ov_i + 1, int(out_rf))
    tail_a, tail_b, head_end = max(0, rf_i - max(2, ov_i)), rf_i - 1, max(1, ov_i - 1)
    if tr_s == "whip_blur":
        if "hblur" in supported:
            return "hblur", "", ""
        return "fade", f"boxblur=lr=24:lp=2:cr=8:cp=1:enable='between(n,{tail_a},{tail_b})'", f"boxblur=lr=24:lp=2:cr=8:cp=1:enable='between(n,0,{head_end})'"
    if tr_s == "luma_flash":
        xf = "fadewhite" if "fadewhite" in supported else ("dissolve" if "dissolve" in supported else "fade")
        return xf, f"eq=brightness=0.22:saturation=1.18:enable='between(n,{max(0, rf_i - 2)},{tail_b})'", "eq=brightness=0.22:saturation=1.18:enable='between(n,0,1)'"
    if tr_s == "zoom_through":
        if "zoomin" in supported:
            return "zoomin", "", ""
        return "fade", f"eq=brightness=0.08:contrast=1.08:enable='between(n,{max(0, rf_i - 2)},{tail_b})'", "eq=brightness=0.10:contrast=1.10:enable='between(n,0,2)',boxblur=lr=10:lp=1:cr=4:cp=1:enable='between(n,0,1)'"
    if tr_s == "black_dip":
        return ("fadeblack" if ("fadeblack" in supported or not supported) else "fade"), "", ""
    return "fade", "", ""


fonts_dir = work / "fonts"
if fonts_dir.is_dir():
    lf = Path.home() / ".local/share/fonts"
    lf.mkdir(parents=True, exist_ok=True)
    for ttf in fonts_dir.glob("*.ttf"):
        shutil.copy2(ttf, lf / ttf.name)
    subprocess.run(["fc-cache", "-f", str(lf)], check=False, capture_output=True)

w, h, sw, sh, fps = int(manifest["width"]), int(manifest["height"]), int(manifest["scale_w"]), int(manifest["scale_h"]), int(manifest["fps"])
poster_frames, delogo_f, c_idx = int(manifest["poster_frames"]), str(manifest.get("delogo_filter") or "").strip(), int(manifest["chunk_index"])
has_poster, expected_frames, items = bool(manifest.get("has_poster", False)) and poster_frames > 0, int(manifest["expected_frames"]), manifest["items"]
is_v7_chunk = bool(manifest.get("viral_v7", False))
supported_xfades = _probe_xfades() if is_v7_chunk else set()
huds = list(manifest.get("local_huds") or [])
has_ass_events = any(ln.strip().startswith("Dialogue:") for ln in (work / "chunk.ass").read_text(encoding="utf-8").splitlines())

head_fx, tail_fx, xfade_specs = [""] * len(items), [""] * len(items), []
for k in range(max(0, len(items) - 1)):
    ov = int(items[k]["overlap_frames"])
    if ov <= 0:
        xfade_specs.append(("concat", 0))
    elif is_v7_chunk:
        xf_name, out_f, in_f = _resolve_v7_xfade(items[k].get("xfade_transition"), supported_xfades, int(items[k]["render_frames"]), ov)
        if out_f:
            tail_fx[k] = (tail_fx[k] + "," + out_f) if tail_fx[k] else out_f
        if in_f:
            head_fx[k + 1] = (head_fx[k + 1] + "," + in_f) if head_fx[k + 1] else in_f
        xfade_specs.append((xf_name, ov))
    else:
        tr = str(items[k].get("xfade_transition") or "fade")
        if tr not in ("fade", "fadeblack", "smoothleft", "smoothright", "dissolve", "circleopen"):
            tr = "fade"
        xfade_specs.append((tr, ov))

cmd = ["ffmpeg", "-y", "-nostats"]
clip_offset = 0
if has_poster:
    cmd.extend(["-i", "poster_9x16.png"])
    clip_offset = 1
for ce in items:
    cmd.extend(["-i", ce["arcname"]])
hud_offset = clip_offset + len(items)
for hud in huds:
    cmd.extend(["-loop", "1", "-framerate", str(fps), "-t", f"{float(hud['hud_dur']):.4f}", "-i", hud["arcname"]])
wm_idx = hud_offset + len(huds)
cmd.extend(["-i", "watermark_150x150.png"])

fc = []
dseg = f"{delogo_f}," if delogo_f else ""
if has_poster:
    pn = max(1, poster_frames - 1)
    pw, ph = (int(round(w * 1.14)) // 2) * 2, (int(round(h * 1.14)) // 2) * 2
    fc.append(f"[0:v]scale={pw}:{ph}:flags=bicubic:force_original_aspect_ratio=increase,crop={pw}:{ph},setsar=1,zoompan=z='1.0+0.08*(on/{pn})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={poster_frames}:s={w}x{h}:fps={fps},setsar=1,{dseg}setpts=N/({fps}*TB),tpad=stop_mode=clone:stop_duration=0.2,fps={fps},settb=1/{fps},trim=end_frame={poster_frames},setpts=PTS-STARTPTS,fps={fps},settb=1/{fps},format=yuv420p[vposter]")

for li, ce in enumerate(items):
    inp_i, rf = clip_offset + li, int(ce["render_frames"])
    grade_f = str(ce.get("color_grade_filter") or "").strip()
    gseg = f",{grade_f}" if grade_f else ""
    edge_filters = [f for f in (head_fx[li], tail_fx[li]) if f]
    edge_seg = ("," + ",".join(edge_filters)) if edge_filters else ""
    if ce.get("asset_mode") == "2k_native_kenburns":
        fc.append(f"[{inp_i}:v]{ce['kenburns_filter']},{dseg}unsharp=3:3:0.45:3:3:0.25{gseg},setpts=N/({fps}*TB),tpad=stop_mode=clone:stop_duration=0.4,fps={fps},settb=1/{fps},trim=end_frame={rf},setpts=PTS-STARTPTS,fps={fps},settb=1/{fps},format=yuv420p{edge_seg}[vc{li}]")
    else:
        raw_dur, raw_fps = float(ce["raw_dur"]), float(ce.get("raw_fps") or 24.0)
        eff_raw = float(ce.get("usable_raw_dur") or raw_dur)
        tfirst = bool(ce.get("trim_lead_frame", False))
        rt_trim = f"trim=start=0:end={eff_raw:.6f},setpts=PTS-STARTPTS," if eff_raw < raw_dur - 0.02 else ""
        ptsf = (rf / float(fps)) / max(0.5, eff_raw - (1.0 / raw_fps if tfirst else 0.0))
        lt = f"{rt_trim}trim=start_frame=1,setpts=PTS-STARTPTS," if tfirst else rt_trim
        ov_scale = float(ce.get("overscan_scale") or (1.09 if ce.get("cinematic_v5") else 1.0667))
        fw = max(sw, (int(round(w * ov_scale)) // 2) * 2)
        fh = max(sh, (int(round(h * ov_scale)) // 2) * 2)
        cx = max(0, (fw - w) // 2 if ce.get("cinematic_v5") else (fw - w) // 3)
        cy = max(0, (fh - h) // 2 if ce.get("cinematic_v5") else (fh - h) // 3)
        scr = ce.get("sub_cut_ratio")
        f_a = int(round(rf * float(scr))) if (ce.get("cinematic_v5") and scr is not None) else 0
        is_v7_item = bool(ce.get("viral_v7", False))
        if ce.get("cinematic_v5") and 24 <= f_a <= (rf - 24):
            z1 = float(ce.get("focus_zoom") or (1.32 if is_v7_item else 1.26))
            fw1, fh1 = max(sw, (int(round(w * z1)) // 2) * 2), max(sh, (int(round(h * z1)) // 2) * 2)
            fcx, fcy = float(ce.get("focus_cx", 0.50)), float(ce.get("focus_cy", 0.34))
            if is_v7_item:
                fcy = max(0.20, fcy)
            cx1 = max(0, min(fw1 - w, int(round((fw1 - w) * fcx))))
            cy1 = max(0, min(fh1 - h, int(round((fh1 - h) * fcy))))
            flash_amp = float(ce.get("sub_cut_luma_flash") or 0.0) if is_v7_item else 0.0
            flash_seg = f",eq=brightness='if(lt(n,2),{flash_amp:.3f}*(1-n/2),0)':eval=frame" if flash_amp > 0.005 else ""
            ts_b, te_b = ce.get("tail_sample_start_sec"), ce.get("tail_sample_end_sec")
            if is_v7_item and ts_b is not None and te_b is not None and not tfirst:
                a_dur = f_a / float(fps)
                body_end = min(raw_dur, max(0.8, a_dur * 1.10))
                ptsf_a = a_dur / max(0.3, body_end)
                b_dur = (rf - f_a) / float(fps)
                ptsf_b = b_dur / max(0.3, float(te_b) - float(ts_b))
                na, nb = max(1, f_a - 1), max(1, (rf - f_a) - 1)
                fc.append(f"[{inp_i}:v]split=2[ra{li}][rb{li}]")
                fc.append(f"[ra{li}]trim=start=0:end={body_end:.6f},setpts={ptsf_a:.8f}*PTS,tpad=stop_mode=clone:stop_duration=0.4,fps={fps},settb=1/{fps},trim=end_frame={f_a},setpts=PTS-STARTPTS,scale={fw}:{fh}:flags=bicubic,zoompan=z='1.0+0.04*(in/{na})':x='(iw-iw/zoom)*0.5':y='(ih-ih/zoom)*0.34':d=1:s={w}x{h}:fps={fps},setsar=1,{dseg}unsharp=3:3:0.45:3:3:0.25{gseg}[vca{li}]")
                fc.append(f"[rb{li}]trim=start={float(ts_b):.6f}:end={float(te_b):.6f},setpts=({ptsf_b:.8f})*(PTS-STARTPTS),tpad=stop_mode=clone:stop_duration=0.4,fps={fps},settb=1/{fps},trim=end_frame={rf - f_a},setpts=PTS-STARTPTS,scale={fw1}:{fh1}:flags=bicubic,zoompan=z='1.0+0.04*(in/{nb})':x='(iw-iw/zoom)*{fcx:.4f}':y='(ih-ih/zoom)*{fcy:.4f}':d=1:s={w}x{h}:fps={fps},setsar=1,{dseg}unsharp=3:3:0.55:3:3:0.30{gseg}{flash_seg}[vcb{li}]")
                fc.append(f"[vca{li}][vcb{li}]concat=n=2:v=1:a=0,fps={fps},settb=1/{fps},trim=end_frame={rf},setpts=PTS-STARTPTS,fps={fps},settb=1/{fps},format=yuv420p{edge_seg}[vc{li}]")
            elif is_v7_item:
                na, nb = max(1, f_a - 1), max(1, (rf - f_a) - 1)
                fc.append(f"[{inp_i}:v]{lt}setpts={ptsf:.8f}*PTS,tpad=stop_mode=clone:stop_duration=0.6,fps={fps},settb=1/{fps},trim=end_frame={rf},setpts=PTS-STARTPTS,split=2[spa{li}][spb{li}]")
                fc.append(f"[spa{li}]trim=start_frame=0:end_frame={f_a},setpts=PTS-STARTPTS,scale={fw}:{fh}:flags=bicubic,zoompan=z='1.0+0.04*(in/{na})':x='(iw-iw/zoom)*0.5':y='(ih-ih/zoom)*0.34':d=1:s={w}x{h}:fps={fps},setsar=1,{dseg}unsharp=3:3:0.45:3:3:0.25{gseg}[vca{li}]")
                fc.append(f"[spb{li}]trim=start_frame={f_a}:end_frame={rf},setpts=PTS-STARTPTS,scale={fw1}:{fh1}:flags=bicubic,zoompan=z='1.0+0.04*(in/{nb})':x='(iw-iw/zoom)*{fcx:.4f}':y='(ih-ih/zoom)*{fcy:.4f}':d=1:s={w}x{h}:fps={fps},setsar=1,{dseg}unsharp=3:3:0.55:3:3:0.30{gseg}{flash_seg}[vcb{li}]")
                fc.append(f"[vca{li}][vcb{li}]concat=n=2:v=1:a=0,fps={fps},settb=1/{fps},trim=end_frame={rf},setpts=PTS-STARTPTS,fps={fps},settb=1/{fps},format=yuv420p{edge_seg}[vc{li}]")
            else:
                fc.append(f"[{inp_i}:v]{lt}setpts={ptsf:.8f}*PTS,tpad=stop_mode=clone:stop_duration=0.6,fps={fps},settb=1/{fps},trim=end_frame={rf},setpts=PTS-STARTPTS,split=2[spa{li}][spb{li}]")
                fc.append(f"[spa{li}]scale={fw}:{fh}:flags=bicubic,crop={w}:{h}:{cx}:{cy},setsar=1,{dseg}unsharp=3:3:0.45:3:3:0.25{gseg},trim=start_frame=0:end_frame={f_a},setpts=PTS-STARTPTS[vca{li}]")
                fc.append(f"[spb{li}]scale={fw1}:{fh1}:flags=bicubic,crop={w}:{h}:{cx1}:{cy1},setsar=1,{dseg}unsharp=3:3:0.55:3:3:0.30{gseg},trim=start_frame={f_a}:end_frame={rf},setpts=PTS-STARTPTS[vcb{li}]")
                fc.append(f"[vca{li}][vcb{li}]concat=n=2:v=1:a=0,fps={fps},settb=1/{fps},trim=end_frame={rf},setpts=PTS-STARTPTS,format=yuv420p[vc{li}]")
        else:
            if is_v7_item:
                push_d = max(0.0, float(ce.get("push_in_scale") or 1.07) - 1.0)
                nr = max(1, rf - 1)
                fc.append(f"[{inp_i}:v]{lt}setpts={ptsf:.8f}*PTS,tpad=stop_mode=clone:stop_duration=0.6,fps={fps},settb=1/{fps},trim=end_frame={rf},setpts=PTS-STARTPTS,scale={fw}:{fh}:flags=bicubic,zoompan=z='1.0+{push_d:.4f}*(in/{nr})':x='(iw-iw/zoom)*0.5':y='(ih-ih/zoom)*0.32':d=1:s={w}x{h}:fps={fps},setsar=1,{dseg}unsharp=3:3:0.45:3:3:0.25{gseg},fps={fps},settb=1/{fps},format=yuv420p{edge_seg}[vc{li}]")
            else:
                fc.append(f"[{inp_i}:v]{lt}scale={fw}:{fh}:flags=bicubic,crop={w}:{h}:{cx}:{cy},setsar=1,{dseg}unsharp=3:3:0.45:3:3:0.25{gseg},setpts={ptsf:.8f}*PTS,tpad=stop_mode=clone:stop_duration=0.6,fps={fps},settb=1/{fps},trim=end_frame={rf},setpts=PTS-STARTPTS,fps={fps},settb=1/{fps},format=yuv420p[vc{li}]")

if len(items) == 1:
    fc.append(f"[vc0]setpts=PTS-STARTPTS,fps={fps},settb=1/{fps}[vchunk]")
else:
    prev, cum_int = "[vc0]", 0
    for k in range(len(items) - 1):
        cum_int += int(items[k]["base_frames"])
        tr, ov = xfade_specs[k]
        ol = "[vchunk]" if k == len(items) - 2 else f"[vx{k}]"
        fc.append(f"{prev}[vc{k + 1}]xfade=transition={tr}:duration={ov / fps:.6f}:offset={cum_int / fps:.6f}{ol}" if ov > 0 else f"{prev}[vc{k + 1}]concat=n=2:v=1:a=0{ol}")
        prev = ol

base_prefix = "[vposter][vchunk]concat=n=2:v=1:a=0," if has_poster else "[vchunk]"
vig_seg = ",vignette=angle=PI/5.2" if manifest.get("cinematic_v5") else ""
chk_pops = []
if is_v7_chunk:
    if c_idx > 0:
        chk_pops.append("eq=brightness=0.14:contrast=1.10:saturation=1.12:enable='between(n,0,1)'")
    if not manifest.get("is_last_chunk", True) and expected_frames >= 4:
        chk_pops.append(f"eq=brightness=0.16:contrast=1.12:saturation=1.15:enable='between(n,{expected_frames - 2},{expected_frames - 1})'")
chk_pop_seg = ("," + ",".join(chk_pops)) if chk_pops else ""
fc.append(f"{base_prefix}fps={fps},settb=1/{fps},setsar=1,trim=end_frame={expected_frames},setpts=PTS-STARTPTS{vig_seg}{chk_pop_seg},format=yuv420p[vbase]")
cur_v = "[vbase]"
for hi, hud in enumerate(huds):
    hs, he, hd, ay = float(hud["hud_start"]), float(hud["hud_end"]), float(hud["hud_dur"]), int(hud.get("anchor_y", 150))
    ax_expr = str(hud.get("anchor_x_expr") or "(W-w)/2")
    is_anim = str(hud.get("motion_style") or "").lower() in ("pop_y", "slide_y") or is_v7_chunk
    fd = 0.12 if is_anim else 0.20
    ay_expr = f"'{ay}+38*pow(max(0,1-(t-{hs:.4f})/0.16),2)'" if is_anim else str(ay)
    fc.append(f"[{hud_offset + hi}:v]format=rgba,settb=1/{fps},fade=t=in:st=0:d={fd:.2f}:alpha=1,fade=t=out:st={max(0.1, hd - fd):.4f}:d={fd:.2f}:alpha=1,setpts=PTS-STARTPTS+{hs:.4f}/TB[hud{hi}]")
    nv = f"[vh{hi}]"
    fc.append(f"{cur_v}[hud{hi}]overlay={ax_expr}:{ay_expr}:eof_action=pass:enable='between(t,{hs:.4f},{he:.4f})'{nv}")
    cur_v = nv

if has_ass_events:
    fc.append(f"{cur_v}ass=filename='chunk.ass':fontsdir='fonts'[vsub]")
    cur_v = "[vsub]"
fc.append(f"{cur_v}[{wm_idx}:v]overlay=W-w-36:H-h-36,format=yuv420p[vchkout]")

chunk_mp4 = work / f"chunk_{c_idx}.mp4"
cmd.extend(["-filter_complex", ";".join(fc), "-map", "[vchkout]", "-an", *nvenc_args, "-r", str(fps), "-video_track_timescale", "30000", str(chunk_mp4)])
res = subprocess.run(cmd, cwd=str(work), capture_output=True, text=True)
if res.returncode != 0:
    raise RuntimeError(f"SINGLE_PASS_CHUNK_{c_idx}_FAILED:\n" + res.stderr[-2500:])

cp = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=nb_frames,duration", "-of", "json", str(chunk_mp4)], text=True))["streams"][0]
got_f = int(cp.get("nb_frames") or round(float(cp["duration"]) * fps))
if got_f != expected_frames:
    raise RuntimeError(f"SINGLE_PASS_CHUNK_{c_idx}_FRAMES: got={got_f} expected={expected_frames}")
print(f"SINGLE_PASS_CHUNK_{c_idx}_SUCCESS frames={got_f} elapsed={time.time() - t0:.2f}s", flush=True)
"""


REMOTE_PASS1_CHUNK_SCRIPT = r"""import json, subprocess, time
from pathlib import Path

work = Path(__file__).resolve().parent
t0 = time.time()
gpu_out = subprocess.check_output(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], text=True).strip()
if "T4" not in gpu_out:
    raise RuntimeError(f"Tesla T4 GPU required, got: {gpu_out}")
manifest = json.loads((work / "chunk_manifest.json").read_text(encoding="utf-8"))
pref = str(manifest.get("nvenc_preset", "p4"))
nvenc_args = None
for preset in [pref] + [p for p in ("p4", "p5", "p6") if p != pref]:
    args = ["-c:v", "h264_nvenc", "-profile:v", "high", "-preset", preset, "-rc", "vbr", "-cq", "14", "-b:v", "22M", "-maxrate", "34M", "-bufsize", "44M", "-g", "30", "-pix_fmt", "yuv420p"]
    if subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.08:r=30", *args, "-f", "null", "-"], capture_output=True).returncode == 0:
        nvenc_args = args
        break
if nvenc_args is None:
    raise RuntimeError("COLAB_NVENC_UNAVAILABLE")


def _probe_xfades():
    pr_x = subprocess.run(["ffmpeg", "-h", "filter=xfade"], capture_output=True, text=True)
    txt = (pr_x.stdout or "") + "\n" + (pr_x.stderr or "")
    out, in_tr = set(), False
    for ln in txt.splitlines():
        s = ln.strip()
        if s.startswith("transition "):
            in_tr = True
            continue
        if in_tr:
            if not s or not ln.startswith("     "):
                if out:
                    break
                continue
            tok = s.split()[0].strip().lower()
            if tok and tok != "custom":
                out.add(tok)
    return out


def _resolve_v7_xfade(tr_name, supported, out_rf, ov):
    tr_s = str(tr_name or "hard_impact").strip().lower()
    ov_i = max(1, int(ov))
    rf_i = max(ov_i + 1, int(out_rf))
    tail_a, tail_b, head_end = max(0, rf_i - max(2, ov_i)), rf_i - 1, max(1, ov_i - 1)
    if tr_s == "whip_blur":
        if "hblur" in supported:
            return "hblur", "", ""
        return "fade", f"boxblur=lr=24:lp=2:cr=8:cp=1:enable='between(n,{tail_a},{tail_b})'", f"boxblur=lr=24:lp=2:cr=8:cp=1:enable='between(n,0,{head_end})'"
    if tr_s == "luma_flash":
        xf = "fadewhite" if "fadewhite" in supported else ("dissolve" if "dissolve" in supported else "fade")
        return xf, f"eq=brightness=0.22:saturation=1.18:enable='between(n,{max(0, rf_i - 2)},{tail_b})'", "eq=brightness=0.22:saturation=1.18:enable='between(n,0,1)'"
    if tr_s == "zoom_through":
        if "zoomin" in supported:
            return "zoomin", "", ""
        return "fade", f"eq=brightness=0.08:contrast=1.08:enable='between(n,{max(0, rf_i - 2)},{tail_b})'", "eq=brightness=0.10:contrast=1.10:enable='between(n,0,2)',boxblur=lr=10:lp=1:cr=4:cp=1:enable='between(n,0,1)'"
    if tr_s == "black_dip":
        return ("fadeblack" if ("fadeblack" in supported or not supported) else "fade"), "", ""
    return "fade", "", ""


w, h, sw, sh, fps = int(manifest["width"]), int(manifest["height"]), int(manifest["scale_w"]), int(manifest["scale_h"]), int(manifest["fps"])
poster_frames, delogo_f, c_idx = int(manifest["poster_frames"]), str(manifest.get("delogo_filter") or "").strip(), int(manifest["chunk_index"])
has_poster, expected_frames, items = bool(manifest.get("has_poster", False)) and poster_frames > 0, int(manifest["expected_frames"]), manifest["items"]
is_v7_chunk = bool(manifest.get("viral_v7", False))
supported_xfades = _probe_xfades() if is_v7_chunk else set()

head_fx, tail_fx, xfade_specs = [""] * len(items), [""] * len(items), []
for k in range(max(0, len(items) - 1)):
    ov = int(items[k]["overlap_frames"])
    if ov <= 0:
        xfade_specs.append(("concat", 0))
    elif is_v7_chunk:
        xf_name, out_f, in_f = _resolve_v7_xfade(items[k].get("xfade_transition"), supported_xfades, int(items[k]["render_frames"]), ov)
        if out_f:
            tail_fx[k] = (tail_fx[k] + "," + out_f) if tail_fx[k] else out_f
        if in_f:
            head_fx[k + 1] = (head_fx[k + 1] + "," + in_f) if head_fx[k + 1] else in_f
        xfade_specs.append((xf_name, ov))
    else:
        tr = str(items[k].get("xfade_transition") or "fade")
        if tr not in ("fade", "fadeblack", "smoothleft", "smoothright", "dissolve", "circleopen"):
            tr = "fade"
        xfade_specs.append((tr, ov))

cmd = ["ffmpeg", "-y", "-nostats"]
clip_offset = 0
if has_poster:
    cmd.extend(["-i", "poster_9x16.png"])
    clip_offset = 1
for ce in items:
    cmd.extend(["-i", ce["arcname"]])

fc = []
dseg = f"{delogo_f}," if delogo_f else ""
if has_poster:
    pn = max(1, poster_frames - 1)
    pw, ph = (int(round(w * 1.14)) // 2) * 2, (int(round(h * 1.14)) // 2) * 2
    fc.append(f"[0:v]scale={pw}:{ph}:flags=bicubic:force_original_aspect_ratio=increase,crop={pw}:{ph},setsar=1,zoompan=z='1.0+0.08*(on/{pn})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={poster_frames}:s={w}x{h}:fps={fps},setsar=1,{dseg}setpts=N/({fps}*TB),tpad=stop_mode=clone:stop_duration=0.2,fps={fps},settb=1/{fps},trim=end_frame={poster_frames},setpts=PTS-STARTPTS,fps={fps},settb=1/{fps},format=yuv420p[vposter]")
for li, ce in enumerate(items):
    inp_i, rf = clip_offset + li, int(ce["render_frames"])
    grade_f = str(ce.get("color_grade_filter") or "").strip()
    gseg = f",{grade_f}" if grade_f else ""
    edge_filters = [f for f in (head_fx[li], tail_fx[li]) if f]
    edge_seg = ("," + ",".join(edge_filters)) if edge_filters else ""
    if ce.get("asset_mode") == "2k_native_kenburns":
        fc.append(f"[{inp_i}:v]{ce['kenburns_filter']},{dseg}unsharp=3:3:0.45:3:3:0.25{gseg},setpts=N/({fps}*TB),tpad=stop_mode=clone:stop_duration=0.4,fps={fps},settb=1/{fps},trim=end_frame={rf},setpts=PTS-STARTPTS,fps={fps},settb=1/{fps},format=yuv420p{edge_seg}[vc{li}]")
    else:
        raw_dur, raw_fps = float(ce["raw_dur"]), float(ce.get("raw_fps") or 24.0)
        eff_raw = float(ce.get("usable_raw_dur") or raw_dur)
        tfirst = bool(ce.get("trim_lead_frame", False))
        rt_trim = f"trim=start=0:end={eff_raw:.6f},setpts=PTS-STARTPTS," if eff_raw < raw_dur - 0.02 else ""
        ptsf = (rf / float(fps)) / max(0.5, eff_raw - (1.0 / raw_fps if tfirst else 0.0))
        lt = f"{rt_trim}trim=start_frame=1,setpts=PTS-STARTPTS," if tfirst else rt_trim
        ov_scale = float(ce.get("overscan_scale") or (1.09 if ce.get("cinematic_v5") else 1.0667))
        fw = max(sw, (int(round(w * ov_scale)) // 2) * 2)
        fh = max(sh, (int(round(h * ov_scale)) // 2) * 2)
        cx = max(0, (fw - w) // 2 if ce.get("cinematic_v5") else (fw - w) // 3)
        cy = max(0, (fh - h) // 2 if ce.get("cinematic_v5") else (fh - h) // 3)
        is_v7_item = bool(ce.get("viral_v7", False))
        scr = ce.get("sub_cut_ratio")
        f_a = int(round(rf * float(scr))) if (is_v7_item and scr is not None) else 0
        if is_v7_item and 24 <= f_a <= (rf - 24):
            z1 = float(ce.get("focus_zoom") or 1.32)
            fw1, fh1 = max(sw, (int(round(w * z1)) // 2) * 2), max(sh, (int(round(h * z1)) // 2) * 2)
            fcx, fcy = float(ce.get("focus_cx", 0.50)), max(0.20, float(ce.get("focus_cy", 0.28)))
            flash_amp = float(ce.get("sub_cut_luma_flash") or 0.0)
            flash_seg = f",eq=brightness='if(lt(n,2),{flash_amp:.3f}*(1-n/2),0)':eval=frame" if flash_amp > 0.005 else ""
            ts_b, te_b = ce.get("tail_sample_start_sec"), ce.get("tail_sample_end_sec")
            na, nb = max(1, f_a - 1), max(1, (rf - f_a) - 1)
            if ts_b is not None and te_b is not None and not tfirst:
                a_dur = f_a / float(fps)
                body_end = min(raw_dur, max(0.8, a_dur * 1.10))
                ptsf_a = a_dur / max(0.3, body_end)
                b_dur = (rf - f_a) / float(fps)
                ptsf_b = b_dur / max(0.3, float(te_b) - float(ts_b))
                fc.append(f"[{inp_i}:v]split=2[ra{li}][rb{li}]")
                fc.append(f"[ra{li}]trim=start=0:end={body_end:.6f},setpts={ptsf_a:.8f}*PTS,tpad=stop_mode=clone:stop_duration=0.4,fps={fps},settb=1/{fps},trim=end_frame={f_a},setpts=PTS-STARTPTS,scale={fw}:{fh}:flags=bicubic,zoompan=z='1.0+0.04*(in/{na})':x='(iw-iw/zoom)*0.5':y='(ih-ih/zoom)*0.34':d=1:s={w}x{h}:fps={fps},setsar=1,{dseg}unsharp=3:3:0.45:3:3:0.25{gseg}[vca{li}]")
                fc.append(f"[rb{li}]trim=start={float(ts_b):.6f}:end={float(te_b):.6f},setpts=({ptsf_b:.8f})*(PTS-STARTPTS),tpad=stop_mode=clone:stop_duration=0.4,fps={fps},settb=1/{fps},trim=end_frame={rf - f_a},setpts=PTS-STARTPTS,scale={fw1}:{fh1}:flags=bicubic,zoompan=z='1.0+0.04*(in/{nb})':x='(iw-iw/zoom)*{fcx:.4f}':y='(ih-ih/zoom)*{fcy:.4f}':d=1:s={w}x{h}:fps={fps},setsar=1,{dseg}unsharp=3:3:0.55:3:3:0.30{gseg}{flash_seg}[vcb{li}]")
            else:
                fc.append(f"[{inp_i}:v]{lt}setpts={ptsf:.8f}*PTS,tpad=stop_mode=clone:stop_duration=0.6,fps={fps},settb=1/{fps},trim=end_frame={rf},setpts=PTS-STARTPTS,split=2[spa{li}][spb{li}]")
                fc.append(f"[spa{li}]trim=start_frame=0:end_frame={f_a},setpts=PTS-STARTPTS,scale={fw}:{fh}:flags=bicubic,zoompan=z='1.0+0.04*(in/{na})':x='(iw-iw/zoom)*0.5':y='(ih-ih/zoom)*0.34':d=1:s={w}x{h}:fps={fps},setsar=1,{dseg}unsharp=3:3:0.45:3:3:0.25{gseg}[vca{li}]")
                fc.append(f"[spb{li}]trim=start_frame={f_a}:end_frame={rf},setpts=PTS-STARTPTS,scale={fw1}:{fh1}:flags=bicubic,zoompan=z='1.0+0.04*(in/{nb})':x='(iw-iw/zoom)*{fcx:.4f}':y='(ih-ih/zoom)*{fcy:.4f}':d=1:s={w}x{h}:fps={fps},setsar=1,{dseg}unsharp=3:3:0.55:3:3:0.30{gseg}{flash_seg}[vcb{li}]")
            fc.append(f"[vca{li}][vcb{li}]concat=n=2:v=1:a=0,fps={fps},settb=1/{fps},trim=end_frame={rf},setpts=PTS-STARTPTS,fps={fps},settb=1/{fps},format=yuv420p{edge_seg}[vc{li}]")
        elif is_v7_item:
            push_d = max(0.0, float(ce.get("push_in_scale") or 1.07) - 1.0)
            nr = max(1, rf - 1)
            fc.append(f"[{inp_i}:v]{lt}setpts={ptsf:.8f}*PTS,tpad=stop_mode=clone:stop_duration=0.6,fps={fps},settb=1/{fps},trim=end_frame={rf},setpts=PTS-STARTPTS,scale={fw}:{fh}:flags=bicubic,zoompan=z='1.0+{push_d:.4f}*(in/{nr})':x='(iw-iw/zoom)*0.5':y='(ih-ih/zoom)*0.32':d=1:s={w}x{h}:fps={fps},setsar=1,{dseg}unsharp=3:3:0.45:3:3:0.25{gseg},fps={fps},settb=1/{fps},format=yuv420p{edge_seg}[vc{li}]")
        else:
            fc.append(f"[{inp_i}:v]{lt}scale={fw}:{fh}:flags=bicubic,crop={w}:{h}:{cx}:{cy},setsar=1,{dseg}unsharp=3:3:0.45:3:3:0.25,setpts={ptsf:.8f}*PTS,tpad=stop_mode=clone:stop_duration=0.6,fps={fps},settb=1/{fps},trim=end_frame={rf},setpts=PTS-STARTPTS,fps={fps},settb=1/{fps},format=yuv420p[vc{li}]")
if len(items) == 1:
    fc.append(f"[vc0]setpts=PTS-STARTPTS,fps={fps},settb=1/{fps}[vchunk_clips]")
else:
    prev, cum_int = "[vc0]", 0
    for k in range(len(items) - 1):
        cum_int += int(items[k]["base_frames"])
        tr, ov = xfade_specs[k]
        ol = "[vchunk_clips]" if k == len(items) - 2 else f"[vx{k}]"
        fc.append(f"{prev}[vc{k + 1}]xfade=transition={tr}:duration={ov / fps:.6f}:offset={cum_int / fps:.6f}{ol}" if ov > 0 else f"{prev}[vc{k + 1}]concat=n=2:v=1:a=0{ol}")
        prev = ol
fc.append((f"[vposter][vchunk_clips]concat=n=2:v=1:a=0," if has_poster else "[vchunk_clips]") + f"fps={fps},settb=1/{fps},setsar=1,trim=end_frame={expected_frames},setpts=PTS-STARTPTS,format=yuv420p[vchkout]")
chunk_mp4 = work / f"chunk_{c_idx}.mp4"
cmd.extend(["-filter_complex", ";".join(fc), "-map", "[vchkout]", "-an", *nvenc_args, "-r", str(fps), str(chunk_mp4)])
res = subprocess.run(cmd, cwd=str(work), capture_output=True, text=True)
if res.returncode != 0:
    raise RuntimeError(f"CHUNK_{c_idx}_NVENC_FAILED:\n" + res.stderr[-2500:])
print(f"PASS1_CHUNK_{c_idx}_SUCCESS elapsed={time.time() - t0:.2f}s", flush=True)
"""


REMOTE_PASS2_SCRIPT = r"""import json, shutil, subprocess, time
from pathlib import Path

work = Path(__file__).resolve().parent
t0 = time.time()
gpu_out = subprocess.check_output(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], text=True).strip()
if "T4" not in gpu_out:
    raise RuntimeError(f"Tesla T4 GPU required, got: {gpu_out}")
manifest = json.loads((work / "manifest.json").read_text(encoding="utf-8"))
pref = str(manifest.get("nvenc_preset", "p4"))
nvenc_args = None
for preset in [pref] + [p for p in ("p4", "p5", "p6") if p != pref]:
    args = ["-c:v", "h264_nvenc", "-profile:v", "high", "-preset", preset, "-rc", "vbr", "-cq", "14", "-b:v", "22M", "-maxrate", "34M", "-bufsize", "44M", "-g", "30", "-pix_fmt", "yuv420p"]
    if subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.08:r=30", *args, "-f", "null", "-"], capture_output=True).returncode == 0:
        nvenc_args = args
        break
if nvenc_args is None:
    raise RuntimeError("COLAB_NVENC_UNAVAILABLE")

fonts_dir = work / "fonts"
if fonts_dir.is_dir():
    lf = Path.home() / ".local/share/fonts"
    lf.mkdir(parents=True, exist_ok=True)
    for ttf in fonts_dir.glob("*.ttf"):
        shutil.copy2(ttf, lf / ttf.name)
    subprocess.run(["fc-cache", "-f", str(lf)], check=False, capture_output=True)

fps, total_frames, chunks, hud_stamps = int(manifest["fps"]), int(manifest["total_frames"]), manifest["chunks"], manifest["hud_stamps"]
cmd = ["ffmpeg", "-y", "-nostats"]
for chk in chunks:
    cmd.extend(["-i", f"chunk_{int(chk['chunk_index'])}.mp4"])
hud_offset = len(chunks)
for h_ent in hud_stamps:
    cmd.extend(["-loop", "1", "-framerate", str(fps), "-t", f"{float(h_ent['hud_dur']):.4f}", "-i", h_ent["arcname"]])
wm_idx = hud_offset + len(hud_stamps)
cmd.extend(["-i", "watermark_150x150.png", "-i", "narration.m4a"])
audio_idx = wm_idx + 1

fc = [f"[{c}:v]fps={fps},settb=1/{fps},trim=end_frame={int(chk['expected_frames'])},setpts=PTS-STARTPTS,fps={fps},settb=1/{fps},setsar=1,format=yuv420p[chk{c}]" for c, chk in enumerate(chunks)]
if len(chunks) == 1:
    fc.append(f"[chk0]trim=end_frame={total_frames},setpts=PTS-STARTPTS[vconcat]")
else:
    prev, cum_base = "[chk0]", 0
    for c in range(len(chunks) - 1):
        cum_base += int(chunks[c]["chunk_base_frames"])
        ov = int(chunks[c]["overhang_frames"])
        ol = "[vchunks]" if c == len(chunks) - 2 else f"[vcx{c}]"
        fc.append(f"{prev}[chk{c + 1}]xfade=transition=fade:duration={ov / fps:.6f}:offset={cum_base / fps:.6f}{ol}" if ov > 0 else f"{prev}[chk{c + 1}]concat=n=2:v=1:a=0{ol}")
        prev = ol
    fc.append(f"[vchunks]trim=end_frame={total_frames},setpts=PTS-STARTPTS[vconcat]")

cur_v = "[vconcat]"
for hi, h_ent in enumerate(hud_stamps):
    hs, he, hd, ay = float(h_ent["hud_start"]), float(h_ent["hud_end"]), float(h_ent["hud_dur"]), int(h_ent.get("anchor_y", 150))
    ax_expr = str(h_ent.get("anchor_x_expr") or "(W-w)/2")
    is_anim = str(h_ent.get("motion_style") or "").lower() in ("pop_y", "slide_y") or bool(manifest.get("viral_v7", False))
    fd = 0.12 if is_anim else 0.25
    ay_expr = f"'{ay}+38*pow(max(0,1-(t-{hs:.4f})/0.16),2)'" if is_anim else str(ay)
    fc.append(f"[{hud_offset + hi}:v]format=rgba,settb=1/{fps},fade=t=in:st=0:d={fd:.2f}:alpha=1,fade=t=out:st={max(0.1, hd - fd):.4f}:d={fd:.2f}:alpha=1,setpts=PTS-STARTPTS+{hs:.4f}/TB[hud{hi}]")
    nv = f"[vh{hi}]"
    fc.append(f"{cur_v}[hud{hi}]overlay={ax_expr}:{ay_expr}:eof_action=pass:enable='between(t,{hs:.4f},{he:.4f})'{nv}")
    cur_v = nv
has_ass_events = any(ln.strip().startswith("Dialogue:") for ln in (work / "subtitles_kinetic_2k.ass").read_text(encoding="utf-8").splitlines())
if has_ass_events:
    fc.append(f"{cur_v}ass=filename='subtitles_kinetic_2k.ass':fontsdir='fonts'[vsub]")
    cur_v = "[vsub]"
fc.append(f"{cur_v}[{wm_idx}:v]overlay=W-w-36:H-h-36,format=yuv420p[vout]")

out_mp4 = work / "final_short_2k.mp4"
cmd.extend(["-filter_complex", ";".join(fc), "-map", "[vout]", "-map", f"{audio_idx}:a", *nvenc_args, "-r", str(fps), "-c:a", "copy", "-movflags", "+faststart", str(out_mp4)])
res = subprocess.run(cmd, cwd=str(work), capture_output=True, text=True)
if res.returncode != 0:
    raise RuntimeError("PASS2_NVENC_FAILED:\n" + res.stderr[-2500:])
print(f"PASS2_COMPLETE_SUCCESS elapsed={time.time() - t0:.2f}s", flush=True)
"""


def encode_calibrated_m4a(wav_path: Path, out_m4a: Path, target_lufs: float = -11.0, max_tp_db: float = -1.0) -> dict[str, float]:
    out_m4a.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-hide_banner", "-y", "-i", str(wav_path), "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2", str(out_m4a)], check=True, capture_output=True)
    stats = measure_ebur128(out_m4a)
    if abs(stats["integrated_lufs"] - target_lufs) <= 0.25 and stats["true_peak_dbtp"] <= max_tp_db:
        return stats

    with wave.open(str(wav_path), "rb") as wf:
        sr, nch, _, nf = wf.getframerate(), wf.getnchannels(), wf.getsampwidth(), wf.getnframes()
        raw = np.frombuffer(wf.readframes(nf), dtype=np.int16).astype(np.float32).reshape(-1, nch) / 32768.0
    if nch == 1:
        raw = np.column_stack([raw[:, 0], raw[:, 0]])

    win = 128
    kern = np.hanning(win * 2 + 1)
    kern /= kern.sum()
    pre_gain, thr = 1.05, 0.80
    for _ in range(14):
        boosted = raw * pre_gain
        env = maximum_filter1d(np.max(np.abs(boosted), axis=1), size=win * 2)
        smooth_gain = np.minimum(1.0, np.convolve(1.0 / np.maximum(env / thr, 1.0), kern, mode="same"))
        pcm = np.clip(np.round(np.clip(boosted * smooth_gain[:, None], -0.99, 0.99) * 32767.0), -32768, 32767).astype(np.int16)
        with tempfile.TemporaryDirectory() as td:
            tw = Path(td) / "pre_aac.wav"
            with wave.open(str(tw), "wb") as ow:
                ow.setnchannels(2)
                ow.setsampwidth(2)
                ow.setframerate(sr)
                ow.writeframes(pcm.tobytes())
            subprocess.run(["ffmpeg", "-hide_banner", "-y", "-i", str(tw), "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2", str(out_m4a)], check=True, capture_output=True)
            stats = measure_ebur128(out_m4a)
            if stats["true_peak_dbtp"] <= max_tp_db and abs(stats["integrated_lufs"] - target_lufs) <= 0.65:
                return stats
            if stats["true_peak_dbtp"] > max_tp_db:
                tp_over = stats["true_peak_dbtp"] - max_tp_db
                thr = max(0.42, min(0.88, thr * (10.0 ** (-(tp_over + 0.15) / 20.0))))
            if abs(stats["integrated_lufs"] - target_lufs) > 0.25:
                delta_db = max(-4.0, min(4.0, target_lufs - stats["integrated_lufs"]))
                pre_gain = max(0.50, min(3.60, pre_gain * (10.0 ** (delta_db / 20.0))))
    raise RuntimeError(f"Failed to calibrate narration.m4a: {stats}")


def _dispatch_chunks_parallel(
    *,
    job_id: str,
    manifest_items: list[dict[str, Any]],
    chunks_plan: list[dict[str, Any]],
    poster_png: Path,
    delogo_filter: str,
    nvenc_preset: str,
    out_dir: Path,
    colab_render_workers: int,
    single_pass: bool,
    hud_entries: list[dict[str, Any]] | None = None,
    ass_path: Path | None = None,
    fonts_dir: Path | None = None,
    watermark_png: Path | None = None,
) -> tuple[list[Path], float]:
    t0 = time.monotonic()
    out_dir.mkdir(parents=True, exist_ok=True)
    session_name = f"vp-r1-{job_id[:16]}"
    idle_accounts = select_idle_colab_accounts(session_name, max_accounts=max(10, colab_render_workers * 2 + 2), min_seconds=360.0)
    if not idle_accounts:
        raise RuntimeError("No idle budget-verified Colab T4 accounts available for render")

    concurrency = max(1, min(colab_render_workers, len(idle_accounts), len(chunks_plan)))
    logger.info("[Colab Render single_pass=%s] Dispatching %d chunks across %d/%d T4 worker(s): %s", single_pass, len(chunks_plan), concurrency, len(idle_accounts), idle_accounts)

    pm = ColabPoolManager(accounts_config=[{"id": acc, "role": "render", "session": session_name} for acc in idle_accounts], session_name=session_name)
    dispatcher = ColabPoolDispatcher(pm, max_retries_per_task=4)
    cfg_base = json.loads((SYS_DIR / "config.json").read_text(encoding="utf-8"))
    guard_lock = threading.Lock()
    unconfirmed_streak = 0
    started_accounts: set[str] = set()

    def _run_chunk(worker: Any, task: dict[str, Any]) -> Path:
        nonlocal unconfirmed_streak
        with guard_lock:
            if unconfirmed_streak >= 2:
                raise RuntimeError("ABORT_FAILOVER: 2 consecutive COLAB_EXEC_UNCONFIRMED failures")
            started_accounts.add(worker.account_id)

        chk = task["chunk"]
        c_idx = int(chk["chunk_index"])
        c_items = [manifest_items[i] for i in chk["clip_indices"]]
        tmp_dir = Path(tempfile.mkdtemp(prefix=f"vp_sp_chk{c_idx}_"))
        client: Client | None = None
        try:
            local_huds: list[dict[str, Any]] = []
            chk_s, chk_e = float(chk["chunk_start_sec"]), float(chk["chunk_end_sec"])
            chk_dur = max(0.2, chk_e - chk_s)
            if single_pass and hud_entries:
                for h_ent in hud_entries:
                    hs, he = float(h_ent["hud_start"]), float(h_ent["hud_end"])
                    if min(he, chk_e) <= max(hs, chk_s) + 0.05:
                        continue
                    ls, le = max(0.0, hs - chk_s), min(chk_dur, he - chk_s)
                    if le > ls + 0.05:
                        local_huds.append({**h_ent, "hud_start": round(ls, 6), "hud_end": round(le, 6), "hud_dur": round(le - ls, 6)})

            chunk_manifest = {
                "job_id": job_id, "chunk_index": c_idx, "is_last_chunk": (c_idx == len(chunks_plan) - 1),
                "width": WIDTH, "height": HEIGHT,
                "scale_w": SCALE_W, "scale_h": SCALE_H, "fps": FPS, "poster_frames": POSTER_FRAMES,
                "has_poster": chk["has_poster"], "expected_frames": chk["expected_frames"],
                "delogo_filter": delogo_filter, "nvenc_preset": nvenc_preset,
                "cinematic_v5": any(bool(it.get("cinematic_v5")) for it in c_items),
                "viral_v7": any(bool(it.get("viral_v7")) for it in c_items),
                "items": c_items, "local_huds": local_huds,
            }
            bundle_zip = tmp_dir / f"chunk_{c_idx}_bundle.zip"
            needs_lut = any("kodak_2383.cube" in str(ce.get("color_grade_filter") or "") for ce in c_items)
            with zipfile.ZipFile(bundle_zip, "w", compression=zipfile.ZIP_STORED) as zf:
                zf.writestr("chunk_manifest.json", json.dumps(chunk_manifest, ensure_ascii=False, indent=2))
                zf.writestr("run_chunk.py", REMOTE_SINGLE_PASS_CHUNK_SCRIPT if single_pass else REMOTE_PASS1_CHUNK_SCRIPT)
                if needs_lut:
                    lut_p = generate_kodak_2383_cube_lut(tmp_dir / "kodak_2383.cube", size=33)
                    zf.write(lut_p, "kodak_2383.cube")
                if chk["has_poster"]:
                    zf.write(poster_png, "poster_9x16.png")
                for ce in c_items:
                    zf.write(Path(ce["local_path"]), ce["arcname"])
                if single_pass:
                    assert ass_path is not None and watermark_png is not None
                    chk_ass = tmp_dir / "chunk.ass"
                    slice_ass_for_window(ass_path, chk_s, chk_e, chk_ass)
                    zf.write(chk_ass, "chunk.ass")
                    zf.write(watermark_png, "watermark_150x150.png")
                    if fonts_dir and fonts_dir.is_dir():
                        for ttf in fonts_dir.glob("*.ttf"):
                            zf.write(ttf, f"fonts/{ttf.name}")
                    for hud in local_huds:
                        zf.write(Path(hud["local_path"]), hud["arcname"])

            cfg = copy.deepcopy(cfg_base)
            cfg.setdefault("colab_tts", {}).update({"account": worker.account_id, "session": worker.session_name, "_session_explicit": True, "job_id": job_id})
            client = Client(SYS_DIR, cfg)
            client.account, client.session, client._runtime_role = worker.account_id, worker.session_name, "render"
            client.ensure_authenticated()
            client.start()

            rw = f"/content/vp_r_c{c_idx}"
            client.exec(f"import shutil, pathlib; shutil.rmtree({rw!r}, ignore_errors=True); pathlib.Path({rw!r}).mkdir(parents=True, exist_ok=True)", timeout=90)
            with guard_lock:
                unconfirmed_streak = 0

            client.call("upload", "-s", client.session, str(bundle_zip.resolve()), f"{rw}/bundle.zip", timeout=300)
            client.exec(
                f"import pathlib, zipfile, subprocess, sys\nzp = pathlib.Path({rw + '/bundle.zip'!r})\n"
                f"with zipfile.ZipFile(zp, 'r') as zf: zf.extractall({rw!r})\nzp.unlink(missing_ok=True)\n"
                f"p = subprocess.run([sys.executable, {rw + '/run_chunk.py'!r}], cwd={rw!r}, capture_output=True, text=True)\n"
                f"print(p.stdout)\nif p.returncode != 0: raise RuntimeError(p.stderr[-1500:] + p.stdout[-1500:])\n",
                timeout=900,
            )
            local_chunk = out_dir / f"chunk_{c_idx}.mp4"
            tmp_dl = local_chunk.with_suffix(".mp4.tmp")
            client.call("download", "-s", client.session, f"{rw}/chunk_{c_idx}.mp4", str(tmp_dl.resolve()), timeout=300)
            tmp_dl.replace(local_chunk)
            return local_chunk
        except Exception as exc:
            if "COLAB_EXEC_UNCONFIRMED" in str(exc):
                with guard_lock:
                    unconfirmed_streak += 1
            raise
        finally:
            if client is not None:
                try:
                    client.stop()
                except Exception:
                    pass
            shutil.rmtree(tmp_dir, ignore_errors=True)

    try:
        chunk_paths = dispatcher.dispatch_all([{"id": f"chunk_{chk['chunk_index']}", "chunk": chk} for chk in chunks_plan], _run_chunk, max_concurrency=concurrency, role="render")
    finally:
        if started_accounts:
            pm.stop_pool(sorted(started_accounts), unassign_server=True)
    return chunk_paths, round(time.monotonic() - t0, 2)


def _run_pass2_composite(
    *,
    job_id: str,
    chunk_paths: list[Path],
    chunks_plan: list[dict[str, Any]],
    hud_entries: list[dict[str, Any]],
    total_frames: int,
    nvenc_preset: str,
    ass_path: Path,
    fonts_dir: Path,
    watermark_png: Path,
    narration_m4a: Path,
    out_mp4: Path,
    viral_v7: bool = False,
) -> tuple[str, float]:
    t0 = time.monotonic()
    candidates = select_idle_colab_accounts(f"vp-r2-{job_id[:16]}", max_accounts=4, min_seconds=360.0)
    if not candidates:
        raise RuntimeError("No idle budget-verified Colab T4 accounts available for Pass 2")
    cfg_base, pm = json.loads((SYS_DIR / "config.json").read_text(encoding="utf-8")), ColabPoolManager()
    unconfirmed, last_exc = 0, None

    with tempfile.TemporaryDirectory(prefix="vp_pass2_") as td:
        bundle_zip = Path(td) / "pass2_bundle.zip"
        with zipfile.ZipFile(bundle_zip, "w", compression=zipfile.ZIP_STORED) as zf:
            zf.writestr("manifest.json", json.dumps({"job_id": job_id, "fps": FPS, "total_frames": total_frames, "nvenc_preset": nvenc_preset, "viral_v7": viral_v7, "chunks": chunks_plan, "hud_stamps": hud_entries}, ensure_ascii=False, indent=2))
            zf.writestr("run_pass2.py", REMOTE_PASS2_SCRIPT)
            for cp in chunk_paths:
                zf.write(cp, cp.name)
            for h_ent in hud_entries:
                zf.write(Path(h_ent["local_path"]), h_ent["arcname"])
            if fonts_dir.is_dir():
                for ttf in fonts_dir.glob("*.ttf"):
                    zf.write(ttf, f"fonts/{ttf.name}")
            zf.write(ass_path, "subtitles_kinetic_2k.ass")
            zf.write(watermark_png, "watermark_150x150.png")
            zf.write(narration_m4a, "narration.m4a")

        for acc in candidates:
            client, started, sess = None, False, f"vp-p2-{int(time.time())}"
            try:
                cfg = copy.deepcopy(cfg_base)
                cfg.setdefault("colab_tts", {}).update({"account": acc, "session": sess, "_session_explicit": True, "job_id": job_id})
                client = Client(SYS_DIR, cfg)
                client.account, client.session, client._runtime_role = acc, sess, "render"
                client.ensure_authenticated()
                client.start()
                started, unconfirmed, rw = True, 0, "/content/vp_short_p2"
                client.exec(f"import shutil, pathlib; shutil.rmtree({rw!r}, ignore_errors=True); pathlib.Path({rw!r}).mkdir(parents=True, exist_ok=True)", timeout=90)
                client.call("upload", "-s", sess, str(bundle_zip.resolve()), f"{rw}/bundle.zip", timeout=300)
                out_log = client.exec(f"import pathlib, zipfile, subprocess, sys\nzp = pathlib.Path({rw + '/bundle.zip'!r})\nwith zipfile.ZipFile(zp, 'r') as zf: zf.extractall({rw!r})\nzp.unlink(missing_ok=True)\np = subprocess.run([sys.executable, {rw + '/run_pass2.py'!r}], cwd={rw!r}, capture_output=True, text=True)\nprint(p.stdout)\nif p.returncode != 0: raise RuntimeError(p.stderr[-2000:] + p.stdout[-2000:])\n", timeout=1200)
                if "PASS2_COMPLETE_SUCCESS" not in out_log:
                    raise RuntimeError(f"Pass 2 missing marker:\n{text_tail(out_log, 1000)}")
                out_mp4.parent.mkdir(parents=True, exist_ok=True)
                tmp_dl = out_mp4.with_suffix(".mp4.tmp")
                client.call("download", "-s", sess, f"{rw}/final_short_2k.mp4", str(tmp_dl.resolve()), timeout=300)
                tmp_dl.replace(out_mp4)
                return acc, round(time.monotonic() - t0, 2)
            except Exception as exc:
                last_exc = exc
                unconfirmed = (unconfirmed + 1) if "COLAB_EXEC_UNCONFIRMED" in str(exc) else 0
                if unconfirmed >= 2:
                    raise RuntimeError(f"Aborted Pass 2 after 2 consecutive COLAB_EXEC_UNCONFIRMED: {exc}") from exc
                logger.warning("[Pass 2] %s failed (%s); failing over...", acc, exc)
            finally:
                if client is not None and started:
                    try:
                        client.stop()
                    except Exception:
                        pass
                    pm.stop_pool([acc], unassign_server=True)
    raise RuntimeError(f"All Colab accounts failed Pass 2: {last_exc}")


def _resolve_ass_and_fonts(spec_dir: Path, work_root: Path) -> tuple[Path, Path]:
    cands = [work_root / "subtitles_kinetic_2k.ass", spec_dir / "_work_short" / "subtitles_kinetic_2k.ass"]
    ass_src = next((p for p in cands if p.is_file()), None)
    if ass_src is None:
        raise FileNotFoundError(f"Missing subtitles_kinetic_2k.ass in {cands}")
    fonts_dir = work_root / "fonts"
    fonts_dir.mkdir(parents=True, exist_ok=True)
    su_ke_lai_fonts = SYS_DIR / "assets" / "fonts" / "su_ke_lai"
    if su_ke_lai_fonts.is_dir():
        for ttf in sorted(su_ke_lai_fonts.glob("*.ttf")):
            if not (fonts_dir / ttf.name).is_file():
                shutil.copy2(ttf, fonts_dir / ttf.name)
    for cand in (spec_dir / "_work_short" / "fonts", SYS_DIR / "assets" / "fonts" / "chanh_niem_ke", Path("/usr/share/fonts/truetype/noto")):
        if cand.is_dir():
            for ttf in cand.glob("*.ttf"):
                if ("NotoSans" in ttf.name or "DejaVu" in ttf.name) and not (fonts_dir / ttf.name).is_file():
                    shutil.copy2(ttf, fonts_dir / ttf.name)
    return ass_src, fonts_dir


def _local_lossless_concat_mux(chunk_paths: list[Path], narration_m4a: Path, out_mp4: Path, work_dir: Path) -> float:
    t0 = time.monotonic()
    concat_txt = work_dir / "chunks.txt"
    concat_txt.write_text("\n".join(f"file '{cp.resolve().as_posix()}'" for cp in chunk_paths) + "\n", encoding="utf-8")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp_mp4 = out_mp4.with_suffix(".concat.tmp.mp4")
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt),
            "-i", str(narration_m4a), "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "copy", "-shortest", "-movflags", "+faststart", str(tmp_mp4),
        ],
        check=True,
        capture_output=True,
    )
    tmp_mp4.replace(out_mp4)
    return round(time.monotonic() - t0, 2)


def _estimate_timings_from_spec(short_spec: dict[str, Any]) -> dict[str, Any]:
    """Synthesize deterministic in-memory beat timings from `short_spec` for `--prep-only` pre-audio checks."""
    est_beats: list[dict[str, Any]] = []
    cur = 0.0
    for idx_b, b in enumerate(short_spec.get("beats") or []):
        raw_dur = float(b.get("duration_sec") or b.get("est_duration_sec") or b.get("duration") or 4.0)
        dur = max(1.6, round(raw_dur, 6))
        s_sec = round(cur, 6)
        e_sec = round(cur + dur, 6)
        cur = e_sec
        est_beats.append({
            "index": idx_b,
            "beat_id": str(b["beat_id"]),
            "start_sec": s_sec,
            "end_sec": e_sec,
            "duration_sec": dur,
        })
    return {
        "job_id": str(short_spec.get("job_id") or "short"),
        "estimated_for_prep_only": True,
        "total_duration_sec": round(cur, 6),
        "beats": est_beats,
    }


def run_render_stage(
    short_spec: dict[str, Any],
    spec_dir: Path,
    work_root: Path,
    *,
    visual_mode: str = "hybrid_2k",
    render_mode: str = "single_pass",
    colab_render_workers: int = 4,
    nvenc_preset: str = "p4",
    delogo: str = "on",
    prep_only: bool = False,
    out_mp4: Path,
    out_overridden: bool,
    stage_timings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute Distributed 4-GPU Colab T4 Render (`single_pass` + `<2s` lossless concat or `two_pass`)."""
    t0 = time.monotonic()
    job_id, channel_id = str(short_spec["job_id"]), str(short_spec["channel_id"])
    timings_path = spec_dir / "audio_timings.json"
    if timings_path.is_file():
        timings = json.loads(timings_path.read_text(encoding="utf-8"))
    elif prep_only:
        timings = _estimate_timings_from_spec(short_spec)
    else:
        raise FileNotFoundError(f"Missing required audio_timings.json: {timings_path}")

    render_work = work_root / "render_2k"
    hud_entries = build_hud_stamps(short_spec, timings, hud_out_dir=render_work / "hud_stamps", preview_path=render_work / "hud_stamps_preview.png", width=WIDTH, height=HEIGHT)
    manifest_items, chunks_plan, total_frames = plan_chunked_render_timeline(
        short_spec, timings, visual_mode=visual_mode, render_mode=render_mode,
        clips_dir=spec_dir / "clips", frames_dir=spec_dir / "frames",
        fps=FPS, poster_frames=POSTER_FRAMES, width=WIDTH, height=HEIGHT, require_media=(not prep_only),
    )

    flow_count = sum(1 for m in manifest_items if m["asset_mode"] == "flow_video")
    kb_count = sum(1 for m in manifest_items if m["asset_mode"] == "2k_native_kenburns")
    delogo_filter = _compute_bottom_right_delogo_filter(WIDTH, HEIGHT) if delogo == "on" else ""

    if prep_only:
        render_work.mkdir(parents=True, exist_ok=True)
        mute_wins, top_wins = resolve_subtitle_mute_windows(short_spec, timings)
        prep = {
            "prep_only": True, "job_id": job_id, "viral_v7": is_viral_v7_spec(short_spec),
            "visual_mode": visual_mode, "render_mode": render_mode,
            "total_beats": len(manifest_items), "flow_video_beats": flow_count, "kenburns_2k_beats": kb_count,
            "total_duration_sec": float(timings["total_duration_sec"]), "total_frames": total_frames,
            "poster_frames": POSTER_FRAMES, "sum_base_frames": sum(m["base_frames"] for m in manifest_items),
            "hud_stamps_count": len(hud_entries), "hud_stamps_preview": str(render_work / "hud_stamps_preview.png"),
            "subtitle_mute_windows": mute_wins, "subtitle_top_shift_windows": top_wins,
            "chunks": [{"chunk_index": c["chunk_index"], "beat_range": c["beat_range"], "items": len(c["clip_indices"]), "chunk_base_frames": c["chunk_base_frames"], "overhang_frames": c["overhang_frames"], "expected_frames": c["expected_frames"]} for c in chunks_plan],
            "elapsed_sec": round(time.monotonic() - t0, 2),
        }
        (render_work / "prep_manifest.json").write_text(json.dumps(prep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return prep

    audio_wav, poster_png = spec_dir / "narration_master.wav", spec_dir / "thumbnail_9x16.png"
    raw_ass_src, fonts_dir = _resolve_ass_and_fonts(spec_dir, work_root)
    for req_p in (audio_wav, poster_png, raw_ass_src):
        if not req_p.is_file():
            raise FileNotFoundError(f"Missing required pre-render file: {req_p}")
    ass_src = render_work / "subtitles_v12_clean_2k.ass"
    sanitize_v12_ass_subtitles(raw_ass_src, ass_src, short_spec=short_spec, timings=timings)

    render_lock = GlobalRenderIoLock(job_id=job_id, stage="render")
    acquired = render_lock.acquire_patiently(
        timeout=7200.0,
        poll_interval=4.0,
        on_wait=lambda holder, waited: logger.info(
            "[RESOURCE_GUARD] Waiting for active render %s (pid=%s, waited=%.1fs) to protect SSD I/O...",
            holder.get("job_id", "unknown"),
            holder.get("pid", "?"),
            waited,
        ),
    )
    if not acquired:
        raise TimeoutError(f"Timed out waiting for GlobalRenderIoLock ({job_id})")

    try:
        v5_remix = remix_v5_soundstage_with_veo_ambience(short_spec, spec_dir, work_root)
        if v5_remix is not None:
            timings = json.loads((spec_dir / "audio_timings.json").read_text(encoding="utf-8"))

        wm_src = resolve_channel_logo_source(channel_id) or (SYS_DIR / "channels" / channel_id / "assets" / "watermark_150x150.png")
        wm_dst = render_work / "watermark_150x150.png"
        make_rounded_watermark(wm_src, wm_dst, size=150, opacity=0.92, radius=24)

        narration_m4a = render_work / "narration.m4a"
        a_stats = encode_calibrated_m4a(audio_wav, narration_m4a)
        if abs(a_stats["integrated_lufs"] - (-11.0)) > 0.65 or a_stats["true_peak_dbtp"] > -1.0:
            raise RuntimeError(f"narration.m4a failed pre-upload ebur128 gate: {a_stats}")

        chunk_paths, pass1_sec = _dispatch_chunks_parallel(
            job_id=job_id, manifest_items=manifest_items, chunks_plan=chunks_plan,
            poster_png=poster_png, delogo_filter=delogo_filter, nvenc_preset=nvenc_preset,
            out_dir=render_work / "chunks", colab_render_workers=colab_render_workers,
            single_pass=(render_mode == "single_pass"), hud_entries=hud_entries,
            ass_path=ass_src, fonts_dir=fonts_dir, watermark_png=wm_dst,
        )

        if render_mode == "single_pass":
            pass2_sec = _local_lossless_concat_mux(chunk_paths, narration_m4a, out_mp4, render_work)
            pass2_acc = "local_lossless_concat"
        else:
            pass2_acc, pass2_sec = _run_pass2_composite(
                job_id=job_id, chunk_paths=chunk_paths, chunks_plan=chunks_plan, hud_entries=hud_entries,
                total_frames=total_frames, nvenc_preset=nvenc_preset, ass_path=ass_src, fonts_dir=fonts_dir,
                watermark_png=wm_dst, narration_m4a=narration_m4a, out_mp4=out_mp4,
                viral_v7=is_viral_v7_spec(short_spec),
            )
    finally:
        render_lock.release()

    probe, ebur = ffprobe_json(out_mp4), measure_ebur128(out_mp4)
    v_s = next(s for s in probe["streams"] if s["codec_type"] == "video")
    a_s = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    mp4_dur, wav_dur = float(probe["format"]["duration"]), float(timings["total_duration_sec"])
    got_nb_frames = int(v_s.get("nb_frames") or round(mp4_dur * FPS))

    assert int(v_s["width"]) == WIDTH and int(v_s["height"]) == HEIGHT
    assert v_s["codec_name"] == "h264" and a_s["codec_name"] == "aac" and int(a_s["sample_rate"]) == 48000
    assert abs(mp4_dur - wav_dur) <= 0.20, f"A/V duration mismatch: mp4={mp4_dur:.3f}s wav={wav_dur:.3f}s"
    assert abs(got_nb_frames - total_frames) <= 2, f"MP4 frame count mismatch: got={got_nb_frames} expected={total_frames}"
    assert abs(ebur["integrated_lufs"] - (-11.0)) <= 0.65 and ebur["true_peak_dbtp"] <= -1.0, f"Bad ebur128: {ebur}"

    verify_frames: list[str] = []
    tb_list = timings["beats"]
    sample_indices = sorted({0, min(5, len(tb_list) - 1), min(13, len(tb_list) - 1), len(tb_list) - 1})
    for c_i, b_idx in enumerate(sample_indices):
        tb = tb_list[b_idx]
        ts = 0.5 * (float(tb["start_sec"]) + float(tb["end_sec"]))
        fp = out_mp4.parent / f"verify_chunk{c_i}_{tb['beat_id']}.png"
        subprocess.run(["ffmpeg", "-y", "-ss", f"{ts:.3f}", "-i", str(out_mp4), "-frames:v", "1", str(fp)], check=True, capture_output=True)
        verify_frames.append(str(fp))

    if not out_overridden:
        shutil.copy2(out_mp4, spec_dir / f"{job_id}.mp4")

    rec = {
        "job_id": job_id, "visual_mode": visual_mode, "render_mode": render_mode,
        "nvenc_preset": nvenc_preset, "delogo": delogo, "out_mp4": str(out_mp4),
        "total_beats": len(manifest_items), "flow_video_beats": flow_count, "kenburns_2k_beats": kb_count,
        "render_chunks": len(chunks_plan), "colab_render_workers_requested": colab_render_workers,
        "pass1_sec": pass1_sec, "pass2_sec": pass2_sec, "pass2_account": pass2_acc,
        "render_total_sec": round(time.monotonic() - t0, 2), "stage_timings": stage_timings or {},
        "duration_sec": mp4_dur, "total_frames": got_nb_frames, "size_bytes": out_mp4.stat().st_size,
        "ebur128": ebur, "verify_frames": verify_frames, "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    (out_mp4.parent / "benchmark_timings.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rec
