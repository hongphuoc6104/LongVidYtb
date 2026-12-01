"""V13 Competitor-Grade Geopolitical GIS Map & Analytical Evidence Engine (`ban_do_quyen_luc`).

Implements Johnny Harris / RealLifeLore / Wendover / CaspianReport / Fern / CDTeam visual modes
at True 2K (`2560x1440` Long & `1440x2560` Short @ 30fps) with a hard `>=96px` Zero-Clipping guard
and 100% Zero-Box baseline-aligned kinetic captions on Shorts (`y in [1720..1960]`).
"""
from __future__ import annotations

import math
import re
import textwrap
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from shapely.geometry import box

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

ENGINE_ID = "ban_do_quyen_luc_v13_analytical"
ENGINE_VERSION = "13.0.0"
SAFE_MARGIN_MIN_PX = 96
OCEAN_DEEP_RGB = (10, 20, 32)      # #0A1420
OCEAN_SHELF_RGB = (19, 39, 60)     # #13273C
TERRAIN_BASE_RGB = (28, 40, 54)    # #1C2836
TERRAIN_HIGH_RGB = (52, 70, 92)    # #34465C
MODES = ("M1_LIVING_CINEMA", "M2_GIS_THEATER_MAP", "M3_ANALYTICAL_EVIDENCE_RIG", "M4_DOCUMENTARY")
ROLE_COLORS: dict[str, dict[str, tuple[int, int, int]]] = {
    "amber": {"fill": (217, 138, 60), "border": (255, 190, 92), "text": (255, 224, 102)},
    "crimson": {"fill": (200, 62, 59), "border": (255, 104, 98), "text": (255, 128, 122)},
    "cyan": {"fill": (0, 229, 255), "border": (110, 242, 255), "text": (86, 236, 255)},
    "white": {"fill": (226, 232, 240), "border": (248, 250, 252), "text": (248, 250, 252)},
}

