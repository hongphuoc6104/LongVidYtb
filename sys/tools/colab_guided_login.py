#!/usr/bin/env python3
"""Guided interactive Colab multi-account OAuth login assistant.

Reads Colab accounts (~/.config/video-pilot/colab/) and Flow Chrome profiles
(~/.config/video-pilot/flow/ + Chrome Local State/Preferences), builds a queue of:
  1. Duplicate Colab slots (e.g. account-06, 07, 09, 11, 14) paired with unlogged
     Flow profiles so duplicate emails are replaced first.
  2. New Colab slots (account-21+) paired with remaining unlogged Flow profiles.

For each item, opens a visible Chrome window ALREADY signed into the matching
Flow profile at the generated Colab OAuth URL so the user only clicks Allow and
pastes the authorization code back into this terminal.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
SYS_DIR = REPO_ROOT / "sys"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SYS_DIR) not in sys.path:
    sys.path.insert(0, str(SYS_DIR))

LOGIN_HELPER_PATH = SYS_DIR / "colab_bridge" / "login_helper.py"


def _google_identity_hash(email: str) -> str:
    norm = (email or "").strip().lower()
    if not norm:
        return ""
    return "google:" + hashlib.sha256(norm.encode("utf-8")).hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _extract_chrome_profile_email(user_data_dir: Path, profile_dir: str) -> str:
    """Read-only lookup of Google account email from Chrome Local State / Preferences."""
    ls_data = _read_json(user_data_dir / "Local State")
    info_cache = (ls_data.get("profile") or {}).get("info_cache") or {}
    if isinstance(info_cache, dict):
        entry = info_cache.get(profile_dir)
        if isinstance(entry, dict):
            user_name = str(entry.get("user_name") or "").strip().lower()
            if user_name:
                return user_name

    prefs_data = _read_json(user_data_dir / profile_dir / "Preferences")
    acct_info = prefs_data.get("account_info")
    if isinstance(acct_info, list):
        for item in acct_info:
            if isinstance(item, dict) and item.get("email"):
                return str(item["email"]).strip().lower()
    return ""


def _slot_sort_key(account_id: str) -> tuple[int, str]:
    m = re.search(r"(\d+)$", account_id)
    return (int(m.group(1)) if m else 999999, account_id)


def resolve_colab_python(colab_bin: str | Path | None = None) -> str:
    """Resolve the Python interpreter used by the `colab` CLI (contains `colab_cli`)."""
    candidate = colab_bin or shutil.which("colab") or (Path.home() / ".local/bin/colab")
    p = Path(candidate)
    if p.is_file():
        try:
            first = p.read_text(encoding="utf-8", errors="ignore").splitlines()[0].strip()
            if first.startswith("#!/") and Path(first[2:].strip()).exists():
                return first[2:].strip()
        except OSError:
            pass
    return sys.executable


def resolve_chrome_binary() -> str:
    """Locate desktop Google Chrome / Chromium executable."""
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    raise FileNotFoundError("Google Chrome / Chromium binary not found in PATH")


def build_chrome_launch_command(
    *,
    chrome_bin: str,
    user_data_dir: str | Path,
    profile_directory: str,
    auth_url: str,
) -> list[str]:
    """Build visible Chrome launch argv opening the exact Flow profile straight to auth_url."""
    cmd = [
        str(chrome_bin),
        f"--user-data-dir={user_data_dir}",
    ]
    if profile_directory:
        cmd.append(f"--profile-directory={profile_directory}")
    cmd.extend(
        [
            "--new-window",
            "--no-first-run",
            "--no-default-browser-check",
            str(auth_url),
        ]
    )
    return cmd


def _find_pids_using_user_data_dir(user_data_dir: Path) -> list[int]:
    """Return PIDs of Chrome processes running specifically against `user_data_dir`."""
    target = f"--user-data-dir={user_data_dir}"
    try:
        out = subprocess.check_output(["pgrep", "-af", target], text=True, stderr=subprocess.DEVNULL)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return []
    pids: list[int] = []
    for line in out.splitlines():
        parts = line.strip().split(None, 1)
        if not parts:
            continue
        try:
            pid = int(parts[0])
        except ValueError:
            continue
        cmd_str = parts[1] if len(parts) > 1 else ""
        if target in cmd_str and "--type=" not in cmd_str:
            pids.append(pid)
    return pids


def stop_profile_chrome_if_running(user_data_dir: Path, *, headless_only: bool = True) -> None:
    """Stop Chrome instances holding `user_data_dir` so opening a visible tab works cleanly."""
    if not str(user_data_dir).strip():
        return
    target = f"--user-data-dir={user_data_dir}"
    try:
        out = subprocess.check_output(["pgrep", "-af", target], text=True, stderr=subprocess.DEVNULL)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return
    for line in out.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) < 2:
            continue
        cmd_str = parts[1]
        if target not in cmd_str:
            continue
        if headless_only and "--headless" not in cmd_str:
            continue
        try:
            pid = int(parts[0])
            os.kill(pid, signal.SIGTERM)
        except (ValueError, ProcessLookupError, PermissionError):
            continue


def build_guided_login_queue(
    *,
    config_root: Path | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build dynamic login queue pairing unlogged Flow Chrome profiles with Colab slots."""
    cfg_root = config_root or (Path.home() / ".config")
    colab_dir = cfg_root / "video-pilot" / "colab"
    flow_dir = cfg_root / "video-pilot" / "flow"

    accounts_data = _read_json(colab_dir / "accounts.json")
    health_data = _read_json(colab_dir / "colab-health.json")
    flow_profiles_data = _read_json(flow_dir / "profiles.json")
    flow_credits_data = _read_json(flow_dir / "credits.json")

    registered_profiles = flow_profiles_data.get("profiles") or []
    credits_profiles = flow_credits_data.get("profiles") or {}

    flow_records: dict[str, dict[str, Any]] = {}
    email_to_flow_ids: dict[str, list[str]] = {}
    hash_to_email: dict[str, str] = {}

    for prof in registered_profiles:
        if not isinstance(prof, dict) or not prof.get("id"):
            continue
        pid = str(prof["id"])
        udd = Path(str(prof.get("user_data_dir") or ""))
        pdir = str(prof.get("directory") or "")
        declared_email = str(prof.get("email") or "").strip().lower()
        chrome_email = _extract_chrome_profile_email(udd, pdir) if udd.is_dir() else ""
        email = declared_email or chrome_email
        cred_entry = credits_profiles.get(pid) if isinstance(credits_profiles, dict) else None
        ident = _google_identity_hash(email)
        rec = {
            "profile_id": pid,
            "email": email,
            "identity_hash": ident,
            "user_data_dir": str(udd) if str(udd) else "",
            "directory": pdir,
            "credits_remaining": cred_entry.get("credits_remaining") if isinstance(cred_entry, dict) else None,
        }
        flow_records[pid] = rec
        if email:
            email_to_flow_ids.setdefault(email, []).append(pid)
            hash_to_email[ident] = email

    # Scan Chrome CDP dirs for any extra emails not in profiles.json
    if cfg_root.is_dir():
        for cdp_dir in sorted(cfg_root.iterdir()):
            if not cdp_dir.is_dir() or not cdp_dir.name.startswith("google-chrome-cdp"):
                continue
            ls_data = _read_json(cdp_dir / "Local State")
            info_cache = (ls_data.get("profile") or {}).get("info_cache") or {}
            if not isinstance(info_cache, dict):
                continue
            for _, meta in info_cache.items():
                if not isinstance(meta, dict):
                    continue
                em = str(meta.get("user_name") or "").strip().lower()
                if em:
                    hash_to_email.setdefault(_google_identity_hash(em), em)

    health_by_id = {
        str(item["id"]): item
        for item in (health_data.get("accounts") or [])
        if isinstance(item, dict) and item.get("id")
    }
    account_ids = sorted(
        {
            *(str(a["id"]) for a in (accounts_data.get("accounts") or []) if isinstance(a, dict) and a.get("id")),
            *health_by_id.keys(),
        },
        key=_slot_sort_key,
    )

    identity_groups: dict[str, list[str]] = {}
    for aid in account_ids:
        srv = (health_by_id.get(aid) or {}).get("server_assignment") or {}
        ident = str(srv.get("identity") or "")
        if ident and (colab_dir / "profiles" / aid / "token.json").is_file():
            identity_groups.setdefault(ident, []).append(aid)

    duplicate_slots: list[dict[str, str]] = []
    for ident, aids in sorted(identity_groups.items(), key=lambda kv: _slot_sort_key(kv[1][0])):
        sorted_aids = sorted(aids, key=_slot_sort_key)
        for dup_id in sorted_aids[1:]:
            duplicate_slots.append(
                {
                    "duplicate_account_id": dup_id,
                    "shares_identity_with": sorted_aids[0],
                    "duplicate_email": hash_to_email.get(ident, ""),
                }
            )
    duplicate_slots.sort(key=lambda d: _slot_sort_key(d["duplicate_account_id"]))
    logged_hashes = set(identity_groups.keys())

    # Deduplicate unlogged Flow profiles by email in sorted profile_id order
    unlogged_unique: list[dict[str, Any]] = []
    seen_emails: set[str] = set()
    for pid in sorted(flow_records):
        rec = flow_records[pid]
        em = rec["email"]
        ident = rec["identity_hash"]
        if not em or ident in logged_hashes or em in seen_emails:
            continue
        if not rec["user_data_dir"] or not Path(rec["user_data_dir"]).is_dir():
            continue
        seen_emails.add(em)
        unlogged_unique.append(
            {
                "flow_profile_id": pid,
                "all_flow_profile_ids": email_to_flow_ids.get(em, [pid]),
                "email": em,
                "user_data_dir": rec["user_data_dir"],
                "directory": rec["directory"],
                "credits_remaining": rec["credits_remaining"],
            }
        )

    existing_slot_set = set(account_ids)
    # Also find any registered slot missing token.json (empty/removed slot ready for login)
    empty_registered_slots = [
        aid
        for aid in account_ids
        if not (colab_dir / "profiles" / aid / "token.json").is_file()
    ]

    queue: list[dict[str, Any]] = []
    next_slot_num = 21
    for idx, item in enumerate(unlogged_unique):
        if idx < len(duplicate_slots):
            dup = duplicate_slots[idx]
            target_id = dup["duplicate_account_id"]
            slot_type = "replace_duplicate_slot"
            note = f"trùng {dup['shares_identity_with']} ({dup['duplicate_email']})"
        elif empty_registered_slots:
            target_id = empty_registered_slots.pop(0)
            slot_type = "replace_empty_slot"
            note = "slot trống chưa có token"
        else:
            while f"account-{next_slot_num:02d}" in existing_slot_set:
                next_slot_num += 1
            target_id = f"account-{next_slot_num:02d}"
            existing_slot_set.add(target_id)
            next_slot_num += 1
            slot_type = "new_colab_slot"
            note = "slot mới"

        queue.append(
            {
                "target_colab_account_id": target_id,
                "slot_type": slot_type,
                "note": note,
                "flow_profile_id": item["flow_profile_id"],
                "all_flow_profile_ids": item["all_flow_profile_ids"],
                "email": item["email"],
                "user_data_dir": item["user_data_dir"],
                "directory": item["directory"],
                "credits_remaining": item["credits_remaining"],
            }
        )

    summary = {
        "colab_total_slots": len(account_ids),
        "colab_unique_identities": len(identity_groups),
        "duplicate_slots_remaining": len(duplicate_slots),
        "unlogged_unique_flow_emails": len(unlogged_unique),
        "queue_length": len(queue),
    }
    return queue, summary


