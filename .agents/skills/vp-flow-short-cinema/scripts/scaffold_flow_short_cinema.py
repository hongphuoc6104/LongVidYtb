#!/usr/bin/env python3
"""Turnkey V16.0 Goosebump Flow Short Cinema Scaffolder & Pre-Flight Validator CLI."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
SYS_DIR = REPO_ROOT / "sys"
SKILL_SCRIPTS_DIR = Path(__file__).resolve().parent
for _p in (str(SYS_DIR), str(SKILL_SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from short_engine.archetype_packs import build_flow_cinema_short_scaffold, validate_v4_short_spec  # noqa: E402
from short_engine.storytelling_gate import audit_short_storytelling_cadence  # noqa: E402
from validate_flow_short_cinema import validate_v15_spec  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Scaffold & validate a V16.0 Goosebump Flow Short Cinema short_spec.json."
    )
    parser.add_argument("--channel", required=True, help="Target channel_id")
    parser.add_argument("--topic", required=True, help="Episode hook/title (<=55 chars recommended)")
    parser.add_argument("--job-id", default=None, help="Explicit output job_id")
    parser.add_argument("--parent-long-id", default="", help="Optional parent Long job_id for funnel bridging")
    parser.add_argument("--ethnicity-lock", default="auto", help="Ethnicity lock (default: auto)")
    parser.add_argument("--out", default=None, help="Output path for short_spec.json")
    args = parser.parse_args(argv)

    spec = build_flow_cinema_short_scaffold(
        channel_id=args.channel,
        topic_title=args.topic,
        job_id=args.job_id,
        parent_long_id=args.parent_long_id,
        ethnicity_lock=args.ethnicity_lock,
    )
    out_path = Path(args.out) if args.out else (SYS_DIR / "runs" / spec["job_id"] / "short_spec.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    v4_errors = validate_v4_short_spec(spec)
    cadence = audit_short_storytelling_cadence(spec)
    v16_gate = validate_v15_spec(spec)

    out_mp4 = REPO_ROOT / "video" / spec["job_id"] / "final_short_2k.mp4"
    pipeline_commands = [
        f"./vp short --spec {out_path} --format-profile serialized_detail_short --visual-mode smart_max_flow --stage audio --out-mp4 {out_mp4}",
        f"PYTHONPATH=sys sys/.venv/bin/python .agents/skills/vp-flow-short-cinema/scripts/validate_flow_short_cinema.py --spec {out_path} --frames-dir {out_path.parent / 'frames'}",
        f"VP_FLOW_DISPERSION_POOL=1 ./vp short --spec {out_path} --format-profile serialized_detail_short --visual-mode smart_max_flow --img-workers 1 --vid-workers 1 --stage flow --out-mp4 {out_mp4}",
        f"./vp short --spec {out_path} --format-profile serialized_detail_short --visual-mode smart_max_flow --stage render --colab-render-workers 4 --out-mp4 {out_mp4}",
        "./pipeline colab teardown && ./pipeline flow stop",
    ]
    payload = {
        "status": "ok" if (not v4_errors and cadence["passed"] and v16_gate["passed"]) else "failed",
        "job_id": spec["job_id"],
        "channel_id": spec["channel_id"],
        "schema_version": spec["schema_version"],
        "spec_path": str(out_path),
        "v4_errors": v4_errors,
        "cadence": cadence,
        "v16_validator": v16_gate,
        "pipeline_commands": pipeline_commands,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
