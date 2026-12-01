#!/usr/bin/env python3
"""Studio V5 Drafted Spec Queue, Inline Script Editor & Sequential Production Runner.

Discovers drafted Short/Long specs across `sys/runs/` and `video/`, inspects and saves
inline script edits, links finished MP4s into `/media/` and the Review Queue, and runs
single-file-at-a-time background production jobs safely within Flow/Colab rate limits.
"""

from __future__ import annotations

import ctypes
import gc
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
SYS_DIR = REPO_ROOT / "sys"
for _p in (str(REPO_ROOT), str(SYS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from channels.lifecycle_ssot import get_twin_channel_id, resolve_canonical_channel_id  # noqa: E402
from short_engine.archetype_packs import (  # noqa: E402
    _slugify_ascii,
    build_v4_short_spec_scaffold,
    validate_v4_short_spec,
)
from tools import review_queue_manager  # noqa: E402

logger = logging.getLogger("studio_spec_manager")

IGNORE_FILENAMES = {"channel_setup_spec.json", "competitor_research.json"}
DEFAULT_CHANNEL_MAP_PATH = SYS_DIR / "channels" / "youtube_channel_map.json"
DEFAULT_CHANNELS_DIR = SYS_DIR / "channels"
DEFAULT_RUNS_DIR = SYS_DIR / "runs"
DEFAULT_VIDEO_DIR = REPO_ROOT / "video"
DEFAULT_ARCHIVE_DIR = SYS_DIR / "scratch" / "_deleted_specs"
PAUSE_TAG_RE = re.compile(r"\[pause:[^\]]+\]", re.IGNORECASE)
EP_NUM_RE = re.compile(r"ep(\d{1,4})", re.IGNORECASE)

_STATUS_SORT_ORDER = {
    "RUNNING": 0,
    "QUEUED": 1,
    "READY": 2,
    "FAILED": 3,
    "RENDERED": 4,
}

_SPEC_CACHE_LOCK = threading.Lock()
_SPEC_PARSE_CACHE: dict[str, tuple[int, int, dict[str, Any]]] = {}
_RQ_SPEC_META_CACHE: dict[str, tuple[int, int, tuple[str, str, str, str]]] = {}
_MAX_SPEC_CACHE_ENTRIES = 1024


def invalidate_spec_cache(spec_path: Path | None = None) -> None:
    """Invalidate cached static metadata for `spec_path` (or clear all when None)."""
    with _SPEC_CACHE_LOCK:
        if spec_path is None:
            _SPEC_PARSE_CACHE.clear()
            _RQ_SPEC_META_CACHE.clear()
        else:
            key = str(Path(spec_path).resolve())
            _SPEC_PARSE_CACHE.pop(key, None)
            _RQ_SPEC_META_CACHE.pop(key, None)


def _strip_pause_tags(text: str) -> str:
    return re.sub(r"\s+", " ", PAUSE_TAG_RE.sub(" ", str(text or ""))).strip()


def _load_channel_meta_map(channel_map_path: Path = DEFAULT_CHANNEL_MAP_PATH) -> dict[str, dict[str, Any]]:
    if not channel_map_path.is_file():
        return {}
    try:
        raw = json.loads(channel_map_path.read_text(encoding="utf-8"))
        ch = raw.get("channels")
        return ch if isinstance(ch, dict) else {}
    except Exception:
        return {}


def _is_within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _make_spec_id(path: Path, runs_dir: Path, video_dir: Path) -> str:
    rp = path.resolve()
    rr = runs_dir.resolve()
    vr = video_dir.resolve()
    if _is_within(rp, video_dir):
        return f"video:{rp.relative_to(vr).as_posix()}"
    if _is_within(rp, runs_dir):
        return f"runs:{rp.relative_to(rr).as_posix()}"
    return rp.as_posix()


def resolve_spec_path(
    spec_id_or_path: str,
    *,
    runs_dir: Path = DEFAULT_RUNS_DIR,
    video_dir: Path = DEFAULT_VIDEO_DIR,
) -> Path:
    """Resolve a `video:...`, `runs:...`, repo-relative, or safe path inside allowed dirs."""
    raw = str(spec_id_or_path or "").strip()
    if not raw:
        raise ValueError("Missing 'spec_id' or 'spec_path'")

    runs_root = Path(runs_dir).resolve()
    video_root = Path(video_dir).resolve()
    if raw.startswith("video:"):
        cand = (video_root / raw[len("video:") :].lstrip("/")).resolve()
    elif raw.startswith("runs:"):
        cand = (runs_root / raw[len("runs:") :].lstrip("/")).resolve()
    else:
        p = Path(raw).expanduser()
        cand = p.resolve() if p.is_absolute() else (REPO_ROOT / p).resolve()

    if not (_is_within(cand, runs_root) or _is_within(cand, video_root)):
        raise ValueError(f"Spec path outside runs/video roots: {raw}")
    if not cand.is_file():
        raise FileNotFoundError(f"Spec file not found: {cand}")
    return cand


def find_rendered_mp4(*search_dirs: Path, job_id: str = "") -> Path | None:
    """Locate the primary non-backup rendered MP4 inside candidate directories."""
    preferred_names: list[str] = []
    if job_id:
        preferred_names.extend([f"{job_id}.mp4", f"{job_id}_9x16.mp4", f"{job_id}_16x9.mp4"])
    preferred_names.extend([
        "final_short_2k.mp4",
        "short_9x16.mp4",
        "video_9x16.mp4",
        "video_16x9.mp4",
        "final.mp4",
    ])

    for d in search_dirs:
        if not d or not d.is_dir():
            continue
        for name in preferred_names:
            cand = d / name
            try:
                if cand.is_file() and cand.stat().st_size > 100_000:
                    return cand.resolve()
            except OSError:
                continue

        try:
            for cand in sorted(d.glob("*.mp4")):
                nm = cand.name.lower()
                if "backup" in nm or ".bak" in nm:
                    continue
                if cand.is_file() and cand.stat().st_size > 100_000:
                    return cand.resolve()
        except OSError:
            continue
    return None


def _detect_engine_type(data: dict[str, Any], beats: list[dict[str, Any]]) -> tuple[str, str]:
    """Return `(engine_type, format_label_vi)` where engine_type is `short_v4|short_dual|long_dual`."""
    fmt = str(data.get("format_profile") or data.get("mode") or "").strip().lower()
    aspect = str(data.get("aspect_ratio") or data.get("aspect") or "").strip()
    is_short = (
        fmt in ("viral_fast_loop_short", "serialized_detail_short", "v7_model_twin_short", "short_9x16", "short")
        or aspect == "9:16"
        or ("short" in str(data.get("job_id") or "").lower() and "long" not in fmt)
    )
    if not is_short:
        return "long_dual", "Long 16:9"

    first_beat = beats[0] if beats and isinstance(beats[0], dict) else {}
    spec_ver = str(data.get("spec_version") or "").strip()
    is_v7 = (
        bool(data.get("viral_v7"))
        or str(data.get("viral_protocol") or "") == "su_ke_lai_viral_v7_model_twin"
        or fmt == "v7_model_twin_short"
        or spec_ver == "7.0"
    )
    is_v4 = (
        is_v7
        or str(data.get("schema_version") or "") == "4.0"
        or spec_ver in ("5.0", "6.0", "7.0")
        or bool(data.get("viral_protocol"))
        or "tts_text" in first_beat
        or "display_text" in first_beat
        or fmt in ("viral_fast_loop_short", "serialized_detail_short", "v7_model_twin_short")
    )
    if is_v7:
        return "short_v4", "Short 9:16 V7"
    if is_v4:
        return "short_v4", "Short 9:16 V4"
    return "short_dual", "Short 9:16"


def _extract_pinned_comment(data: dict[str, Any]) -> str:
    cta = data.get("cta_plan") if isinstance(data.get("cta_plan"), dict) else {}
    pm = data.get("publish_metadata") if isinstance(data.get("publish_metadata"), dict) else {}
    return str(
        data.get("pinned_comment")
        or pm.get("pinned_comment_vi")
        or cta.get("pinned_comment")
        or cta.get("close")
        or ""
    ).strip()


def _extract_thumbnail_text(data: dict[str, Any]) -> str:
    ts = data.get("thumbnail_spec") if isinstance(data.get("thumbnail_spec"), dict) else {}
    return str(
        data.get("thumbnail_text")
        or ts.get("text_prompt")
        or ts.get("allowed_text")
        or ""
    ).strip()


def _extract_beat_spoken(beat: dict[str, Any]) -> str:
    return str(
        beat.get("tts_text")
        or beat.get("narration")
        or beat.get("display_text")
        or beat.get("text")
        or ""
    ).strip()


def _extract_beat_visual(beat: dict[str, Any]) -> str:
    return str(beat.get("visual_prompt") or beat.get("prompt") or "").strip()


def _register_series_entry(
    plans: dict[str, dict[str, Any]],
    ep_lookup: dict[str, dict[str, Any]],
    *,
    channel_id: str,
    series_id: str,
    series_title: str,
    historical_span: str,
    episodes: list[Any],
    plan_file: str,
    from_master_plan: bool,
) -> None:
    sid = str(series_id or "").strip()
    if not sid:
        return
    clean_cid = str(channel_id or "").strip()
    clean_title = str(series_title or sid).strip()
    norm_eps: list[dict[str, Any]] = []
    valid_eps = [ep for ep in episodes if isinstance(ep, dict)]
    total = len(valid_eps)

    for idx, ep in enumerate(valid_eps, start=1):
        ejob = str(ep.get("job_slug") or ep.get("job_id") or "").strip()
        eorder = int(ep.get("series_order") or idx)
        ecode = str(ep.get("episode_code") or f"E{eorder:02d}").strip()
        etitle = str(ep.get("youtube_title") or ep.get("title") or ejob or ecode).strip()
        norm_eps.append({
            "episode_code": ecode,
            "series_order": eorder,
            "series_total": total,
            "job_id": ejob,
            "youtube_title": etitle,
        })
        if ejob:
            ep_lookup[ejob] = {
                "series_id": sid,
                "series_title": clean_title,
                "series_order": eorder,
                "series_total": total,
            }

    plans[sid] = {
        "series_id": sid,
        "series_title": clean_title,
        "channel_id": clean_cid,
        "historical_span": str(historical_span or "").strip(),
        "plan_file": plan_file,
        "from_master_plan": from_master_plan,
        "episodes": norm_eps,
    }


def _load_series_catalog(
    channels_dir: Path,
    runs_dir: Path,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Load Series blueprints from `channels_dir/*/multi_series_*.json`, `series_plans/`, and `runs_dir/`."""
    plans: dict[str, dict[str, Any]] = {}
    ep_lookup: dict[str, dict[str, Any]] = {}

    sources: list[tuple[Path, bool]] = []
    if Path(channels_dir).is_dir():
        for p in sorted(Path(channels_dir).glob("*/multi_series_*.json")):
            sources.append((p, True))
        for p in sorted(Path(channels_dir).glob("*/series_plans/*.json")):
            sources.append((p, False))
    if Path(runs_dir).is_dir():
        for p in sorted(Path(runs_dir).glob("*/series_plan.json")):
            sources.append((p, False))

    for src_path, is_master in sources:
        if not src_path.is_file():
            continue
        try:
            data = json.loads(src_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue

        top_cid = str(data.get("channel_id") or "").strip()
        if not top_cid and src_path.parent.parent != Path(runs_dir) and src_path.parent.name != "series_plans":
            top_cid = src_path.parent.name
        elif not top_cid and src_path.parent.name == "series_plans":
            top_cid = src_path.parent.parent.name

        if isinstance(data.get("series"), list):
            for s_obj in data["series"]:
                if not isinstance(s_obj, dict):
                    continue
                _register_series_entry(
                    plans,
                    ep_lookup,
                    channel_id=str(s_obj.get("channel_id") or top_cid),
                    series_id=str(s_obj.get("series_id") or ""),
                    series_title=str(s_obj.get("series_title") or ""),
                    historical_span=str(s_obj.get("historical_span") or ""),
                    episodes=list(s_obj.get("episodes") or []),
                    plan_file=str(src_path.resolve()),
                    from_master_plan=is_master,
                )
        elif isinstance(data.get("episodes"), list) and data.get("series_id"):
            _register_series_entry(
                plans,
                ep_lookup,
                channel_id=top_cid,
                series_id=str(data.get("series_id") or ""),
                series_title=str(data.get("series_title") or ""),
                historical_span=str(data.get("historical_span") or ""),
                episodes=list(data.get("episodes") or []),
                plan_file=str(src_path.resolve()),
                from_master_plan=is_master,
            )

    return plans, ep_lookup


def _extract_static_spec_fields(spec_path: Path) -> dict[str, Any] | None:
    resolved_key = str(spec_path.resolve())
    try:
        st = spec_path.stat()
        sig_mtime, sig_size = int(st.st_mtime_ns), int(st.st_size)
    except OSError:
        return None

    with _SPEC_CACHE_LOCK:
        cached = _SPEC_PARSE_CACHE.get(resolved_key)
        if cached and cached[0] == sig_mtime and cached[1] == sig_size:
            return cached[2]

    try:
        data = json.loads(spec_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None

    beats_raw = data.get("beats") or data.get("scenes")
    if not isinstance(beats_raw, list) or not beats_raw:
        return None

    job_id = str(data.get("job_id") or spec_path.parent.name).strip()
    raw_cid = str(data.get("channel_id") or data.get("channel_slug") or "").strip()
    if raw_cid:
        try:
            cid = resolve_canonical_channel_id(raw_cid)
        except Exception:
            cid = raw_cid.replace("-", "_")
    else:
        cid = "su_ke_lai" if "su_ke_lai" in job_id else ""

    engine_type, format_label = _detect_engine_type(data, beats_raw)
    title = str(data.get("youtube_title") or data.get("title") or job_id).strip()
    first_beat = beats_raw[0] if isinstance(beats_raw[0], dict) else {}
    hook_preview = _strip_pause_tags(_extract_beat_spoken(first_beat))[:140]
    est_dur = float(
        data.get("est_total_duration_sec")
        or data.get("total_duration_sec")
        or sum(float(b.get("duration_sec") or b.get("duration") or 0.0) for b in beats_raw if isinstance(b, dict))
    )

    fmt_prof = str(data.get("format_profile") or ("short_9x16" if engine_type != "long_dual" else "long_16x9"))
    spec_ver = str(data.get("spec_version") or data.get("schema_version") or "").strip()
    viral_v7 = (
        bool(data.get("viral_v7"))
        or str(data.get("viral_protocol") or "") == "su_ke_lai_viral_v7_model_twin"
        or fmt_prof == "v7_model_twin_short"
        or spec_ver == "7.0"
    )
    v7_badge = "V7 MODEL-TWIN" if viral_v7 else ("V6 PRESTIGE" if spec_ver == "6.0" else ("V5 CINEMA" if data.get("cinematic_v5") else ""))
    hud_count = len(data.get("hud_stamps") or []) if isinstance(data.get("hud_stamps"), list) else 0
    cast_count = len(data.get("cast_roster") or []) if isinstance(data.get("cast_roster"), list) else 0

    static_info = {
        "job_id": job_id,
        "cid": cid,
        "data_channel_name": str(data.get("channel_name") or "").strip(),
        "language": str(data.get("language") or ("en" if cid.startswith("en_") else "vi")).strip().lower(),
        "twin_cid": str(data.get("twin_channel_id") or get_twin_channel_id(cid) if cid else "").strip(),
        "engine_type": engine_type,
        "format_label": format_label,
        "format_profile": fmt_prof,
        "spec_version": "7.0" if viral_v7 and not spec_ver else spec_ver,
        "viral_v7": viral_v7,
        "v7_badge": v7_badge,
        "hud_count": hud_count,
        "cast_count": cast_count,
        "title": title,
        "hook_preview": hook_preview,
        "est_dur": round(est_dur, 1),
        "beats_count": len(beats_raw),
        "data_series_id": str(data.get("series_id") or "").strip(),
        "data_series_title": str(data.get("series_title") or "").strip(),
        "data_series_order": int(data.get("series_order") or 0),
        "data_series_total": int(data.get("series_total") or 0),
        "thumbnail_text": _extract_thumbnail_text(data),
        "pinned_comment": _extract_pinned_comment(data),
        "updated_ts": int(sig_mtime // 1_000_000_000),
    }

    with _SPEC_CACHE_LOCK:
        if len(_SPEC_PARSE_CACHE) >= _MAX_SPEC_CACHE_ENTRIES:
            _SPEC_PARSE_CACHE.clear()
        _SPEC_PARSE_CACHE[resolved_key] = (sig_mtime, sig_size, static_info)
    return static_info


def _build_spec_summary(
    spec_path: Path,
    *,
    runs_dir: Path,
    video_dir: Path,
    runner_snapshot: dict[str, Any] | None = None,
    channel_meta: dict[str, dict[str, Any]] | None = None,
    ep_lookup: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    static_info = _extract_static_spec_fields(spec_path)
    if not static_info:
        return None

    job_id = static_info["job_id"]
    cid = static_info["cid"]
    meta_entry = (channel_meta or {}).get(cid, {})
    channel_name = static_info["data_channel_name"] or str(meta_entry.get("channel_name") or cid or "Video Pilot").strip()

    spec_id = _make_spec_id(spec_path, runs_dir, video_dir)
    mp4_path = find_rendered_mp4(spec_path.parent, Path(video_dir) / job_id, job_id=job_id)
    mp4_relpath = ""
    if mp4_path and _is_within(mp4_path, video_dir):
        mp4_relpath = mp4_path.resolve().relative_to(Path(video_dir).resolve()).as_posix()

    runner = runner_snapshot or {}
    active_id = str(runner.get("active_spec_id") or "")
    queued_ids = set(runner.get("queued_spec_ids") or [])
    failed_map = runner.get("failed_errors") or {}

    if spec_id == active_id:
        prod_status = "RUNNING"
    elif spec_id in queued_ids:
        prod_status = "QUEUED"
    elif mp4_path is not None:
        prod_status = "RENDERED"
    elif spec_id in failed_map:
        prod_status = "FAILED"
    else:
        prod_status = "READY"

    ep_m = EP_NUM_RE.search(job_id) or EP_NUM_RE.search(spec_path.name)
    ep_num = int(ep_m.group(1)) if ep_m else 0
    plan_ep = (ep_lookup or {}).get(job_id, {})
    series_id = static_info["data_series_id"] or str(plan_ep.get("series_id") or "").strip()
    series_title = static_info["data_series_title"] or str(plan_ep.get("series_title") or "").strip()
    series_order = static_info["data_series_order"] or int(plan_ep.get("series_order") or 0)
    series_total = static_info["data_series_total"] or int(plan_ep.get("series_total") or 0)

    frames_done = 0
    clips_done = 0
    for cand_dir in (spec_path.parent, Path(video_dir) / job_id):
        if not cand_dir.is_dir():
            continue
        f_dir = cand_dir / "frames"
        if f_dir.is_dir():
            frames_done = max(frames_done, sum(1 for _ in f_dir.glob("beat_*.png")))
        for c_rel in ("clips", "_work_short/flow_video/clips"):
            c_dir = cand_dir / c_rel
            if c_dir.is_dir():
                clips_done = max(clips_done, sum(1 for _ in c_dir.glob("clip_*.mp4")))

    return {
        "spec_id": spec_id,
        "spec_path": str(spec_path.resolve()),
        "job_id": job_id,
        "channel_id": cid,
        "channel_name": channel_name,
        "language": static_info["language"],
        "twin_channel_id": static_info["twin_cid"],
        "title": static_info["title"],
        "series_id": series_id,
        "series_title": series_title,
        "series_order": series_order,
        "series_total": series_total,
        "thumbnail_text": static_info["thumbnail_text"],
        "pinned_comment": static_info["pinned_comment"],
        "engine_type": static_info["engine_type"],
        "format_label": static_info["format_label"],
        "format_profile": static_info["format_profile"],
        "spec_version": static_info["spec_version"],
        "viral_v7": static_info["viral_v7"],
        "v7_badge": static_info["v7_badge"],
        "hud_count": static_info["hud_count"],
        "cast_count": static_info["cast_count"],
        "frames_done": frames_done,
        "clips_done": clips_done,
        "beats_count": static_info["beats_count"],
        "est_duration_sec": static_info["est_dur"],
        "hook_preview": static_info["hook_preview"],
        "prod_status": prod_status,
        "last_error": str(failed_map.get(spec_id) or ""),
        "mp4_path": str(mp4_path) if mp4_path else "",
        "mp4_relpath": mp4_relpath,
        "episode_num": ep_num,
        "updated_at_ts": static_info["updated_ts"],
    }


def _build_series_groups(
    all_items: list[dict[str, Any]],
    plans: dict[str, dict[str, Any]],
    ch_meta: dict[str, dict[str, Any]],
    channel_filter: str = "",
) -> list[dict[str, Any]]:
    items_by_series: dict[str, list[dict[str, Any]]] = {}
    for it in all_items:
        sid = str(it.get("series_id") or "").strip()
        if sid:
            items_by_series.setdefault(sid, []).append(it)

    want_ch = channel_filter.strip()
    groups: list[dict[str, Any]] = []
    for sid in sorted(set(plans) | set(items_by_series)):
        plan = plans.get(sid) or {}
        drafted = sorted(
            items_by_series.get(sid) or [],
            key=lambda x: (int(x.get("series_order") or 999), int(x.get("episode_num") or 999), x["job_id"]),
        )
        cid = str(plan.get("channel_id") or (drafted[0]["channel_id"] if drafted else "")).strip()
        if want_ch and want_ch != "ALL" and cid != want_ch:
            continue

        stitle = str(plan.get("series_title") or (drafted[0]["series_title"] if drafted else sid)).strip()
        cname = str(
            (ch_meta.get(cid) or {}).get("channel_name")
            or (drafted[0]["channel_name"] if drafted else "")
            or cid
        ).strip()
        plan_eps = list(plan.get("episodes") or [])
        drafted_jobs = {d["job_id"] for d in drafted}
        drafted_orders = {int(d.get("series_order") or 0) for d in drafted if int(d.get("series_order") or 0) > 0}
        missing_eps = [
            {
                "episode_code": ep["episode_code"],
                "series_order": ep["series_order"],
                "title": ep["youtube_title"],
                "job_id": ep["job_id"],
            }
            for ep in plan_eps
            if ep["job_id"] not in drafted_jobs and int(ep.get("series_order") or 0) not in drafted_orders
        ]

        max_declared = max([int(d.get("series_total") or 0) for d in drafted] + [0])
        total_planned = max(len(plan_eps), len(drafted), max_declared)
        ready_items = [d for d in drafted if d["prod_status"] in ("READY", "FAILED")]
        rendered_items = [d for d in drafted if d["prod_status"] == "RENDERED"]
        running_items = [d for d in drafted if d["prod_status"] in ("RUNNING", "QUEUED")]

        groups.append({
            "series_id": sid,
            "series_title": stitle,
            "channel_id": cid,
            "channel_name": cname,
            "historical_span": str(plan.get("historical_span") or ""),
            "from_master_plan": bool(plan.get("from_master_plan", False)),
            "total_planned": total_planned,
            "drafted_count": len(drafted),
            "ready_count": len(ready_items),
            "rendered_count": len(rendered_items),
            "running_count": len(running_items),
            "missing_spec_count": len(missing_eps),
            "ready_spec_ids": [d["spec_id"] for d in ready_items],
            "all_spec_ids": [d["spec_id"] for d in drafted],
            "missing_episodes": missing_eps,
        })

    groups.sort(
        key=lambda g: (
            0 if g["ready_count"] > 0 else (1 if g["missing_spec_count"] > 0 else 2),
            -g["ready_count"],
            -g["missing_spec_count"],
            g["series_id"],
        )
    )
    return groups


def discover_specs(
    *,
    runs_dir: Path = DEFAULT_RUNS_DIR,
    video_dir: Path = DEFAULT_VIDEO_DIR,
    channels_dir: Path | None = None,
    channel_filter: str = "",
    status_filter: str = "",
    series_filter: str = "",
    runner_snapshot: dict[str, Any] | None = None,
    channel_map_path: Path = DEFAULT_CHANNEL_MAP_PATH,
) -> dict[str, Any]:
    """Scan `runs_dir` and `video_dir` for all valid drafted specs and return Series-grouped queue."""
    eff_channels_dir = Path(channels_dir) if channels_dir is not None else DEFAULT_CHANNELS_DIR
    ch_meta = _load_channel_meta_map(channel_map_path)
    plans, ep_lookup = _load_series_catalog(eff_channels_dir, Path(runs_dir))

    candidates: list[Path] = []
    for base in (Path(video_dir), Path(runs_dir)):
        if not base.is_dir():
            continue
        for p in base.glob("*/*spec*.json"):
            if not p.is_file():
                continue
            parent_nm = p.parent.name
            fn_low = p.name.lower()
            if parent_nm.startswith((".", "_")):
                continue
            if p.name in IGNORE_FILENAMES or fn_low.endswith("_backup.json") or fn_low.startswith("raw_"):
                continue
            candidates.append(p)

    by_job: dict[str, dict[str, Any]] = {}
    for cand in candidates:
        summary = _build_spec_summary(
            cand,
            runs_dir=Path(runs_dir),
            video_dir=Path(video_dir),
            runner_snapshot=runner_snapshot,
            channel_meta=ch_meta,
            ep_lookup=ep_lookup,
        )
        if not summary:
            continue
        jid = summary["job_id"]
        prev = by_job.get(jid)
        if prev is None:
            by_job[jid] = summary
            continue
        prev_score = (2 if prev["mp4_path"] else 0) + (1 if prev["spec_id"].startswith("video:") else 0)
        new_score = (2 if summary["mp4_path"] else 0) + (1 if summary["spec_id"].startswith("video:") else 0)
        if new_score > prev_score or (new_score == prev_score and summary["updated_at_ts"] > prev["updated_at_ts"]):
            by_job[jid] = summary

    all_items = list(by_job.values())
    counts = {
        "ready": sum(1 for x in all_items if x["prod_status"] == "READY"),
        "running": sum(1 for x in all_items if x["prod_status"] in ("RUNNING", "QUEUED")),
        "rendered": sum(1 for x in all_items if x["prod_status"] == "RENDERED"),
        "failed": sum(1 for x in all_items if x["prod_status"] == "FAILED"),
    }

    want_ch = channel_filter.strip()
    want_st = status_filter.strip().upper()
    want_ser = series_filter.strip()
    filtered = [
        x
        for x in all_items
        if (not want_ch or want_ch == "ALL" or x["channel_id"] == want_ch)
        and (
            not want_st
            or want_st == "ALL"
            or (want_st == "RUNNING" and x["prod_status"] in ("RUNNING", "QUEUED"))
            or x["prod_status"] == want_st
        )
        and (
            not want_ser
            or want_ser == "ALL"
            or (want_ser == "STANDALONE" and not x["series_id"])
            or x["series_id"] == want_ser
        )
    ]

    if want_ser and want_ser not in ("ALL", "STANDALONE"):
        filtered.sort(
            key=lambda x: (
                int(x.get("series_order") or 999),
                int(x.get("episode_num") or 999),
                x["job_id"],
            )
        )
    else:
        filtered.sort(
            key=lambda x: (
                _STATUS_SORT_ORDER.get(x["prod_status"], 9),
                -int(x["episode_num"]),
                -int(x["updated_at_ts"]),
                x["job_id"],
            )
        )

    series_groups = _build_series_groups(all_items, plans, ch_meta, channel_filter=want_ch)
    return {
        "status": "ok",
        "total": len(all_items),
        "filtered_count": len(filtered),
        "counts": counts,
        "series_groups": series_groups,
        "specs": filtered,
    }


def get_spec_detail(
    spec_id: str,
    *,
    runs_dir: Path = DEFAULT_RUNS_DIR,
    video_dir: Path = DEFAULT_VIDEO_DIR,
) -> dict[str, Any]:
    """Return editable metadata and beat rows for a single spec."""
    spec_path = resolve_spec_path(spec_id, runs_dir=runs_dir, video_dir=video_dir)
    data = json.loads(spec_path.read_text(encoding="utf-8"))
    summary = _build_spec_summary(spec_path, runs_dir=Path(runs_dir), video_dir=Path(video_dir))
    beats_raw = data.get("beats") or data.get("scenes") or []
    beats_out: list[dict[str, Any]] = []
    for idx, b in enumerate(beats_raw):
        if not isinstance(b, dict):
            continue
        beats_out.append({
            "index": idx,
            "beat_id": str(b.get("beat_id") or b.get("id") or f"B{idx:02d}"),
            "role": str(b.get("beat_role") or b.get("role") or f"act_{b.get('act', '')}").strip("_"),
            "duration_sec": round(float(b.get("duration_sec") or b.get("duration") or 0.0), 2),
            "spoken_text": _extract_beat_spoken(b),
            "visual_prompt": _extract_beat_visual(b),
        })

    warnings = validate_v4_short_spec(data) if (summary and summary["engine_type"] == "short_v4") else []
    return {
        "status": "ok",
        "summary": summary,
        "title": _build_title_value(data),
        "thumbnail_text": _extract_thumbnail_text(data),
        "pinned_comment": _extract_pinned_comment(data),
        "beats": beats_out,
        "v4_warnings": warnings,
    }


def _build_title_value(data: dict[str, Any]) -> str:
    return str(data.get("youtube_title") or data.get("title") or data.get("job_id") or "").strip()


def save_spec_edits(
    payload: dict[str, Any],
    *,
    runs_dir: Path = DEFAULT_RUNS_DIR,
    video_dir: Path = DEFAULT_VIDEO_DIR,
) -> dict[str, Any]:
    """Persist title, thumbnail headline, pinned comment, and beat lines back to spec JSON."""
    spec_id = str(payload.get("spec_id") or payload.get("spec_path") or "").strip()
    spec_path = resolve_spec_path(spec_id, runs_dir=runs_dir, video_dir=video_dir)
    data = json.loads(spec_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Invalid spec JSON object")

    if "title" in payload:
        new_title = str(payload.get("title") or "").strip()
        if new_title:
            data["youtube_title"] = new_title
            if "title" in data:
                data["title"] = new_title

    if "thumbnail_text" in payload:
        new_thumb = str(payload.get("thumbnail_text") or "").strip()
        data["thumbnail_text"] = new_thumb
        if isinstance(data.get("thumbnail_spec"), dict):
            if "text_prompt" in data["thumbnail_spec"] or new_thumb:
                data["thumbnail_spec"]["text_prompt"] = new_thumb
            if "allowed_text" in data["thumbnail_spec"]:
                data["thumbnail_spec"]["allowed_text"] = new_thumb

    if "pinned_comment" in payload:
        new_pin = str(payload.get("pinned_comment") or "").strip()
        if "pinned_comment" in data or not isinstance(data.get("publish_metadata"), dict):
            data["pinned_comment"] = new_pin
        if isinstance(data.get("publish_metadata"), dict):
            data["publish_metadata"]["pinned_comment_vi"] = new_pin
        if isinstance(data.get("cta_plan"), dict) and "pinned_comment" in data["cta_plan"]:
            data["cta_plan"]["pinned_comment"] = new_pin

    edits = payload.get("beats")
    target_list = data.get("beats") if isinstance(data.get("beats"), list) else data.get("scenes")
    if isinstance(edits, list) and isinstance(target_list, list):
        for item in edits:
            if not isinstance(item, dict):
                continue
            idx = item.get("index")
            if not isinstance(idx, int) or idx < 0 or idx >= len(target_list):
                continue
            b = target_list[idx]
            if not isinstance(b, dict):
                continue
            if "spoken_text" in item:
                spoken = str(item.get("spoken_text") or "").strip()
                if "tts_text" in b or "display_text" in b:
                    b["tts_text"] = spoken
                    b["display_text"] = _strip_pause_tags(spoken)
                    if "narration" in b:
                        b["narration"] = b["display_text"]
                else:
                    b["narration"] = spoken
            if "visual_prompt" in item:
                vp = str(item.get("visual_prompt") or "").strip()
                if "visual_prompt" in b:
                    b["visual_prompt"] = vp
                if "prompt" in b or "visual_prompt" not in b:
                    b["prompt"] = vp

    tmp = spec_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(spec_path)
    invalidate_spec_cache(spec_path)

    summary = _build_spec_summary(spec_path, runs_dir=Path(runs_dir), video_dir=Path(video_dir))
    warnings = validate_v4_short_spec(data) if (summary and summary["engine_type"] == "short_v4") else []
    return {
        "status": "ok",
        "summary": summary,
        "v4_warnings": warnings,
    }


def scaffold_series_specs(
    payload: dict[str, Any],
    *,
    runs_dir: Path = DEFAULT_RUNS_DIR,
    channels_dir: Path | None = None,
) -> dict[str, Any]:
    """Scaffold 2..15 linked episode specs under a cohesive Series blueprint."""
    channel_id = resolve_canonical_channel_id(str(payload.get("channel_id") or "su_ke_lai").strip())
    series_title = str(payload.get("series_title") or "").strip()
    if not series_title:
        raise ValueError("Vui lòng nhập Tên Bộ Series!")

    raw_eps = payload.get("episode_titles") if payload.get("episode_titles") is not None else payload.get("episodes")
    if isinstance(raw_eps, str):
        ep_titles = [ln.strip(" -\t\r") for ln in raw_eps.splitlines() if ln.strip(" -\t\r")]
    elif isinstance(raw_eps, list):
        ep_titles = [str(x).strip() for x in raw_eps if str(x).strip()]
    else:
        ep_titles = []

    if len(ep_titles) < 2 or len(ep_titles) > 15:
        raise ValueError("Mỗi Bộ Series cần từ 2 đến 15 tên tập (khuyên dùng 3–5 tập)!")

    fmt = str(payload.get("format_profile") or "serialized_detail_short").strip()
    if fmt not in ("serialized_detail_short", "viral_fast_loop_short"):
        fmt = "serialized_detail_short"

    series_id = str(payload.get("series_id") or f"{channel_id}_{_slugify_ascii(series_title)}").strip()
    prefix = "en" if channel_id.startswith("en_") else "vn"
    total = len(ep_titles)
    eff_runs = Path(runs_dir)
    eff_channels = Path(channels_dir) if channels_dir is not None else DEFAULT_CHANNELS_DIR

    plan_episodes: list[dict[str, Any]] = []
    created_specs: list[dict[str, Any]] = []
    for idx, title in enumerate(ep_titles, start=1):
        job_id = f"{prefix}_{channel_id}_{_slugify_ascii(series_title)[:18]}_s{idx:02d}_{_slugify_ascii(title)[:16]}"
        spec = build_v4_short_spec_scaffold(
            channel_id=channel_id,
            topic_title=title,
            format_profile=fmt,
            job_id=job_id,
            series_id=series_id,
            series_title=series_title,
            series_order=idx,
            series_total=total,
        )
        spec_path = eff_runs / job_id / "short_spec.json"
        spec_path.parent.mkdir(parents=True, exist_ok=True)
        spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        spec_id = f"runs:{job_id}/short_spec.json"
        plan_episodes.append({
            "episode_code": f"S{idx:02d}",
            "series_order": idx,
            "job_id": job_id,
            "youtube_title": spec["youtube_title"],
        })
        created_specs.append({
            "spec_id": spec_id,
            "job_id": job_id,
            "title": spec["youtube_title"],
            "spec_path": str(spec_path),
            "series_order": idx,
        })

    plan_obj = {
        "schema_version": "5.0",
        "channel_id": channel_id,
        "series_id": series_id,
        "series_title": series_title,
        "episode_count": total,
        "format_profile": fmt,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "episodes": plan_episodes,
    }
    run_plan_path = eff_runs / series_id / "series_plan.json"
    run_plan_path.parent.mkdir(parents=True, exist_ok=True)
    run_plan_path.write_text(json.dumps(plan_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    ch_plan_dir = eff_channels / channel_id / "series_plans"
    if eff_channels.is_dir():
        ch_plan_dir.mkdir(parents=True, exist_ok=True)
        (ch_plan_dir / f"{series_id}.json").write_text(
            json.dumps(plan_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    return {
        "status": "ok",
        "channel_id": channel_id,
        "series_id": series_id,
        "series_title": series_title,
        "count": total,
        "plan_path": str(run_plan_path),
        "spec_ids": [s["spec_id"] for s in created_specs],
        "specs": created_specs,
    }


def delete_draft_specs(
    spec_ids: list[str],
    *,
    runs_dir: Path = DEFAULT_RUNS_DIR,
    video_dir: Path = DEFAULT_VIDEO_DIR,
    archive_dir: Path | None = None,
) -> dict[str, Any]:
    """Safely archive unrendered draft specs while refusing to delete any spec that has an MP4."""
    clean_ids = [str(s).strip() for s in spec_ids if str(s).strip()]
    if not clean_ids:
        raise ValueError("Chưa chọn kịch bản nháp nào để xóa.")

    eff_runs = Path(runs_dir).resolve()
    eff_video = Path(video_dir).resolve()
    eff_archive = Path(archive_dir) if archive_dir is not None else DEFAULT_ARCHIVE_DIR

    resolved: list[tuple[str, Path, str]] = []
    for sid in clean_ids:
        spec_path = resolve_spec_path(sid, runs_dir=eff_runs, video_dir=eff_video)
        job_id = spec_path.parent.name
        try:
            data = json.loads(spec_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("job_id"):
                job_id = str(data["job_id"]).strip()
        except Exception:
            pass
        mp4 = find_rendered_mp4(spec_path.parent, eff_video / job_id, job_id=job_id)
        if mp4 is not None:
            raise ValueError(f"Không thể xóa tập đã có video MP4 hoàn chỉnh: {job_id}")
        resolved.append((sid, spec_path, job_id))

    eff_archive.mkdir(parents=True, exist_ok=True)
    ts = int(time.time())
    deleted: list[str] = []
    archived_paths: list[str] = []
    for sid, spec_path, job_id in resolved:
        parent = spec_path.parent
        dst = eff_archive / f"{ts}_{job_id}_{spec_path.name}"
        shutil.move(str(spec_path), str(dst))
        try:
            if parent != eff_runs and parent != eff_video and not any(parent.iterdir()):
                parent.rmdir()
        except OSError:
            pass
        deleted.append(sid)
        archived_paths.append(str(dst))

    return {
        "status": "ok",
        "deleted": deleted,
        "archived_to": archived_paths,
        "count": len(deleted),
    }


def _classify_log_stage(line: str, current_stage: str) -> str:
    low = line.lower()
    if any(tok in low for tok in ("resource_guard", "waiting for active flow", "đang chờ tiến trình")):
        return "🛡️ Đang chờ tác vụ Flow khác hoàn tất để bảo vệ RAM/GPU..."
    if any(
        tok in low
        for tok in (
            "studio_stage 3/3",
            "render_single_pass",
            "nvenc",
            "colab_render",
            "ffmpeg",
            "concat",
            "final_short_2k",
        )
    ):
        return "⚡ Bước 3/3: Đang ghép MP4 2K trên Colab T4..."
    if any(
        tok in low
        for tok in (
            "studio_stage 2/3",
            "stage_b",
            "flow_stage_b",
            "flow_video",
            "veo_",
            "omni_1_2",
            "macaron_cookie",
        )
    ):
        return "🎬 Bước 2/3: Đang dựng chuyển động video Flow..."
    if any(
        tok in low
        for tok in (
            "studio_stage 1/3",
            "audio",
            "omnivoice",
            "stage_a",
            "flow_stage_a",
            "beluga",
            "processgroupmanager",
            "[worker-",
            "short_beat_",
            "rescued staged",
        )
    ):
        return "🎙️ Bước 1/3: Đang tạo giọng đọc Colab T4 & ảnh gốc Flow..."
    return current_stage


class StudioProductionRunner:
    """Thread-safe sequential background job runner for Studio V5 Web production."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._queue: deque[dict[str, Any]] = deque()
        self._worker: threading.Thread | None = None
        self._active_proc: subprocess.Popen[str] | None = None
        self._active_job: dict[str, Any] | None = None
        self._stop_requested = False
        self._log_tail: deque[str] = deque(maxlen=40)
        self._history: deque[dict[str, Any]] = deque(maxlen=15)
        self._failed_errors: dict[str, str] = {}

    def _python_bin(self) -> str:
        venv_py = REPO_ROOT / "sys" / ".venv" / "bin" / "python"
        return str(venv_py) if venv_py.is_file() else sys.executable

    def _build_command(self, summary: dict[str, Any], visual_mode: str, prep_only: bool) -> list[str]:
        py = self._python_bin()
        spec_path = summary["spec_path"]
        engine_type = summary["engine_type"]
        if engine_type == "short_v4":
            cmd = [
                py,
                str(SYS_DIR / "tools" / "produce_serialized_short.py"),
                "--spec",
                spec_path,
                "--visual-mode",
                visual_mode or "hybrid_2k",
                "--render-mode",
                "single_pass",
            ]
            if prep_only:
                cmd.append("--prep-only")
            return cmd

        fmt = "short_9x16" if engine_type == "short_dual" else "long_16x9"
        cmd = [
            py,
            str(SYS_DIR / "tools" / "produce_vn_dual_mode.py"),
            "--spec",
            spec_path,
            "--channel",
            str(summary["channel_id"] or "su_ke_lai").replace("_", "-"),
            "--job-id",
            summary["job_id"],
            "--format",
            fmt,
        ]
        if prep_only:
            cmd.append("--dry-run")
        return cmd

    def enqueue(
        self,
        spec_ids: list[str],
        *,
        runs_dir: Path = DEFAULT_RUNS_DIR,
        video_dir: Path = DEFAULT_VIDEO_DIR,
        visual_mode: str = "hybrid_2k",
        prep_only: bool = False,
    ) -> dict[str, Any]:
        """Validate and enqueue 1 or more spec IDs for safe sequential production."""
        if not spec_ids:
            raise ValueError("Vui lòng tick chọn ít nhất 1 kịch bản để sản xuất!")

        added: list[dict[str, Any]] = []
        with self._lock:
            existing_ids = {j["spec_id"] for j in self._queue}
            if self._active_job:
                existing_ids.add(self._active_job["spec_id"])

            for sid in spec_ids:
                spec_path = resolve_spec_path(sid, runs_dir=runs_dir, video_dir=video_dir)
                summary = _build_spec_summary(spec_path, runs_dir=Path(runs_dir), video_dir=Path(video_dir))
                if not summary:
                    raise ValueError(f"Spec không hợp lệ (thiếu beats): {sid}")
                canon_sid = summary["spec_id"]
                self._failed_errors.pop(canon_sid, None)
                if canon_sid in existing_ids:
                    continue
                item = {
                    "spec_id": canon_sid,
                    "job_id": summary["job_id"],
                    "title": summary["title"],
                    "channel_id": summary["channel_id"],
                    "channel_name": summary["channel_name"],
                    "visual_mode": visual_mode,
                    "prep_only": bool(prep_only),
                    "runs_dir": Path(runs_dir),
                    "video_dir": Path(video_dir),
                    "summary": summary,
                }
                self._queue.append(item)
                existing_ids.add(canon_sid)
                added.append({"spec_id": canon_sid, "job_id": summary["job_id"], "title": summary["title"]})

            self._stop_requested = False
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._worker_loop, name="vp-studio-runner", daemon=True)
                self._worker.start()

        return {
            "status": "ok",
            "added": added,
            "runner": self.get_status(),
        }

    def cancel(self, *, stop_active: bool = True) -> dict[str, Any]:
        """Clear pending queue items and optionally terminate the currently running job."""
        proc_to_stop: subprocess.Popen[str] | None = None
        with self._lock:
            self._queue.clear()
            self._stop_requested = bool(stop_active)
            if stop_active:
                proc_to_stop = self._active_proc

        if proc_to_stop is not None and proc_to_stop.poll() is None:
            try:
                pgid = os.getpgid(proc_to_stop.pid)
                os.killpg(pgid, signal.SIGTERM)
                try:
                    proc_to_stop.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    os.killpg(pgid, signal.SIGKILL)
            except Exception as exc:
                logger.warning("Failed terminating active studio job group: %s", exc)
            try:
                from flow_cdp import stop_all_profiles

                stop_all_profiles(force_all=False)
            except Exception:
                pass

        return {"status": "ok", "runner": self.get_status()}

    def _sync_finished_outputs(self, job: dict[str, Any]) -> None:
        """Copy rendered artifacts to `video_dir/<job_id>/` and register in review queue."""
        if job["prep_only"]:
            return
        summary = job["summary"]
        spec_path = Path(summary["spec_path"])
        job_id = summary["job_id"]
        target_dir = Path(job["video_dir"]) / job_id
        mp4 = find_rendered_mp4(spec_path.parent, target_dir, job_id=job_id)
        if mp4 and not _is_within(mp4, job["video_dir"]):
            target_dir.mkdir(parents=True, exist_ok=True)
            dst_mp4 = target_dir / mp4.name
            if not dst_mp4.exists():
                shutil.copy2(mp4, dst_mp4)
            for pattern in ("*.srt", "thumbnail*.png", "thumbnail*.jpg"):
                for extra in spec_path.parent.glob(pattern):
                    dst_extra = target_dir / extra.name
                    if extra.is_file() and not dst_extra.exists():
                        shutil.copy2(extra, dst_extra)
            mp4 = dst_mp4

        if mp4 and mp4.is_file() and str(job["video_dir"].resolve()) == str(DEFAULT_VIDEO_DIR.resolve()):
            try:
                review_queue_manager.register_video_for_review(
                    job_id=job_id,
                    channel_id=summary["channel_id"],
                    channel_name=summary["channel_name"],
                    format_profile=summary["format_profile"],
                    title=summary["title"],
                    mp4_path=str(mp4),
                    duration_sec=float(summary["est_duration_sec"] or 0.0),
                )
            except Exception as exc:
                logger.warning("Could not register finished job %s in review queue: %s", job_id, exc)

    def _worker_loop(self) -> None:
        while True:
            with self._lock:
                if not self._queue:
                    self._active_job = None
                    self._active_proc = None
                    return
                job = self._queue.popleft()
                started = time.time()
                self._active_job = {
                    "spec_id": job["spec_id"],
                    "job_id": job["job_id"],
                    "title": job["title"],
                    "channel_id": job["channel_id"],
                    "channel_name": job["channel_name"],
                    "prep_only": job["prep_only"],
                    "stage_label": "🧪 Đang kiểm tra nhanh kịch bản..."
                    if job["prep_only"]
                    else "🚀 Đang khởi động tiến trình sản xuất...",
                    "started_at": started,
                }
                self._log_tail.clear()

            log_dir = Path(job["runs_dir"]) / "_studio_jobs"
            log_dir.mkdir(parents=True, exist_ok=True)
            log_path = log_dir / f"{job['job_id']}.log"
            cmd = self._build_command(job["summary"], job["visual_mode"], job["prep_only"])
            rc = 1
            err_msg = ""

            try:
                child_env = {**os.environ, "PYTHONUNBUFFERED": "1", "MALLOC_ARENA_MAX": "2"}
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(REPO_ROOT),
                    env=child_env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    start_new_session=True,
                )
                try:
                    Path(f"/proc/{proc.pid}/oom_score_adj").write_text("300\n", encoding="utf-8")
                except OSError:
                    pass
                try:
                    if hasattr(os, "setpriority") and hasattr(os, "PRIO_PROCESS"):
                        os.setpriority(os.PRIO_PROCESS, proc.pid, 5)
                except OSError:
                    pass
                with self._lock:
                    self._active_proc = proc

                with open(log_path, "w", encoding="utf-8") as lf:
                    if proc.stdout is not None:
                        for raw_line in proc.stdout:
                            line = raw_line.rstrip("\r\n")
                            lf.write(raw_line)
                            lf.flush()
                            with self._lock:
                                self._log_tail.append(line)
                                if self._active_job:
                                    self._active_job["stage_label"] = _classify_log_stage(
                                        line, self._active_job["stage_label"]
                                    )
                rc = proc.wait()
                if rc == 0:
                    self._sync_finished_outputs(job)
                else:
                    with self._lock:
                        err_msg = (
                            "Đã dừng theo yêu cầu."
                            if self._stop_requested
                            else (self._log_tail[-1] if self._log_tail else f"Thoát mã {rc}")
                        )
            except Exception as exc:
                err_msg = str(exc)
                rc = 1
                with self._lock:
                    self._log_tail.append(f"ERROR: {exc}")
            finally:
                elapsed = round(time.time() - started, 1)
                with self._lock:
                    if rc == 0:
                        self._failed_errors.pop(job["spec_id"], None)
                    else:
                        self._failed_errors[job["spec_id"]] = err_msg or f"Exit code {rc}"
                    self._history.appendleft({
                        "spec_id": job["spec_id"],
                        "job_id": job["job_id"],
                        "title": job["title"],
                        "status": "DONE" if rc == 0 else "FAILED",
                        "prep_only": job["prep_only"],
                        "elapsed_sec": elapsed,
                        "error": "" if rc == 0 else err_msg,
                        "finished_at": datetime.now(timezone.utc).isoformat(),
                    })
                    self._active_proc = None
                    self._active_job = None

    def get_status(self) -> dict[str, Any]:
        """Return thread-safe snapshot of current production runner queue and progress."""
        with self._lock:
            active = dict(self._active_job) if self._active_job else None
            if active:
                active["elapsed_sec"] = round(time.time() - float(active.get("started_at") or time.time()), 1)
            queued = [
                {
                    "spec_id": q["spec_id"],
                    "job_id": q["job_id"],
                    "title": q["title"],
                    "channel_name": q["channel_name"],
                    "prep_only": q["prep_only"],
                }
                for q in self._queue
            ]
            return {
                "state": "RUNNING" if active or queued else "IDLE",
                "active": active,
                "active_spec_id": active["spec_id"] if active else "",
                "queued": queued,
                "queued_spec_ids": [q["spec_id"] for q in queued],
                "log_tail": list(self._log_tail),
                "recent": list(self._history),
                "failed_errors": dict(self._failed_errors),
            }


STUDIO_RUNNER = StudioProductionRunner()


def enrich_review_queue_for_studio(
    q_data: dict[str, Any],
    *,
    video_dir: Path = DEFAULT_VIDEO_DIR,
    channel_map_path: Path = DEFAULT_CHANNEL_MAP_PATH,
) -> dict[str, Any]:
    """Ensure `video_relpath`/`media_mtime` are populated and surface local rendered MP4s."""
    if not isinstance(q_data, dict):
        return q_data
    items = q_data.setdefault("items", {})
    if not isinstance(items, dict):
        return q_data

    video_root = Path(video_dir).resolve()
    published_titles: dict[str, str] = {}
    for cid, meta in _load_channel_meta_map(channel_map_path).items():
        for pv in meta.get("published_videos") or []:
            if isinstance(pv, dict) and pv.get("title"):
                t_norm = re.sub(r"\s+", " ", str(pv["title"]).strip().lower())
                published_titles[f"{cid}::{t_norm}"] = str(pv.get("video_url") or "")

    # 1. Enrich existing items with exact `video_relpath` & `media_mtime`
    for it in items.values():
        if not isinstance(it, dict):
            continue
        jid = str(it.get("job_id") or "").strip()
        raw_vpath = str(it.get("video_path") or it.get("mp4_path") or "").strip()
        mp4: Path | None = None
        if raw_vpath and Path(raw_vpath).is_file():
            mp4 = Path(raw_vpath).resolve()
        elif jid:
            mp4 = find_rendered_mp4(video_root / jid, job_id=jid)

        if mp4 and mp4.is_file():
            it["mp4_path"] = str(mp4)
            if _is_within(mp4, video_root):
                it["video_relpath"] = mp4.relative_to(video_root).as_posix()
            mtime = int(mp4.stat().st_mtime)
            it["media_mtime"] = mtime
            if not it.get("updated_at"):
                it["updated_at"] = str(mtime)

    # 2. Discover local video/<job>/ folders with real MP4s not yet in review_queue.json
    if video_root.is_dir():
        for entry in sorted(video_root.iterdir()):
            if not entry.is_dir() or entry.name.startswith((".", "_")):
                continue
            jid = entry.name
            if jid in items:
                continue
            mp4 = find_rendered_mp4(entry, job_id=jid)
            if not mp4:
                continue
            spec_cand = next((p for p in sorted(entry.glob("*spec*.json")) if "backup" not in p.name.lower()), None)
            title = jid
            cid = ""
            cname = ""
            fmt = "short_9x16" if "short" in jid or "9x16" in jid else "long_16x9"
            if spec_cand:
                try:
                    st = spec_cand.stat()
                    ckey = str(spec_cand.resolve())
                    sig = (int(st.st_mtime_ns), int(st.st_size))
                    with _SPEC_CACHE_LOCK:
                        cached_rq = _RQ_SPEC_META_CACHE.get(ckey)
                    if cached_rq and cached_rq[0] == sig[0] and cached_rq[1] == sig[1]:
                        title, cid, cname, fmt = cached_rq[2]
                    else:
                        sd = json.loads(spec_cand.read_text(encoding="utf-8"))
                        title = str(sd.get("youtube_title") or sd.get("title") or jid).strip()
                        cid = str(sd.get("channel_id") or "").strip()
                        cname = str(sd.get("channel_name") or cid).strip()
                        fmt = str(sd.get("format_profile") or fmt)
                        with _SPEC_CACHE_LOCK:
                            if len(_RQ_SPEC_META_CACHE) >= _MAX_SPEC_CACHE_ENTRIES:
                                _RQ_SPEC_META_CACHE.clear()
                            _RQ_SPEC_META_CACHE[ckey] = (sig[0], sig[1], (title, cid, cname, fmt))
                except Exception:
                    pass
            t_key = f"{cid}::{re.sub(r'\s+', ' ', title.lower())}"
            pub_url = published_titles.get(t_key, "")
            mtime = int(mp4.stat().st_mtime)
            items[jid] = {
                "job_id": jid,
                "channel_id": cid,
                "channel_name": cname,
                "format_profile": fmt,
                "title": title,
                "mp4_path": str(mp4),
                "video_relpath": mp4.relative_to(video_root).as_posix(),
                "media_mtime": mtime,
                "updated_at": str(mtime),
                "status": "PUBLISHED" if pub_url else "PENDING_REVIEW",
                "published_url": pub_url or None,
                "review_notes": "",
            }
    return q_data


def _read_self_rss_mb() -> float:
    """Return current Python process Resident Set Size (RSS) in MiB."""
    try:
        for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
            if line.startswith("VmRSS:"):
                parts = line.split()
                if len(parts) >= 2 and parts[1].isdigit():
                    return round(int(parts[1]) / 1024.0, 1)
    except OSError:
        pass
    return 0.0


def free_host_and_studio_ram() -> dict[str, Any]:
    """Safely reap dead-owner Chrome orphans, trim Studio caches, and release unused glibc heap."""
    from flow_cdp.process_manager import ProcessGroupManager, clean_stale_chrome_tmp_artifacts
    from flow_cdp.resource_locks import get_host_ram_available_mb, get_host_ram_total_mb

    before_mb = get_host_ram_available_mb()
    total_mb = get_host_ram_total_mb()

    reaped_orphans = 0
    try:
        reaped_orphans = int(ProcessGroupManager().clean_orphans_from_registry(force_all=False) or 0)
    except Exception:
        pass

    cleaned_tmp = 0
    try:
        cleaned_tmp = len(clean_stale_chrome_tmp_artifacts() or [])
    except Exception:
        pass

    with _SPEC_CACHE_LOCK:
        _SPEC_PARSE_CACHE.clear()
        _RQ_SPEC_META_CACHE.clear()
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass

    after_mb = get_host_ram_available_mb()
    reclaimed = max(0, (after_mb or 0) - (before_mb or 0))
    return {
        "status": "ok",
        "before_available_mb": before_mb or 0,
        "after_available_mb": after_mb or 0,
        "reclaimed_mb": reclaimed,
        "total_ram_mb": total_mb or 0,
        "reaped_chrome_orphans": reaped_orphans,
        "cleaned_tmp_dirs": cleaned_tmp,
        "studio_rss_mb": _read_self_rss_mb(),
    }