def get_oauth_url(account_id: str, *, colab_python: str) -> str:
    res = subprocess.run(
        [colab_python, str(LOGIN_HELPER_PATH), "get-url", account_id],
        capture_output=True,
        text=True,
        check=True,
    )
    for line in res.stdout.splitlines():
        if line.startswith("AUTH_URL="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError(f"Could not parse AUTH_URL from login_helper output: {res.stdout}\n{res.stderr}")


def purge_duplicate_slot_before_save(account_id: str) -> None:
    """Safely clear an existing duplicate Colab profile's old token/session before saving new code."""
    from colab_bridge import accounts as colab_accounts

    try:
        colab_accounts.remove(account_id, delete_files=True)
    except ValueError:
        dest = colab_accounts.folder(account_id)
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)


def exchange_oauth_code(account_id: str, code: str, *, colab_python: str) -> None:
    res = subprocess.run(
        [colab_python, str(LOGIN_HELPER_PATH), "exchange", account_id, code.strip()],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0 or "SUCCESS" not in res.stdout:
        raise RuntimeError(f"OAuth exchange failed for {account_id}: {res.stdout}\n{res.stderr}")


def _print_queue_table(queue: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    print(
        f"\n=== Colab Guided Login Queue ({summary['queue_length']} mục | "
        f"{summary['colab_unique_identities']} duy nhất hiện tại | "
        f"{summary['duplicate_slots_remaining']} slot trùng) ==="
    )
    for i, item in enumerate(queue, 1):
        cred = item["credits_remaining"]
        cred_str = f"{cred}c" if cred is not None else "?c"
        print(
            f"  [{i:02d}] {item['target_colab_account_id']:<10} | {item['slot_type']:<22} | "
            f"{item['flow_profile_id']:<12} ({cred_str:>5}) | {item['email']} | "
            f"{item['user_data_dir']} [{item['directory']}]"
        )
    print("")


def _run_interactive_queue(
    queue: list[dict[str, Any]],
    *,
    no_browser: bool = False,
) -> int:
    if not queue:
        print("Không còn tài khoản trùng hoặc profile Flow nào chưa đăng nhập Colab.")
        return 0

    colab_python = resolve_colab_python()
    chrome_bin = None if no_browser else resolve_chrome_binary()
    saved_count = 0

    for idx, item in enumerate(queue, 1):
        acc_id = item["target_colab_account_id"]
        slot_type = item["slot_type"]
        email = item["email"]
        pid = item["flow_profile_id"]
        udd = Path(item["user_data_dir"])
        pdir = item["directory"]

        print("\n" + "=" * 78)
        print(f"[{idx}/{len(queue)}] {acc_id} ({slot_type}: {item['note']})")
        print(f"   Profile Flow : {pid} | Gmail: {email} | Credits: {item['credits_remaining']}")
        print(f"   Chrome Profile: {udd} [{pdir}]")

        auth_url = get_oauth_url(acc_id, colab_python=colab_python)
        print(f"   OAuth URL    : {auth_url}")

        proc: subprocess.Popen[bytes] | None = None

        def _open_browser(
            target_url: str = auth_url,
            target_udd: Path = udd,
            target_pdir: str = pdir,
        ) -> subprocess.Popen[bytes] | None:
            if no_browser or chrome_bin is None:
                return None
            stop_profile_chrome_if_running(target_udd, headless_only=True)
            cmd = build_chrome_launch_command(
                chrome_bin=chrome_bin,
                user_data_dir=target_udd,
                profile_directory=target_pdir,
                auth_url=target_url,
            )
            return subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )

        proc = _open_browser()
        try:
            while True:
                try:
                    raw = input("Dán mã xác thực (hoặc [r]=mở lại trình duyệt, [s]=bỏ qua, [q]=thoát): ").strip()
                except (EOFError, KeyboardInterrupt):
                    print("\nĐã dừng theo yêu cầu người dùng.")
                    return 0

                low = raw.lower()
                if low == "q":
                    print(f"Đã lưu {saved_count} tài khoản trong phiên này. Thoát.")
                    return 0
                if low == "s":
                    print(f"Bỏ qua {acc_id} ({email}).")
                    break
                if low == "r":
                    auth_url = get_oauth_url(acc_id, colab_python=colab_python)
                    print(f"Đã tạo OAuth URL mới: {auth_url}")
                    if proc and proc.poll() is None:
                        proc.terminate()
                    proc = _open_browser(target_url=auth_url)
                    continue
                if not raw:
                    print("Mã trống — hãy dán mã xác thực Google hoặc nhập [s] để bỏ qua.")
                    continue

                if slot_type == "replace_duplicate_slot":
                    purge_duplicate_slot_before_save(acc_id)
                try:
                    exchange_oauth_code(acc_id, raw, colab_python=colab_python)
                except Exception as exc:
                    print(f"❌ Lỗi xác thực {acc_id}: {exc}")
                    print("Nhập [r] để mở lại trình duyệt lấy mã mới, hoặc [s] để bỏ qua.")
                    continue

                saved_count += 1
                print(f"✅ Đã lưu thành công {acc_id} <- {pid} ({email})")
                break
        finally:
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()

    print(f"\nHoàn tất phiên đăng nhập: đã lưu {saved_count}/{len(queue)} tài khoản.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Interactive Chrome-guided Google Colab OAuth login assistant for unlogged Flow profiles."
    )
    parser.add_argument("--list", action="store_true", help="Preview remaining duplicate & unlogged slots without opening Chrome.")
    parser.add_argument("--replace-duplicates-only", action="store_true", help="Login only duplicate slots (account-06, 07, 09, 11, 14).")
    parser.add_argument("--only", default="", help="Comma-separated target Colab account IDs to process (e.g. account-06,account-07).")
    parser.add_argument("--all", action="store_true", help="Run interactively through all queued slots.")
    parser.add_argument("--no-browser", action="store_true", help="Do not launch Chrome; print OAuth URLs only.")
    args = parser.parse_args(argv)

    queue, summary = build_guided_login_queue()
    if args.replace_duplicates_only:
        queue = [item for item in queue if item["slot_type"] == "replace_duplicate_slot"]
    elif args.only.strip():
        wanted = {x.strip() for x in args.only.split(",") if x.strip()}
        queue = [item for item in queue if item["target_colab_account_id"] in wanted]

    _print_queue_table(queue, summary)
    if args.list or (not args.all and not args.replace_duplicates_only and not args.only.strip()):
        if not args.list:
            print("Gợi ý: chạy với `--replace-duplicates-only`, `--only account-06,account-07`, hoặc `--all` để tự động mở Chrome đăng nhập từng tài khoản.")
        return 0

    return _run_interactive_queue(queue, no_browser=args.no_browser)


if __name__ == "__main__":
    raise SystemExit(main())
