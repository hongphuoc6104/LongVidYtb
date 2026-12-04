"""Unit tests for sys/tools/colab_guided_login.py."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from sys.tools import colab_guided_login as cgl
from unittest import mock

import pytest


def _id_hash(email: str) -> str:
    return "google:" + hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()


def test_build_guided_login_queue_pairs_duplicates_then_new_slots(tmp_path: Path) -> None:
    cfg = tmp_path / ".config"
    colab_dir = cfg / "video-pilot" / "colab"
    flow_dir = cfg / "video-pilot" / "flow"
    colab_dir.mkdir(parents=True)
    flow_dir.mkdir(parents=True)

    # Create 2 real Flow profile chrome dirs
    p11_dir = cfg / "google-chrome-cdp-p11"
    p18_dir = cfg / "google-chrome-cdp-p18"
    p1_dir = cfg / "google-chrome-cdp-p1"
    for d in (p11_dir, p18_dir, p1_dir):
        d.mkdir(parents=True)

    for aid in ("account-01", "account-06"):
        prof = colab_dir / "profiles" / aid
        prof.mkdir(parents=True)
        (prof / "token.json").write_text('{"token":"ok"}')

    (colab_dir / "accounts.json").write_text(
        json.dumps(
            {
                "preferred": "account-01",
                "accounts": [
                    {"id": "account-01", "enabled": True},
                    {"id": "account-06", "enabled": True},
                ],
            }
        )
    )
    (colab_dir / "colab-health.json").write_text(
        json.dumps(
            {
                "accounts": [
                    {"id": "account-01", "server_assignment": {"identity": _id_hash("a1@gmail.com")}},
                    {"id": "account-06", "server_assignment": {"identity": _id_hash("a1@gmail.com")}},
                ]
            }
        )
    )
    (flow_dir / "profiles.json").write_text(
        json.dumps(
            {
                "profiles": [
                    {
                        "id": "profile_1",
                        "user_data_dir": str(p1_dir),
                        "directory": "Profile 1",
                        "email": "a1@gmail.com",
                    },
                    {
                        "id": "profile_11",
                        "user_data_dir": str(p11_dir),
                        "directory": "Profile 11",
                        "email": "new11@gmail.com",
                    },
                    {
                        "id": "profile_18",
                        "user_data_dir": str(p18_dir),
                        "directory": "Profile 18",
                        "email": "new18@gmail.com",
                    },
                ]
            }
        )
    )
    (flow_dir / "credits.json").write_text(
        json.dumps(
            {
                "profiles": {
                    "profile_11": {"credits_remaining": 1050},
                    "profile_18": {"credits_remaining": 50},
                }
            }
        )
    )

    queue, summary = cgl.build_guided_login_queue(config_root=cfg)
    assert summary["duplicate_slots_remaining"] == 1
    assert summary["unlogged_unique_flow_emails"] == 2
    assert len(queue) == 2

    assert queue[0]["target_colab_account_id"] == "account-06"
    assert queue[0]["slot_type"] == "replace_duplicate_slot"
    assert queue[0]["flow_profile_id"] == "profile_11"
    assert queue[0]["email"] == "new11@gmail.com"
    assert queue[0]["user_data_dir"] == str(p11_dir)
    assert queue[0]["directory"] == "Profile 11"

    assert queue[1]["target_colab_account_id"] == "account-21"
    assert queue[1]["slot_type"] == "new_colab_slot"
    assert queue[1]["flow_profile_id"] == "profile_18"
    assert queue[1]["email"] == "new18@gmail.com"


def test_build_chrome_launch_command_contains_exact_profile_flags() -> None:
    cmd = cgl.build_chrome_launch_command(
        chrome_bin="/usr/bin/google-chrome",
        user_data_dir="/home/user/.config/google-chrome-cdp-p11",
        profile_directory="Profile 11",
        auth_url="https://accounts.google.com/o/oauth2/auth?foo=bar",
    )
    assert cmd[0] == "/usr/bin/google-chrome"
    assert "--user-data-dir=/home/user/.config/google-chrome-cdp-p11" in cmd
    assert "--profile-directory=Profile 11" in cmd
    assert "--new-window" in cmd
    assert cmd[-1] == "https://accounts.google.com/o/oauth2/auth?foo=bar"


def test_list_cli_exits_zero_without_spawning_chrome(capsys: pytest.CaptureFixture[str]) -> None:
    fake_queue = [
        {
            "target_colab_account_id": "account-06",
            "slot_type": "replace_duplicate_slot",
            "note": "trùng account-03",
            "flow_profile_id": "profile_11",
            "all_flow_profile_ids": ["profile_11"],
            "email": "bkphuong83@gmail.com",
            "user_data_dir": "/tmp/chrome-p11",
            "directory": "Profile 11",
            "credits_remaining": 1050,
        }
    ]
    fake_summary = {
        "colab_total_slots": 20,
        "colab_unique_identities": 15,
        "duplicate_slots_remaining": 5,
        "unlogged_unique_flow_emails": 24,
        "queue_length": 1,
    }
    with (
        mock.patch.object(cgl, "build_guided_login_queue", return_value=(fake_queue, fake_summary)),
        mock.patch("subprocess.Popen") as popen_mock,
    ):
        rc = cgl.main(["--list"])
    assert rc == 0
    popen_mock.assert_not_called()
    out = capsys.readouterr().out
    assert "account-06" in out
    assert "bkphuong83@gmail.com" in out
