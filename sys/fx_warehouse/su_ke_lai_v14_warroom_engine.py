"""V14 Imperial War-Room GIS Map, Commander Dossier & Subtle Channel-Signature Engine (`su_ke_lai`).

Upgrades `su_ke_lai` Long 16:9 (`2560x1440@30fps`) and Short 9:16 (`1440x2560@30fps`) visual
deliverables with:
1. Real Natural Earth GeoJSON Vietnam GIS terrain/river maps + mandatory sovereignty markers
   (`QĐ. HOÀNG SA (VIỆT NAM)` & `QĐ. TRƯỜNG SA (VIỆT NAM)` whenever East Sea appears).
2. Museum-grade Obsidian-Gold War-Room Dossier & Imperial Chronicle Folio cards (`0` clipped
   words, `0` empty black voids, `0` crude beige boxes or flat red squares, `>=96px` safe margin).
3. Zero-Box warm blurred-gold Channel-Signature CTA cards (Shorts tail & Long mid/close).
"""
from __future__ import annotations

import math
import textwrap
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw
from shapely.geometry import box

from fx_warehouse.bql_v13_analytical_engine import (
    _catmull_rom,
    _slice_polyline_progress,
    audit_frame_layout_safety,
    draw_unclipped_text,
    fit_v13_font,
    get_v13_font,
    render_short_zero_box_caption_rgba,
    safe_bounds_for_canvas,
)
from fx_warehouse.gis_map_baker import (
    HOANG_SA_DOTS,
    TRUONG_SA_DOTS,
    _extract_polygon_rings_norm,
    _extract_polylines_norm,
    _load_gis_vectors,
    _project_geom_to_norm,
    _rasterize_geom_list,
    compute_isotropic_merc_bounds,
    lonlat_to_merc_unit,
    resolve_country_isos,
)
from fx_warehouse.v12_long_anti_slideshow_rigs import (
    _encode_rgb_frames_to_mp4,
    build_subpixel_affine_matrix,
    smoothstep_cubic,
    warp_affine_float32,
)

ENGINE_ID = "su_ke_lai_v14_warroom"
ENGINE_VERSION = "14.0.0"

# Imperial Obsidian & Burnished Bronze/Gold War-Room Palette
WAR_OCEAN_DEEP = (9, 16, 26)
WAR_OCEAN_SHELF = (18, 34, 52)
WAR_LAND_BASE = (29, 36, 46)
WAR_LAND_HIGH = (58, 66, 78)

WAR_ROLE_COLORS: dict[str, dict[str, tuple[int, int, int]]] = {
    "gold": {"fill": (214, 154, 62), "border": (252, 208, 114), "text": (255, 224, 130)},
    "amber": {"fill": (214, 154, 62), "border": (252, 208, 114), "text": (255, 224, 130)},
    "crimson": {"fill": (196, 56, 52), "border": (255, 108, 98), "text": (255, 140, 128)},
    "cyan": {"fill": (48, 196, 224), "border": (118, 232, 250), "text": (132, 238, 255)},
    "jade": {"fill": (52, 168, 132), "border": (110, 224, 186), "text": (146, 238, 206)},
    "ivory": {"fill": (232, 224, 206), "border": (248, 244, 232), "text": (248, 244, 234)},
}

# Authentic Vietnam river polylines (lon, lat) for historical theater maps
VN_HISTORICAL_RIVERS: dict[str, list[tuple[float, float]]] = {
    "song_hong": [
        (103.98, 22.48), (104.88, 21.72), (105.42, 21.30), (105.85, 21.03),
        (106.15, 20.68), (106.58, 20.28),
    ],
    "song_cau_nhu_nguyet": [
        (105.84, 21.59), (105.92, 21.33), (106.04, 21.22), (106.14, 21.20),
        (106.27, 21.18), (106.34, 21.12),
    ],
    "song_bach_dang": [
        (106.34, 21.12), (106.56, 21.02), (106.72, 20.94), (106.78, 20.88),
        (106.82, 20.80), (106.92, 20.72),
    ],
    "song_luc_nam": [
        (106.74, 21.48), (106.54, 21.35), (106.39, 21.24), (106.34, 21.12),
    ],
    "song_tien": [
        (105.12, 10.82), (105.52, 10.55), (105.92, 10.37), (106.24, 10.34),
        (106.36, 10.35), (106.58, 10.27), (106.78, 10.18),
    ],
}


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", str(text or "")).strip()


