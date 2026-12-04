#!/usr/bin/env python3
"""Audit a production spec against `vp-omni-flash-cinema` contracts.

Checks:
1. Video model preference (`macaron_cookie` / Omni 1.2 Flash primary, zero deprecated models).
2. `1.0x` Variable-Duration Gearbox (`4s/6s/8s/10s`) and ASL / max shot duration (`< 10s`).
3. Transition & lighting/color mix (`70% hard_cut / 24% cross_dissolve / 6% fade_black`,
   `kodak_2383_anti_ai`, `hybrid_85_15` vignette/Zero-Box `#FFF5D6` checks).
4. Audio `-11.0 LUFS / <= -1.0 dBTP`, sparkle `delogo` + `W-w-36:H-h-36` logo, and T4 chunk readiness.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]
SYS_DIR = REPO_ROOT / "sys"
if str(SYS_DIR) not in sys.path:
    sys.path.insert(0, str(SYS_DIR))

from flow_cdp.flow_rpc import is_video_model_deprecated
from fx_warehouse.reborn_long_cinema import (
    CHRONICLE_TEXT_COLOR_HEX,
    HYBRID_PERIPHERAL_VIGNETTE_DARKNESS,
    OMNI_1_2_VARIABLE_DURATIONS,
    WATERMARK_POS,
    load_pilot_spec,
    plan_omni_1_2_variable_duration_shot,
    validate_beat_anti_ai_contract,
    validate_compress_then_explode_pacing,
    validate_pov_macro_cinematography,
    validate_sparkle_cleanup_contract,
    validate_visual_choreography,
)


def _iter_raw_beats(raw: dict[str, Any]) -> list[dict[str, Any]]:
    beats: list[dict[str, Any]] = []
    for ch in raw.get("chapters") or []:
        if isinstance(ch, dict):
            beats.extend(b for b in (ch.get("beats") or []) if isinstance(b, dict))
    if not beats and isinstance(raw.get("beats"), list):
        beats.extend(b for b in raw["beats"] if isinstance(b, dict))
    return beats


def audit_spec_file(spec_path: Path, *, max_chunk_beats: int = 16) -> dict[str, Any]:
    """Run non-destructive Omni 1.2 Flash & forensic cinema readiness checks on a spec JSON."""
    raw = json.loads(spec_path.read_text(encoding="utf-8"))
    spec = load_pilot_spec(spec_path)
    all_beats = spec.all_beats()
    raw_beats = _iter_raw_beats(raw)
    raw_by_id = {str(b.get("beat_id") or ""): b for b in raw_beats}

    warnings: list[str] = []
    errors: list[str] = []

    errors.extend(spec.validate())
    errors.extend(validate_visual_choreography(spec))
    errors.extend(validate_sparkle_cleanup_contract(spec))
    if spec.style_mode in ("pure_ai_film", "hybrid_85_15"):
        errors.extend(validate_pov_macro_cinematography(spec))
        errors.extend(validate_compress_then_explode_pacing(spec))

    for beat in all_beats:
        errors.extend(validate_beat_anti_ai_contract(beat, character_roster=spec.character_roster))

    model_counts: dict[str, int] = {"macaron_cookie": 0, "veo_3_1_lite": 0, "deprecated": 0, "other": 0}
    gearbox_counts: dict[int, int] = {d: 0 for d in OMNI_1_2_VARIABLE_DURATIONS}
    est_durations: list[float] = []
    long_shots: list[str] = []

    for beat in all_beats:
        raw_b = raw_by_id.get(beat.beat_id, {})
        est_dur = float(raw_b.get("target_duration_sec") or raw_b.get("duration_sec") or 0.0)
        if beat.visual_mode == "moving_cinema" and beat.moving_cinema:
            mc = beat.moving_cinema
            m_name = str(mc.model or "macaron_cookie").strip().lower()
            dep, notice = is_video_model_deprecated(m_name)
            if dep:
                model_counts["deprecated"] += 1
                errors.append(f"beat {beat.beat_id}: deprecated video model ({notice})")
            elif any(tok in m_name for tok in ("macaron_cookie", "omni_flash", "omni_1_2", "omni")):
                model_counts["macaron_cookie"] += 1
            elif "veo_3_1_lite" in m_name or "lite" in m_name:
                model_counts["veo_3_1_lite"] += 1
            else:
                model_counts["other"] += 1

            if est_dur <= 0.0:
                rng = mc.clip_duration_range or (3.2, 4.8)
                est_dur = 0.5 * (float(rng[0]) + float(rng[-1]))
            gear = plan_omni_1_2_variable_duration_shot(beat, beat_audio_dur_sec=est_dur)
            gearbox_counts[int(gear["duration_seconds"])] += 1
        elif est_dur <= 0.0:
            est_dur = 4.0

        est_durations.append(est_dur)
        if est_dur >= 10.0:
            long_shots.append(f"{beat.beat_id}({est_dur:.2f}s)")

    if model_counts["macaron_cookie"] == 0 and any(b.visual_mode == "moving_cinema" for b in all_beats):
        warnings.append("No moving_cinema beats routed to primary Omni 1.2 Flash (macaron_cookie)")
    if long_shots:
        warnings.append(f"gqrvfaRUOGY forensic ceiling recommends 0 shots >=10s; found: {', '.join(long_shots[:5])}")

    asl_sec = round(sum(est_durations) / max(1, len(est_durations)), 3)
    if asl_sec > 5.0:
        warnings.append(f"Estimated ASL {asl_sec:.2f}s exceeds recommended 3.55s–4.80s cinema target")

    if str(spec.color_grade or "").strip().lower() != "kodak_2383_anti_ai":
        warnings.append(f"color_grade={spec.color_grade!r}; recommended 'kodak_2383_anti_ai' for Reinhard Lab + 35mm harmony")

    if spec.style_mode == "hybrid_85_15":
        terrain_beats = [b for b in all_beats if b.visual_mode == "spatial_terrain_ops" and b.spatial_terrain_ops]
        forensic_beats = [b for b in all_beats if b.visual_mode == "forensic_evidence_reveal" and b.forensic_evidence_reveal]
        for tb in terrain_beats:
            if float(tb.spatial_terrain_ops.peripheral_vignette_darkness) < HYBRID_PERIPHERAL_VIGNETTE_DARKNESS - 1e-6:
                errors.append(
                    f"beat {tb.beat_id}: hybrid_85_15 spatial_terrain_ops vignette "
                    f"{tb.spatial_terrain_ops.peripheral_vignette_darkness:.2f} < {HYBRID_PERIPHERAL_VIGNETTE_DARKNESS:.2f}"
                )
        for fb in forensic_beats:
            if str(fb.forensic_evidence_reveal.text_color_hex or "").upper() != CHRONICLE_TEXT_COLOR_HEX:
                warnings.append(
                    f"beat {fb.beat_id}: forensic text_color_hex={fb.forensic_evidence_reveal.text_color_hex!r} "
                    f"(expected {CHRONICLE_TEXT_COLOR_HEX!r})"
                )

    if abs(float(spec.target_lufs) - (-11.0)) > 0.5:
        errors.append(f"target_lufs={spec.target_lufs} outside -11.0 +/- 0.5 LUFS contract")
    if float(spec.max_true_peak_dbtp) > -1.0:
        errors.append(f"max_true_peak_dbtp={spec.max_true_peak_dbtp} exceeds -1.0 dBTP ceiling")
    if spec.watermark_position != WATERMARK_POS:
        errors.append(f"watermark_position={spec.watermark_position!r} must be {WATERMARK_POS!r}")

    est_chunks = max(1, (len(all_beats) + max_chunk_beats - 1) // max_chunk_beats)
    return {
        "spec_path": str(spec_path),
        "job_id": spec.job_id,
        "channel_id": spec.channel_id,
        "style_mode": spec.style_mode,
        "color_grade": spec.color_grade,
        "total_beats": len(all_beats),
        "estimated_asl_sec": asl_sec,
        "model_counts": model_counts,
        "gearbox_counts": gearbox_counts,
        "audio_lock": {
            "target_lufs": spec.target_lufs,
            "max_true_peak_dbtp": spec.max_true_peak_dbtp,
        },
        "t4_chunk_readiness": {
            "max_chunk_beats": max_chunk_beats,
            "estimated_chunks": est_chunks,
            "zero_overhang_boundary": True,
            "watermark_position": spec.watermark_position,
            "delogo": spec.delogo,
        },
        "errors": errors,
        "warnings": warnings,
        "passed": len(errors) == 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit a Video Pilot cinema spec against vp-omni-flash-cinema contracts."
    )
    parser.add_argument("--spec", type=Path, required=True, help="Path to pilot_spec.json or full_spec.json")
    parser.add_argument("--max-chunk-beats", type=int, default=16, help="Max beats per Colab T4 NVENC chunk (default: 16)")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON audit report")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if warnings or errors are present")
    args = parser.parse_args(argv)

    if not args.spec.is_file():
        print(f"ERROR: Spec file not found: {args.spec}", file=sys.stderr)
        return 2

    report = audit_spec_file(args.spec, max_chunk_beats=max(2, args.max_chunk_beats))
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        status = "PASS" if report["passed"] else "FAIL"
        print(
            f"[{status}] {report['job_id']} ({report['channel_id']}) | style={report['style_mode']} "
            f"| beats={report['total_beats']} | est_ASL={report['estimated_asl_sec']}s "
            f"| models={report['model_counts']} | gearbox={report['gearbox_counts']}"
        )
        for err in report["errors"]:
            print(f"  ERROR: {err}")
        for warn in report["warnings"]:
            print(f"  WARN:  {warn}")

    if not report["passed"]:
        return 1
    if args.strict and report["warnings"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
