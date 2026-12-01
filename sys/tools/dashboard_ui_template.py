"""Modular Web UI Loader for Video Pilot Studio V5 (`sys/dashboard/`).

Replaces the legacy 5,087-line inline HTML template with modular HTML/CSS/JS files
under `sys/dashboard/` while remaining 100% compatible with standalone HTML exports
and existing dashboard tests.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional

SYS_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = SYS_DIR.parent
DASHBOARD_DIR = SYS_DIR / "dashboard"

for _p in (str(REPO_ROOT), str(SYS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _read_asset(name: str) -> str:
    path = DASHBOARD_DIR / name
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def _build_base_template() -> str:
    html = _read_asset("index.html")
    css = "\n\n".join(part for part in (_read_asset("styles.css"), _read_asset("director_v7.css")) if part)
    legacy_html = _read_asset("legacy_compat.html")
    legacy_js = _read_asset("legacy_compat.js")
    app_js = _read_asset("app.js")
    director_v7_js = _read_asset("director_v7.js")
    combined_js = "\n\n".join(part for part in (legacy_js, app_js, director_v7_js) if part)
    return (
        html.replace("/* {{INLINE_STYLES}} */", css)
        .replace("<!-- {{LEGACY_COMPAT_DOM}} -->", legacy_html)
        .replace("/* {{INLINE_SCRIPT}} */", combined_js)
    )


HTML_TEMPLATE: str = _build_base_template()


def get_dashboard_html(embedded_data: Optional[Dict[str, Any]] = None) -> str:
    """Render the self-contained Studio V5 HTML document, optionally embedding snapshot JSON."""
    template = _build_base_template()
    if embedded_data is not None:
        enriched = dict(embedded_data)
        if "review_queue" not in enriched:
            try:
                rq_path = SYS_DIR / "channels" / "video_review_queue.json"
                if rq_path.is_file():
                    enriched["review_queue"] = json.loads(rq_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        if "fleet_lifecycle" not in enriched:
            try:
                from channels.lifecycle_ssot import load_fleet_lifecycle

                enriched["fleet_lifecycle"] = load_fleet_lifecycle()
            except Exception:
                pass
        safe_json = json.dumps(enriched, ensure_ascii=False).replace("</", "<\\/")
        embedded_script = (
            f'<script id="__INITIAL_DATA__" type="application/json">\n{safe_json}\n</script>\n'
            "<script>\n"
            "  window.__INITIAL_DASHBOARD_DATA__ = "
            "JSON.parse(document.getElementById('__INITIAL_DATA__').textContent);\n"
            "</script>"
        )
    else:
        embedded_script = "<script>\n  window.__INITIAL_DASHBOARD_DATA__ = null;\n</script>"

    return template.replace("<!-- {{EMBEDDED_DATA_SCRIPT}} -->", embedded_script)