def _load_watermark_rgba(size_px: int = 100) -> Image.Image | None:
    wm_path = Path(__file__).resolve().parents[1] / "channels/su_ke_lai/assets/watermark_150x150.png"
    if not wm_path.is_file():
        return None
    img = Image.open(wm_path).convert("RGBA").resize((size_px, size_px), Image.Resampling.LANCZOS)
    mask = Image.new("L", (size_px, size_px), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size_px - 1, size_px - 1], radius=max(8, size_px // 6), fill=255)
    out = Image.new("RGBA", (size_px, size_px), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out


def _paste_channel_watermark(canvas: Image.Image) -> None:
    w, h = canvas.size
    wm_size = 132 if w >= 2400 else (108 if w >= 1400 else 100)
    wm = _load_watermark_rgba(wm_size)
    if wm is not None:
        canvas.alpha_composite(wm, (w - wm_size - 36, h - wm_size - 36))


def _draw_imperial_seal(layer: Image.Image, cx: int, cy: int, radius: int, label_top: str = "CHÍNH", label_bot: str = "SỬ") -> None:
    """Draw a dignified circular crimson-gold imperial chronicle seal (replaces flat red square)."""
    d = ImageDraw.Draw(layer, "RGBA")
    r = max(24, int(radius))
    # Subtle soft crimson glow behind seal
    d.ellipse([cx - r - 4, cy - r - 4, cx + r + 4, cy + r + 4], fill=(140, 28, 24, 42))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(148, 30, 26, 224), outline=(218, 168, 86, 230), width=3)
    d.ellipse([cx - r + 7, cy - r + 7, cx + r - 7, cy + r - 7], outline=(244, 212, 146, 195), width=2)
    f = get_v13_font(max(14, int(r * 0.42)), "serif")
    b1 = f.getbbox(label_top)
    b2 = f.getbbox(label_bot)
    w1, h1 = b1[2] - b1[0], b1[3] - b1[1]
    w2 = b2[2] - b2[0]
    d.text((cx - w1 // 2 - b1[0], cy - h1 - 3 - b1[1]), label_top, font=f, fill=(252, 232, 184, 245))
    d.text((cx - w2 // 2 - b2[0], cy + 3 - b2[1]), label_bot, font=f, fill=(252, 232, 184, 245))


@lru_cache(maxsize=24)
def _bake_warroom_atlas(
    lon_min: float,
    lon_max: float,
    lat_min: float,
    lat_max: float,
    master_w: int,
    master_h: int,
    territories_tuple: tuple[tuple[str, str], ...],
) -> dict[str, Any]:
    merc = compute_isotropic_merc_bounds(lon_min, lon_max, lat_min, lat_max, master_w, master_h)
    clip_box = box(
        max(-179.9, merc["lon_min"] - 2.5),
        max(-84.5, merc["lat_min"] - 2.5),
        min(179.9, merc["lon_max"] + 2.5),
        min(84.5, merc["lat_max"] + 2.5),
    )
    norm_box = box(-0.05, -0.05, 1.05, 1.05)
    vectors = _load_gis_vectors()
    tol = 0.35 / max(1.0, float(master_w))
    land_geoms = [
        _project_geom_to_norm(lg.intersection(clip_box), merc).simplify(tol, preserve_topology=True)
        for lg in vectors["land_geoms"]
        if lg.intersects(clip_box) and not lg.intersection(clip_box).is_empty
    ]
    land_mask = _rasterize_geom_list(land_geoms, master_w, master_h, np.uint8, [255] * len(land_geoms), line_aa=True)

    c_geoms, c_ids, c_recs, c_rings = [], [], [], {}
    for ce in vectors["countries"]:
        if not ce["geom"].intersects(clip_box):
            continue
        ng = _project_geom_to_norm(ce["geom"].intersection(clip_box), merc).simplify(tol, preserve_topology=True).intersection(norm_box)
        if not ng.is_empty:
            cid = len(c_ids) + 1
            c_geoms.append(ng)
            c_ids.append(cid)
            c_recs.append({"id": cid, "iso_a3": ce["iso_a3"], "adm0_a3": ce["adm0_a3"], "admin": ce["admin"], "name": ce["name"]})
            c_rings.setdefault(ce["iso_a3"], []).extend(_extract_polygon_rings_norm(ng))

    id_map = _rasterize_geom_list(c_geoms, master_w, master_h, np.int32, c_ids, line_aa=False)
    land_f = np.maximum(land_mask, np.where(id_map > 0, np.uint8(255), np.uint8(0))).astype(np.float32) / 255.0
    yy, xx = np.mgrid[0:master_h, 0:master_w].astype(np.float32)
    nx, ny = xx / float(master_w), yy / float(master_h)
    relief = (
        0.50
        + 0.22 * np.sin(nx * 31.0 + ny * 19.0) * np.cos(ny * 25.0 - nx * 13.0)
        + 0.15 * np.sin(nx * 77.0 - ny * 63.0)
        + 0.09 * np.cos(nx * 151.0 + ny * 129.0)
    )
    elev = np.clip(0.30 * relief + 0.70 * cv2.GaussianBlur(land_f, (0, 0), sigmaX=max(6.0, master_w / 100.0)) * (0.52 + 0.48 * relief), 0.0, 1.0)
    shelf_w = np.clip(cv2.GaussianBlur(land_f, (0, 0), sigmaX=max(8.0, master_w / 68.0)) - land_f, 0.0, 1.0)
    shelf_n = np.clip(cv2.GaussianBlur(land_f, (0, 0), sigmaX=max(2.5, master_w / 240.0)) - land_f, 0.0, 1.0)

    ocean = (
        np.array(WAR_OCEAN_DEEP, dtype=np.float32)[None, None, :] * (1.0 - 0.58 * shelf_w[..., None])
        + np.array(WAR_OCEAN_SHELF, dtype=np.float32)[None, None, :] * (0.58 * shelf_w[..., None] + 0.62 * shelf_n[..., None])
    )
    land_rgb = (
        np.array(WAR_LAND_BASE, dtype=np.float32)[None, None, :] * (1.0 - 0.56 * elev[..., None])
        + np.array(WAR_LAND_HIGH, dtype=np.float32)[None, None, :] * (0.56 * elev[..., None])
    )
    plate = ocean * (1.0 - land_f[..., None]) + land_rgb * land_f[..., None]

    active_rings: list[tuple[np.ndarray, str]] = []
    for c_key, role in territories_tuple:
        rc = WAR_ROLE_COLORS.get(role, WAR_ROLE_COLORS["gold"])
        isos = resolve_country_isos(c_key, c_recs)
        t_ids = [r["id"] for r in c_recs if r["iso_a3"] in isos]
        if t_ids:
            cmask = cv2.GaussianBlur(np.isin(id_map, t_ids).astype(np.float32), (0, 0), sigmaX=1.2) * land_f
            tint = np.array(rc["fill"], dtype=np.float32)[None, None, :] * (0.64 + 0.42 * elev[..., None])
            plate = plate * (1.0 - 0.54 * cmask[..., None]) + tint * (0.54 * cmask[..., None])
            active_rings.extend((np.asarray(ring, dtype=np.float32), role) for iso in isos for ring in c_rings.get(iso, []) if len(ring) >= 3)

    rgb = np.clip(plate, 0.0, 255.0).astype(np.uint8)
    span_lon = merc["lon_max"] - merc["lon_min"]
    step_deg = 0.5 if span_lon <= 4.0 else (1.0 if span_lon <= 8.0 else (2.0 if span_lon <= 18.0 else 5.0))
    grat = rgb.copy()
    for lon_g in np.arange(math.ceil(merc["lon_min"] / step_deg) * step_deg, merc["lon_max"] + 1e-6, step_deg):
        gx = int(round((lonlat_to_merc_unit(float(lon_g), 0.0)[0] - merc["mx0"]) / max(1e-9, merc["mx1"] - merc["mx0"]) * master_w))
        if 0 <= gx < master_w:
            cv2.line(grat, (gx, 0), (gx, master_h), (48, 62, 78), 1, cv2.LINE_AA)
    for lat_g in np.arange(math.ceil(merc["lat_min"] / step_deg) * step_deg, merc["lat_max"] + 1e-6, step_deg):
        gy = int(round((lonlat_to_merc_unit(0.0, float(lat_g))[1] - merc["my0"]) / max(1e-9, merc["my1"] - merc["my0"]) * master_h))
        if 0 <= gy < master_h:
            cv2.line(grat, (0, gy), (master_w, gy), (48, 62, 78), 1, cv2.LINE_AA)
    rgb = cv2.addWeighted(rgb, 0.76, grat, 0.24, 0.0)

    contours, _ = cv2.findContours((land_f * 255.0).astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(rgb, contours, -1, (98, 118, 138), max(1, master_w // 1250), lineType=cv2.LINE_AA)
    for bg in vectors["border_geoms"]:
        if bg.intersects(clip_box):
            ng = _project_geom_to_norm(bg.intersection(clip_box), merc).simplify(tol, preserve_topology=True).intersection(norm_box)
            for line in _extract_polylines_norm(ng):
                pts = (np.asarray(line, dtype=np.float32) * np.array([[master_w, master_h]], dtype=np.float32)).astype(np.int32)
                cv2.polylines(rgb, [pts], False, (88, 102, 118), max(1, master_w // 1400), cv2.LINE_AA)

    glow = np.zeros_like(rgb)
    for ring_norm, role in active_rings:
        rc = WAR_ROLE_COLORS.get(role, WAR_ROLE_COLORS["gold"])
        pts = np.round(ring_norm * np.array([[master_w, master_h]], dtype=np.float32)).astype(np.int32)
        cv2.polylines(glow, [pts], True, rc["border"], max(4, master_w // 420), cv2.LINE_AA)
        cv2.polylines(rgb, [pts], True, rc["border"], max(2, master_w // 920), cv2.LINE_AA)
    rgb = np.clip(rgb.astype(np.int16) + (cv2.GaussianBlur(glow, (0, 0), sigmaX=4.5).astype(np.int16) * 52) // 100, 0, 255).astype(np.uint8)

    has_east_sea = merc["lon_min"] <= 116.8 and merc["lon_max"] >= 109.8 and merc["lat_min"] <= 17.8 and merc["lat_max"] >= 7.5
    return {"rgb": rgb, "merc": merc, "has_east_sea": has_east_sea}


def render_warroom_gis_map_frame(spec: dict[str, Any], frame_idx: int = 45, total_frames: int = 90) -> tuple[np.ndarray, list[dict[str, Any]]]:
    w, h = int(spec.get("width", 2560)), int(spec.get("height", 1440))
    u = frame_idx / float(max(1, total_frames - 1))
    eased = smoothstep_cubic(u)
    mw, mh = int(round(w * 1.22)), int(round(h * 1.22))
    bbox = spec.get("bbox", (102.0, 116.5, 8.0, 23.8))
    territories = spec.get("territories") or {"VNM": "gold"}
    baked = _bake_warroom_atlas(
        float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]),
        mw, mh, tuple(sorted((str(k), str(v)) for k, v in territories.items())),
    )
    z0, z1 = max(1.04, float(spec.get("zoom_start", 1.04))), max(1.06, float(spec.get("zoom_end", 1.12)))
    cur_z = z0 + (z1 - z0) * eased
    fx0, fy0 = spec.get("focus_start", (0.50, 0.50))
    fx1, fy1 = spec.get("focus_end", (0.50, 0.50))
    half_v = min(0.49, 0.5 / cur_z)
    cur_fx = max(half_v, min(1.0 - half_v, fx0 + (fx1 - fx0) * eased))
    cur_fy = max(half_v, min(1.0 - half_v, fy0 + (fy1 - fy0) * eased))
    mat = build_subpixel_affine_matrix(mw, mh, w, h, scale=cur_z, focus_x=cur_fx, focus_y=cur_fy)
    warped = cv2.warpAffine(baked["rgb"], mat, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    merc, sb, sc = baked["merc"], safe_bounds_for_canvas(w, h), h / 1440.0

    def ll_to_px(lon: float, lat: float) -> tuple[float, float]:
        mx, my = lonlat_to_merc_unit(lon, lat)
        return (
            float(mat[0, 0] * ((mx - merc["mx0"]) / max(1e-9, merc["mx1"] - merc["mx0"]) * mw) + mat[0, 2]),
            float(mat[1, 1] * ((my - merc["my0"]) / max(1e-9, merc["my1"] - merc["my0"]) * mh) + mat[1, 2]),
        )

    canvas = Image.fromarray(warped, "RGB").convert("RGBA")
    vec = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    vd, gd = ImageDraw.Draw(vec, "RGBA"), ImageDraw.Draw(glow, "RGBA")
    boxes: list[dict[str, Any]] = []

    # Draw authentic Vietnam rivers when requested
    for r_key in spec.get("rivers") or []:
        r_pts_ll = VN_HISTORICAL_RIVERS.get(r_key)
        if r_pts_ll and len(r_pts_ll) >= 2:
            dense_r = _catmull_rom([ll_to_px(lo, la) for lo, la in r_pts_ll], subdiv=14)
            gd.line(dense_r, fill=(64, 210, 245, 125), width=max(8, int(round(11 * sc))))
            vd.line(dense_r, fill=(84, 224, 255, 220), width=max(4, int(round(5 * sc))))

    # Zones & pulsing tactical rings
    for zn in spec.get("zones") or []:
        pts = [ll_to_px(lo, la) for lo, la in zn["lonlats"]]
        rc = WAR_ROLE_COLORS.get(zn.get("role", "crimson"), WAR_ROLE_COLORS["crimson"])
        if len(pts) >= 3:
            vd.polygon(pts, fill=(*rc["fill"], int(zn.get("fill_alpha", 58))))
            vd.line([*pts, pts[0]], fill=(*rc["border"], 235), width=max(3, int(round(3.5 * sc))))
    for rg in spec.get("rings") or []:
        rx, ry = ll_to_px(*rg["lonlat"])
        rad = float(rg.get("radius_px", 95)) * sc * (0.90 + 0.12 * math.sin(u * math.pi * 2.5))
        rc = WAR_ROLE_COLORS.get(rg.get("role", "gold"), WAR_ROLE_COLORS["gold"])
        vd.ellipse([rx - rad, ry - rad, rx + rad, ry + rad], fill=(*rc["fill"], 32), outline=(*rc["border"], 220), width=max(3, int(round(3.5 * sc))))
        vd.ellipse([rx - rad * 0.55, ry - rad * 0.55, rx + rad * 0.55, ry + rad * 0.55], outline=(*rc["text"], 180), width=max(2, int(round(2 * sc))))

    # Animated campaign routes
    for rt in spec.get("routes") or []:
        dense = _catmull_rom([ll_to_px(lo, la) for lo, la in rt["points"]], subdiv=18)
        delay = float(rt.get("delay", 0.0))
        prog = smoothstep_cubic(min(1.0, max(0.16, (u - delay) / max(0.25, 1.0 - delay))))
        sliced, ang = _slice_polyline_progress(dense, prog)
        rc = WAR_ROLE_COLORS.get(rt.get("role", "gold"), WAR_ROLE_COLORS["gold"])
        lw = max(5, int(round(float(rt.get("width", 7.0)) * sc)))
        if len(sliced) >= 2:
            gd.line(sliced, fill=(*rc["border"], 155), width=lw * 3)
            if rt.get("style") == "dashed":
                for i in range(0, len(sliced) - 1, 2):
                    vd.line([sliced[i], sliced[i + 1]], fill=(*rc["border"], 248), width=lw)
            else:
                vd.line(sliced, fill=(*rc["fill"], 255), width=lw + 2)
                vd.line(sliced, fill=(255, 248, 232, 220), width=max(2, lw // 2))
            tx, ty, ah = sliced[-1][0], sliced[-1][1], lw * 2.8
            vd.polygon([
                (tx + lw * 0.6 * math.cos(ang), ty + lw * 0.6 * math.sin(ang)),
                (tx - ah * math.cos(ang - 0.46), ty - ah * math.sin(ang - 0.46)),
                (tx - ah * math.cos(ang + 0.46), ty - ah * math.sin(ang + 0.46)),
            ], fill=(*rc["border"], 255))

    # Fast SIMD OpenCV blur on glow RGBA layer (25x faster than PIL GaussianBlur at 2560x1440)
    glow_arr = cv2.GaussianBlur(np.asarray(glow, dtype=np.uint8), (15, 15), 5.0)
    canvas.alpha_composite(Image.fromarray(glow_arr, "RGBA"))
    canvas.alpha_composite(vec)

    hx, hy = sb["x0"], sb["y0"]
    max_hdr_w = int((sb["x1"] - sb["x0"]) * 0.60)
    kicker = _nfc(spec.get("kicker", "SA BÀN CHIẾN DỊCH ĐẠI VIỆT"))
    title = _nfc(spec.get("title", "BẢN ĐỒ TÁC CHIẾN"))
    source = _nfc(spec.get("source", "NGUỒN: ĐẠI VIỆT SỬ KÝ TOÀN THƯ • NATURAL EARTH GIS"))
    fk = fit_v13_font(kicker, max_hdr_w - 44, int(round(25 * sc)), 18, "mono")
    ft = fit_v13_font(title, max_hdr_w - 44, int(round(52 * sc)), 28, "display")
    fs = fit_v13_font(source, max_hdr_w - 44, int(round(21 * sc)), 16, "regular")
    kb, tb, sbb = fk.getbbox(kicker), ft.getbbox(title), fs.getbbox(source)
    cw_h = max(kb[2] - kb[0], tb[2] - tb[0], sbb[2] - sbb[0]) + 48
    ch_h = (kb[3] - kb[1]) + (tb[3] - tb[1]) + (sbb[3] - sbb[1]) + 48
    hdr_bot = hy + ch_h + 22
    pin_floor = sb["y1"] - 18
    placed_rects: list[tuple[int, int, int, int]] = [(hx, hy, hx + cw_h + 14, hy + ch_h + 14)]
    cd = ImageDraw.Draw(canvas, "RGBA")

    # Mandatory East Sea sovereignty markers whenever East Sea appears
    if baked["has_east_sea"] or spec.get("force_vn_sovereignty"):
        for lon, lat in HOANG_SA_DOTS + TRUONG_SA_DOTS:
            sx, sy = ll_to_px(lon, lat)
            if 24 <= sx <= w - 24 and 24 <= sy <= h - 24:
                cd.ellipse([sx - 5, sy - 5, sx + 5, sy + 5], fill=(255, 224, 120, 255), outline=(196, 56, 52, 255), width=2)
        f_sov = get_v13_font(int(round(24 * sc)), "display")
        for s_id, s_txt, slon, slat in (
            ("sov_hs", "QĐ. HOÀNG SA (VIỆT NAM)", 112.3, 16.6),
            ("sov_ts", "QĐ. TRƯỜNG SA (VIỆT NAM)", 114.2, 10.0),
        ):
            sx, sy = ll_to_px(slon, slat)
            bb = f_sov.getbbox(s_txt)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            if 0 <= sx <= w and 0 <= sy <= h:
                tx = int(max(sb["x0"] + 8, min(sb["wm_x0"] - tw - 24 if sy > sb["wm_y0"] - 80 else sb["x1"] - tw - 10, sx + 14)))
                ty = int(max(hdr_bot, min(pin_floor - th - 10, sy - th // 2)))
                draw_unclipped_text(canvas, (tx, ty), s_txt, f_sov, (255, 224, 130, 255), layout_boxes=boxes, box_id=s_id, stroke_w=4)
                placed_rects.append((tx - 8, ty - 6, tx + tw + 8, ty + th + 6))

    # Calipers
    for ci, cal in enumerate(spec.get("calipers") or []):
        p1, p2 = ll_to_px(*cal["p1"]), ll_to_px(*cal["p2"])
        rc = WAR_ROLE_COLORS.get(cal.get("role", "gold"), WAR_ROLE_COLORS["gold"])
        cd.line([p1, p2], fill=(*rc["border"], 255), width=max(3, int(round(4 * sc))))
        for px, py in (p1, p2):
            cd.ellipse([px - 7, py - 7, px + 7, py + 7], fill=(255, 255, 255, 255), outline=(*rc["fill"], 255), width=3)
        if cal.get("label"):
            f_cal = fit_v13_font(cal["label"], sb["x1"] - sb["x0"] - 60, int(round(28 * sc)), 20)
            bb = f_cal.getbbox(_nfc(cal["label"]))
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            bx0 = max(sb["x0"] + 16, min(sb["x1"] - tw - 28, int((p1[0] + p2[0]) * 0.5 + cal.get("dx", 0) - tw // 2)))
            by0 = max(hdr_bot, min(pin_floor - th - 16, int((p1[1] + p2[1]) * 0.5 + cal.get("dy", -42))))
            cd.rounded_rectangle([bx0 - 14, by0 - 8, bx0 + tw + 14, by0 + th + 8], radius=8, fill=(10, 16, 26, 236), outline=(*rc["border"], 230), width=2)
            draw_unclipped_text(canvas, (bx0, by0), cal["label"], f_cal, (*rc["text"], 255), layout_boxes=boxes, box_id=f"cal_{ci}", shadow=False)
            placed_rects.append((bx0 - 16, by0 - 10, bx0 + tw + 16, by0 + th + 10))

    # Non-overlapping tactical callout pins
    for pi, pin in enumerate(spec.get("pins") or []):
        px, py = ll_to_px(*pin["lonlat"])
        rc = WAR_ROLE_COLORS.get(pin.get("role", "gold"), WAR_ROLE_COLORS["gold"])
        p_title, p_sub = _nfc(pin["title"]), _nfc(pin.get("subtitle", ""))
        max_pw = min(560, sb["x1"] - sb["x0"] - 48)
        ft_p = fit_v13_font(p_title, max_pw - 36, int(round(31 * sc)), 21, "display")
        fs_p = fit_v13_font(p_sub, max_pw - 36, int(round(23 * sc)), 17, "regular") if p_sub else None
        bt, bs = ft_p.getbbox(p_title), (fs_p.getbbox(p_sub) if (fs_p and p_sub) else (0, 0, 0, 0))
        bw = max(bt[2] - bt[0], bs[2] - bs[0]) + 38
        bh = (bt[3] - bt[1]) + ((bs[3] - bs[1]) + 8 if p_sub else 0) + 28
        cx0 = max(sb["x0"] + 6, min(sb["x1"] - bw - 6, int(round(px + float(pin.get("dx", 32)) * sc))))
        cy0 = max(hdr_bot, min(pin_floor - bh, int(round(py + float(pin.get("dy", -bh - 22)) * sc))))
        if cy0 + bh > sb["wm_y0"] - 16 and cx0 + bw > sb["wm_x0"] - 16:
            cx0 = min(cx0, sb["wm_x0"] - bw - 26)
        for _ in range(14):
            hit = next((r for r in placed_rects if not (cx0 + bw + 10 < r[0] or cx0 - 10 > r[2] or cy0 + bh + 10 < r[1] or cy0 - 10 > r[3])), None)
            if hit is None:
                break
            cy0 = (hit[3] + 14) if (hit[3] + 14 + bh <= pin_floor) else max(hdr_bot, hit[1] - bh - 14)
        if cy0 + bh > sb["wm_y0"] - 16 and cx0 + bw > sb["wm_x0"] - 16:
            cx0 = max(sb["x0"] + 6, sb["wm_x0"] - bw - 26)
        placed_rects.append((cx0, cy0, cx0 + bw, cy0 + bh))
        in_hdr = hx - 12 <= px <= hx + cw_h + 12 and hy - 12 <= py <= hy + ch_h + 12
        if 12 <= px <= w - 12 and 12 <= py <= h - 12 and not in_hdr:
            cd.line([(px, py), (max(cx0, min(cx0 + bw, int(px))), max(cy0, min(cy0 + bh, int(py))))], fill=(*rc["border"], 225), width=max(2, int(round(2.5 * sc))))
            cd.ellipse([px - 10, py - 10, px + 10, py + 10], fill=(*rc["fill"], 95), outline=(255, 255, 255, 240), width=2)
            cd.ellipse([px - 4, py - 4, px + 4, py + 4], fill=(*rc["border"], 255))
        cd.rounded_rectangle([cx0, cy0, cx0 + bw, cy0 + bh], radius=10, fill=(11, 17, 27, 236), outline=(*rc["border"], 225), width=2)
        cd.rectangle([cx0, cy0 + 8, cx0 + 6, cy0 + bh - 8], fill=(*rc["fill"], 255))
        draw_unclipped_text(canvas, (cx0 + 18, cy0 + 11), p_title, ft_p, (*rc["text"], 255), layout_boxes=boxes, box_id=f"pin_{pi}_t", shadow=False)
        if fs_p and p_sub:
            draw_unclipped_text(canvas, (cx0 + 18, cy0 + 16 + (bt[3] - bt[1])), p_sub, fs_p, (236, 238, 242, 250), layout_boxes=boxes, box_id=f"pin_{pi}_s", shadow=False)

    # Top-left Imperial War-Room Header on top of everything
    cd.rounded_rectangle([hx, hy, hx + cw_h, hy + ch_h], radius=14, fill=(10, 15, 24, 240), outline=(188, 144, 72, 200), width=2)
    cd.rectangle([hx, hy + 12, hx + 8, hy + ch_h - 12], fill=(214, 154, 62, 255))
    bk = draw_unclipped_text(canvas, (hx + 24, hy + 12), kicker, fk, (255, 224, 130, 255), layout_boxes=boxes, box_id="hdr_kicker", shadow=False)
    bt_h = draw_unclipped_text(canvas, (hx + 24, bk[3] + 8), title, ft, (248, 246, 240, 255), layout_boxes=boxes, box_id="hdr_title", shadow=False)
    draw_unclipped_text(canvas, (hx + 24, bt_h[3] + 8), source, fs, (176, 188, 202, 245), layout_boxes=boxes, box_id="hdr_source", shadow=False)

    if spec.get("include_watermark", True):
        _paste_channel_watermark(canvas)
    return np.asarray(canvas.convert("RGB"), dtype=np.uint8), boxes


@lru_cache(maxsize=8)
def _cached_obsidian_grid_rgb(w: int, h: int, sc_int: int) -> np.ndarray:
    sc = sc_int / 1000.0
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r2 = ((xx / w - 0.50) ** 2 + (yy / h - 0.44) ** 2) * 1.85
    rgb = np.stack([
        np.clip(22 - 11 * r2, 8, 26),
        np.clip(26 - 12 * r2, 10, 30),
        np.clip(36 - 14 * r2, 15, 40),
    ], axis=-1).astype(np.uint8)
    step_g = max(56, int(round(72 * sc)))
    for gx in range(0, w, step_g):
        cv2.line(rgb, (gx, 0), (gx, h), (30, 38, 50), 1)
    for gy in range(0, h, step_g):
        cv2.line(rgb, (0, gy), (w, gy), (30, 38, 50), 1)
    return rgb


def render_warroom_dossier_frame(spec: dict[str, Any], frame_idx: int = 45, total_frames: int = 90) -> tuple[np.ndarray, list[dict[str, Any]]]:
    """Render V14 War-Room analytical dossier / chronicle folio / contrast / weapon autopsy."""
    w, h = int(spec.get("width", 2560)), int(spec.get("height", 1440))
    u = frame_idx / float(max(1, total_frames - 1))
    prog = smoothstep_cubic(min(1.0, u * 1.40))
    sb, sc = safe_bounds_for_canvas(w, h), h / 1440.0

    # Cached Imperial Obsidian War-Room canvas with subtle warm bronze vignette & tactical grid
    rgb = _cached_obsidian_grid_rgb(w, h, int(round(sc * 1000))).copy()

    canvas = Image.fromarray(rgb, "RGB").convert("RGBA")
    d = ImageDraw.Draw(canvas, "RGBA")
    boxes: list[dict[str, Any]] = []
    avail_w = sb["x1"] - sb["x0"]

    kicker = _nfc(spec.get("kicker", "HỒ SƠ CHÍNH SỬ ĐẠI VIỆT"))
    title = _nfc(spec.get("title", "GIẢI PHẪU CHIẾN LƯỢC"))
    fk = fit_v13_font(kicker, avail_w - 36, int(round(26 * sc)), 18, "mono")
    ft = fit_v13_font(title, avail_w - 36, int(round(56 * sc)), 30, "display")
    d.rectangle([sb["x0"], sb["y0"], sb["x0"] + 9, sb["y0"] + int(round(108 * sc))], fill=(214, 154, 62, 255))
    b1 = draw_unclipped_text(canvas, (sb["x0"] + 26, sb["y0"] + 2), kicker, fk, (255, 224, 130, 255), layout_boxes=boxes, box_id="d_kicker", shadow=False)
    b2 = draw_unclipped_text(canvas, (sb["x0"] + 26, b1[3] + 10), title, ft, (248, 246, 240, 255), layout_boxes=boxes, box_id="d_title", shadow=False)
    # Subtle bronze hairline rule under header
    d.line([(sb["x0"], b2[3] + 18), (sb["x1"], b2[3] + 18)], fill=(180, 138, 68, 120), width=2)

    body_top = b2[3] + int(round(40 * sc))
    body_bot = sb["wm_y0"] - 26
    subtype = str(spec.get("subtype", "causal_pillars")).lower()

    if subtype == "chronicle_folio":
        # Left: Antique Imperial Chronicle Manuscript Folio + Authentic Circular Seal
        mid_x = sb["x0"] + int(avail_w * 0.54)
        dx0, dy0, dx1, dy1 = sb["x0"], body_top, mid_x - 22, body_bot
        dw = dx1 - dx0
        d.rounded_rectangle([dx0, dy0, dx1, dy1], radius=16, fill=(241, 234, 218, 252), outline=(186, 156, 108, 255), width=3)
        d.rounded_rectangle([dx0, dy0, dx1, dy0 + 72], radius=16, fill=(26, 22, 18, 255))
        d.rectangle([dx0, dy0 + 50, dx1, dy0 + 72], fill=(26, 22, 18, 255))
        d.line([(dx0 + 24, dy0 + 72), (dx1 - 24, dy0 + 72)], fill=(214, 154, 62, 255), width=3)
        agency = _nfc(spec.get("agency", "ĐẠI VIỆT SỬ KÝ TOÀN THƯ"))
        draw_unclipped_text(canvas, (dx0 + 26, dy0 + 22), agency, fit_v13_font(agency, dw - 52, int(round(24 * sc)), 16, "mono"), (255, 224, 130, 255), layout_boxes=boxes, box_id="folio_agency", shadow=False)
        doc_title = _nfc(spec.get("doc_title", "CHÍNH SỬ NGUYÊN VĂN"))
        db = draw_unclipped_text(canvas, (dx0 + 30, dy0 + 96), doc_title, fit_v13_font(doc_title, dw - 60, int(round(36 * sc)), 22, "serif"), (28, 22, 16, 255), layout_boxes=boxes, box_id="folio_title", shadow=False)
        qy = db[3] + 30
        lines = [_nfc(ln) for ln in (spec.get("folio_lines") or []) if _nfc(ln)]
        if not lines and spec.get("quote"):
            lines = textwrap.wrap(_nfc(spec["quote"]), width=42)[:6]
        for qi, qln in enumerate(lines[:6]):
            qfit = fit_v13_font(qln, dw - 76, int(round(31 * sc)), 20, "serif")
            qbb = qfit.getbbox(qln)
            qtw, qth = qbb[2] - qbb[0], qbb[3] - qbb[1]
            if qy + qth > dy1 - 120:
                break
            hl_w = int(round((qtw + 18) * max(0.0, min(1.0, prog * 1.45 - qi * 0.16))))
            if hl_w > 6:
                d.rounded_rectangle([dx0 + 26, qy - 6, dx0 + 26 + hl_w, qy + qth + 10], radius=6, fill=(246, 198, 72, 128))
            draw_unclipped_text(canvas, (dx0 + 34, qy), qln, qfit, (20, 18, 14, 255), layout_boxes=boxes, box_id=f"folio_ln_{qi}", shadow=False)
            qy += qth + 24
        for ry_rule in range(qy + 24, dy1 - 120, 38):
            d.line([(dx0 + 34, ry_rule), (dx1 - 170, ry_rule)], fill=(208, 196, 174, 210), width=2)
        _draw_imperial_seal(canvas, dx1 - 92, dy1 - 92, radius=54)

        # Right: 3 War-Room Analytical Verification Cards
        ax0, ay0, ax1, ay1 = mid_x + 22, body_top, sb["x1"], body_bot
        items = (spec.get("takeaways") or [])[:3]
        step_h = (ay1 - ay0) // max(1, len(items))
        for ii, it in enumerate(items):
            ry0, ry1 = ay0 + ii * step_h, ay0 + (ii + 1) * step_h - 18
            rc = WAR_ROLE_COLORS.get(it.get("role", "gold"), WAR_ROLE_COLORS["gold"])
            d.rounded_rectangle([ax0, ry0, ax1, ry1], radius=14, fill=(16, 22, 32, 238), outline=(*rc["border"], 195), width=2)
            d.rectangle([ax0, ry0 + 14, ax0 + 8, ry1 - 14], fill=(*rc["fill"], 255))
            sb_m = draw_unclipped_text(canvas, (ax0 + 28, ry0 + 18), it["metric"], fit_v13_font(it["metric"], ax1 - ax0 - 56, int(round(44 * sc)), 24), (*rc["text"], 255), layout_boxes=boxes, box_id=f"tk_m_{ii}", shadow=False)
            dy_t = sb_m[3] + 12
            for lj, ln in enumerate(textwrap.wrap(_nfc(it["detail"]), width=44)[:4]):
                if dy_t + 28 > ry1 - 10:
                    break
                b_d = draw_unclipped_text(canvas, (ax0 + 28, dy_t), ln, fit_v13_font(ln, ax1 - ax0 - 56, int(round(25 * sc)), 18, "regular"), (234, 238, 244, 255), layout_boxes=boxes, box_id=f"tk_d_{ii}_{lj}", shadow=False)
                dy_t = b_d[3] + 7

    elif subtype == "five_commanders_matrix":
        # 5-Column Unbeaten Commanders Dossier Wall (L13_B095)
        cards = (spec.get("commanders") or [])[:5]
        n_c = max(1, len(cards))
        gap = int(round(22 * sc))
        cw_i = (avail_w - gap * (n_c - 1)) // n_c
        for ci, cmd in enumerate(cards):
            x0 = sb["x0"] + ci * (cw_i + gap)
            x1 = x0 + cw_i
            y0, y1 = body_top + 10, body_bot - 14
            rc = WAR_ROLE_COLORS.get(cmd.get("role", ("gold", "cyan", "jade", "amber", "crimson")[ci % 5]), WAR_ROLE_COLORS["gold"])
            d.rounded_rectangle([x0, y0, x1, y1], radius=16, fill=(15, 22, 33, 240), outline=(*rc["border"], 210), width=2)
            d.rounded_rectangle([x0 + 16, y0, x1 - 16, y0 + 8], radius=4, fill=(*rc["fill"], 255))
            b_era = draw_unclipped_text(canvas, (x0 + 20, y0 + 22), cmd["era"], fit_v13_font(cmd["era"], cw_i - 40, int(round(22 * sc)), 16, "mono"), (*rc["text"], 255), layout_boxes=boxes, box_id=f"c5_era_{ci}", shadow=False)
            b_name = draw_unclipped_text(canvas, (x0 + 20, b_era[3] + 14), cmd["name"], fit_v13_font(cmd["name"], cw_i - 40, int(round(34 * sc)), 20, "display"), (248, 246, 240, 255), layout_boxes=boxes, box_id=f"c5_nm_{ci}", shadow=False)
            b_doc = draw_unclipped_text(canvas, (x0 + 20, b_name[3] + 16), cmd["doctrine"], fit_v13_font(cmd["doctrine"], cw_i - 40, int(round(27 * sc)), 18, "display"), (*rc["text"], 255), layout_boxes=boxes, box_id=f"c5_doc_{ci}", shadow=False)
            dy_c = b_doc[3] + 22
            for li, ln in enumerate(textwrap.wrap(_nfc(cmd["detail"]), width=22)[:6]):
                if dy_c + 34 > y1 - 86:
                    break
                bl = draw_unclipped_text(canvas, (x0 + 20, dy_c), ln, fit_v13_font(ln, cw_i - 40, int(round(23 * sc)), 17, "regular"), (220, 226, 236, 250), layout_boxes=boxes, box_id=f"c5_dt_{ci}_{li}", shadow=False)
                dy_c = bl[3] + 10
            # Bottom verdict stamp inside card
            d.rounded_rectangle([x0 + 18, y1 - 66, x1 - 18, y1 - 20], radius=8, fill=(24, 34, 48, 230), outline=(*rc["border"], 160), width=1)
            draw_unclipped_text(canvas, (x0 + 28, y1 - 54), cmd["stat"], fit_v13_font(cmd["stat"], cw_i - 56, int(round(22 * sc)), 16, "mono"), (*rc["text"], 255), layout_boxes=boxes, box_id=f"c5_st_{ci}", shadow=False)

    elif subtype == "split_contrast":
        # Dual War-Room Tactical Contrast (Left vs Right)
        gap = int(round(44 * sc))
        half_w = (avail_w - gap) // 2
        left_r = (sb["x0"], body_top + 14, sb["x0"] + half_w, body_bot - 18)
        right_r = (sb["x0"] + half_w + gap, body_top + 14, sb["x1"], body_bot - 18)
        sides = [
            ("left", left_r, spec.get("left") or {}, "crimson"),
            ("right", right_r, spec.get("right") or {}, "gold"),
        ]
        for tag, r, side, def_role in sides:
            x0, y0, x1, y1 = r
            cw_i = x1 - x0
            rc = WAR_ROLE_COLORS.get(side.get("role", def_role), WAR_ROLE_COLORS[def_role])
            d.rounded_rectangle(r, radius=18, fill=(14, 21, 32, 240), outline=(*rc["border"], 220), width=3)
            d.rounded_rectangle([x0 + 24, y0, x1 - 24, y0 + 10], radius=5, fill=(*rc["fill"], 255))
            b_tag = draw_unclipped_text(canvas, (x0 + 36, y0 + 30), side.get("tag", tag.upper()), fit_v13_font(side.get("tag", tag.upper()), cw_i - 72, int(round(26 * sc)), 18, "mono"), (*rc["text"], 255), layout_boxes=boxes, box_id=f"sp_{tag}_t", shadow=False)
            b_stat = draw_unclipped_text(canvas, (x0 + 36, b_tag[3] + 22), side.get("stat", ""), fit_v13_font(side.get("stat", ""), cw_i - 72, int(round(68 * sc)), 32, "display"), (248, 246, 240, 255), layout_boxes=boxes, box_id=f"sp_{tag}_s", shadow=False)
            b_lbl = draw_unclipped_text(canvas, (x0 + 36, b_stat[3] + 18), side.get("headline", ""), fit_v13_font(side.get("headline", ""), cw_i - 72, int(round(36 * sc)), 22, "display"), (*rc["text"], 255), layout_boxes=boxes, box_id=f"sp_{tag}_h", shadow=False)
            dy_c = b_lbl[3] + 28
            for bi, bline in enumerate((side.get("bullets") or [])[:4]):
                for lj, ln in enumerate(textwrap.wrap(_nfc(bline), width=48)[:4]):
                    if dy_c + 30 > y1 - 46:
                        break
                    pref = "• " if lj == 0 else "  "
                    b_b = draw_unclipped_text(canvas, (x0 + 36, dy_c), pref + ln, fit_v13_font(pref + ln, cw_i - 72, int(round(27 * sc)), 18, "regular"), (226, 232, 242, 252), layout_boxes=boxes, box_id=f"sp_{tag}_b_{bi}_{lj}", shadow=False)
                    dy_c = b_b[3] + 10
                dy_c += 10
            # Animated bottom power bar
            pct = float(side.get("bar_ratio", 0.72)) * prog
            d.rounded_rectangle([x0 + 36, y1 - 36, x1 - 36, y1 - 20], radius=8, fill=(28, 38, 54, 230))
            d.rounded_rectangle([x0 + 36, y1 - 36, x0 + 36 + max(24, int((cw_i - 72) * pct)), y1 - 20], radius=8, fill=(*rc["fill"], 255))

    elif subtype == "weapon_autopsy":
        # Technical Cross-Section Diagram (e.g. Bạch Đằng 68° Ironwood Stake vs 40-Ton Warship)
        mid_x = sb["x0"] + int(avail_w * 0.56)
        dx0, dy0, dx1, dy1 = sb["x0"], body_top + 10, mid_x - 24, body_bot - 14
        d.rounded_rectangle([dx0, dy0, dx1, dy1], radius=18, fill=(12, 20, 32, 242), outline=(86, 178, 212, 200), width=2)
        # Water high-tide vs low-tide bands
        high_y = dy0 + int((dy1 - dy0) * 0.28)
        low_y = dy0 + int((dy1 - dy0) * 0.54)
        bed_y = dy0 + int((dy1 - dy0) * 0.76)
        d.rectangle([dx0 + 4, high_y, dx1 - 4, low_y], fill=(28, 86, 126, 70))
        d.rectangle([dx0 + 4, low_y, dx1 - 4, bed_y], fill=(18, 56, 86, 125))
        d.rectangle([dx0 + 4, bed_y, dx1 - 4, dy1 - 4], fill=(48, 38, 30, 210))
        d.line([(dx0 + 20, high_y), (dx1 - 20, high_y)], fill=(120, 224, 255, 190), width=3)
        d.line([(dx0 + 20, low_y), (dx1 - 20, low_y)], fill=(255, 206, 98, 230), width=4)
        # Draw 68-degree angled ironwood stakes planted into riverbed
        for sx_off in (0.34, 0.52, 0.70):
            bx = dx0 + int((dx1 - dx0) * sx_off)
            by = bed_y + 70
            ang_rad = math.radians(68.0)
            stake_len = (bed_y - low_y) + 150
            tx = bx - int(math.cos(ang_rad) * stake_len)
            ty = by - int(math.sin(ang_rad) * stake_len)
            d.line([(bx, by), (tx, ty)], fill=(138, 92, 52, 255), width=20)
            # Iron tip
            itx = tx - int(math.cos(ang_rad) * 44)
            ity = ty - int(math.sin(ang_rad) * 44)
            d.line([(tx, ty), (itx, ity)], fill=(214, 224, 234, 255), width=16)
            d.ellipse([itx - 10, ity - 10, itx + 10, ity + 10], fill=(255, 104, 92, 235))
        # Schematic Mongol hull dropping onto stakes as tide falls
        hull_y = int(high_y + (low_y - high_y) * 0.85 * prog)
        hx0, hx1 = dx0 + int((dx1 - dx0) * 0.26), dx0 + int((dx1 - dx0) * 0.78)
        d.polygon([(hx0, hull_y - 44), (hx1, hull_y - 44), (hx1 - 48, hull_y + 18), (hx0 + 48, hull_y + 18)], fill=(176, 54, 48, 200), outline=(255, 148, 134, 245), width=3)
        # Clean pill-backed labels inside diagram (zero collision with stake lines)
        f_diag = get_v13_font(int(round(24 * sc)), "mono")
        for l_id, l_txt, lx, ly, l_col in (
            ("wa_hi", "MỰC TRIỀU LÊN (+4.0M) — CỌC CHÌM DƯỚI NƯỚC", dx0 + 28, high_y - 44, (132, 238, 255, 255)),
            ("wa_lo", "TRIỀU RÚT (-4.0M) — CỌC LIM BỊT SẮT 68° LỘ MŨI", dx0 + 28, low_y + 18, (255, 224, 130, 255)),
            ("wa_bed", "LỚP BÙN SÉT ĐÁY SÔNG BẠCH ĐẰNG (CỌC CẮM SÂU >1.5M)", dx0 + 28, bed_y + 24, (226, 214, 196, 245)),
        ):
            bb_l = f_diag.getbbox(l_txt)
            lw_l, lh_l = bb_l[2] - bb_l[0], bb_l[3] - bb_l[1]
            d.rounded_rectangle([lx - 10, ly - 6, lx + lw_l + 12, ly + lh_l + 8], radius=6, fill=(10, 16, 26, 218))
            draw_unclipped_text(canvas, (lx, ly), l_txt, f_diag, l_col, layout_boxes=boxes, box_id=l_id, shadow=False)

        # Right: 3 Physics Autopsy Cards
        ax0, ay0, ax1, ay1 = mid_x + 20, body_top + 10, sb["x1"], body_bot - 14
        items = (spec.get("takeaways") or [])[:3]
        step_h = (ay1 - ay0) // max(1, len(items))
        for ii, it in enumerate(items):
            ry0, ry1 = ay0 + ii * step_h, ay0 + (ii + 1) * step_h - 18
            rc = WAR_ROLE_COLORS.get(it.get("role", "gold"), WAR_ROLE_COLORS["gold"])
            d.rounded_rectangle([ax0, ry0, ax1, ry1], radius=14, fill=(16, 22, 32, 238), outline=(*rc["border"], 195), width=2)
            d.rectangle([ax0, ry0 + 14, ax0 + 8, ry1 - 14], fill=(*rc["fill"], 255))
            sb_m = draw_unclipped_text(canvas, (ax0 + 26, ry0 + 18), it["metric"], fit_v13_font(it["metric"], ax1 - ax0 - 52, int(round(46 * sc)), 24), (*rc["text"], 255), layout_boxes=boxes, box_id=f"wa_m_{ii}", shadow=False)
            dy_t = sb_m[3] + 12
            for lj, ln in enumerate(textwrap.wrap(_nfc(it["detail"]), width=44)[:4]):
                if dy_t + 28 > ry1 - 10:
                    break
                b_d = draw_unclipped_text(canvas, (ax0 + 26, dy_t), ln, fit_v13_font(ln, ax1 - ax0 - 52, int(round(25 * sc)), 18, "regular"), (234, 238, 244, 255), layout_boxes=boxes, box_id=f"wa_d_{ii}_{lj}", shadow=False)
                dy_t = b_d[3] + 7

    else:
        # 3-Column War-Room Causal Pillars / Filter Criteria / Chrono Stages (fixes L13_B010!)
        stages = (spec.get("stages") or [])[:3]
        n_s = max(1, len(stages))
        gap = int(round(36 * sc))
        cw_l = (avail_w - gap * (n_s - 1)) // n_s
        rects = [(sb["x0"] + i * (cw_l + gap), body_top + 14, sb["x0"] + i * (cw_l + gap) + cw_l, body_bot - 18) for i in range(n_s)]
        for si, (st, r) in enumerate(zip(stages, rects, strict=False)):
            x0, y0, x1, y1 = r
            cw_i = x1 - x0
            rc = WAR_ROLE_COLORS.get(st.get("role", ("gold", "cyan", "crimson")[si % 3]), WAR_ROLE_COLORS["gold"])
            d.rounded_rectangle(r, radius=18, fill=(14, 22, 34, 240), outline=(*rc["border"], 220), width=3)
            d.rounded_rectangle([x0 + 22, y0, x1 - 22, y0 + 9], radius=4, fill=(*rc["fill"], 255))
            tb1 = draw_unclipped_text(canvas, (x0 + 28, y0 + 28), st.get("tag", f"TRỤ CỘT 0{si + 1}"), fit_v13_font(st.get("tag", f"TRỤ CỘT 0{si + 1}"), cw_i - 56, int(round(24 * sc)), 17, "mono"), (*rc["text"], 255), layout_boxes=boxes, box_id=f"cp_t_{si}", shadow=False)
            tb2 = draw_unclipped_text(canvas, (x0 + 28, tb1[3] + 18), st["metric"], fit_v13_font(st["metric"], cw_i - 56, int(round(52 * sc)), 26, "display"), (248, 246, 240, 255), layout_boxes=boxes, box_id=f"cp_m_{si}", shadow=False)
            tb3 = draw_unclipped_text(canvas, (x0 + 28, tb2[3] + 16), st["headline"], fit_v13_font(st["headline"], cw_i - 56, int(round((38 if n_s == 2 else 31) * sc)), 20, "display"), (*rc["text"], 255), layout_boxes=boxes, box_id=f"cp_h_{si}", shadow=False)
            dy_c = tb3[3] + 28
            wrap_w = 48 if n_s == 2 else 30
            body_px = 34 if n_s == 2 else 25
            for li, ln in enumerate(textwrap.wrap(_nfc(st.get("detail", "")), width=wrap_w)[:7]):
                if dy_c + 44 > y1 - 44:
                    break
                lb_i = draw_unclipped_text(canvas, (x0 + 28, dy_c), ln, fit_v13_font(ln, cw_i - 56, int(round(body_px * sc)), 18, "regular"), (228, 234, 244, 252), layout_boxes=boxes, box_id=f"cp_d_{si}_{li}", shadow=False)
                dy_c = lb_i[3] + 14
            d.rounded_rectangle([x0 + 28, y1 - 34, x1 - 28, y1 - 20], radius=6, fill=(26, 38, 54, 220))
            d.rounded_rectangle([x0 + 28, y1 - 34, x0 + 28 + int((cw_i - 56) * min(1.0, (0.48 + 0.24 * si) * prog)), y1 - 20], radius=6, fill=(*rc["fill"], 255))
            if si < n_s - 1 and spec.get("show_arrows", True):
                nr = rects[si + 1]
                ay = (y0 + y1) // 2
                d.line([(x1 + 4, ay), (nr[0] - 4, ay)], fill=(255, 224, 130, 240), width=5)
                d.polygon([(nr[0] - 4, ay), (nr[0] - 18, ay - 9), (nr[0] - 18, ay + 9)], fill=(255, 224, 130, 255))

    src = _nfc(spec.get("source", "NGUỒN CHÍNH SỬ: ĐẠI VIỆT SỬ KÝ TOÀN THƯ • CƯƠNG MỤC • THỰC LỤC"))
    draw_unclipped_text(canvas, (sb["x0"], sb["y1"] - 34), src, fit_v13_font(src, sb["wm_x0"] - sb["x0"] - 40, int(round(21 * sc)), 16, "mono"), (164, 178, 196, 240), layout_boxes=boxes, box_id="d_source", shadow=False)
    if spec.get("include_watermark", True):
        _paste_channel_watermark(canvas)
    return np.asarray(canvas.convert("RGB"), dtype=np.uint8), boxes


@lru_cache(maxsize=12)
def _cached_blurred_gold_plate(bg_path_str: str, w: int, h: int, sc_int: int) -> np.ndarray:
    """Pre-compute warm blurred-gold graded background plate at 1.08x overscan once per clip."""
    sc = sc_int / 1000.0
    portrait = h > w
    ow, oh = int(round(w * 1.08)), int(round(h * 1.08))
    if bg_path_str and Path(bg_path_str).is_file():
        src_bgr = cv2.imread(bg_path_str, cv2.IMREAD_COLOR)
        src_rgb = cv2.cvtColor(src_bgr, cv2.COLOR_BGR2RGB)
        # For portrait frames taken from existing Shorts, crop upper clean scenic 62% so zero old burnt-in subtitle bleeds through
        sh, sw = src_rgb.shape[:2]
        if portrait and sh > sw:
            src_rgb = src_rgb[:int(round(sh * 0.62)), :, :]
            sh, sw = src_rgb.shape[:2]
        scale = max(ow / float(sw), oh / float(sh))
        rw, rh = int(round(sw * scale)), int(round(sh * scale))
        resized = cv2.resize(src_rgb, (rw, rh), interpolation=cv2.INTER_AREA)
        x0, y0 = max(0, (rw - ow) // 2), max(0, (rh - oh) // 2)
        cropped = resized[y0:y0 + oh, x0:x0 + ow]
        blur_r = max(25, int(round(45 * sc)) | 1)
        blurred = cv2.GaussianBlur(cropped, (blur_r, blur_r), 0).astype(np.float32)
    else:
        yy, xx = np.mgrid[0:oh, 0:ow].astype(np.float32)
        blurred = np.stack([52 + 32 * (1 - yy / oh), 38 + 24 * (1 - yy / oh), 22 + 12 * (xx / ow)], axis=-1)

    yy, xx = np.mgrid[0:oh, 0:ow].astype(np.float32)
    cy_glow = 0.42 if portrait else 0.40
    rad2 = ((xx / ow - 0.50) ** 2) * 1.6 + ((yy / oh - cy_glow) ** 2) * 1.4
    vignette = np.clip(1.0 - 0.68 * rad2, 0.24, 1.0)[..., None]
    gold_tint = np.array([216.0, 162.0, 78.0], dtype=np.float32)[None, None, :]
    glow_mask = np.clip(1.0 - rad2 * 1.5, 0.0, 1.0)[..., None]
    graded = blurred * 0.50 * vignette + gold_tint * (0.20 * glow_mask + 0.07)
    return np.clip(graded, 0.0, 255.0).astype(np.uint8)


def render_channel_signature_cta_frame(
    spec: dict[str, Any],
    frame_idx: int = 30,
    total_frames: int = 90,
) -> tuple[np.ndarray, list[dict[str, Any]]]:
    """Render Zero-Box warm blurred-gold Channel-Signature CTA clip (Short 9:16 or Long 16:9).

    Zero opaque boxes; uses the episode's own scenic frame blurred with a warm burnished-gold
    vignette, delicate golden hairline crest (`SỬ KỂ LẠI`), and Zero-Box baseline-locked
    captions synced to the spoken subtle CTA. End-Screen bottom corners remain clear on Long.
    """
    w, h = int(spec.get("width", 1440)), int(spec.get("height", 2560))
    portrait = h > w
    u = frame_idx / float(max(1, total_frames - 1))
    eased = smoothstep_cubic(u)
    sb = safe_bounds_for_canvas(w, h)
    sc = (w / 1440.0) if portrait else (h / 1440.0)

    # Cached warm blurred-gold plate -> fast sub-pixel ken-burns drift
    plate = _cached_blurred_gold_plate(str(spec.get("bg_image_path") or ""), w, h, int(round(sc * 1000)))
    graded = warp_affine_float32(plate, w, h, scale=1.00 + 0.04 * eased, pan_px_x=8.0 * (eased - 0.5), pan_px_y=-5.0 * (eased - 0.5))

    canvas = Image.fromarray(graded, "RGB").convert("RGBA")
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov, "RGBA")
    boxes: list[dict[str, Any]] = []

    # Subtle drifting golden dust bokeh motes
    for mi in range(14):
        mx = int(((0.12 + 0.76 * ((mi * 0.37) % 1.0)) + 0.02 * math.sin(u * 4.0 + mi)) * w)
        my = int(((0.15 + 0.65 * ((mi * 0.53) % 1.0)) - 0.04 * u) * h)
        mr = int((6 + (mi % 4) * 4) * sc)
        od.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=(255, 224, 140, 38))
    ov_arr = cv2.GaussianBlur(np.asarray(ov, dtype=np.uint8), (9, 9), 3.0)
    canvas.alpha_composite(Image.fromarray(ov_arr, "RGBA"))

    # Centered Zero-Box Imperial Crest Typography (no opaque boxes!)
    d = ImageDraw.Draw(canvas, "RGBA")
    center_x = w // 2 if not portrait else (sb["x0"] + sb["x1"]) // 2
    crest_y = int(h * (0.34 if portrait else 0.26))
    line_half = int((210 if portrait else 300) * sc * (0.55 + 0.45 * eased))
    d.line([(center_x - line_half, crest_y), (center_x + line_half, crest_y)], fill=(246, 204, 118, 215), width=max(2, int(round(3 * sc))))
    d.ellipse([center_x - 6, crest_y - 6, center_x + 6, crest_y + 6], fill=(255, 232, 162, 245))

    brand = _nfc(spec.get("brand_title", "SỬ KỂ LẠI"))
    tagline = _nfc(spec.get("brand_tagline", "CHÍNH SỬ ĐẠI VIỆT • @SuKeLaiVN"))
    max_tw = (sb["x1"] - sb["x0"] - 40) if portrait else int(w * 0.68)
    fb = fit_v13_font(brand, max_tw, int(round((84 if portrait else 92) * sc)), 42, "serif")
    ftg = fit_v13_font(tagline, max_tw, int(round((30 if portrait else 32) * sc)), 20, "mono")
    bb_b = fb.getbbox(brand)
    bb_t = ftg.getbbox(tagline)
    bw_b = bb_b[2] - bb_b[0]
    bw_t = bb_t[2] - bb_t[0]
    b_brand = draw_unclipped_text(canvas, (center_x - bw_b // 2, crest_y + int(round(32 * sc))), brand, fb, (255, 232, 168, 255), layout_boxes=boxes, box_id="sig_brand", stroke_w=4)
    b_tag = draw_unclipped_text(canvas, (center_x - bw_t // 2, b_brand[3] + int(round(18 * sc))), tagline, ftg, (238, 224, 194, 245), layout_boxes=boxes, box_id="sig_tag", stroke_w=3)
    d.line([(center_x - int(line_half * 0.7), b_tag[3] + int(round(26 * sc))), (center_x + int(line_half * 0.7), b_tag[3] + int(round(26 * sc)))], fill=(246, 204, 118, 165), width=max(2, int(round(2 * sc))))

    # Active spoken caption text (Zero-Box kinetic caption on Shorts; upper-center poetic line on Longs leaving bottom End-Screen zone 100% clear)
    spoken = _nfc(spec.get("caption_text", ""))
    if spoken:
        if portrait:
            cap_ov, cap_boxes = render_short_zero_box_caption_rgba(spoken, width=w, height=h)
            canvas.alpha_composite(cap_ov)
            boxes.extend(cap_boxes)
        else:
            # Place in middle-upper band (y ~ 54%-68%) so bottom-left & bottom-right End-Screen slots stay 100% unobstructed
            lines = textwrap.wrap(spoken, width=52)[:2]
            sy = b_tag[3] + int(round(78 * sc))
            for li, ln in enumerate(lines):
                f_ln = fit_v13_font(ln, int(w * 0.74), int(round(44 * sc)), 26, "display")
                lbb = f_ln.getbbox(ln)
                lw_i = lbb[2] - lbb[0]
                b_ln = draw_unclipped_text(canvas, (center_x - lw_i // 2, sy), ln, f_ln, (250, 248, 242, 255), layout_boxes=boxes, box_id=f"sig_cap_{li}", stroke_w=5)
                sy = b_ln[3] + int(round(16 * sc))

    if spec.get("include_watermark", True):
        _paste_channel_watermark(canvas)
    return np.asarray(canvas.convert("RGB"), dtype=np.uint8), boxes


def render_v14_clip_mp4(
    spec: dict[str, Any],
    out_mp4_path: str | Path,
    *,
    duration_sec: float,
    fps: int = 30,
    prefer_nvenc: bool = False,
) -> dict[str, Any]:
    """Render an animated V14 clip (`warroom_map` | `warroom_dossier` | `channel_signature`) to MP4."""
    kind = str(spec.get("v14_kind", "warroom_dossier")).lower()
    w, h = int(spec.get("width", 2560)), int(spec.get("height", 1440))
    n_frames = max(6, int(round(duration_sec * fps)))
    if kind == "warroom_map":
        fn = render_warroom_gis_map_frame
    elif kind == "channel_signature":
        fn = render_channel_signature_cta_frame
    else:
        fn = render_warroom_dossier_frame
    _, mid_boxes = fn(spec, n_frames // 2, n_frames)
    safety = audit_frame_layout_safety(mid_boxes, w, h)
    if not safety["ok"]:
        raise ValueError(f"V14 Zero-Clipping Gate failed ({kind}): {safety['violations']}")
    out_p = _encode_rgb_frames_to_mp4(
        (fn(spec, i, n_frames)[0] for i in range(n_frames)),
        out_mp4_path,
        width=w,
        height=h,
        fps=fps,
        prefer_nvenc=prefer_nvenc,
    )
    return {"path": str(out_p), "kind": kind, "width": w, "height": h, "fps": fps, "n_frames": n_frames, "safety": safety}