_SYS_DIR = Path(__file__).resolve().parents[1]
_FONT_PATHS: dict[str, tuple[str, ...]] = {
    "display": (str(_SYS_DIR / "assets/fonts/su_ke_lai/BeVietnamPro-ExtraBold.ttf"), "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
    "regular": ("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
    "mono": (str(_SYS_DIR / "assets/fonts/chanh_niem_ke/IBMPlexMono-Bold.ttf"), "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
    "serif": (str(_SYS_DIR / "assets/fonts/chanh_niem_ke/RobotoSlab-Bold.ttf"), "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
}
_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}
_NUM_EMPH_RE = re.compile(r"(\d[\d.,/%+-]*|%|km|tỷ|triệu|nghìn|usd|m\b)", re.IGNORECASE)


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", str(text or "")).strip()


def get_v13_font(size_px: int, style: str = "display") -> ImageFont.FreeTypeFont:
    key = (style, max(12, int(round(size_px))))
    if key not in _FONT_CACHE:
        path = next((p for p in _FONT_PATHS.get(style, _FONT_PATHS["display"]) if Path(p).is_file()), None)
        if not path:
            raise FileNotFoundError(f"Missing Vietnamese font for style={style}")
        _FONT_CACHE[key] = ImageFont.truetype(path, key[1])
    return _FONT_CACHE[key]


def fit_v13_font(text: str, max_w: int, start_px: int, min_px: int = 20, style: str = "display") -> ImageFont.FreeTypeFont:
    txt = _nfc(text)
    for sz in range(int(start_px), int(min_px) - 1, -2):
        f = get_v13_font(sz, style)
        bb = f.getbbox(txt)
        if (bb[2] - bb[0]) <= max_w:
            return f
    return get_v13_font(min_px, style)


def safe_bounds_for_canvas(width: int, height: int) -> dict[str, int]:
    if height > width:
        return {
            "x0": max(SAFE_MARGIN_MIN_PX, int(round(width * 0.072))),
            "x1": min(width - SAFE_MARGIN_MIN_PX, int(round(width * 0.840))),
            "y0": max(SAFE_MARGIN_MIN_PX, int(round(height * 0.074))),
            "y1": min(height - SAFE_MARGIN_MIN_PX, int(round(height * 0.820))),
            "wm_x0": width - 168,
            "wm_y0": height - 168,
        }
    return {
        "x0": max(SAFE_MARGIN_MIN_PX, int(round(width * 0.044))),
        "x1": min(width - SAFE_MARGIN_MIN_PX, int(round(width * 0.956))),
        "y0": max(SAFE_MARGIN_MIN_PX, int(round(height * 0.075))),
        "y1": min(height - SAFE_MARGIN_MIN_PX, int(round(height * 0.925))),
        "wm_x0": width - 204,
        "wm_y0": height - 204,
    }


def draw_unclipped_text(
    layer: Image.Image, xy: tuple[int, int], text: str, font: ImageFont.FreeTypeFont, fill: tuple[int, int, int, int], *,
    layout_boxes: list[dict[str, Any]] | None = None, box_id: str = "text", shadow: bool = True, stroke_w: int = 0,
    stroke_fill: tuple[int, int, int, int] = (8, 12, 18, 245),
) -> tuple[int, int, int, int]:
    txt = _nfc(text)
    if not txt:
        return (xy[0], xy[1], xy[0], xy[1])
    bb = font.getbbox(txt)
    ink_box = (xy[0], xy[1], xy[0] + (bb[2] - bb[0]), xy[1] + (bb[3] - bb[1]))
    if shadow:
        pad = 22 + stroke_w * 2
        sh = Image.new("RGBA", (max(8, bb[2] - bb[0] + pad * 2), max(8, bb[3] - bb[1] + pad * 2)), (0, 0, 0, 0))
        ImageDraw.Draw(sh).text((pad - bb[0], pad - bb[1] + 4), txt, font=font, fill=(0, 0, 0, 195), stroke_width=stroke_w, stroke_fill=(0, 0, 0, 210))
        layer.alpha_composite(sh.filter(ImageFilter.GaussianBlur(radius=6)), (xy[0] - pad, xy[1] - pad))
    ImageDraw.Draw(layer).text((int(xy[0] - bb[0]), int(xy[1] - bb[1])), txt, font=font, fill=fill, stroke_width=stroke_w, stroke_fill=stroke_fill if stroke_w > 0 else None)
    if layout_boxes is not None:
        layout_boxes.append({"id": box_id, "text": txt, "bbox": ink_box})
    return ink_box


def _catmull_rom(pts: list[tuple[float, float]], subdiv: int = 18) -> list[tuple[float, float]]:
    if len(pts) <= 2:
        return list(pts)
    ext = [(2 * pts[0][0] - pts[1][0], 2 * pts[0][1] - pts[1][1]), *pts, (2 * pts[-1][0] - pts[-2][0], 2 * pts[-1][1] - pts[-2][1])]
    out: list[tuple[float, float]] = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for s in range(subdiv):
            t = s / float(subdiv)
            t2, t3 = t * t, t * t * t
            out.append((
                0.5 * (2 * p1[0] + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3),
                0.5 * (2 * p1[1] + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3),
            ))
    out.append(pts[-1])
    return out


def _slice_polyline_progress(pts: list[tuple[float, float]], progress: float) -> tuple[list[tuple[float, float]], float]:
    if len(pts) < 2:
        return list(pts), 0.0
    lens = [math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1)]
    target, out, acc = sum(lens) * max(0.02, min(1.0, float(progress))), [pts[0]], 0.0
    for i, sl in enumerate(lens):
        if acc + sl >= target or i == len(lens) - 1:
            f = max(0.0, min(1.0, (target - acc) / max(1e-6, sl)))
            out.append((pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f))
            return out, math.atan2(pts[i + 1][1] - pts[i][1], pts[i + 1][0] - pts[i][0])
        out.append(pts[i + 1])
        acc += sl
    return out, 0.0


@lru_cache(maxsize=24)
def _bake_offline_atlas_viewport(lon_min: float, lon_max: float, lat_min: float, lat_max: float, master_w: int, master_h: int, territories_tuple: tuple[tuple[str, str], ...]) -> dict[str, Any]:
    merc = compute_isotropic_merc_bounds(lon_min, lon_max, lat_min, lat_max, master_w, master_h)
    clip_box = box(max(-179.9, merc["lon_min"] - 2.5), max(-84.5, merc["lat_min"] - 2.5), min(179.9, merc["lon_max"] + 2.5), min(84.5, merc["lat_max"] + 2.5))
    norm_box, vectors, tol = box(-0.05, -0.05, 1.05, 1.05), _load_gis_vectors(), 0.35 / max(1.0, float(master_w))
    land_geoms = [_project_geom_to_norm(lg.intersection(clip_box), merc).simplify(tol, preserve_topology=True) for lg in vectors["land_geoms"] if lg.intersects(clip_box) and not lg.intersection(clip_box).is_empty]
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
    relief = 0.50 + 0.22 * np.sin(nx * 29.0 + ny * 17.0) * np.cos(ny * 23.0 - nx * 11.0) + 0.15 * np.sin(nx * 73.0 - ny * 61.0) + 0.10 * np.cos(nx * 149.0 + ny * 131.0)
    elev = np.clip(0.32 * relief + 0.68 * cv2.GaussianBlur(land_f, (0, 0), sigmaX=max(6.0, master_w / 110.0)) * (0.55 + 0.45 * relief), 0.0, 1.0)
    shelf_w = np.clip(cv2.GaussianBlur(land_f, (0, 0), sigmaX=max(8.0, master_w / 72.0)) - land_f, 0.0, 1.0)
    shelf_n = np.clip(cv2.GaussianBlur(land_f, (0, 0), sigmaX=max(2.5, master_w / 240.0)) - land_f, 0.0, 1.0)
    ocean = np.array(OCEAN_DEEP_RGB, dtype=np.float32)[None, None, :] * (1.0 - 0.55 * shelf_w[..., None]) + np.array(OCEAN_SHELF_RGB, dtype=np.float32)[None, None, :] * (0.55 * shelf_w[..., None] + 0.65 * shelf_n[..., None])
    land_rgb = np.array(TERRAIN_BASE_RGB, dtype=np.float32)[None, None, :] * (1.0 - 0.55 * elev[..., None]) + np.array(TERRAIN_HIGH_RGB, dtype=np.float32)[None, None, :] * (0.55 * elev[..., None])
    plate = ocean * (1.0 - land_f[..., None]) + land_rgb * land_f[..., None]

    active_rings: list[tuple[np.ndarray, str]] = []
    for c_key, role in territories_tuple:
        rc = ROLE_COLORS.get(role, ROLE_COLORS["amber"])
        isos = resolve_country_isos(c_key, c_recs)
        t_ids = [r["id"] for r in c_recs if r["iso_a3"] in isos]
        if t_ids:
            cmask = cv2.GaussianBlur(np.isin(id_map, t_ids).astype(np.float32), (0, 0), sigmaX=1.2) * land_f
            tint = np.array(rc["fill"], dtype=np.float32)[None, None, :] * (0.68 + 0.42 * elev[..., None])
            plate = plate * (1.0 - 0.60 * cmask[..., None]) + tint * (0.60 * cmask[..., None])
            active_rings.extend((np.asarray(ring, dtype=np.float32), role) for iso in isos for ring in c_rings.get(iso, []) if len(ring) >= 3)

    rgb = np.clip(plate, 0.0, 255.0).astype(np.uint8)
    step_deg = 2.0 if (merc["lon_max"] - merc["lon_min"]) <= 16 else (5.0 if (merc["lon_max"] - merc["lon_min"]) <= 45 else 10.0)
    grat = rgb.copy()
    for lon_g in np.arange(math.ceil(merc["lon_min"] / step_deg) * step_deg, merc["lon_max"] + 1e-6, step_deg):
        gx = int(round((lonlat_to_merc_unit(float(lon_g), 0.0)[0] - merc["mx0"]) / max(1e-9, merc["mx1"] - merc["mx0"]) * master_w))
        if 0 <= gx < master_w:
            cv2.line(grat, (gx, 0), (gx, master_h), (48, 68, 90), 1, cv2.LINE_AA)
    for lat_g in np.arange(math.ceil(merc["lat_min"] / step_deg) * step_deg, merc["lat_max"] + 1e-6, step_deg):
        gy = int(round((lonlat_to_merc_unit(0.0, float(lat_g))[1] - merc["my0"]) / max(1e-9, merc["my1"] - merc["my0"]) * master_h))
        if 0 <= gy < master_h:
            cv2.line(grat, (0, gy), (master_w, gy), (48, 68, 90), 1, cv2.LINE_AA)
    rgb = cv2.addWeighted(rgb, 0.72, grat, 0.28, 0.0)

    contours, _ = cv2.findContours((land_f * 255.0).astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(rgb, contours, -1, (76, 102, 128), max(1, master_w // 1400), lineType=cv2.LINE_AA)
    for bg in vectors["border_geoms"]:
        if bg.intersects(clip_box):
            ng = _project_geom_to_norm(bg.intersection(clip_box), merc).simplify(tol, preserve_topology=True).intersection(norm_box)
            for line in _extract_polylines_norm(ng):
                cv2.polylines(rgb, [(np.asarray(line, dtype=np.float32) * np.array([[master_w, master_h]], dtype=np.float32)).astype(np.int32)], False, (68, 90, 114), max(1, master_w // 1500), cv2.LINE_AA)

    glow = np.zeros_like(rgb)
    for ring_norm, role in active_rings:
        rc = ROLE_COLORS.get(role, ROLE_COLORS["amber"])
        pts = np.round(ring_norm * np.array([[master_w, master_h]], dtype=np.float32)).astype(np.int32)
        cv2.polylines(glow, [pts], True, rc["border"], max(4, master_w // 420), cv2.LINE_AA)
        cv2.polylines(rgb, [pts], True, rc["border"], max(2, master_w // 950), cv2.LINE_AA)
    rgb = np.clip(rgb.astype(np.int16) + (cv2.GaussianBlur(glow, (0, 0), sigmaX=4.5).astype(np.int16) * 55) // 100, 0, 255).astype(np.uint8)
    has_vn_sea = merc["lon_min"] <= 116.5 and merc["lon_max"] >= 110.5 and merc["lat_min"] <= 17.5 and merc["lat_max"] >= 7.5
    return {"rgb": rgb, "merc": merc, "has_vn_sea": has_vn_sea}


def render_gis_theater_frame(spec: dict[str, Any], frame_idx: int = 45, total_frames: int = 90) -> tuple[np.ndarray, list[dict[str, Any]]]:
    w, h = int(spec.get("width", 2560)), int(spec.get("height", 1440))
    portrait, u = h > w, frame_idx / float(max(1, total_frames - 1))
    eased, mw, mh = smoothstep_cubic(u), int(round(w * 1.24)), int(round(h * 1.24))
    bbox = spec.get("bbox", (48.0, 61.5, 22.0, 30.5))
    baked = _bake_offline_atlas_viewport(float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]), mw, mh, tuple(sorted((str(k), str(v)) for k, v in (spec.get("territories") or {}).items())))
    z0, z1 = max(1.04, float(spec.get("zoom_start", 1.04))), max(1.06, float(spec.get("zoom_end", 1.14)))
    cur_z = z0 + (z1 - z0) * eased
    fx0, fy0 = spec.get("focus_start", (0.50, 0.50))
    fx1, fy1 = spec.get("focus_end", (0.50, 0.50))
    half_v = min(0.49, 0.5 / cur_z)
    cur_fx = max(half_v, min(1.0 - half_v, fx0 + (fx1 - fx0) * eased))
    cur_fy = max(half_v, min(1.0 - half_v, fy0 + (fy1 - fy0) * eased))
    mat = build_subpixel_affine_matrix(mw, mh, w, h, scale=cur_z, focus_x=cur_fx, focus_y=cur_fy)
    warped = cv2.warpAffine(baked["rgb"], mat, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    merc, sb, sc = baked["merc"], safe_bounds_for_canvas(w, h), (w / 1440.0) if portrait else (h / 1440.0)

    def ll_to_px(lon: float, lat: float) -> tuple[float, float]:
        mx, my = lonlat_to_merc_unit(lon, lat)
        return float(mat[0, 0] * ((mx - merc["mx0"]) / max(1e-9, merc["mx1"] - merc["mx0"]) * mw) + mat[0, 2]), float(mat[1, 1] * ((my - merc["my0"]) / max(1e-9, merc["my1"] - merc["my0"]) * mh) + mat[1, 2])

    canvas = Image.fromarray(warped, "RGB").convert("RGBA")
    vec, glow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0)), Image.new("RGBA", (w, h), (0, 0, 0, 0))
    vd, gd = ImageDraw.Draw(vec, "RGBA"), ImageDraw.Draw(glow_layer, "RGBA")
    boxes: list[dict[str, Any]] = []

    for zn in spec.get("zones") or []:
        pts = [ll_to_px(lo, la) for lo, la in zn["lonlats"]]
        rc = ROLE_COLORS.get(zn.get("role", "crimson"), ROLE_COLORS["crimson"])
        if len(pts) >= 3:
            vd.polygon(pts, fill=(*rc["fill"], int(zn.get("fill_alpha", 60))))
            vd.line([*pts, pts[0]], fill=(*rc["border"], 235), width=max(3, int(round(3.5 * sc))))
    for rg in spec.get("rings") or []:
        rx, ry = ll_to_px(*rg["lonlat"])
        rad = float(rg.get("radius_px", 110)) * sc * (0.92 + 0.08 * math.sin(u * math.pi * 2.0))
        rc = ROLE_COLORS.get(rg.get("role", "crimson"), ROLE_COLORS["crimson"])
        vd.ellipse([rx - rad, ry - rad, rx + rad, ry + rad], fill=(*rc["fill"], 30), outline=(*rc["border"], 215), width=max(2, int(round(3 * sc))))
    for rt in spec.get("routes") or []:
        dense = _catmull_rom([ll_to_px(lo, la) for lo, la in rt["points"]], subdiv=18)
        delay = float(rt.get("delay", 0.0))
        sliced, ang = _slice_polyline_progress(dense, smoothstep_cubic(min(1.0, max(0.18, (u - delay) / max(0.25, 1.0 - delay)))))
        rc, lw = ROLE_COLORS.get(rt.get("role", "cyan"), ROLE_COLORS["cyan"]), max(4, int(round(float(rt.get("width", 6.0)) * sc)))
        if len(sliced) >= 2:
            gd.line(sliced, fill=(*rc["border"], 150), width=lw * 3)
            if rt.get("style") == "dashed":
                for i in range(0, len(sliced) - 1, 2):
                    vd.line([sliced[i], sliced[i + 1]], fill=(*rc["border"], 248), width=lw)
            else:
                vd.line(sliced, fill=(*rc["fill"], 255), width=lw + 2)
                vd.line(sliced, fill=(248, 252, 255, 220), width=max(2, lw // 2))
            tx, ty, ah = sliced[-1][0], sliced[-1][1], lw * 2.7
            vd.polygon([(tx + lw * 0.6 * math.cos(ang), ty + lw * 0.6 * math.sin(ang)), (tx - ah * math.cos(ang - 0.48), ty - ah * math.sin(ang - 0.48)), (tx - ah * math.cos(ang + 0.48), ty - ah * math.sin(ang + 0.48))], fill=(*rc["border"], 255))

    canvas.alpha_composite(glow_layer.filter(ImageFilter.GaussianBlur(radius=7)))
    canvas.alpha_composite(vec)

    hx, hy = sb["x0"], sb["y0"]
    max_hdr_w = (sb["x1"] - sb["x0"]) if portrait else int((sb["x1"] - sb["x0"]) * 0.62)
    kicker, title, source = _nfc(spec.get("kicker", "BẢN ĐỒ ĐỊA CHÍNH TRỊ")), _nfc(spec.get("title", "ĐỊA THẾ CHIẾN LƯỢC")), _nfc(spec.get("source", "NGUỒN: NATURAL EARTH GIS • US EIA 2024"))
    fk, ft, fs = fit_v13_font(kicker, max_hdr_w - 36, int(round(25 * sc)), 18, "mono"), fit_v13_font(title, max_hdr_w - 36, int(round(52 * sc)), 28, "display"), fit_v13_font(source, max_hdr_w - 36, int(round(22 * sc)), 16, "regular")
    kb, tb, sbb = fk.getbbox(kicker), ft.getbbox(title), fs.getbbox(source)
    cw_h, ch_h = max(kb[2] - kb[0], tb[2] - tb[0], sbb[2] - sbb[0]) + 44, (kb[3] - kb[1]) + (tb[3] - tb[1]) + (sbb[3] - sbb[1]) + 48
    hdr_bot = max(hy + ch_h + 18, 320 if portrait else hy + ch_h + 18)
    pin_floor = 1580 if (portrait and spec.get("short_caption")) else (sb["y1"] - 16)
    placed_rects: list[tuple[int, int, int, int]] = [(hx, hy, hx + cw_h + 12, hy + ch_h + 12)]
    cd = ImageDraw.Draw(canvas, "RGBA")

    for ci, cal in enumerate(spec.get("calipers") or []):
        p1, p2 = ll_to_px(*cal["p1"]), ll_to_px(*cal["p2"])
        rc = ROLE_COLORS.get(cal.get("role", "amber"), ROLE_COLORS["amber"])
        cd.line([p1, p2], fill=(*rc["border"], 255), width=max(3, int(round(4 * sc))))
        for px, py in (p1, p2):
            cd.ellipse([px - 7, py - 7, px + 7, py + 7], fill=(255, 255, 255, 255), outline=(*rc["fill"], 255), width=3)
        if cal.get("label"):
            f_cal = fit_v13_font(cal["label"], sb["x1"] - sb["x0"] - 40, int(round(29 * sc)), 20)
            bb = f_cal.getbbox(_nfc(cal["label"]))
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            bx0, by0 = max(sb["x0"] + 16, min(sb["x1"] - tw - 28, int((p1[0] + p2[0]) * 0.5 + cal.get("dx", 0) - tw // 2))), max(hdr_bot, min(pin_floor - th - 16, int((p1[1] + p2[1]) * 0.5 + cal.get("dy", -42))))
            cd.rounded_rectangle([bx0 - 14, by0 - 8, bx0 + tw + 14, by0 + th + 8], radius=8, fill=(9, 16, 26, 232), outline=(*rc["border"], 235), width=2)
            draw_unclipped_text(canvas, (bx0, by0), cal["label"], f_cal, (*rc["text"], 255), layout_boxes=boxes, box_id=f"caliper_{ci}", shadow=False)
            placed_rects.append((bx0 - 16, by0 - 10, bx0 + tw + 16, by0 + th + 10))

    if baked["has_vn_sea"] or spec.get("force_vn_sovereignty"):
        for lon, lat in HOANG_SA_DOTS + TRUONG_SA_DOTS:
            sx, sy = ll_to_px(lon, lat)
            if 20 <= sx <= w - 20 and 20 <= sy <= h - 20:
                cd.ellipse([sx - 5, sy - 5, sx + 5, sy + 5], fill=(255, 214, 102, 255), outline=(200, 62, 59, 255), width=2)
        f_sov = get_v13_font(int(round(23 * sc)), "display")
        for s_id, s_txt, slon, slat in (("sov_hs", "QĐ. HOÀNG SA (VIỆT NAM)", 112.3, 16.6), ("sov_ts", "QĐ. TRƯỜNG SA (VIỆT NAM)", 114.4, 9.8)):
            sx, sy = ll_to_px(slon, slat)
            bb = f_sov.getbbox(s_txt)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            if 0 <= sx <= w and 0 <= sy <= h:
                tx, ty = int(max(sb["x0"], min(sb["x1"] - tw - 8, sx + 12))), int(max(hdr_bot, min(pin_floor - th - 8, sy - th // 2)))
                # Prevent bottom-edge clamp collision between Hoang Sa and Truong Sa labels
                for px0, py0, px1, py1 in placed_rects:
                    if not (tx + tw + 8 < px0 or tx - 8 > px1 or ty + th + 8 < py0 or ty - 8 > py1):
                        ty = max(hdr_bot, py0 - th - 10)
                if not any(not (tx + tw + 4 < px0 or tx - 4 > px1 or ty + th + 4 < py0 or ty - 4 > py1) for px0, py0, px1, py1 in placed_rects):
                    draw_unclipped_text(canvas, (tx, ty), s_txt, f_sov, (255, 224, 130, 255), layout_boxes=boxes, box_id=s_id, stroke_w=4)
                    placed_rects.append((tx, ty, tx + tw, ty + th))

    for pi, pin in enumerate(spec.get("pins") or []):
        px, py = ll_to_px(*pin["lonlat"])
        rc = ROLE_COLORS.get(pin.get("role", "amber"), ROLE_COLORS["amber"])
        p_title, p_sub = _nfc(pin["title"]), _nfc(pin.get("subtitle", ""))
        max_pw = min(560 if not portrait else 620, sb["x1"] - sb["x0"] - 40)
        ft_p = fit_v13_font(p_title, max_pw - 36, int(round(31 * sc)), 21, "display")
        fs_p = fit_v13_font(p_sub, max_pw - 36, int(round(23 * sc)), 17, "regular") if p_sub else None
        bt, bs = ft_p.getbbox(p_title), (fs_p.getbbox(p_sub) if (fs_p and p_sub) else (0, 0, 0, 0))
        bw, bh = max(bt[2] - bt[0], bs[2] - bs[0]) + 36, (bt[3] - bt[1]) + ((bs[3] - bs[1]) + 8 if p_sub else 0) + 26
        cx0 = max(sb["x0"] + 6, min(sb["x1"] - bw - 6, int(round(px + float(pin.get("dx", 28)) * sc))))
        cy0 = max(hdr_bot, min(pin_floor - bh, int(round(py + float(pin.get("dy", -bh - 22)) * sc))))
        if not portrait and cy0 + bh > sb["wm_y0"] - 16 and cx0 + bw > sb["wm_x0"] - 16:
            cx0 = min(cx0, sb["wm_x0"] - bw - 24)
        for _ in range(12):
            hit = next((r for r in placed_rects if not (cx0 + bw + 10 < r[0] or cx0 - 10 > r[2] or cy0 + bh + 10 < r[1] or cy0 - 10 > r[3])), None)
            if hit is None:
                break
            cy0 = (hit[3] + 14) if (hit[3] + 14 + bh <= pin_floor) else max(hdr_bot, hit[1] - bh - 14)
        placed_rects.append((cx0, cy0, cx0 + bw, cy0 + bh))
        in_hdr = hx - 12 <= px <= hx + cw_h + 12 and hy - 12 <= py <= hy + ch_h + 12
        if 12 <= px <= w - 12 and 12 <= py <= h - 12 and not in_hdr:
            cd.line([(px, py), (max(cx0, min(cx0 + bw, int(px))), max(cy0, min(cy0 + bh, int(py))))], fill=(*rc["border"], 225), width=max(2, int(round(2.5 * sc))))
            cd.ellipse([px - 10, py - 10, px + 10, py + 10], fill=(*rc["fill"], 95), outline=(255, 255, 255, 240), width=2)
            cd.ellipse([px - 4, py - 4, px + 4, py + 4], fill=(*rc["border"], 255))
        cd.rounded_rectangle([cx0, cy0, cx0 + bw, cy0 + bh], radius=10, fill=(10, 18, 30, 232), outline=(*rc["border"], 225), width=2)
        cd.rectangle([cx0, cy0 + 8, cx0 + 6, cy0 + bh - 8], fill=(*rc["fill"], 255))
        draw_unclipped_text(canvas, (cx0 + 18, cy0 + 11), p_title, ft_p, (*rc["text"], 255), layout_boxes=boxes, box_id=f"pin_{pi}_t", shadow=False)
        if fs_p and p_sub:
            draw_unclipped_text(canvas, (cx0 + 18, cy0 + 15 + (bt[3] - bt[1])), p_sub, fs_p, (232, 240, 248, 250), layout_boxes=boxes, box_id=f"pin_{pi}_s", shadow=False)

    # Draw Top-Left Atlas Header on top of map terrain/pins so zero dots ever pierce header text
    cd.rounded_rectangle([hx, hy, hx + cw_h, hy + ch_h], radius=14, fill=(8, 15, 26, 236), outline=(64, 96, 128, 195), width=2)
    cd.rectangle([hx, hy + 12, hx + 7, hy + ch_h - 12], fill=(217, 138, 60, 255))
    b_k = draw_unclipped_text(canvas, (hx + 22, hy + 12), kicker, fk, (86, 236, 255, 255), layout_boxes=boxes, box_id="hdr_kicker", shadow=False)
    b_t = draw_unclipped_text(canvas, (hx + 22, b_k[3] + 8), title, ft, (248, 250, 252, 255), layout_boxes=boxes, box_id="hdr_title", shadow=False)
    draw_unclipped_text(canvas, (hx + 22, b_t[3] + 8), source, fs, (168, 188, 210, 245), layout_boxes=boxes, box_id="hdr_source", shadow=False)

    if portrait and spec.get("short_caption"):
        cap_ov, cap_boxes = render_short_zero_box_caption_rgba(spec["short_caption"], width=w, height=h)
        canvas.alpha_composite(cap_ov)
        boxes.extend(cap_boxes)
    return np.asarray(canvas.convert("RGB"), dtype=np.uint8), boxes


def render_analytical_rig_frame(spec: dict[str, Any], frame_idx: int = 45, total_frames: int = 90) -> tuple[np.ndarray, list[dict[str, Any]]]:
    w, h = int(spec.get("width", 2560)), int(spec.get("height", 1440))
    portrait, prog = h > w, smoothstep_cubic(min(1.0, (frame_idx / float(max(1, total_frames - 1))) * 1.35))
    sb, sc = safe_bounds_for_canvas(w, h), (w / 1440.0) if (h > w) else (h / 1440.0)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r2 = ((xx / w - 0.48) ** 2 + (yy / h - 0.45) ** 2) * 1.9
    rgb = np.stack([np.clip(15 - 7 * r2, 7, 18), np.clip(25 - 11 * r2, 11, 28), np.clip(39 - 15 * r2, 18, 42)], axis=-1).astype(np.uint8)
    step_g = max(48, int(round(64 * sc)))
    for gx in range(0, w, step_g):
        cv2.line(rgb, (gx, 0), (gx, h), (22, 35, 52), 1)
    for gy in range(0, h, step_g):
        cv2.line(rgb, (0, gy), (w, gy), (22, 35, 52), 1)

    canvas = Image.fromarray(rgb, "RGB").convert("RGBA")
    d, boxes, avail_w = ImageDraw.Draw(canvas, "RGBA"), [], sb["x1"] - sb["x0"]
    fk = fit_v13_font(spec.get("kicker", "BẰNG CHỨNG ĐỊA KINH TẾ"), avail_w - 28, int(round(26 * sc)), 18, "mono")
    ft = fit_v13_font(spec.get("title", "PHÂN TÍCH CƠ CHẾ"), avail_w - 28, int(round(54 * sc)), 28, "display")
    d.rectangle([sb["x0"], sb["y0"], sb["x0"] + 8, sb["y0"] + 100], fill=(0, 229, 255, 255))
    b1 = draw_unclipped_text(canvas, (sb["x0"] + 24, sb["y0"] + 2), spec.get("kicker", "BẰNG CHỨNG ĐỊA KINH TẾ"), fk, (86, 236, 255, 255), layout_boxes=boxes, box_id="m3_kicker", shadow=False)
    b2 = draw_unclipped_text(canvas, (sb["x0"] + 24, b1[3] + 10), spec.get("title", "PHÂN TÍCH CƠ CHẾ"), ft, (248, 250, 252, 255), layout_boxes=boxes, box_id="m3_title", shadow=False)
    body_top = b2[3] + int(round(32 * sc))
    body_bot = 1620 if (portrait and spec.get("short_caption")) else (sb["wm_y0"] - 24 if not portrait else sb["y1"] - 48)
    subtype = str(spec.get("subtype", "primary_source")).lower()

    if subtype == "primary_source":
        mid_x = sb["x0"] + int(avail_w * 0.53)
        doc_r = (sb["x0"], body_top, sb["x1"], body_top + int((body_bot - body_top) * 0.54)) if portrait else (sb["x0"], body_top, mid_x - 18, body_bot)
        ana_r = (sb["x0"], doc_r[3] + 24, sb["x1"], body_bot) if portrait else (mid_x + 18, body_top, sb["x1"], body_bot)
        dx0, dy0, dx1, dy1 = doc_r
        dw = dx1 - dx0
        d.rounded_rectangle(doc_r, radius=16, fill=(242, 238, 228, 252), outline=(188, 178, 158, 255), width=3)
        d.rounded_rectangle([dx0, dy0, dx1, dy0 + 68], radius=16, fill=(22, 34, 50, 255))
        d.rectangle([dx0, dy0 + 48, dx1, dy0 + 68], fill=(22, 34, 50, 255))
        draw_unclipped_text(canvas, (dx0 + 24, dy0 + 20), spec.get("agency", "PRIMARY REPORT"), fit_v13_font(spec.get("agency", "PRIMARY REPORT"), dw - 48, int(round(24 * sc)), 16, "mono"), (255, 224, 102, 255), layout_boxes=boxes, box_id="doc_agency", shadow=False)
        db = draw_unclipped_text(canvas, (dx0 + 28, dy0 + 92), spec.get("doc_title", "BÁO CÁO CHUYÊN MÔN"), fit_v13_font(spec.get("doc_title", "BÁO CÁO CHUYÊN MÔN"), dw - 56, int(round(34 * sc)), 22, "serif"), (18, 26, 38, 255), layout_boxes=boxes, box_id="doc_title", shadow=False)
        qy = db[3] + 26
        for qi, qln in enumerate(textwrap.wrap(_nfc(spec.get("quote", "")), width=44 if not portrait else 36)[:7]):
            qfit = fit_v13_font(qln, dw - 68, int(round(28 * sc)), 19, "serif")
            qbb = qfit.getbbox(qln)
            qtw, qth = qbb[2] - qbb[0], qbb[3] - qbb[1]
            if qy + qth > dy1 - 36:
                break
            hl_w = int(round((qtw + 16) * max(0.0, min(1.0, prog * 1.4 - qi * 0.16))))
            if hl_w > 4:
                d.rounded_rectangle([dx0 + 24, qy - 4, dx0 + 24 + hl_w, qy + qth + 8], radius=6, fill=(255, 214, 10, 138))
            draw_unclipped_text(canvas, (dx0 + 32, qy), qln, qfit, (15, 23, 34, 255), layout_boxes=boxes, box_id=f"doc_q_{qi}", shadow=False)
            qy += qth + 16
        for ry_rule in range(qy + 28, dy1 - 48, 34):
            d.line([(dx0 + 32, ry_rule), (dx1 - 48, ry_rule)], fill=(208, 200, 184, 220), width=2)
        ax0, ay0, ax1, ay1 = ana_r
        items = (spec.get("takeaways") or [])[:3]
        step_h = (ay1 - ay0) // max(1, len(items))
        for ii, it in enumerate(items):
            ry0, ry1 = ay0 + ii * step_h, ay0 + (ii + 1) * step_h - 16
            rc = ROLE_COLORS.get(it.get("role", "amber"), ROLE_COLORS["amber"])
            d.rounded_rectangle([ax0, ry0, ax1, ry1], radius=14, fill=(13, 24, 38, 236), outline=(*rc["border"], 195), width=2)
            d.rectangle([ax0, ry0 + 14, ax0 + 8, ry1 - 14], fill=(*rc["fill"], 255))
            sb_m = draw_unclipped_text(canvas, (ax0 + 26, ry0 + 16), it["metric"], fit_v13_font(it["metric"], ax1 - ax0 - 52, int(round(46 * sc)), 24), (*rc["text"], 255), layout_boxes=boxes, box_id=f"ana_m_{ii}", shadow=False)
            draw_unclipped_text(canvas, (ax0 + 26, sb_m[3] + 10), it["detail"], fit_v13_font(it["detail"], ax1 - ax0 - 52, int(round(26 * sc)), 18, "regular"), (232, 240, 248, 255), layout_boxes=boxes, box_id=f"ana_d_{ii}", shadow=False)
    elif subtype == "bar_chart":
        bars, verdict = (spec.get("bars") or [])[:4], _nfc(spec.get("verdict", ""))
        chart_bot = body_bot - (104 if verdict else 16)
        row_h, max_v = (chart_bot - body_top) // max(1, len(bars)), max((float(b.get("value", 1.0)) for b in bars), default=1.0)
        for bi, b in enumerate(bars):
            ry0, rc = body_top + bi * row_h + 6, ROLE_COLORS.get(b.get("role", "cyan"), ROLE_COLORS["cyan"])
            fv = fit_v13_font(b["value_text"], int(avail_w * 0.32), int(round(34 * sc)), 20, "mono")
            vb = fv.getbbox(_nfc(b["value_text"]))
            draw_unclipped_text(canvas, (sb["x0"], ry0), b["label"], fit_v13_font(b["label"], int(avail_w * 0.65), int(round(31 * sc)), 20), (240, 246, 252, 255), layout_boxes=boxes, box_id=f"bar_l_{bi}", shadow=False)
            draw_unclipped_text(canvas, (sb["x1"] - (vb[2] - vb[0]), ry0), b["value_text"], fv, (*rc["text"], 255), layout_boxes=boxes, box_id=f"bar_v_{bi}", shadow=False)
            ty0, th = ry0 + int(round(46 * sc)), max(22, min(44, row_h - int(round(66 * sc))))
            d.rounded_rectangle([sb["x0"], ty0, sb["x1"], ty0 + th], radius=10, fill=(22, 34, 50, 230))
            d.rounded_rectangle([sb["x0"], ty0, sb["x0"] + max(18, int(round(avail_w * (float(b["value"]) / max(1e-6, max_v)) * prog))), ty0 + th], radius=10, fill=(*rc["fill"], 255))
        if verdict:
            vy0 = chart_bot + 12
            d.rounded_rectangle([sb["x0"], vy0, sb["x1"], vy0 + 80], radius=12, fill=(44, 14, 18, 236), outline=(255, 104, 98, 230), width=2)
            draw_unclipped_text(canvas, (sb["x0"] + 24, vy0 + 20), verdict, fit_v13_font(verdict, avail_w - 48, int(round(31 * sc)), 20), (255, 224, 102, 255), layout_boxes=boxes, box_id="bar_verdict", shadow=False)
    else:
        stages = (spec.get("stages") or [])[:3]
        n_s, gap = max(1, len(stages)), int(round(34 * sc))
        ch_p, cw_l = (body_bot - body_top - gap * (n_s - 1)) // n_s, (avail_w - gap * (n_s - 1)) // n_s
        rects = [(sb["x0"], body_top + i * (ch_p + gap), sb["x1"], body_top + i * (ch_p + gap) + ch_p) for i in range(n_s)] if portrait else [(sb["x0"] + i * (cw_l + gap), body_top + 14, sb["x0"] + i * (cw_l + gap) + cw_l, body_bot - 22) for i in range(n_s)]
        for si, (st, r) in enumerate(zip(stages, rects, strict=False)):
            x0, y0, x1, y1 = r
            cw_i, rc = x1 - x0, ROLE_COLORS.get(st.get("role", ("amber", "cyan", "crimson")[si % 3]), ROLE_COLORS["amber"])
            d.rounded_rectangle(r, radius=18, fill=(13, 23, 36, 238), outline=(*rc["border"], 220), width=3)
            d.rounded_rectangle([x0 + 20, y0, x1 - 20, y0 + 8], radius=4, fill=(*rc["fill"], 255))
            tb1 = draw_unclipped_text(canvas, (x0 + 24, y0 + 24), st.get("tag", f"BƯỚC 0{si + 1}"), fit_v13_font(st.get("tag", f"BƯỚC 0{si + 1}"), cw_i - 48, int(round(24 * sc)), 17, "mono"), (*rc["text"], 255), layout_boxes=boxes, box_id=f"cc_tag_{si}", shadow=False)
            tb2 = draw_unclipped_text(canvas, (x0 + 24, tb1[3] + 16), st["metric"], fit_v13_font(st["metric"], cw_i - 48, int(round(50 * sc)), 26), (248, 250, 252, 255), layout_boxes=boxes, box_id=f"cc_m_{si}", shadow=False)
            tb3 = draw_unclipped_text(canvas, (x0 + 24, tb2[3] + 14), st["headline"], fit_v13_font(st["headline"], cw_i - 48, int(round(31 * sc)), 20), (*rc["text"], 255), layout_boxes=boxes, box_id=f"cc_h_{si}", shadow=False)
            dy_c = tb3[3] + 18
            for li, ln in enumerate(textwrap.wrap(_nfc(st.get("detail", "")), width=32 if not portrait else 38)[:6]):
                if dy_c + 34 > y1 - 32:
                    break
                lb_i = draw_unclipped_text(canvas, (x0 + 24, dy_c), ln, fit_v13_font(ln, cw_i - 48, int(round(25 * sc)), 17, "regular"), (214, 224, 238, 250), layout_boxes=boxes, box_id=f"cc_d_{si}_{li}", shadow=False)
                dy_c = lb_i[3] + 10
            d.rounded_rectangle([x0 + 24, y1 - 30, x1 - 24, y1 - 18], radius=6, fill=(24, 38, 56, 220))
            d.rounded_rectangle([x0 + 24, y1 - 30, x0 + 24 + int((cw_i - 48) * min(1.0, (0.45 + 0.25 * si) * prog)), y1 - 18], radius=6, fill=(*rc["fill"], 255))
            if si < n_s - 1:
                nr = rects[si + 1]
                if portrait:
                    d.line([((x0 + x1) // 2, y1 + 4), ((x0 + x1) // 2, nr[1] - 4)], fill=(255, 224, 102, 245), width=5)
                else:
                    ay = (y0 + y1) // 2
                    d.line([(x1 + 4, ay), (nr[0] - 4, ay)], fill=(255, 224, 102, 245), width=5)
                    d.polygon([(nr[0] - 4, ay), (nr[0] - 18, ay - 9), (nr[0] - 18, ay + 9)], fill=(255, 224, 102, 255))

    src = _nfc(spec.get("source", "NGUỒN DỮ LIỆU: US EIA • USGS • LLOYD'S MARKET ASSOCIATION"))
    draw_unclipped_text(canvas, (sb["x0"], sb["y1"] - 34 if not portrait else (body_bot + 12)), src, fit_v13_font(src, (sb["wm_x0"] - sb["x0"] - 32) if not portrait else avail_w, int(round(22 * sc)), 16, "mono"), (148, 168, 192, 240), layout_boxes=boxes, box_id="m3_source", shadow=False)
    if portrait and spec.get("short_caption"):
        cap_ov, cap_boxes = render_short_zero_box_caption_rgba(spec["short_caption"], width=w, height=h)
        canvas.alpha_composite(cap_ov)
        boxes.extend(cap_boxes)
    return np.asarray(canvas.convert("RGB"), dtype=np.uint8), boxes


def render_short_zero_box_caption_rgba(text: str, *, width: int = 1440, height: int = 2560) -> tuple[Image.Image, list[dict[str, Any]]]:
    """Render 100% Zero-Box baseline-locked kinetic caption in `y=[1720..1960]`."""
    ov, clean = Image.new("RGBA", (width, height), (0, 0, 0, 0)), _nfc(text)
    if not clean:
        return ov, []
    sb = safe_bounds_for_canvas(width, height)
    max_w = sb["x1"] - sb["x0"] - 20
    font, lines = get_v13_font(int(round(56 * (width / 1440.0))), "display"), textwrap.wrap(clean, width=28)[:3]
    for f_px in (62, 56, 50, 44):
        cand_f = get_v13_font(int(round(f_px * (width / 1440.0))), "display")
        cur, cand_lines = [], []
        for w_tok in clean.split():
            trial = " ".join([*cur, w_tok])
            if cur and (cand_f.getbbox(trial)[2] - cand_f.getbbox(trial)[0]) > max_w:
                cand_lines.append(" ".join(cur))
                cur = [w_tok]
            else:
                cur.append(w_tok)
        if cur:
            cand_lines.append(" ".join(cur))
        if len(cand_lines) <= 3 and all((cand_f.getbbox(ln)[2] - cand_f.getbbox(ln)[0]) <= max_w for ln in cand_lines):
            font, lines = cand_f, cand_lines
            break

    boxes, gap = [], int(round(14 * (height / 2560.0)))
    line_bbs = [font.getbbox(ln) for ln in lines]
    heights = [bb[3] - bb[1] for bb in line_bbs]
    total_h = sum(heights) + gap * max(0, len(lines) - 1)
    y_top, y_bot = int(round(height * (1720.0 / 2560.0))), int(round(height * (1960.0 / 2560.0)))
    cy = max(y_top, min(y_bot - total_h, (y_top + y_bot - total_h) // 2))
    d = ImageDraw.Draw(ov)

    for li, (ln, lbb) in enumerate(zip(lines, line_bbs, strict=False)):
        lw, lh = lbb[2] - lbb[0], lbb[3] - lbb[1]
        lx = sb["x0"] + max(0, (max_w - lw) // 2)
        draw_y = int(cy - lbb[1])
        pad = 38
        sh = Image.new("RGBA", (lw + pad * 2, lh + pad * 2), (0, 0, 0, 0))
        ImageDraw.Draw(sh).text((pad - lbb[0], pad - lbb[1] + 4), ln, font=font, fill=(0, 0, 0, 205), stroke_width=8, stroke_fill=(0, 0, 0, 220))
        ov.alpha_composite(sh.filter(ImageFilter.GaussianBlur(radius=6)), (lx - pad, cy - pad))
        tokens = ln.split()
        for ti, tok in enumerate(tokens):
            prefix = (" ".join(tokens[:ti]) + " ") if ti > 0 else ""
            dx = int(round(lx - lbb[0] + font.getlength(prefix)))
            col = (255, 224, 102, 255) if _NUM_EMPH_RE.search(tok) else (248, 250, 252, 255)
            d.text((dx, draw_y), tok, font=font, fill=col, stroke_width=8, stroke_fill=(8, 12, 18, 245))
        boxes.append({"id": f"zb_line_{li}", "text": ln, "bbox": (lx, cy, lx + lw, cy + lh)})
        cy += lh + gap
    return ov, boxes


def render_living_doc_frame(spec: dict[str, Any], frame_idx: int = 45, total_frames: int = 90) -> tuple[np.ndarray, list[dict[str, Any]]]:
    w, h = int(spec.get("width", 2560)), int(spec.get("height", 1440))
    portrait, u, src_path = h > w, smoothstep_cubic(frame_idx / float(max(1, total_frames - 1))), spec.get("image_path")
    if src_path and Path(src_path).is_file():
        base = cv2.cvtColor(cv2.imread(str(src_path), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
    else:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        base = np.stack([22 + 45 * (1 - yy / h), 38 + 52 * (xx / w), 58 + 64 * (1 - 0.5 * yy / h)], axis=-1).astype(np.uint8)
    canvas = Image.fromarray(warp_affine_float32(base, w, h, scale=1.06 + 0.05 * u, pan_px_x=16.0 * (u - 0.5), pan_px_y=-8.0 * (u - 0.5)), "RGB").convert("RGBA")
    boxes: list[dict[str, Any]] = []
    if portrait and spec.get("short_caption"):
        cap_ov, cap_boxes = render_short_zero_box_caption_rgba(spec["short_caption"], width=w, height=h)
        canvas.alpha_composite(cap_ov)
        boxes.extend(cap_boxes)
    elif not portrait and spec.get("headline"):
        sb = safe_bounds_for_canvas(w, h)
        draw_unclipped_text(canvas, (sb["x0"] + 8, sb["y1"] - 110), spec["headline"], fit_v13_font(spec["headline"], sb["wm_x0"] - sb["x0"] - 60, 68, 36, "display"), (255, 224, 102, 255), layout_boxes=boxes, box_id="m1_headline", stroke_w=6)
    return np.asarray(canvas.convert("RGB"), dtype=np.uint8), boxes


def audit_frame_layout_safety(layout_boxes: list[dict[str, Any]], width: int, height: int) -> dict[str, Any]:
    portrait, sb, violations, min_margin = height > width, safe_bounds_for_canvas(width, height), [], min(width, height)
    for b in layout_boxes:
        x0, y0, x1, y1 = b["bbox"]
        min_margin = min(min_margin, x0, y0, width - x1, height - y1)
        if x0 < SAFE_MARGIN_MIN_PX or y0 < SAFE_MARGIN_MIN_PX or x1 > width - SAFE_MARGIN_MIN_PX or y1 > height - SAFE_MARGIN_MIN_PX:
            violations.append(f"{b['id']} violated >=96px margin: {b['bbox']}")
        if portrait and x1 > int(width * 0.865) and y1 > int(height * 0.44):
            violations.append(f"{b['id']} intruded YT Shorts right rail: {b['bbox']}")
        if not (x1 < sb["wm_x0"] or y1 < sb["wm_y0"]):
            violations.append(f"{b['id']} overlapped bottom-right watermark: {b['bbox']}")
    return {"ok": len(violations) == 0, "min_margin_px": int(min_margin), "box_count": len(layout_boxes), "violations": violations}


def validate_v13_visual_mix(beats: list[dict[str, Any]], *, format_profile: str = "long_16x9", max_same_prop: int = 2) -> dict[str, Any]:
    n, counts, prop_counts = max(1, len(beats)), dict.fromkeys(MODES, 0), {}
    for b in beats:
        m = str(b.get("v13_mode") or "M1_LIVING_CINEMA")
        counts[m] = counts.get(m, 0) + 1
        prop = str(b.get("prop_signature") or "").strip().lower()
        if prop:
            prop_counts[prop] = prop_counts.get(prop, 0) + 1
    m2_ratio, m3_ratio = counts["M2_GIS_THEATER_MAP"] / n, counts["M3_ANALYTICAL_EVIDENCE_RIG"] / n
    min_m2, min_m3 = (0.399, 0.149) if "short" in format_profile.lower() else (0.349, 0.249)
    repeated = {k: v for k, v in prop_counts.items() if v > max_same_prop}
    return {"ok": (m2_ratio >= min_m2) and (m3_ratio >= min_m3) and not repeated, "m2_ratio": round(m2_ratio, 4), "m3_ratio": round(m3_ratio, 4), "repeated_props": repeated}


def render_v13_clip_mp4(spec: dict[str, Any], out_mp4_path: str | Path, *, duration_sec: float = 3.2, fps: int = 30, prefer_nvenc: bool = True) -> dict[str, Any]:
    mode, w, h = str(spec.get("v13_mode", "M2_GIS_THEATER_MAP")), int(spec.get("width", 2560)), int(spec.get("height", 1440))
    n_frames = max(6, int(round(duration_sec * fps)))
    fn = render_gis_theater_frame if mode == "M2_GIS_THEATER_MAP" else (render_analytical_rig_frame if mode == "M3_ANALYTICAL_EVIDENCE_RIG" else render_living_doc_frame)
    _, mid_boxes = fn(spec, n_frames // 2, n_frames)
    safety = audit_frame_layout_safety(mid_boxes, w, h)
    if not safety["ok"]:
        raise ValueError(f"V13 Zero-Clipping Gate failed: {safety['violations']}")
    out_p = _encode_rgb_frames_to_mp4((fn(spec, i, n_frames)[0] for i in range(n_frames)), out_mp4_path, width=w, height=h, fps=fps, prefer_nvenc=prefer_nvenc)
    return {"path": str(out_p), "mode": mode, "width": w, "height": h, "fps": fps, "n_frames": n_frames, "safety": safety}
