#!/usr/bin/env python3
"""Validate CharacterAnchorSpec, voice_dna_lock, and Dual-Source Dialogue contracts.

Audits a Video Pilot spec JSON against `vp-character-studio` contracts using SSOT
functions from `sys/fx_warehouse/reborn_long_cinema.py`:
- `CharacterAnchorSpec.validate()`
- `resolve_beat_dialogue_source()`
- `build_flow_character_dialogue_prompt()`
- `validate_beat_anti_ai_contract()`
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

from fx_warehouse.reborn_long_cinema import (
    ANTI_AI_QA_RULES,
    SPEAKER_ROLE_AUDIO_PRESETS,
    build_character_anchor_prompt,
    build_flow_character_dialogue_prompt,
    load_pilot_spec,
    resolve_beat_dialogue_source,
    validate_beat_anti_ai_contract,
)


def validate_bible_file(
    spec_path: Path,
    *,
    style_mode: str | None = None,
    era_year: int | None = None,
) -> dict[str, Any]:
    """Validate character roster, Voice-DNA locks, dialogue routing, and anti-anachronism rules."""
    spec = load_pilot_spec(spec_path)
    eff_style = style_mode or spec.style_mode
    all_beats = spec.all_beats()
    max_refs = int(ANTI_AI_QA_RULES["character_continuity_rules"]["max_refs_per_beat"])

    errors: list[str] = []
    warnings: list[str] = []

    roster_by_id = {}
    for ch in spec.character_roster:
        errors.extend(ch.validate())
        roster_by_id[ch.character_id] = ch
        if not ch.voice_dna_lock:
            warnings.append(
                f"character {ch.character_id!r}: voice_dna_lock empty (will fall back to DEFAULT_FLOW_CHARACTER_VOICE_PRESETS)"
            )
        if not ch.profile_media_ids:
            warnings.append(f"character {ch.character_id!r}: profile_media_ids empty (run Stage A0 --stage anchors)")
        # Ensure turnaround prompt generates cleanly without error
        _ = build_character_anchor_prompt(ch)

    if not spec.character_roster:
        warnings.append("character_roster is empty; Stage A0 reference_media_ids locking will be skipped")

    dialogue_counts = {"flow_native": 0, "omnivoice_narrator": 0, "silence": 0}
    speaker_role_counts: dict[str, int] = {}

    for beat in all_beats:
        if len(beat.character_ids) > max_refs:
            errors.append(
                f"beat {beat.beat_id}: {len(beat.character_ids)} character_ids exceeds max {max_refs} REF_TYPE_IMAGE=1 refs"
            )
        for cid in beat.character_ids:
            if cid not in roster_by_id:
                errors.append(f"beat {beat.beat_id}: character_id {cid!r} missing from character_roster")

        role = beat.speaker_role or "narrator"
        speaker_role_counts[role] = speaker_role_counts.get(role, 0) + 1
        if role not in SPEAKER_ROLE_AUDIO_PRESETS:
            errors.append(f"beat {beat.beat_id}: unsupported speaker_role {role!r}")

        source = resolve_beat_dialogue_source(beat, style_mode=eff_style)
        dialogue_counts[source] = dialogue_counts.get(source, 0) + 1
        prompt_bundle = build_flow_character_dialogue_prompt(
            beat,
            spec.character_roster,
            style_mode=eff_style,
        )

        if source == "flow_native":
            if prompt_bundle["no_talking_prompt_guard"] is not False or prompt_bundle["keep_veo_audio"] is not True:
                errors.append(f"beat {beat.beat_id}: flow_native audio/talking flags inconsistent")
            if not prompt_bundle["voice_dna_lock"]:
                errors.append(f"beat {beat.beat_id}: flow_native missing resolved voice_dna_lock")
        elif source == "omnivoice_narrator":
            if prompt_bundle["no_talking_prompt_guard"] is not True or prompt_bundle["omit_omnivoice_tts"] is not False:
                errors.append(f"beat {beat.beat_id}: omnivoice_narrator guard/TTS flags inconsistent")

        errors.extend(
            validate_beat_anti_ai_contract(
                beat,
                character_roster=spec.character_roster,
                historical_era_year=era_year,
            )
        )

    return {
        "spec_path": str(spec_path),
        "job_id": spec.job_id,
        "style_mode": eff_style,
        "era_year": era_year,
        "character_count": len(spec.character_roster),
        "total_beats": len(all_beats),
        "dialogue_sources": dialogue_counts,
        "speaker_roles": speaker_role_counts,
        "errors": errors,
        "warnings": warnings,
        "passed": len(errors) == 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate CharacterAnchorSpec, voice_dna_lock, and Flow dialogue routing in a spec JSON."
    )
    parser.add_argument("--spec", type=Path, required=True, help="Path to pilot_spec.json or full_spec.json")
    parser.add_argument("--style-mode", default=None, help="Override spec style_mode (e.g. pure_ai_film, hybrid_85_15)")
    parser.add_argument("--era-year", type=int, default=None, help="Historical era year for anachronism checks (e.g. 938)")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON validation report")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if warnings or errors are present")
    args = parser.parse_args(argv)

    if not args.spec.is_file():
        print(f"ERROR: Spec file not found: {args.spec}", file=sys.stderr)
        return 2

    report = validate_bible_file(args.spec, style_mode=args.style_mode, era_year=args.era_year)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        status = "PASS" if report["passed"] else "FAIL"
        print(
            f"[{status}] {report['job_id']} | chars={report['character_count']} "
            f"| beats={report['total_beats']} | dialogue={report['dialogue_sources']} "
            f"| roles={report['speaker_roles']}"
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
