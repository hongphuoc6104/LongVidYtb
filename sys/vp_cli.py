#!/usr/bin/env python3
"""Video Pilot Unified 38-Channel CLI (`./vp`).

Provides one clean entrypoint for:
- Inspecting 38-channel lifecycle valves (`ACTIVE` / `CANARY` / `STANDBY` / `NEEDS_AUTH`)
- Filtering channels by wave, archetype, or language
- Activating/pausing a channel or an entire rollout wave (`wave_0`..`wave_5`)
- Scaffolding V4 Short specs for ANY of the 38 channels
- Cloning proven VN V4 specs onto symmetric EN twin channels
- Dispatching Short V4, Long Reborn V11 Omni Cinema, Long M1-Flex, YouTube CDP Publish, and VP Studio V5 Dashboard
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Sequence

os.environ.setdefault("MALLOC_ARENA_MAX", "2")

REPO_ROOT = Path(__file__).resolve().parents[1]
SYS_DIR = REPO_ROOT / "sys"
for _p in (str(REPO_ROOT), str(SYS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from channels.lifecycle_ssot import (  # noqa: E402
    DEFAULT_LIFECYCLE_PATH,
    VALID_LIFECYCLE_STATES,
    WAVE_ASSIGNMENTS,
    collect_system_health,
    lifecycle_counts,
    load_fleet_lifecycle,
    resolve_canonical_channel_id,
    set_channel_lifecycle_state,
    set_wave_lifecycle_state,
)
from channels.playbook_registry import (  # noqa: E402
    PILLAR_TO_FILE,
    get_workflows_catalog,
    load_channel_playbook,
    validate_all_channel_playbooks,
)
from channels.registry import get_channel  # noqa: E402
from fx_warehouse.archetypes import get_channel_archetype  # noqa: E402
from short_engine.archetype_packs import (  # noqa: E402
    build_flow_cinema_short_scaffold,
    build_v4_short_spec_scaffold,
    clone_vn_short_spec_to_en_twin,
    validate_v4_short_spec,
)


def _load_metrics_views() -> dict[str, dict[str, int]]:
    metrics_path = SYS_DIR / "channels" / "dashboard_metrics.json"
    out: dict[str, dict[str, int]] = {}
    if not metrics_path.is_file():
        return out
    try:
        data = json.loads(metrics_path.read_text(encoding="utf-8"))
        for ch in data.get("channels") or []:
            if isinstance(ch, dict) and ch.get("channel_id"):
                cid = str(ch["channel_id"])
                out[cid] = {
                    "views": int(ch.get("channel_views") or 0),
                    "subs": int(ch.get("subscriber_count") or 0),
                    "videos": len(ch.get("videos") or []),
                }
    except Exception:
        pass
    return out


def cmd_status(args: argparse.Namespace) -> int:
    lc_path = Path(args.lifecycle_path)
    lc = load_fleet_lifecycle(lc_path)
    health = collect_system_health(lc_path)
    counts = health["lifecycle_counts"]
    active_ids = [cid for cid, e in lc["channels"].items() if e.get("state") == "ACTIVE"]
    canary_ids = [cid for cid, e in lc["channels"].items() if e.get("state") == "CANARY"]
    payload = {
        "status": "ok",
        "lifecycle_counts": counts,
        "active_channels": active_ids,
        "canary_channels": canary_ids,
        "waves": {k: len(v) for k, v in lc["waves"].items()},
        "flow_pool": health["flow_pool"],
        "colab_pool": health["colab_pool"],
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    print("=" * 72)
    print(f"  VIDEO PILOT 38-CHANNEL STUDIO STATUS | Total={counts['total']}")
    print("=" * 72)
    print(
        f"  Valves : ACTIVE={counts['ACTIVE']} | CANARY={counts['CANARY']} | "
        f"STANDBY={counts['STANDBY']} | NEEDS_AUTH={counts['NEEDS_AUTH']}"
    )
    print(f"  Active : {', '.join(active_ids) or '(none)'}")
    print(f"  Canary : {', '.join(canary_ids) or '(none)'}")
    print(
        f"  Flow   : {health['flow_pool']['eligible_profiles']}/{health['flow_pool']['profiles_tracked']} profiles ready "
        f"({health['flow_pool']['total_credits']:,} credits)"
    )
    print(f"  Colab  : {health['colab_pool']['healthy_idle']}/{health['colab_pool']['total_accounts']} T4 idle")
    print("=" * 72)
    return 0


def cmd_channels(args: argparse.Namespace) -> int:
    lc = load_fleet_lifecycle(Path(args.lifecycle_path))
    views_map = _load_metrics_views()
    rows: list[dict[str, Any]] = []
    want_state = args.state.upper() if args.state else None
    want_wave = args.wave.lower().replace("-", "_") if args.wave else None
    want_arch = args.archetype.lower() if args.archetype else None
    want_lang = args.lang.lower() if args.lang else None

    for cid, entry in lc["channels"].items():
        arch = get_channel_archetype(cid)
        if want_state and str(entry.get("state")).upper() != want_state:
            continue
        if want_wave and str(entry.get("rollout_wave")).lower() != want_wave:
            continue
        if want_arch and want_arch not in arch.lower():
            continue
        if want_lang and str(entry.get("language")).lower() != want_lang:
            continue
        reg = get_channel(cid)
        m = views_map.get(cid, {"views": 0, "subs": 0, "videos": 0})
        rows.append({
            "channel_id": cid,
            "name": reg.name,
            "state": entry["state"],
            "rollout_wave": entry["rollout_wave"],
            "language": entry["language"],
            "archetype_id": arch,
            "twin_channel_id": entry.get("twin_channel_id", ""),
            "views": m["views"],
            "subs": m["subs"],
            "videos": m["videos"],
        })

    if args.json:
        print(json.dumps({"count": len(rows), "channels": rows}, ensure_ascii=False, indent=2))
        return 0

    print(f"{'CHANNEL':22s} | {'STATE':10s} | {'WAVE':6s} | {'LANG':4s} | {'VIEWS':8s} | {'TWIN'}")
    print("-" * 80)
    for r in rows:
        print(
            f"{r['channel_id']:22s} | {r['state']:10s} | {r['rollout_wave']:6s} | "
            f"{r['language']:4s} | {r['views']:8,d} | {r['twin_channel_id']}"
        )
    print(f"Total: {len(rows)} channels")
    return 0


def cmd_activate(args: argparse.Namespace) -> int:
    lc_path = Path(args.lifecycle_path)
    target = args.target.strip().lower().replace("-", "_")
    if target in WAVE_ASSIGNMENTS:
        updated = set_wave_lifecycle_state(target, args.state, note=args.note or "", path=lc_path)
        affected = WAVE_ASSIGNMENTS[target]
    else:
        cid = resolve_canonical_channel_id(target)
        updated = set_channel_lifecycle_state(cid, args.state, note=args.note or "", path=lc_path)
        affected = [cid]
    out = {"status": "ok", "state": args.state.upper(), "affected": affected, "counts": lifecycle_counts(lc_path), "updated_at": updated["updated_at"]}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_scaffold_short(args: argparse.Namespace) -> int:
    raw_mode = args.mode.strip().lower()
    if raw_mode in ("flow_cinema", "goosebump_cinema", "v16_cinema"):
        spec = build_flow_cinema_short_scaffold(
            channel_id=args.channel,
            topic_title=args.topic,
            job_id=args.job_id,
            hook_line=args.hook or "",
            option_a=args.option_a or "",
            option_b=args.option_b or "",
            parent_long_id=getattr(args, "parent_long_id", "") or "",
            series_id=args.series_id or "",
            series_title=args.series_title or "",
            series_order=int(args.series_order or 0),
            series_total=int(args.series_total or 0),
        )
        violations = validate_v4_short_spec(spec)
        out_path = Path(args.out) if args.out else (SYS_DIR / "runs" / spec["job_id"] / "short_spec.json")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        res = {
            "status": "ok",
            "job_id": spec["job_id"],
            "channel_id": spec["channel_id"],
            "format_profile": spec["format_profile"],
            "visual_mode": spec["visual_mode"],
            "schema_version": spec["schema_version"],
            "archetype_id": spec["archetype_id"],
            "series_id": spec.get("series_id", ""),
            "series_title": spec.get("series_title", ""),
            "series_order": spec.get("series_order", 0),
            "series_total": spec.get("series_total", 0),
            "spec_path": str(out_path),
            "v4_violations": violations,
            "next_command": (
                f"./vp short --spec {out_path} --format-profile serialized_detail_short "
                "--visual-mode smart_max_flow --render-mode single_pass"
            ),
        }
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    mode_map = {
        "fast_loop": "viral_fast_loop_short",
        "viral_fast_loop_short": "viral_fast_loop_short",
        "serialized": "serialized_detail_short",
        "serialized_detail_short": "serialized_detail_short",
    }
    fmt = mode_map.get(raw_mode, "viral_fast_loop_short")
    spec = build_v4_short_spec_scaffold(
        channel_id=args.channel,
        topic_title=args.topic,
        format_profile=fmt,
        job_id=args.job_id,
        hook_line=args.hook or "",
        option_a=args.option_a or "",
        option_b=args.option_b or "",
        series_id=args.series_id or "",
        series_title=args.series_title or "",
        series_order=int(args.series_order or 0),
        series_total=int(args.series_total or 0),
    )
    violations = validate_v4_short_spec(spec)
    out_path = Path(args.out) if args.out else (SYS_DIR / "runs" / spec["job_id"] / "short_spec.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    res = {
        "status": "ok",
        "job_id": spec["job_id"],
        "channel_id": spec["channel_id"],
        "format_profile": spec["format_profile"],
        "archetype_id": spec["archetype_id"],
        "series_id": spec.get("series_id", ""),
        "series_title": spec.get("series_title", ""),
        "series_order": spec.get("series_order", 0),
        "series_total": spec.get("series_total", 0),
        "spec_path": str(out_path),
        "v4_violations": violations,
        "next_command": f"./vp short --spec {out_path} --visual-mode hybrid_2k --render-mode single_pass",
    }
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_clone_en(args: argparse.Namespace) -> int:
    src_path = Path(args.spec)
    vn_spec = json.loads(src_path.read_text(encoding="utf-8"))
    cloned = clone_vn_short_spec_to_en_twin(
        vn_spec,
        target_en_channel_id=args.target_channel,
        translated_title=args.title,
    )
    out_path = Path(args.out) if args.out else (SYS_DIR / "runs" / cloned["job_id"] / "short_spec.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(cloned, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out = {
        "status": "ok",
        "source_channel_id": vn_spec.get("channel_id"),
        "target_channel_id": cloned["channel_id"],
        "job_id": cloned["job_id"],
        "spec_path": str(out_path),
        "next_command": f"./vp short --spec {out_path} --visual-mode hybrid_2k --render-mode single_pass",
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_playbook(args: argparse.Namespace) -> int:
    if args.validate_all:
        report = validate_all_channel_playbooks()
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(
                f"Channel Playbooks: {report['valid_channels']}/{report['total_channels']} valid "
                f"(errors={report['invalid_channels']})"
            )
            for err in report["errors"]:
                print(
                    f"  - {err['channel_id']}: missing={err['missing_files']} "
                    f"empty={err['empty_files']} broken={err['broken_links']}"
                )
        return 0 if report["all_valid"] else 1

    if not args.channel:
        print("Error: provide a <channel_id> or pass --validate-all", file=sys.stderr)
        return 2

    pb = load_channel_playbook(args.channel)
    if args.json:
        print(json.dumps(pb, ensure_ascii=False, indent=2))
        return 0 if not pb["missing"] else 1

    print("=" * 72)
    print(
        f"  {pb['channel_name']} ({pb['channel_id']}) | {pb['wave']} | "
        f"{pb['archetype_id']} | State={pb['lifecycle_state']}"
    )
    print(f"  Voice: {pb['voice_id']} @ {pb['default_speaking_rate']:.2f}x | Twin: {pb['twin_channel_id'] or '-'}")
    print(f"  Playbook Dir: {pb['playbook_dir']}")
    print("=" * 72)

    pillars = list(PILLAR_TO_FILE) if args.pillar == "all" else [args.pillar]
    for pillar in pillars:
        print(f"\n--- [{pillar.upper()}] ({PILLAR_TO_FILE[pillar]}) ---")
        print(pb["sections"].get(pillar, "(missing)").strip())
    return 0 if not pb["missing"] else 1


def _format_run_workflow_example(wf: dict[str, Any]) -> str:
    explicit = str(wf.get("run_workflow_example") or "").strip()
    if explicit:
        return explicit
    args_json = json.dumps(wf.get("default_args") or {}, ensure_ascii=False)
    return (
        f'run_workflow(ScriptPath="{wf["script_path"]}", '
        f'Description="{wf["name"]}", Args={args_json})'
    )


def cmd_workflows(args: argparse.Namespace) -> int:
    items = get_workflows_catalog(REPO_ROOT)
    enriched = [
        {**wf, "run_workflow_example": _format_run_workflow_example(wf)}
        for wf in items
    ]
    if args.json:
        print(json.dumps({"status": "ok", "count": len(enriched), "workflows": enriched}, ensure_ascii=False, indent=2))
        return 0
    print("=" * 72)
    print("  TURNKEY /run-workflow SCRIPTS (Copy prompt or run_workflow() below)")
    print("=" * 72)
    for wf in enriched:
        mark = "OK" if wf["exists"] else "MISSING"
        print(f"[{mark}] {wf['id']} — {wf['name']}")
        print(f"      Script : {wf['script_path']}")
        print(f"      Purpose: {wf['summary_vi']}")
        print(f"      Call   : {wf['run_workflow_example']}")
        print(f"      Prompt : {wf['chat_prompt_vi']}\n")
    return 0


def cmd_clean_ram(args: argparse.Namespace) -> int:
    from tools.studio_spec_manager import free_host_and_studio_ram

    res = free_host_and_studio_ram()
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    print(
        f"🧹 Reaped {res['reaped_chrome_orphans']} dead Chrome orphans | "
        f"Cleaned {res['cleaned_tmp_dirs']} /tmp dirs | "
        f"Available RAM: {res['after_available_mb'] / 1024:.1f} / {res['total_ram_mb'] / 1024:.1f} GB"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="./vp", description="Video Pilot Unified 38-Channel Operations CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_stat = sub.add_parser("status", help="Show 38-channel valve summary and Flow/Colab pool health")
    p_stat.add_argument("--json", action="store_true")
    p_stat.add_argument("--lifecycle-path", default=str(DEFAULT_LIFECYCLE_PATH))

    p_ch = sub.add_parser("channels", help="List channels filtered by state, wave, archetype, or language")
    p_ch.add_argument("--state", choices=list(VALID_LIFECYCLE_STATES), default=None)
    p_ch.add_argument("--wave", default=None)
    p_ch.add_argument("--archetype", default=None)
    p_ch.add_argument("--lang", choices=["vi", "en"], default=None)
    p_ch.add_argument("--json", action="store_true")
    p_ch.add_argument("--lifecycle-path", default=str(DEFAULT_LIFECYCLE_PATH))

    p_act = sub.add_parser("activate", help="Switch a channel or wave between ACTIVE/CANARY/STANDBY/NEEDS_AUTH")
    p_act.add_argument("target", help="Channel ID/slug or wave_0..wave_5")
    p_act.add_argument("--state", choices=list(VALID_LIFECYCLE_STATES), default="CANARY")
    p_act.add_argument("--note", default="")
    p_act.add_argument("--lifecycle-path", default=str(DEFAULT_LIFECYCLE_PATH))

    p_sc = sub.add_parser("scaffold-short", help="Create a V4 Short spec scaffold for any of the 38 channels")
    p_sc.add_argument("--channel", required=True)
    p_sc.add_argument("--topic", required=True)
    p_sc.add_argument("--mode", default="viral_fast_loop_short")
    p_sc.add_argument("--job-id", default=None)
    p_sc.add_argument("--hook", default="")
    p_sc.add_argument("--option-a", default="")
    p_sc.add_argument("--option-b", default="")
    p_sc.add_argument("--series-id", default="")
    p_sc.add_argument("--series-title", default="")
    p_sc.add_argument("--series-order", type=int, default=0)
    p_sc.add_argument("--series-total", type=int, default=0)
    p_sc.add_argument("--parent-long-id", default="")
    p_sc.add_argument("--out", default=None)

    p_cl = sub.add_parser("clone-en", help="Clone a VN V4 Short spec onto its symmetric EN twin channel")
    p_cl.add_argument("--spec", required=True)
    p_cl.add_argument("--target-channel", default=None)
    p_cl.add_argument("--title", default=None)
    p_cl.add_argument("--out", default=None)

    sub.add_parser("short", help="Run Short V4 Turbo Engine (`produce_serialized_short.py`)")
    sub.add_parser("long-reborn", help="Run Reborn V11 Long-Form Omni Cinema Engine (`produce_reborn_long_pilot.py`)")
    sub.add_parser("long-m1", help="Run Long M1-Flex V9.2 Engine (`produce_su_ke_lai_long_m1.py`)")
    sub.add_parser("publish", help="Run YouTube Studio CDP Publisher (`publish_youtube_cdp.py`)")

    p_st = sub.add_parser("studio", help="Launch VP Studio V5 Web Dashboard")
    p_st.add_argument("--host", default="127.0.0.1")
    p_st.add_argument("--port", type=int, default=8765)

    p_pb = sub.add_parser("playbook", help="Inspect or validate a channel's 3-pillar data playbook")
    p_pb.add_argument("channel", nargs="?", default=None, help="Channel ID or slug")
    p_pb.add_argument("--pillar", choices=["overview", "content", "visual", "pacing", "all"], default="overview")
    p_pb.add_argument("--validate-all", action="store_true")
    p_pb.add_argument("--json", action="store_true")

    p_wf = sub.add_parser("workflows", help="List turnkey /run-workflow scripts and ready chat prompts")
    p_wf.add_argument("--json", action="store_true")

    p_cr = sub.add_parser("clean-ram", help="Safely reap dead Chrome orphans, sweep temp artifacts, and trim RAM")
    p_cr.add_argument("--json", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] in ("short", "long-reborn", "long-m1", "publish"):
        subcmd, forward = raw_argv[0], raw_argv[1:]
        if subcmd == "short":
            from tools.produce_serialized_short import main as short_main

            return int(short_main(forward))
        if subcmd == "long-reborn":
            from tools.produce_reborn_long_pilot import main as reborn_main

            sys.argv = ["produce_reborn_long_pilot.py", *forward]
            return int(reborn_main())
        if subcmd == "long-m1":
            from tools.produce_su_ke_lai_long_m1 import main as long_main

            sys.argv = ["produce_su_ke_lai_long_m1.py", *forward]
            return int(long_main())
        from tools.publish_youtube_cdp import main as pub_main

        sys.argv = ["publish_youtube_cdp.py", *forward]
        return int(pub_main())

    args = build_parser().parse_args(raw_argv)
    if args.command == "status":
        return cmd_status(args)
    if args.command == "channels":
        return cmd_channels(args)
    if args.command == "activate":
        return cmd_activate(args)
    if args.command == "scaffold-short":
        return cmd_scaffold_short(args)
    if args.command == "clone-en":
        return cmd_clone_en(args)
    if args.command == "playbook":
        return cmd_playbook(args)
    if args.command == "workflows":
        return cmd_workflows(args)
    if args.command == "clean-ram":
        return cmd_clean_ram(args)
    if args.command == "studio":
        from tools.youtube_dashboard import main as dash_main

        sys.argv = ["youtube_dashboard.py", "--serve", "--host", args.host, "--port", str(args.port)]
        return int(dash_main())
    return 1


if __name__ == "__main__":
    sys.exit(main())
