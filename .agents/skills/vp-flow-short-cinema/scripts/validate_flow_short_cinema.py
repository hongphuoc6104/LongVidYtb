#!/usr/bin/env python3
"""Pre-Stage-B Validator for V15.0 Flow Short Cinema (Ethnicity, Split-Screen, Multi-Voice Audio, BGM)."""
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

from short_engine.character_bible import detect_horizontal_panel_split  # noqa: E402
from short_engine.storytelling_gate import audit_short_storytelling_cadence  # noqa: E402


def validate_v15_spec(spec: dict[str, Any], frames_dir: Path | None = None) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    beats = list(spec.get("beats") or [])
    if not beats:
        return {"passed": False, "errors": ["EMPTY_BEATS"], "warnings": [], "metrics": {}}

    eth = str(spec.get("ethnicity_lock") or "").strip()
    if not eth:
        errors.append("MISSING_ETHNICITY_LOCK (expected e.g. 'east_asian_viet_sinosphere')")

    cadence = audit_short_storytelling_cadence(spec, min_delivery_modes=3, min_stddev_words=2.6)
    if not cadence["passed"]:
        errors.extend([f"CADENCE:{e}" for e in cadence["errors"]])

    fg_beats: list[str] = []
    banned_gong_tokens = ("gong", "singing_bowl", "radar_sonar", "caution_chime", "braaam_horn_low")
    pause_tag_count = 0
    for i, b in enumerate(beats):
        bid = str(b.get("beat_id") or f"B{i:02d}")
        fmode = str(b.get("flow_audio_mode") or "").strip().lower()
        prompt_l = str(b.get("prompt") or "").lower()
        tts_txt = str(b.get("tts_text") or "")
        pause_tag_count += tts_txt.lower().count("[pause:")
        sfx_txt = f"{b.get('sfx_prompt') or ''} {b.get('sfx_cue') or ''}".lower()
        for tok in banned_gong_tokens:
            if tok in sfx_txt:
                errors.append(f"{bid}: BANNED_METALLIC_GONG_SFX_PROMPT ({tok!r} in sfx_prompt/sfx_cue)")
        if eth == "east_asian_viet_sinosphere" and b.get("person_count") != 0 and "no human" not in prompt_l:
            if "zero caucasian" not in prompt_l:
                errors.append(f"{bid}: missing EAST_ASIAN_DAI_VIET_PHYSIOGNOMY_LOCK in beat['prompt']")
        if fmode in ("flow_dialogue", "flow_conversation", "flow_battle_cry"):
            fg_beats.append(bid)
            if i == 0:
                errors.append(
                    f"{bid}: HOOK_DELAYED_BY_PRE_FOLEY_LEAD (B00 must keep pre_foley_lead_sec == 0.0 and flow_audio_mode == 'flow_diegetic_bed' for instant 0.05s narrator hook; move foreground Flow speech/cries to B01+)"
                )
            if "lips firmly closed" in prompt_l or "mouths closed" in prompt_l:
                errors.append(f"{bid}: foreground flow speech beat still contains silent mouth-closed phrase")
            if i > 0 and float(b.get("pre_foley_lead_sec") or 0.0) < 0.8:
                warnings.append(f"{bid}: pre_foley_lead_sec < 0.8s may overlap narrator with Flow speech")
        elif i == 0 and float(b.get("pre_foley_lead_sec") or 0.0) > 0.15:
            errors.append(
                f"{bid}: HOOK_DELAYED_BY_PRE_FOLEY_LEAD (B00 must keep pre_foley_lead_sec == 0.0 and flow_audio_mode == 'flow_diegetic_bed' for instant 0.05s narrator hook; move foreground Flow speech/cries to B01+)"
            )

    for cue in spec.get("sfx_cues") or []:
        stem_l = str(cue.get("stem") or "").lower()
        for tok in banned_gong_tokens:
            if tok in stem_l:
                errors.append(f"{cue.get('beat_id', '?')}: BANNED_METALLIC_GONG_SFX_STEM ({cue.get('stem')!r})")

    if not fg_beats:
        errors.append("NO_FOREGROUND_FLOW_AUDIO_BEATS (need at least 1 flow_dialogue/flow_conversation/flow_battle_cry)")

    bgm_plan = dict(spec.get("bgm_plan") or {})
    orch_src = str(bgm_plan.get("orchestra_source") or "").strip().lower()
    if orch_src in ("cc0_epic_war", "freepd"):
        errors.append("BANNED_COPYRIGHT_BGM_SOURCE (use 'v5_original_royalty_free' only)")
    bgm_mode = str(bgm_plan.get("mode") or "").strip()
    if bgm_mode != "v15_flow_cinema_soundstage":
        warnings.append(f"bgm_plan.mode={bgm_mode!r} (expected 'v15_flow_cinema_soundstage' for audible BGM+SFX)")
    if len(beats) >= 16 and len(bgm_plan.get("climax_beats") or []) < 3:
        warnings.append("CLIMAX_TOO_SHORT: >=16-beat cinema Shorts should allocate >=3 climax_beats for goosebump payoff")
    if len(beats) >= 14 and pause_tag_count < 3:
        warnings.append(f"LOW_PAUSE_COUNT: found {pause_tag_count} [pause:...] tags (recommend >=3 for dramatic breathing)")

    split_frames: list[str] = []
    if frames_dir is not None and frames_dir.is_dir():
        for png in sorted(frames_dir.glob("*.png")):
            if detect_horizontal_panel_split(png):
                split_frames.append(png.name)
        if split_frames:
            errors.append(f"HORIZONTAL_PANEL_SPLIT_DETECTED: {split_frames}")

    return {
        "passed": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "metrics": {
            "total_beats": len(beats),
            "foreground_flow_audio_beats": fg_beats,
            "sfx_cues_count": len(spec.get("sfx_cues") or []),
            "split_frames_found": split_frames,
            "cadence": cadence["metrics"],
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate V15 Flow Short Cinema spec & frames.")
    parser.add_argument("--spec", required=True)
    parser.add_argument("--frames-dir", default=None)
    args = parser.parse_args(argv)

    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    fdir = Path(args.frames_dir) if args.frames_dir else None
    rep = validate_v15_spec(spec, frames_dir=fdir)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
