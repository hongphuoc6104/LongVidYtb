#!/usr/bin/env python3
"""YouTube 8-Channel Management & Analytics Dashboard (V3 Scalable).

Fast, modular parallel scraper and lightweight dashboard server for managing
the Video Pilot 8-channel YouTube fleet across N batches (Week 1, Batch 2, Batch 3...)
with zero Chrome overhead during scraping, CORS support, and standalone HTML export.
"""
from __future__ import annotations

import argparse
import ctypes
import gc
import importlib
import json
import logging
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional

os.environ.setdefault("MALLOC_ARENA_MAX", "2")

# Ensure repository root and sys directory are on sys.path
REPO_ROOT = Path(__file__).resolve().parents[2]
SYS_DIR = REPO_ROOT / "sys"
for _p in (str(REPO_ROOT), str(SYS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tools.dashboard_catalog_engine as dashboard_catalog_engine
import tools.dashboard_ui_template as dashboard_ui_template
import tools.review_queue_manager as review_queue_manager
import tools.studio_director_v7 as studio_director_v7
import tools.studio_spec_manager as studio_spec_manager
import tools.vp_fleet_manager as vp_fleet_manager
from channels.lifecycle_ssot import (
    DEFAULT_LIFECYCLE_PATH,
    collect_system_health,
    lifecycle_counts,
    load_fleet_lifecycle,
    set_channel_lifecycle_state,
    set_wave_lifecycle_state,
)
from channels.playbook_registry import (
    get_workflows_catalog,
    load_channel_playbook,
    validate_all_channel_playbooks,
)
from flow_cdp.resource_locks import build_optimized_chrome_launch
from short_engine.archetype_packs import (
    build_v4_short_spec_scaffold,
    clone_vn_short_spec_to_en_twin,
    validate_v4_short_spec,
)
from tools.dashboard_catalog_engine import (
    DEFAULT_CHANNEL_MAP_PATH,
    DEFAULT_HISTORY_PATH,
    DEFAULT_METRICS_PATH,
    collect_scalable_dashboard_metrics,
    extract_video_id,
    fetch_url,
    format_duration,
    parse_numeric_count,
    scrape_channel_metrics,
    scrape_channel_tabs_bulk,
    scrape_video_metrics_resilient,
    sync_discovered_videos_to_channel_map,
    verify_channel_actual_video_count,
)
from tools.dashboard_ui_template import get_dashboard_html
from tools.review_queue_manager import load_review_queue

__all__ = [
    "extract_video_id",
    "parse_numeric_count",
    "format_duration",
    "fetch_url",
    "scrape_video_metrics",
    "scrape_channel_metrics",
    "scrape_channel_tabs_bulk",
    "verify_channel_actual_video_count",
    "collect_dashboard_metrics",
    "render_ascii_table",
    "launch_channel_chrome_studio",
    "export_standalone_html",
    "DashboardHTTPHandler",
    "run_server",
    "main",
    "DASHBOARD_HTML",
]

DEFAULT_BRAIN_EXPORT_PATH = Path(
    "/home/hongphuoc6104/.gemini/antigravity/brain/715cbad2-6a65-4677-b14e-8d30e126287f/youtube_fleet_dashboard.html"
)
DEFAULT_DESKTOP_EXPORT_PATH = Path(
    "/home/hongphuoc6104/Desktop/YOUTUBE_FLEET_DASHBOARD.html"
)
DEFAULT_EXPORT_HTML_PATHS: List[Path] = [
    DEFAULT_BRAIN_EXPORT_PATH,
    DEFAULT_DESKTOP_EXPORT_PATH,
]

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s]: %(message)s")
logger = logging.getLogger("youtube_dashboard")

# Expose default HTML string for backward compatibility
DASHBOARD_HTML: str = get_dashboard_html()
_LAST_MEM_TRIM_AT: float = 0.0


def _trim_process_memory(min_interval_sec: float = 15.0) -> None:
    """Release freed Python/glibc heap pages back to the OS without blocking requests."""
    global _LAST_MEM_TRIM_AT
    now = time.monotonic()
    if min_interval_sec > 0 and (now - _LAST_MEM_TRIM_AT) < min_interval_sec:
        return
    _LAST_MEM_TRIM_AT = now
    try:
        gc.collect()
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass


def scrape_video_metrics(video_id: str, is_short: bool = False, timeout: float = 12.0) -> Dict[str, Any]:
    """Scrape real-time video metrics from YouTube watch page with resilient fallbacks."""
    return scrape_video_metrics_resilient(video_id=video_id, is_short=is_short, timeout=timeout)


def collect_dashboard_metrics(
    channel_map_path: Path = DEFAULT_CHANNEL_MAP_PATH,
    output_path: Optional[Path] = DEFAULT_METRICS_PATH,
    max_workers: int = 16,
    force_full: bool = False,
    incremental: bool = False,
    auto_sync_map: bool = False,
) -> Dict[str, Any]:
    """Scrape and aggregate live metrics for all YouTube channels in parallel across N batches."""
    return collect_scalable_dashboard_metrics(
        channel_map_path=channel_map_path,
        output_path=output_path,
        history_path=DEFAULT_HISTORY_PATH,
        incremental=incremental,
        force_full=force_full,
        auto_sync_map=auto_sync_map,
        max_workers=max_workers,
    )


def _populate_review_queue_media_mtime(
    q_data: Dict[str, Any],
    *,
    video_dir: Optional[Path] = None,
    channel_map_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Ensure video_relpath and media_mtime are populated from disk and surface rendered MP4s."""
    return studio_spec_manager.enrich_review_queue_for_studio(
        q_data,
        video_dir=video_dir or (REPO_ROOT / "video"),
        channel_map_path=channel_map_path or DEFAULT_CHANNEL_MAP_PATH,
    )


def _enrich_with_fleet_state(
    data: Dict[str, Any],
    *,
    runs_dir: Optional[Path] = None,
    video_dir: Optional[Path] = None,
    channels_dir: Optional[Path] = None,
    channel_map_path: Optional[Path] = None,
    lifecycle_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Attach review_queue, fleet_diagnostics, fleet_lifecycle, specs, and runner state."""
    if not isinstance(data, dict):
        return data
    eff_runs = runs_dir or (REPO_ROOT / "sys" / "runs")
    eff_video = video_dir or (REPO_ROOT / "video")
    eff_channels = channels_dir or (REPO_ROOT / "sys" / "channels")
    eff_cmap = channel_map_path or DEFAULT_CHANNEL_MAP_PATH
    eff_lc = lifecycle_path or DEFAULT_LIFECYCLE_PATH
    try:
        data["review_queue"] = _populate_review_queue_media_mtime(
            load_review_queue(),
            video_dir=eff_video,
            channel_map_path=eff_cmap,
        )
    except Exception as exc:
        logger.debug("Could not load review_queue: %s", exc)
    try:
        data["fleet_lifecycle"] = load_fleet_lifecycle(eff_lc)
    except Exception as exc:
        logger.debug("Could not load fleet_lifecycle: %s", exc)
    try:
        data["fleet_diagnostics"] = vp_fleet_manager.build_fleet_diagnostics(output_plan_path=None)
        data["fleet_queue"] = vp_fleet_manager.load_queue_state()
    except Exception as exc:
        logger.debug("Could not load fleet diagnostics/queue: %s", exc)
    try:
        runner_snap = studio_spec_manager.STUDIO_RUNNER.get_status()
        data["production_runner"] = runner_snap
        data["studio_specs"] = studio_spec_manager.discover_specs(
            runs_dir=eff_runs,
            video_dir=eff_video,
            channels_dir=eff_channels,
            runner_snapshot=runner_snap,
            channel_map_path=eff_cmap,
        )
    except Exception as exc:
        logger.debug("Could not load studio specs: %s", exc)
    try:
        data["director_v7"] = studio_director_v7.build_director_initial_snapshot(
            runs_dir=eff_runs,
            video_dir=eff_video,
            channels_dir=eff_channels,
            channel_map_path=eff_cmap,
        )
    except Exception as exc:
        logger.debug("Could not load director_v7 snapshot: %s", exc)
    return data


def export_standalone_html(data: Dict[str, Any], output_html_path: Path) -> Path:
    """Generate and export a standalone self-contained HTML dashboard file."""
    enriched = _enrich_with_fleet_state(dict(data) if data else {})
    html_content = dashboard_ui_template.get_dashboard_html(embedded_data=enriched)
    out_p = Path(output_html_path).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(html_content, encoding="utf-8")
    logger.info("Exported standalone HTML dashboard to %s (%d bytes)", out_p, len(html_content))
    return out_p


def export_all_standalone_dashboards(
    data: Dict[str, Any], extra_paths: Optional[List[Path]] = None
) -> List[Path]:
    """Export standalone HTML dashboard to standard brain/desktop paths plus any extra paths."""
    targets: List[Path] = []
    seen: set[str] = set()
    for p in DEFAULT_EXPORT_HTML_PATHS:
        targets.append(p)
        seen.add(str(p.resolve()))

    if extra_paths:
        for ep in extra_paths:
            if ep and str(ep.resolve()) not in seen:
                targets.append(ep)
                seen.add(str(ep.resolve()))

    exported: List[Path] = []
    for p in targets:
        try:
            export_standalone_html(data, p)
            exported.append(p)
        except Exception as exc:
            logger.warning("Failed exporting standalone HTML to %s: %s", p, exc)
    return exported


def render_ascii_table(data: Dict[str, Any]) -> str:
    """Format metrics into a clean terminal ASCII/Markdown table."""
    totals = data.get("totals", {})
    channels = data.get("channels", [])
    batches = data.get("batches", [])

    lines = [
        "=" * 122,
        "  YOUTUBE FLEET SCALABLE ANALYTICS & CATALOG DASHBOARD (V3)",
        f"  Generated at: {data.get('generated_at', 'N/A')}  |  Scrape Time: {data.get('scrape_duration_seconds', 0)}s  |  Schema: {data.get('schema_version', '3.0')}",
        "=" * 122,
        f"{'Channel':<18} | {'Handle':<16} | {'Subs':>5} | {'Public Vids':<13} | {'Latest (B2) V/L':<18} | {'All-Time V/L':<18} | {'Funnel Status':<16}",
        "-" * 122,
    ]

    for c in channels:
        ch_name = str(c.get("channel_name", ""))[:17]
        handle = str(c.get("handle", ""))[:15]
        subs = str(c.get("subscriber_count", 0))

        vids_list = c.get("videos", [])
        if vids_list:
            long_cnt = sum(1 for v in vids_list if v.get("format") == "long_16x9")
            short_cnt = sum(1 for v in vids_list if v.get("format") == "short_9x16")
            pub_cnt = c.get("videos_count", len(vids_list))
            vids_summary = f"{pub_cnt} ({long_cnt}L+{short_cnt}S)"
        else:
            pub_cnt = c.get("videos_count", 2)
            vids_summary = f"{pub_cnt} vids"

        # Latest Batch (B2) Views / Likes
        b2_vids = [v for v in vids_list if str(v.get("batch", "")).lower() in ("batch2", "b2")]
        if not b2_vids and vids_list:
            latest_batch_id = vids_list[0].get("batch")
            b2_vids = [v for v in vids_list if v.get("batch") == latest_batch_id]

        if b2_vids:
            b2_views = sum(v.get("view_count", 0) for v in b2_vids)
            b2_likes = sum(v.get("like_count", 0) for v in b2_vids)
            b2_summary = f"{b2_views:,} v / {b2_likes} l"
        else:
            lv = c.get("long_video", {})
            sv = c.get("short_video", {})
            b_views = lv.get("view_count", 0) + sv.get("view_count", 0)
            b_likes = lv.get("like_count", 0) + sv.get("like_count", 0)
            b2_summary = f"{b_views:,} v / {b_likes} l"

        tot_views = c.get("channel_views", 0)
        tot_likes = c.get("channel_likes", 0)
        all_time_summary = f"{tot_views:,} v / {tot_likes} l"

        # Funnel status
        funnel_pairs = c.get("funnel_pairs", [])
        if funnel_pairs:
            linked_cnt = sum(1 for fp in funnel_pairs if fp.get("is_linked"))
            tot_fp = len(funnel_pairs)
            if linked_cnt == tot_fp:
                funnel_status = f"✓ {linked_cnt}/{tot_fp} Linked"
            else:
                funnel_status = f"! {linked_cnt}/{tot_fp} Linked"
        else:
            sv = c.get("short_video", {})
            if sv.get("has_funnel_link") or sv.get("related_video_url"):
                funnel_status = "✓ 1/1 Linked"
            else:
                funnel_status = "N/A"

        line = f"{ch_name:<18} | {handle:<16} | {subs:>5} | {vids_summary:<13} | {b2_summary:<18} | {all_time_summary:<18} | {funnel_status:<16}"
        lines.append(line)

    lines.append("-" * 122)

    # Batch Summary Table
    if batches:
        lines.append("")
        lines.append("  BATCH PERFORMANCE BREAKDOWN")
        lines.append("  " + "-" * 105)
        lines.append(f"  {'Batch':<16} | {'Videos':>7} | {'Longs':>6} | {'Shorts':>7} | {'Total Views':>14} | {'Total Likes':>12} | {'Avg Views/Vid':>14}")
        lines.append("  " + "-" * 105)
        for b in batches:
            b_lbl = str(b.get("batch_label", b.get("batch_id", "")))[:15]
            v_cnt = str(b.get("videos_count", 0))
            l_cnt = str(b.get("long_count", 0))
            s_cnt = str(b.get("short_count", 0))
            b_v = f"{b.get('views', 0):,}"
            b_l = f"{b.get('likes', 0):,}"
            avg_v = f"{b.get('avg_views', 0.0):.1f}"
            lines.append(f"  {b_lbl:<16} | {v_cnt:>7} | {l_cnt:>6} | {s_cnt:>7} | {b_v:>14} | {b_l:>12} | {avg_v:>14}")
        lines.append("  " + "-" * 105)

    tot_ch = totals.get("total_channels", len(channels))
    tot_vids = totals.get("total_videos", len(data.get("all_videos", [])))
    tot_views = totals.get("total_views", 0)
    tot_likes = totals.get("total_likes", 0)
    tot_subs = totals.get("total_subscribers", 0)
    v_delta = totals.get("views_delta", 0)
    v_delta_str = f" (+{v_delta:,})" if v_delta > 0 else ""
    f_comp = totals.get("funnel_compliance_pct", 0.0)
    f_linked = totals.get("funnel_linked_shorts", 0)
    f_tot = totals.get("funnel_total_shorts", 0)

    lines.append(
        f"TOTALS: {tot_ch} Channels | {tot_vids} Videos | {tot_views:,} Views{v_delta_str} | "
        f"{tot_likes:,} Likes | {tot_subs} Subscribers | Funnel: {f_linked}/{f_tot} ({f_comp}%)"
    )
    lines.append("=" * 122)
    return "\n".join(lines)


def launch_channel_chrome_studio(channel_id: str, channel_map_path: Path = DEFAULT_CHANNEL_MAP_PATH) -> Dict[str, Any]:
    """Launch dedicated Chrome CDP profile for a channel directly into YouTube Studio."""
    raw_map = json.loads(channel_map_path.read_text(encoding="utf-8"))
    channels = raw_map.get("channels", {})
    if channel_id not in channels:
        return {"status": "error", "message": f"Channel '{channel_id}' not found in map"}

    cfg = channels[channel_id]
    user_data_dir = cfg.get("user_data_dir")
    cdp_port = cfg.get("cdp_port", 9222)
    yt_channel_id = cfg.get("youtube_channel_id", "")
    target_url = f"https://studio.youtube.com/channel/{yt_channel_id}"

    chrome_bin = shutil.which("google-chrome") or shutil.which("google-chrome-stable") or "/usr/bin/google-chrome"
    if not os.path.exists(chrome_bin):
        return {"status": "error", "message": f"Chrome binary not found at {chrome_bin}"}

    cmd, env = build_optimized_chrome_launch(
        binary=chrome_bin,
        user_data_dir=user_data_dir,
        profile_dir=cfg.get("directory"),
        port=int(cdp_port),
        url=target_url,
        headless=False,
    )
    try:
        subprocess.Popen(
            cmd,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return {
            "status": "ok",
            "message": f"Launched Chrome Studio for {cfg.get('channel_name', channel_id)} on port {cdp_port}",
            "channel_id": channel_id,
            "port": cdp_port,
            "studio_url": target_url,
        }
    except Exception as exc:
        return {"status": "error", "message": f"Failed to spawn Chrome: {exc}"}


class DashboardHTTPHandler(BaseHTTPRequestHandler):
    """HTTP Request Handler for the local YouTube Fleet Dashboard (Studio V5)."""

    channel_map_path: Path = DEFAULT_CHANNEL_MAP_PATH
    metrics_path: Path = DEFAULT_METRICS_PATH
    history_path: Path = DEFAULT_HISTORY_PATH
    lifecycle_path: Path = DEFAULT_LIFECYCLE_PATH
    runs_dir: Path = REPO_ROOT / "sys" / "runs"
    video_dir: Path = REPO_ROOT / "video"
    channels_dir: Path = REPO_ROOT / "sys" / "channels"
    analytics_v7_dir: Path = REPO_ROOT / "sys" / "channels" / "analytics_su_ke_lai" / "swarm_v7"
    archive_dir: Optional[Path] = None
    export_paths: List[Path] = DEFAULT_EXPORT_HTML_PATHS

    def _read_json_body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", 0))
        body_bytes = self.rfile.read(length) if length > 0 else b"{}"
        try:
            parsed = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}

    def _send_json(self, payload: Dict[str, Any], status_code: int = HTTPStatus.OK) -> None:
        content = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def _send_png(
        self,
        png_bytes: bytes,
        *,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> None:
        self.send_response(HTTPStatus.OK)
        self._send_cors_headers()
        self.send_header("Content-Type", "image/png")
        self.send_header("Cache-Control", "public, max-age=300")
        if extra_headers:
            for hk, hv in extra_headers.items():
                self.send_header(hk, hv)
        self.send_header("Content-Length", str(len(png_bytes)))
        self.end_headers()
        self.wfile.write(png_bytes)

    def log_message(self, format: str, *args: Any) -> None:
        """Custom logger for clean terminal logs."""
        logger.info("%s - - [%s] %s", self.address_string(), self.log_date_time_string(), format % args)

    def _send_cors_headers(self) -> None:
        """Attach permissive CORS headers for local file:// and web access."""
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Requested-With")

    def do_OPTIONS(self) -> None:
        """Handle CORS preflight requests cleanly."""
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        """Handle dashboard HTML and metrics API calls."""
        parsed = urllib.parse.urlparse(self.path)

        if parsed.path in ("/", "/index.html"):
            if self.metrics_path.exists():
                try:
                    data = json.loads(self.metrics_path.read_text(encoding="utf-8"))
                except Exception:
                    data = collect_dashboard_metrics(self.channel_map_path, self.metrics_path)
            else:
                data = collect_dashboard_metrics(self.channel_map_path, self.metrics_path)

            try:
                _enrich_with_fleet_state(
                    data,
                    runs_dir=self.runs_dir,
                    video_dir=self.video_dir,
                    channels_dir=self.channels_dir,
                    channel_map_path=self.channel_map_path,
                    lifecycle_path=self.lifecycle_path,
                )
            except Exception as exc:
                logger.warning("Failed enriching fleet state in do_GET: %s", exc)

            html = dashboard_ui_template.get_dashboard_html(embedded_data=data)
            content = html.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self._send_cors_headers()
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            _trim_process_memory()
            return

        if parsed.path == "/api/review-queue":
            try:
                q_data = _populate_review_queue_media_mtime(
                    review_queue_manager.load_review_queue(),
                    video_dir=self.video_dir,
                    channel_map_path=self.channel_map_path,
                )
            except Exception as exc:
                q_data = {"schema_version": "1.0", "items": {}, "error": str(exc)}
            content = json.dumps(q_data, ensure_ascii=False).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self._send_cors_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return

        if parsed.path.startswith("/media/"):
            # Safe local media serving across video/, sys/runs/, and sys/channels/
            rel = urllib.parse.unquote(parsed.path[len("/media/"):]).lstrip("/")
            target_file = studio_director_v7.resolve_media_target(
                rel,
                video_dir=self.video_dir,
                runs_dir=self.runs_dir,
                channels_dir=self.channels_dir,
            )
            if target_file is None or not target_file.is_file():
                self.send_error(HTTPStatus.NOT_FOUND, "Media file not found")
                return

            ext = target_file.suffix.lower()
            mime_map = {
                ".mp4": "video/mp4",
                ".webm": "video/webm",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".png": "image/png",
                ".webp": "image/webp",
                ".wav": "audio/wav",
                ".m4a": "audio/mp4",
                ".mp3": "audio/mpeg",
                ".srt": "text/plain; charset=utf-8",
                ".ass": "text/plain; charset=utf-8",
            }
            ctype = mime_map.get(ext, "application/octet-stream")
            file_size = target_file.stat().st_size
            range_header = self.headers.get("Range")
            chunk_cap_bytes = 4 * 1024 * 1024  # Cap open-ended MP4/WAV range reads at 4 MiB to keep RAM < 50 MB

            def _stream_file_slice(path: Path, start_pos: int, length_bytes: int) -> None:
                rem = length_bytes
                with open(path, "rb") as f:
                    f.seek(start_pos)
                    while rem > 0:
                        buf = f.read(min(65536, rem))
                        if not buf:
                            break
                        try:
                            self.wfile.write(buf)
                        except (BrokenPipeError, ConnectionResetError):
                            break
                        rem -= len(buf)

            if range_header and range_header.startswith("bytes="):
                try:
                    byte_range = range_header.split("=", 1)[1].split(",")
                    start_str, end_str = byte_range[0].split("-", 1)
                    start = int(start_str) if start_str else 0
                    if start >= file_size and file_size > 0:
                        self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                        self._send_cors_headers()
                        self.send_header("Content-Range", f"bytes */{file_size}")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    if end_str:
                        end = min(int(end_str), file_size - 1)
                    elif ext in (".mp4", ".wav") and file_size > chunk_cap_bytes:
                        end = min(file_size - 1, start + chunk_cap_bytes - 1)
                    else:
                        end = max(0, file_size - 1)
                    length = max(0, end - start + 1) if file_size > 0 else 0
                    self.send_response(HTTPStatus.PARTIAL_CONTENT)
                    self._send_cors_headers()
                    self.send_header("Content-Type", ctype)
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
                    self.send_header("Content-Length", str(length))
                    self.end_headers()
                    _stream_file_slice(target_file, start, length)
                    return
                except Exception:
                    pass

            self.send_response(HTTPStatus.OK)
            self._send_cors_headers()
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(file_size))
            self.end_headers()
            _stream_file_slice(target_file, 0, file_size)
            return

        if parsed.path == "/api/metrics":
            if self.metrics_path.exists():
                try:
                    data = json.loads(self.metrics_path.read_text(encoding="utf-8"))
                except Exception:
                    data = collect_dashboard_metrics(self.channel_map_path, self.metrics_path)
            else:
                data = collect_dashboard_metrics(self.channel_map_path, self.metrics_path)

            try:
                _enrich_with_fleet_state(
                    data,
                    runs_dir=self.runs_dir,
                    video_dir=self.video_dir,
                    channels_dir=self.channels_dir,
                    channel_map_path=self.channel_map_path,
                    lifecycle_path=self.lifecycle_path,
                )
            except Exception:
                pass
            content = json.dumps(data, ensure_ascii=False).encode("utf-8")

            self.send_response(HTTPStatus.OK)
            self._send_cors_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            _trim_process_memory()
            return

        if parsed.path == "/api/fleet-status":
            try:
                res = {
                    "status": "ok",
                    "fleet_diagnostics": vp_fleet_manager.build_fleet_diagnostics(output_plan_path=None),
                    "fleet_queue": vp_fleet_manager.load_queue_state(),
                }
            except Exception as exc:
                res = {"status": "error", "message": str(exc)}
            content = json.dumps(res, ensure_ascii=False).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self._send_cors_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return

        if parsed.path == "/api/system-health":
            try:
                health = collect_system_health(self.lifecycle_path)
            except Exception as exc:
                health = {"status": "error", "message": str(exc)}
            self._send_json(health)
            return

        if parsed.path == "/api/channel-playbook":
            params = urllib.parse.parse_qs(parsed.query)
            ch_id = (params.get("channel") or [""])[0].strip()
            validate_flag = (params.get("validate") or [""])[0].strip()
            cand_root = self.channel_map_path.parent
            ch_root = cand_root if (cand_root / "su_ke_lai" / "playbook").is_dir() else (SYS_DIR / "channels")
            if ch_id.lower() == "all" or validate_flag in ("1", "true", "yes"):
                res_pb = validate_all_channel_playbooks(channels_root=ch_root)
                self._send_json({"status": "ok" if res_pb["all_valid"] else "error", **res_pb})
                return
            if not ch_id:
                self._send_json({"status": "error", "message": "Missing channel query param"}, status_code=HTTPStatus.BAD_REQUEST)
                return
            try:
                pb = load_channel_playbook(ch_id, channels_root=ch_root)
            except Exception as exc:
                self._send_json({"status": "error", "message": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"status": "ok", **pb})
            return

        if parsed.path == "/api/workflows":
            try:
                wf_items = get_workflows_catalog(REPO_ROOT)
                self._send_json({"status": "ok", "count": len(wf_items), "workflows": wf_items})
            except Exception as exc:
                self._send_json({"status": "error", "message": str(exc)}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        if parsed.path == "/api/specs":
            try:
                params = urllib.parse.parse_qs(parsed.query)
                ch_f = (params.get("channel") or [""])[0]
                st_f = (params.get("status") or [""])[0]
                sr_f = (params.get("series") or [""])[0]
                runner_snap = studio_spec_manager.STUDIO_RUNNER.get_status()
                res_specs = studio_spec_manager.discover_specs(
                    runs_dir=self.runs_dir,
                    video_dir=self.video_dir,
                    channels_dir=self.channels_dir,
                    channel_filter=ch_f,
                    status_filter=st_f,
                    series_filter=sr_f,
                    runner_snapshot=runner_snap,
                    channel_map_path=self.channel_map_path,
                )
                res_specs["runner"] = runner_snap
                self._send_json(res_specs)
            except Exception as exc:
                self._send_json({"status": "error", "message": str(exc)}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        if parsed.path == "/api/spec-detail":
            params = urllib.parse.parse_qs(parsed.query)
            spec_id = (params.get("spec_id") or [""])[0].strip()
            try:
                detail = studio_spec_manager.get_spec_detail(
                    spec_id,
                    runs_dir=self.runs_dir,
                    video_dir=self.video_dir,
                )
                self._send_json(detail)
            except FileNotFoundError as exc:
                self._send_json({"status": "error", "message": str(exc)}, status_code=HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({"status": "error", "message": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
            return

        if parsed.path == "/api/production-jobs":
            self._send_json({"status": "ok", "runner": studio_spec_manager.STUDIO_RUNNER.get_status()})
            return

        if parsed.path == "/api/history":
            history_rows: List[Dict[str, Any]] = []
            if self.history_path.exists():
                try:
                    with open(self.history_path, "r", encoding="utf-8") as f:
                        for line in f:
                            line = line.strip()
                            if line:
                                history_rows.append(json.loads(line))
                except Exception as exc:
                    logger.warning("Error reading history: %s", exc)

            content = json.dumps(history_rows, ensure_ascii=False).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self._send_cors_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return

        if parsed.path == "/api/v7/director/overview":
            params = urllib.parse.parse_qs(parsed.query)
            ch_id = (params.get("channel_id") or params.get("channel") or ["su_ke_lai"])[0].strip() or "su_ke_lai"
            try:
                res_ov = studio_director_v7.get_director_overview(
                    channel_id=ch_id,
                    runs_dir=self.runs_dir,
                    video_dir=self.video_dir,
                    channels_dir=self.channels_dir,
                    analytics_dir=self.analytics_v7_dir,
                    channel_map_path=self.channel_map_path,
                )
                self._send_json(res_ov)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        if parsed.path == "/api/v7/director/episode":
            params = urllib.parse.parse_qs(parsed.query)
            spec_id = (params.get("spec_id") or params.get("id") or [""])[0].strip()
            try:
                res_ep = studio_director_v7.get_director_episode(
                    spec_id,
                    runs_dir=self.runs_dir,
                    video_dir=self.video_dir,
                    channels_dir=self.channels_dir,
                )
                self._send_json(res_ep)
            except FileNotFoundError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
            return

        if parsed.path == "/api/v7/director/characters":
            params = urllib.parse.parse_qs(parsed.query)
            ch_id = (params.get("channel_id") or params.get("channel") or ["su_ke_lai"])[0].strip() or "su_ke_lai"
            try:
                res_chars = studio_director_v7.get_director_characters(
                    channel_id=ch_id,
                    channels_dir=self.channels_dir,
                    video_dir=self.video_dir,
                    runs_dir=self.runs_dir,
                )
                self._send_json(res_chars)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
            return

        if parsed.path == "/api/v7/director/competitors":
            try:
                res_comp = studio_director_v7.get_director_competitors(
                    analytics_dir=self.analytics_v7_dir,
                )
                self._send_json(res_comp)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        if parsed.path == "/api/v7/director/styles-10x10":
            params = urllib.parse.parse_qs(parsed.query)
            ch_id = (params.get("channel_id") or params.get("channel") or ["su_ke_lai"])[0].strip() or "su_ke_lai"
            try:
                res_styles = studio_director_v7.get_director_styles_10x10(
                    channel_id=ch_id,
                    channels_dir=self.channels_dir,
                    analytics_dir=self.analytics_v7_dir,
                )
                self._send_json(res_styles)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        if parsed.path == "/api/v7/director/map-preview":
            params = urllib.parse.parse_qs(parsed.query)
            preset = (params.get("preset") or ["bach_dang_1288"])[0].strip() or "bach_dang_1288"
            t_raw = (params.get("t") or ["0.65"])[0].strip()
            aspect = (params.get("aspect") or ["9x16"])[0].strip() or "9x16"
            theme = (params.get("theme") or [""])[0].strip() or None
            zoom_raw = (params.get("zoom_match") or ["1"])[0].strip().lower()
            zoom_match = zoom_raw not in ("0", "false", "no", "off")
            w_raw = (params.get("width") or [""])[0].strip()
            h_raw = (params.get("height") or [""])[0].strip()
            try:
                t_val = float(t_raw)
                w_val = int(w_raw) if w_raw else None
                h_val = int(h_raw) if h_raw else None
                t0 = time.perf_counter()
                png_bytes = studio_director_v7.render_director_map_preview_png(
                    preset=preset,
                    t=t_val,
                    aspect=aspect,
                    theme=theme,
                    zoom_match=zoom_match,
                    width=w_val,
                    height=h_val,
                )
                render_ms = (time.perf_counter() - t0) * 1000.0
                self._send_png(png_bytes, extra_headers={"X-Render-Ms": f"{render_ms:.2f}"})
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        if parsed.path == "/api/v7/director/style-hud-preview":
            params = urllib.parse.parse_qs(parsed.query)
            style_id = (params.get("style_id") or params.get("style") or ["S02_POV_TIME_TRAVEL_SURVIVAL"])[0].strip()
            crop_raw = (params.get("crop") or ["1"])[0].strip().lower()
            crop = crop_raw not in ("0", "false", "no", "off")
            w_raw = (params.get("width") or [""])[0].strip()
            h_raw = (params.get("height") or [""])[0].strip()
            hud_payload: Dict[str, Any] = {}
            for k in ("headline", "kicker", "subline", "countdown", "location_date", "status"):
                val = (params.get(k) or [""])[0].strip()
                if val:
                    hud_payload[k] = val
            try:
                w_val = int(w_raw) if w_raw else None
                h_val = int(h_raw) if h_raw else None
                t0 = time.perf_counter()
                png_bytes = studio_director_v7.render_director_style_hud_preview_png(
                    style_id=style_id,
                    payload=hud_payload or None,
                    crop=crop,
                    width=w_val,
                    height=h_val,
                )
                render_ms = (time.perf_counter() - t0) * 1000.0
                self._send_png(png_bytes, extra_headers={"X-Render-Ms": f"{render_ms:.2f}"})
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Endpoint not found")

    def do_POST(self) -> None:
        """Handle refresh, sync-map, and Chrome Studio launch actions."""
        parsed = urllib.parse.urlparse(self.path)

        if parsed.path == "/api/refresh":
            try:
                importlib.reload(dashboard_catalog_engine)
                importlib.reload(dashboard_ui_template)
            except Exception as exc:
                logger.debug("Failed reloading modules in do_POST /api/refresh: %s", exc)

            length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                payload = {}

            force_full = bool(payload.get("force_full", False))
            try:
                data = collect_dashboard_metrics(
                    channel_map_path=self.channel_map_path,
                    output_path=self.metrics_path,
                    force_full=force_full,
                )
                export_all_standalone_dashboards(data, self.export_paths)
                content = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self._send_cors_headers()
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
            except Exception as exc:
                logger.error("Refresh error: %s", exc)
                self.send_response(HTTPStatus.INTERNAL_SERVER_ERROR)
                self._send_cors_headers()
                self.send_header("Content-Type", "application/json; charset=utf-8")
                content = json.dumps({"error": str(exc)}).encode("utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
            return

        if parsed.path == "/api/sync-map":
            try:
                importlib.reload(dashboard_catalog_engine)
                importlib.reload(dashboard_ui_template)
            except Exception as exc:
                logger.debug("Failed reloading modules in do_POST /api/sync-map: %s", exc)

            try:
                added_count = sync_discovered_videos_to_channel_map(self.channel_map_path)
                data = collect_dashboard_metrics(
                    channel_map_path=self.channel_map_path,
                    output_path=self.metrics_path,
                    force_full=True,
                )
                export_all_standalone_dashboards(data, self.export_paths)
                res = {
                    "status": "ok",
                    "synced_count": added_count,
                    "message": f"Successfully synced {added_count} discovered videos to channel map",
                    "metrics": data,
                }
                content = json.dumps(res, ensure_ascii=False).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self._send_cors_headers()
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
            except Exception as exc:
                logger.error("Sync map error: %s", exc)
                self.send_response(HTTPStatus.INTERNAL_SERVER_ERROR)
                self._send_cors_headers()
                self.send_header("Content-Type", "application/json; charset=utf-8")
                content = json.dumps({"error": str(exc)}).encode("utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
            return

        if parsed.path == "/api/open-studio":
            length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                payload = {}

            channel_id = payload.get("channel_id", "")
            if not channel_id:
                query_params = urllib.parse.parse_qs(parsed.query)
                channel_id = query_params.get("channel", [""])[0]

            res = launch_channel_chrome_studio(channel_id, self.channel_map_path)
            status_code = HTTPStatus.OK if res.get("status") == "ok" else HTTPStatus.BAD_REQUEST

            self.send_response(status_code)
            self._send_cors_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            content = json.dumps(res, ensure_ascii=False).encode("utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return

        if parsed.path == "/api/review-decision":
            length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                payload = {}

            try:
                q_data = review_queue_manager.load_review_queue()
                items = q_data.setdefault("items", {})
                from datetime import datetime, timezone

                now_iso = datetime.now(timezone.utc).isoformat()
                updated_ids: List[str] = []

                if "decisions" in payload and isinstance(payload["decisions"], dict):
                    for jid, dec in payload["decisions"].items():
                        if jid in items and isinstance(dec, dict):
                            st = str(dec.get("status", items[jid].get("status", "PENDING_REVIEW"))).upper()
                            if st in review_queue_manager.VALID_STATUSES:
                                items[jid]["status"] = st
                                items[jid]["reviewed_at"] = now_iso if st in ("APPROVED", "REJECTED") else None
                            if "review_notes" in dec:
                                items[jid]["review_notes"] = str(dec.get("review_notes") or "")
                            updated_ids.append(jid)
                else:
                    jid = str(payload.get("job_id", "")).strip()
                    if not jid:
                        raise KeyError(f"Job '{jid}' not found in review queue")
                    if jid not in items:
                        disk_mp4 = studio_spec_manager.find_rendered_mp4(Path(self.video_dir) / jid, job_id=jid)
                        if not disk_mp4:
                            raise KeyError(f"Job '{jid}' not found in review queue")
                        disk_enriched = _populate_review_queue_media_mtime(
                            {"schema_version": "1.0", "items": {}},
                            video_dir=self.video_dir,
                            channel_map_path=self.channel_map_path,
                        )["items"]
                        if jid in disk_enriched:
                            items[jid] = disk_enriched[jid]
                        else:
                            raise KeyError(f"Job '{jid}' not found in review queue")
                    st = str(payload.get("status", items[jid].get("status", "PENDING_REVIEW"))).upper()
                    if st in review_queue_manager.VALID_STATUSES:
                        items[jid]["status"] = st
                        items[jid]["reviewed_at"] = now_iso if st in ("APPROVED", "REJECTED") else None
                    if "review_notes" in payload:
                        items[jid]["review_notes"] = str(payload.get("review_notes") or "")
                    updated_ids.append(jid)

                review_queue_manager.save_review_queue(q_data)
                enriched_q = _populate_review_queue_media_mtime(
                    q_data,
                    video_dir=self.video_dir,
                    channel_map_path=self.channel_map_path,
                )
                res = {
                    "status": "ok",
                    "updated": updated_ids,
                    "review_queue": enriched_q,
                }
                status_code = HTTPStatus.OK
            except Exception as exc:
                logger.error("Review decision update error: %s", exc)
                res = {"status": "error", "message": str(exc)}
                status_code = HTTPStatus.BAD_REQUEST

            self.send_response(status_code)
            self._send_cors_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            content = json.dumps(res, ensure_ascii=False).encode("utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return

        if parsed.path == "/api/fleet-action":
            length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                payload = {}

            try:
                mode = str(payload.get("mode", "single")).strip().lower().replace("-", "_")
                if mode == "reset_queue":
                    idle_state = vp_fleet_manager.save_queue_state({
                        "schema_version": "1.0",
                        "status": "IDLE",
                        "mode": None,
                        "wave_size": 4,
                        "total_channels": 0,
                        "completed_channels": 0,
                        "waves": [],
                        "active_command": "",
                    })
                    res = {"status": "ok", "fleet_queue": idle_state}
                elif mode == "diagnose":
                    diag = vp_fleet_manager.build_fleet_diagnostics()
                    vp_fleet_manager._sync_metrics_file_with_learning(
                        diag, vp_fleet_manager.DEFAULT_METRICS_PATH
                    )
                    res = {
                        "status": "ok",
                        "fleet_diagnostics": diag,
                        "fleet_queue": vp_fleet_manager.load_queue_state(),
                    }
                else:
                    channels_arg = str(payload.get("channels") or payload.get("channel") or "all")
                    wave_size = int(payload.get("wave_size") or 4)
                    action = str(payload.get("action") or "bundle")
                    batch = str(payload.get("batch") or "next")
                    exec_bg = bool(payload.get("execute_background", False))
                    plan = vp_fleet_manager.trigger_fleet_action(
                        mode=mode,
                        channels_arg=channels_arg,
                        wave_size=wave_size,
                        action=action,
                        batch=batch,
                        execute_background=exec_bg,
                        channel_map_path=self.channel_map_path,
                    )
                    res = {
                        "status": "ok",
                        "fleet_queue": plan,
                        "fleet_diagnostics": vp_fleet_manager.build_fleet_diagnostics(output_plan_path=None),
                    }
                status_code = HTTPStatus.OK
            except Exception as exc:
                logger.error("Fleet action error: %s", exc)
                res = {"status": "error", "message": str(exc)}
                status_code = HTTPStatus.BAD_REQUEST

            self.send_response(status_code)
            self._send_cors_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            content = json.dumps(res, ensure_ascii=False).encode("utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return

        if parsed.path == "/api/channel-lifecycle":
            payload = self._read_json_body()
            try:
                state_val = str(payload.get("state") or "CANARY").strip().upper()
                note = str(payload.get("note") or "").strip()
                wave_id = str(payload.get("wave_id") or "").strip()
                channel_id = str(payload.get("channel_id") or "").strip()
                if wave_id:
                    updated = set_wave_lifecycle_state(wave_id, state_val, note=note, path=self.lifecycle_path)
                elif channel_id:
                    updated = set_channel_lifecycle_state(channel_id, state_val, note=note, path=self.lifecycle_path)
                else:
                    raise ValueError("Require either 'channel_id' or 'wave_id'")
                self._send_json({
                    "status": "ok",
                    "fleet_lifecycle": updated,
                    "lifecycle_counts": lifecycle_counts(self.lifecycle_path),
                })
            except Exception as exc:
                self._send_json({"status": "error", "message": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
            return

        if parsed.path == "/api/scaffold-short":
            payload = self._read_json_body()
            try:
                channel_id = str(payload.get("channel_id") or "su_ke_lai").strip()
                topic_title = str(payload.get("topic_title") or "").strip()
                if not topic_title:
                    raise ValueError("Missing required 'topic_title'")
                spec = build_v4_short_spec_scaffold(
                    channel_id=channel_id,
                    topic_title=topic_title,
                    format_profile=str(payload.get("format_profile") or "viral_fast_loop_short"),
                    job_id=payload.get("job_id") or None,
                    hook_line=str(payload.get("hook_line") or ""),
                    option_a=str(payload.get("option_a") or ""),
                    option_b=str(payload.get("option_b") or ""),
                )
                spec_path = Path(self.runs_dir) / spec["job_id"] / "short_spec.json"
                spec_path.parent.mkdir(parents=True, exist_ok=True)
                spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                self._send_json({
                    "status": "ok",
                    "job_id": spec["job_id"],
                    "channel_id": spec["channel_id"],
                    "format_profile": spec["format_profile"],
                    "archetype_id": spec["archetype_id"],
                    "spec_id": f"runs:{spec['job_id']}/short_spec.json",
                    "spec_path": str(spec_path),
                    "v4_violations": validate_v4_short_spec(spec),
                    "command": f"./vp short --spec {spec_path} --visual-mode hybrid_2k --render-mode single_pass",
                    "spec": spec,
                })
            except Exception as exc:
                self._send_json({"status": "error", "message": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
            return

        if parsed.path == "/api/clone-twin-spec":
            payload = self._read_json_body()
            try:
                if isinstance(payload.get("spec"), dict):
                    vn_spec = payload["spec"]
                else:
                    spec_ref = str(payload.get("spec_id") or payload.get("spec_path") or "").strip()
                    src_p = studio_spec_manager.resolve_spec_path(
                        spec_ref,
                        runs_dir=self.runs_dir,
                        video_dir=self.video_dir,
                    )
                    vn_spec = json.loads(src_p.read_text(encoding="utf-8"))
                cloned = clone_vn_short_spec_to_en_twin(
                    vn_spec,
                    target_en_channel_id=payload.get("target_channel_id") or None,
                    translated_title=payload.get("translated_title") or None,
                )
                out_path = Path(self.runs_dir) / cloned["job_id"] / "short_spec.json"
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(json.dumps(cloned, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                self._send_json({
                    "status": "ok",
                    "source_channel_id": vn_spec.get("channel_id"),
                    "target_channel_id": cloned["channel_id"],
                    "job_id": cloned["job_id"],
                    "spec_id": f"runs:{cloned['job_id']}/short_spec.json",
                    "spec_path": str(out_path),
                    "command": f"./vp short --spec {out_path} --visual-mode hybrid_2k --render-mode single_pass",
                    "spec": cloned,
                })
            except FileNotFoundError as exc:
                self._send_json({"status": "error", "message": str(exc)}, status_code=HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({"status": "error", "message": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
            return

        if parsed.path == "/api/spec-save":
            payload = self._read_json_body()
            try:
                res = studio_spec_manager.save_spec_edits(
                    payload,
                    runs_dir=self.runs_dir,
                    video_dir=self.video_dir,
                )
                self._send_json(res)
            except FileNotFoundError as exc:
                self._send_json({"status": "error", "message": str(exc)}, status_code=HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({"status": "error", "message": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
            return

        if parsed.path == "/api/produce-specs":
            payload = self._read_json_body()
            try:
                raw_ids = payload.get("spec_ids")
                if raw_ids is None and payload.get("spec_id"):
                    raw_ids = [payload["spec_id"]]
                spec_ids = [str(s).strip() for s in (raw_ids or []) if str(s).strip()]
                visual_mode = str(payload.get("visual_mode") or "hybrid_2k").strip()
                prep_only = bool(payload.get("prep_only", False))
                res = studio_spec_manager.STUDIO_RUNNER.enqueue(
                    spec_ids,
                    runs_dir=self.runs_dir,
                    video_dir=self.video_dir,
                    visual_mode=visual_mode,
                    prep_only=prep_only,
                )
                self._send_json(res)
            except FileNotFoundError as exc:
                self._send_json({"status": "error", "message": str(exc)}, status_code=HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({"status": "error", "message": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
            return

        if parsed.path == "/api/production-cancel":
            payload = self._read_json_body()
            try:
                stop_active = bool(payload.get("stop_active", True))
                res = studio_spec_manager.STUDIO_RUNNER.cancel(stop_active=stop_active)
                self._send_json(res)
            except Exception as exc:
                self._send_json({"status": "error", "message": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
            return

        if parsed.path == "/api/scaffold-series":
            payload = self._read_json_body()
            try:
                res = studio_spec_manager.scaffold_series_specs(
                    payload,
                    runs_dir=self.runs_dir,
                    channels_dir=self.channels_dir,
                )
                self._send_json(res)
            except Exception as exc:
                self._send_json({"status": "error", "message": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
            return

        if parsed.path == "/api/free-ram":
            try:
                res = studio_spec_manager.free_host_and_studio_ram()
                self._send_json(res)
            except Exception as exc:
                self._send_json({"status": "error", "message": str(exc)}, status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        if parsed.path == "/api/spec-delete":
            payload = self._read_json_body()
            try:
                raw_ids = payload.get("spec_ids")
                if raw_ids is None and payload.get("spec_id"):
                    raw_ids = [payload["spec_id"]]
                spec_ids = [str(s).strip() for s in (raw_ids or []) if str(s).strip()]
                res = studio_spec_manager.delete_draft_specs(
                    spec_ids,
                    runs_dir=self.runs_dir,
                    video_dir=self.video_dir,
                    archive_dir=self.archive_dir,
                )
                self._send_json(res)
            except FileNotFoundError as exc:
                self._send_json({"status": "error", "message": str(exc)}, status_code=HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({"status": "error", "message": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
            return

        if parsed.path == "/api/v7/director/episode/save":
            payload = self._read_json_body()
            try:
                res = studio_director_v7.save_director_episode(
                    payload,
                    runs_dir=self.runs_dir,
                    video_dir=self.video_dir,
                    channels_dir=self.channels_dir,
                )
                self._send_json(res)
            except FileNotFoundError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
            return

        if parsed.path == "/api/v7/director/episode/lint":
            payload = self._read_json_body()
            try:
                res = studio_director_v7.lint_director_episode(
                    payload,
                    runs_dir=self.runs_dir,
                    video_dir=self.video_dir,
                )
                self._send_json(res)
            except FileNotFoundError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
            return

        if parsed.path == "/api/v7/director/characters/save":
            payload = self._read_json_body()
            try:
                res = studio_director_v7.save_director_character(
                    payload,
                    channels_dir=self.channels_dir,
                    video_dir=self.video_dir,
                    runs_dir=self.runs_dir,
                )
                self._send_json(res)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
            return

        if parsed.path == "/api/v7/director/episode/apply-cast":
            payload = self._read_json_body()
            try:
                res = studio_director_v7.apply_cast_to_episode(
                    payload,
                    runs_dir=self.runs_dir,
                    video_dir=self.video_dir,
                    channels_dir=self.channels_dir,
                )
                self._send_json(res)
            except FileNotFoundError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
            return

        if parsed.path == "/api/v7/director/scaffold-v7":
            payload = self._read_json_body()
            try:
                res = studio_director_v7.scaffold_v7_episode(
                    payload,
                    runs_dir=self.runs_dir,
                    video_dir=self.video_dir,
                    channels_dir=self.channels_dir,
                )
                self._send_json(res)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
            return

        if parsed.path == "/api/v7/director/apply-style":
            payload = self._read_json_body()
            try:
                res = studio_director_v7.apply_style_to_episode(
                    payload,
                    runs_dir=self.runs_dir,
                    video_dir=self.video_dir,
                    channels_dir=self.channels_dir,
                )
                self._send_json(res)
            except FileNotFoundError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status_code=HTTPStatus.BAD_REQUEST)
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Action not found")


def run_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    channel_map_path: Path = DEFAULT_CHANNEL_MAP_PATH,
    metrics_path: Path = DEFAULT_METRICS_PATH,
    history_path: Path = DEFAULT_HISTORY_PATH,
    export_paths: Optional[List[Path]] = None,
) -> None:
    """Start local dashboard web server."""
    DashboardHTTPHandler.channel_map_path = channel_map_path
    DashboardHTTPHandler.metrics_path = metrics_path
    DashboardHTTPHandler.history_path = history_path
    if export_paths is not None:
        DashboardHTTPHandler.export_paths = export_paths

    # Ensure metrics exist before serving
    if not metrics_path.exists():
        logger.info("Initializing baseline metrics snapshot...")
        collect_dashboard_metrics(channel_map_path, metrics_path)

    try:
        os.nice(3)
    except OSError:
        pass
    try:
        oom_p = Path("/proc/self/oom_score_adj")
        if oom_p.read_text(encoding="utf-8").strip() == "0":
            oom_p.write_text("200\n", encoding="utf-8")
    except OSError:
        pass
    _trim_process_memory(0.0)

    server = ThreadingHTTPServer((host, port), DashboardHTTPHandler)
    logger.info("=" * 70)
    logger.info("  🚀 Video Pilot YouTube Fleet Dashboard Server (V3) Running!")
    logger.info("  Dashboard URL : http://%s:%d", host, port)
    logger.info("  Metrics API   : http://%s:%d/api/metrics", host, port)
    logger.info("  Press Ctrl+C to terminate.")
    logger.info("=" * 70)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Dashboard server shutting down gracefully.")
    finally:
        server.server_close()


def main() -> int:
    parser = argparse.ArgumentParser(description="YouTube Fleet Analytics & Management Dashboard (V3)")
    parser.add_argument("--channel-map", type=Path, default=DEFAULT_CHANNEL_MAP_PATH, help="Path to channel map SSOT")
    parser.add_argument("--output", type=Path, default=DEFAULT_METRICS_PATH, help="Path to output metrics JSON")
    parser.add_argument("--history", type=Path, default=DEFAULT_HISTORY_PATH, help="Path to dashboard history JSONL")
    parser.add_argument("--export-html", type=Path, default=None, help="Export standalone HTML dashboard to custom path")
    parser.add_argument("--sync-map", action="store_true", help="Sync discovered public videos into channel map")
    parser.add_argument("--force-full", action="store_true", help="Force full watch-page scrape bypassing incremental cache")
    parser.add_argument("--workers", type=int, default=32, help="Concurrent HTTP worker threads")
    parser.add_argument("--serve", action="store_true", help="Launch local dashboard web server")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Dashboard server host")
    parser.add_argument("--port", type=int, default=8765, help="Dashboard server port")
    parser.add_argument("--open-studio", type=str, help="Launch dedicated Chrome Studio profile for channel")

    args = parser.parse_args()

    if args.open_studio:
        res = launch_channel_chrome_studio(args.open_studio, args.channel_map)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("status") == "ok" else 1

    extra_export_paths = [args.export_html] if args.export_html else []

    if args.sync_map:
        synced = sync_discovered_videos_to_channel_map(args.channel_map)
        logger.info("CLI sync-map completed: %d new videos added to channel map.", synced)

    if args.serve:
        run_server(
            host=args.host,
            port=args.port,
            channel_map_path=args.channel_map,
            metrics_path=args.output,
            history_path=args.history,
            export_paths=extra_export_paths,
        )
        return 0

    # Default CLI mode: Fetch live metrics, export standalone HTML & print ASCII table
    data = collect_dashboard_metrics(
        channel_map_path=args.channel_map,
        output_path=args.output,
        max_workers=args.workers,
        force_full=args.force_full,
    )
    export_all_standalone_dashboards(data, extra_export_paths)
    table_str = render_ascii_table(data)
    print("\n" + table_str + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
