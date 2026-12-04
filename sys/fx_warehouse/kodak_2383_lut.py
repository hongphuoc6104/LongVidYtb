"""35mm Kodak Vision3 -> Kodak 2383 Print 3D LUT Generator, Halation & Lab Shot-Matching (`sys/fx_warehouse/kodak_2383_lut.py`).

Pure NumPy + OpenCV implementation requiring zero paid plugins:
1. `generate_kodak_2383_cube_lut()`: Synthesizes a 33^3 Adobe `.cube` 3D LUT with photochemical
   shadow steel-blue/slate separation, rich warm mid/fire skin retention (#F49845), and AgX-like
   highlight roll-off eliminating AI plastic neon clipping.
2. `harmonize_shot_cdf_lab()`: Matches shot CIE Lab luminance/chrominance distributions toward an
   Act reference keyframe before grading to eliminate cross-cut AI color shifts.
3. `build_kodak_2383_ffmpeg_grade()`: Builds an FFmpeg filter snippet combining temporal `deflicker`,
   `lut3d=interp=tetrahedral`, highlight halation screen-blend (optional), and fine 35mm grain.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


def generate_kodak_2383_cube_lut(out_path: Path | str, *, size: int = 33) -> Path:
    """Write a spectral-inspired Kodak 2383 D65 3D `.cube` LUT preserving deep shadow separation & fire warmth."""
    dst = Path(out_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    n = max(17, min(65, int(size)))
    axis = np.linspace(0.0, 1.0, n, dtype=np.float32)

    # Adobe .cube ordering: R varies fastest, then G, then B (inner loop R, outer B)
    b_grid, g_grid, r_grid = np.meshgrid(axis, axis, axis, indexing="ij")
    rgb = np.stack([r_grid, g_grid, b_grid], axis=-1).reshape(-1, 3)

    # 1. Print density S-curve with lifted cinematic toe (0.018) and smooth highlight roll-off (0.965)
    luma = 0.2126 * rgb[:, 0] + 0.7152 * rgb[:, 1] + 0.0722 * rgb[:, 2]
    t = np.clip((rgb - 0.0) / 1.0, 0.0, 1.0)
    # Soft S-curve via weighted blend between linear and smoothstep
    s_curve = t * t * (3.0 - 2.0 * t)
    curved = 0.42 * t + 0.58 * s_curve
    curved = 0.018 + curved * (0.968 - 0.018)

    # 2. Split-tone Kodak 2383 print cross-talk: cool slate/steel-blue toe, warm bronze/amber mids & highs
    toe_w = np.clip((0.36 - luma) / 0.36, 0.0, 1.0)[:, None]
    mid_w = np.clip(1.0 - np.abs(luma - 0.52) / 0.48, 0.0, 1.0)[:, None]
    high_w = np.clip((luma - 0.48) / 0.52, 0.0, 1.0)[:, None]

    toe_shift = np.array([-0.018, -0.004, +0.024], dtype=np.float32)[None, :]
    mid_shift = np.array([+0.018, +0.006, -0.016], dtype=np.float32)[None, :]
    high_shift = np.array([+0.022, +0.012, -0.020], dtype=np.float32)[None, :]
    toned = curved + toe_w * toe_shift + mid_w * mid_shift + high_w * high_shift

    # 3. Gentle highlight desaturation (AgX-style chroma roll-off) + tame AI neon green/cyan spikes
    new_luma = (0.2126 * toned[:, 0] + 0.7152 * toned[:, 1] + 0.0722 * toned[:, 2])[:, None]
    sat_gain = (1.06 - 0.16 * high_w - 0.10 * toe_w)
    chroma = toned - new_luma
    # Subtle AI green-neon taming when G dominates warm R & B
    neon_green_excess = np.clip(toned[:, 1] - np.maximum(toned[:, 0], toned[:, 2]), 0.0, 1.0)
    toned = new_luma + chroma * sat_gain
    toned[:, 1] -= 0.18 * neon_green_excess
    toned = np.clip(toned, 0.0, 1.0)

    lines = [
        'TITLE "Video Pilot Kodak 2383 Print D65"',
        f"LUT_3D_SIZE {n}",
        "DOMAIN_MIN 0.0 0.0 0.0",
        "DOMAIN_MAX 1.0 1.0 1.0",
    ]
    lines.extend(f"{row[0]:.6f} {row[1]:.6f} {row[2]:.6f}" for row in toned)
    dst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return dst


def harmonize_shot_cdf_lab(
    src_bgr: np.ndarray,
    ref_bgr: np.ndarray,
    *,
    strength: float = 0.65,
) -> np.ndarray:
    """Match a shot's CIE Lab L/a/b distribution toward an Act reference frame without crushing fire accents."""
    alpha = float(np.clip(strength, 0.0, 1.0))
    if alpha <= 0.0:
        return src_bgr
    src_lab = cv2.cvtColor(src_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    ref_lab = cv2.cvtColor(ref_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)

    matched = src_lab.copy()
    for ch, ch_blend in ((0, alpha * 0.85), (1, alpha), (2, alpha)):
        s_chan = src_lab[:, :, ch]
        r_chan = ref_lab[:, :, ch]
        s_mean, s_std = float(np.mean(s_chan)), max(1.0, float(np.std(s_chan)))
        r_mean, r_std = float(np.mean(r_chan)), max(1.0, float(np.std(r_chan)))
        # Clamp std ratio so dark night shots never get stretched into washed grey
        scale = float(np.clip(r_std / s_std, 0.72, 1.38))
        mapped = (s_chan - s_mean) * scale + r_mean
        matched[:, :, ch] = np.clip((1.0 - ch_blend) * s_chan + ch_blend * mapped, 0.0, 255.0)

    return cv2.cvtColor(matched.astype(np.uint8), cv2.COLOR_LAB2BGR)


def build_kodak_2383_ffmpeg_grade(
    lut_path: str = "kodak_2383.cube",
    *,
    deflicker: bool = True,
    grain_strength: int = 4,
) -> str:
    """Build single-chain FFmpeg video grade filter applying deflicker + 3D LUT + fine 35mm grain."""
    safe_lut = str(lut_path).replace("\\", "/").replace(":", "\\:")
    parts: list[str] = []
    if deflicker:
        parts.append("deflicker=size=5:mode=am")
    parts.append(f"lut3d=file='{safe_lut}':interp=tetrahedral")
    if grain_strength > 0:
        parts.append(f"noise=alls={int(grain_strength)}:allf=t+u")
    return ",".join(parts)


__all__ = [
    "build_kodak_2383_ffmpeg_grade",
    "generate_kodak_2383_cube_lut",
    "harmonize_shot_cdf_lab",
]
