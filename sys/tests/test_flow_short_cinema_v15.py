"""Tests for V15.0 Specialized `vp-flow-short-cinema` Skill, East Asian Lock, Multi-Voice Flow Audio & 5-Layer BGM/SFX Mix."""
from __future__ import annotations

import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
SYS_DIR = REPO_ROOT / "sys"
if str(SYS_DIR) not in sys.path:
    sys.path.insert(0, str(SYS_DIR))


def test_east_asian_physiognomy_lock_roster_preservation_and_split_detector(tmp_path: Path) -> None:
    from short_engine.character_bible import (
        EAST_ASIAN_DAI_VIET_PHYSIOGNOMY_LOCK,
        apply_cast_continuity_to_spec,
        detect_horizontal_panel_split,
    )

    spec = {
        "channel_id": "su_ke_lai",
        "ethnicity_lock": "east_asian_viet_sinosphere",
        "character_roster": [
            {
                "character_id": "dai_viet_troop",
                "name_vi": "Chiến sĩ Đại Việt",
                "faction": "dai_viet",
                "face_and_age_dna": "Sun-tanned 30-year-old East Asian Vietnamese warrior with jet-black topknot",
                "armor_and_wardrobe_lock": "Bronze-trimmed dark indigo leather lamellar cuirass",
                "signature_props": "Long wooden war spear",
            }
        ],
        "beats": [
            {
                "beat_id": "B00",
                "beat_index": 0,
                "flow_audio_mode": "flow_dialogue",
                "character_ids": ["dai_viet_troop"],
                "prompt": "Medium 3/4 shot of armored warrior gesturing forward at dawn, mouths closed.",
                "tts_text": "Mũi tiên phong tiến sát thành đá.",
            },
            {
                "beat_id": "B01",
                "beat_index": 1,
                "person_count": 0,
                "prompt": "Empty rain-soaked wooden pontoon boat floating silently across mist.",
                "tts_text": "Những con thuyền rỗng lặng lẽ áp sát.",
            },
        ],
    }

    enriched = apply_cast_continuity_to_spec(spec, channel_id="su_ke_lai")
    assert enriched["beats"][0]["character_ids"] == ["dai_viet_troop"]
    assert "zero caucasian" in enriched["beats"][0]["prompt"].lower()
    assert EAST_ASIAN_DAI_VIET_PHYSIOGNOMY_LOCK[:40] in enriched["beats"][0]["prompt"]
    # Foreground flow_dialogue beat must strip silent mouth-closed lock
    assert "mouths closed" not in enriched["beats"][0]["prompt"].lower()
    assert "lips moving in exact natural sync" in enriched["beats"][0]["prompt"].lower()
    # Non-human beat respects person_count == 0
    assert EAST_ASIAN_DAI_VIET_PHYSIOGNOMY_LOCK not in enriched["beats"][1]["prompt"]

    # Clean unbroken vertical frame passes horizontal split detector
    clean_png = tmp_path / "clean.png"
    rng = np.random.default_rng(7)
    clean_arr = rng.integers(50, 180, (192, 108, 3), dtype=np.uint8)
    Image.fromarray(clean_arr, "RGB").save(clean_png)
    assert detect_horizontal_panel_split(clean_png) is False

    # 2-panel stacked diptych with dark mid bar fails split detector
    split_png = tmp_path / "split.png"
    split_arr = clean_arr.copy()
    split_arr[94:98, :, :] = 12
    Image.fromarray(split_arr, "RGB").save(split_png)
    assert detect_horizontal_panel_split(split_png) is True


def test_per_clip_no_talking_guard_and_v15_isolated_video_prompt() -> None:
    from flow_video.chain_planner import build_scene_pair_tasks
    from flow_video.models import ScenePairSpec
    from short_engine.flow_stage import format_isolated_flow_video_prompt

    # Flow dialogue & battle cry strip silent tags and inject speech/shout instructions
    p_dlg = format_isolated_flow_video_prompt(
        {
            "beat_id": "B00",
            "flow_audio_mode": "flow_dialogue",
            "spoken_line": "Đánh thẳng Ung Châu!",
            "voice_dna_lock": "Male 55yo Vietnamese supreme commander, resonant deep baritone 108Hz",
            "sfx_cue": "steel sword unsheathing and dawn wind",
        },
        "Push-in onto Lý Thường Kiệt unsheathing blade, mouths closed, zero lip-flap.",
        ethnicity_lock="east_asian_viet_sinosphere",
    )
    assert "mouths closed" not in p_dlg.lower()
    assert "zero lip-flap" not in p_dlg.lower()
    assert "zero caucasian" in p_dlg.lower()
    assert "Đánh thẳng Ung Châu!" in p_dlg
    assert "Zero background music" in p_dlg or "No background music" in p_dlg

    p_cry = format_isolated_flow_video_prompt(
        {
            "beat_id": "B11",
            "flow_audio_mode": "flow_battle_cry",
            "spoken_line": "Xung phong! Phá thành!",
            "sfx_cue": "thunderous war drums",
        },
        "Wide charge over stone wall, no talking.",
        ethnicity_lock="east_asian_viet_sinosphere",
    )
    assert "roar ferocious battle cries" in p_cry
    assert "Xung phong! Phá thành!" in p_cry
    assert "no talking" not in p_cry.lower()

    # Per-clip ScenePairSpec.no_talking_prompt_guard overrides global True inside build_scene_pair_tasks
    pairs = [
        ScenePairSpec(id="B00", start_image_path="/tmp/b0.png", motion_prompt=p_dlg, transition_mode="seam", no_talking_prompt_guard=False),
        ScenePairSpec(id="B01", start_image_path="/tmp/b1.png", motion_prompt="Slow aerial valley flight.", transition_mode="seam", no_talking_prompt_guard=True),
    ]
    tasks = build_scene_pair_tasks(pairs, work_dir="/tmp/v15_test", no_talking_prompt_guard=True)
    assert "silence, mute, no speech" not in tasks[0].motion_prompt.lower()
    assert "no talking" in tasks[1].motion_prompt.lower()


def test_audio_lead_window_timestamp_shift_and_v15_soundstage_mix(tmp_path: Path) -> None:
    from short_engine import TARGET_SR
    from short_engine.audio_epic import _assemble_single_beat, write_short_v7_kinetic_cinema_ass_2k
    from short_engine.neural_soundstage_v5 import build_v15_flow_cinema_soundstage_mix

    raw_dir = tmp_path / "raw"
    post_dir = tmp_path / "post"
    raw_dir.mkdir()
    post_dir.mkdir()

    # Build a synthetic 1.2s narrator speech segment
    sr = TARGET_SR
    t = np.linspace(0.0, 1.2, int(sr * 1.2), endpoint=False)
    sig = (0.28 * np.sin(2.0 * np.pi * 210.0 * t) * 32767.0).astype(np.int16)
    with wave.open(str(raw_dir / "B00_seg00.wav"), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(sig.tobytes())

    res = _assemble_single_beat(
        {
            "beat_id": "B00",
            "delivery_mode": "punchy_hook",
            "pre_foley_lead_sec": 2.0,
            "post_foley_tail_sec": 0.25,
            "tts_text": "Vì sao bức tường đá lại sụp đổ?",
        },
        raw_dir=raw_dir,
        post_dir=post_dir,
    )
    assert res["pre_foley_lead_sec"] == 2.0
    assert res["post_foley_tail_sec"] == 0.25
    assert res["parts"][0]["local_start_sec"] >= 1.99
    assert res["duration_sec"] >= 3.25

    # ASS subtitle writer emits in_scene_subtitle during the pre_foley_lead window
    ass_p = tmp_path / "v15.ass"
    write_short_v7_kinetic_cinema_ass_2k(
        [],
        4.0,
        ass_p,
        beats_meta=[
            {
                "beat_id": "B00",
                "start_sec": 0.0,
                "pre_foley_lead_sec": 2.0,
                "flow_audio_mode": "flow_dialogue",
                "in_scene_subtitle": "[LÝ THƯỜNG KIỆT]: Đánh thẳng Ung Châu!",
            }
        ],
    )
    assert "[LÝ THƯỜNG KIỆT]: Đánh thẳng Ung Châu!" in ass_p.read_text(encoding="utf-8")

    # V15 5-layer soundstage extracts foreground Flow audio & mixes audible BGM (-12.8dB) + explicit sfx_cues
    clips_dir = tmp_path / "clips"
    clips_dir.mkdir()
    ffmpeg = subprocess.run(["which", "ffmpeg"], capture_output=True, text=True).stdout.strip()
    if ffmpeg:
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-f", "lavfi", "-i", "color=c=black:s=64x64:d=4.0:r=24",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=4.0",
                "-af", "volume=0.18",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-ac", "2",
                str(clips_dir / "clip_00.mp4"),
            ],
            check=True,
            capture_output=True,
        )
        n_samples = int(round(4.2 * sr))
        voice_buf = np.zeros((n_samples, 2), dtype=np.float32)
        # Keep [0..2.0s] silent for narrator so Flow foreground speech plays un-ducked, then active speech in [2.0..4.0s]
        tt_v = np.arange(int(2.0 * sr), dtype=np.float32) / sr
        voice_buf[int(2.0 * sr) : int(4.0 * sr), 0] = 0.18 * np.sin(2.0 * np.pi * 200.0 * tt_v)
        voice_buf[int(2.0 * sr) : int(4.0 * sr), 1] = voice_buf[int(2.0 * sr) : int(4.0 * sr), 0]

        bgm_buf, amb_buf, sfx_buf, diag = build_v15_flow_cinema_soundstage_mix(
            voice_buf,
            [{"index": 0, "beat_id": "B00", "act": 1, "role": "hook", "start_sec": 0.0, "end_sec": 4.0, "duration_sec": 4.0}],
            {
                "fps": 30,
                "poster_frames": 4,
                "bgm_plan": {"mode": "v15_flow_cinema_soundstage"},
                "sfx_cues": [{"beat_id": "B00", "stem": "taiko_war_drum.wav", "offset_sec": 0.1}],
                "beats": [{"beat_id": "B00", "flow_audio_mode": "flow_dialogue", "transition_mode": "seam"}],
            },
            clips_dir=clips_dir,
            work_dir=tmp_path / "work",
        )
        assert diag["mode"] == "v15_flow_cinema_soundstage"
        assert diag["bgm_pause_level_db"] == -12.8
        assert diag["explicit_sfx_count"] == 1
        assert float(np.max(np.abs(amb_buf[: int(1.9 * sr)]))) > 0.05
        assert float(np.max(np.abs(bgm_buf))) > 0.01
        assert float(np.max(np.abs(sfx_buf))) > 0.05


def test_vp_flow_short_cinema_skill_validator_cli(tmp_path: Path) -> None:
    skill_md = (REPO_ROOT / ".agents" / "skills" / "vp-flow-short-cinema" / "SKILL.md").read_text(encoding="utf-8")
    for slug in ("su_ke_lai", "co_the_ke", "ho_so_ky_la", "ban_do_quyen_luc", "chanh_niem_ke"):
        assert slug not in skill_md, f"Channel slug {slug!r} leaked into vp-flow-short-cinema/SKILL.md"

    validator = REPO_ROOT / ".agents" / "skills" / "vp-flow-short-cinema" / "scripts" / "validate_flow_short_cinema.py"
    assert validator.is_file()
    spec_p = tmp_path / "spec.json"
    spec_p.write_text(
        json.dumps(
            {
                "ethnicity_lock": "east_asian_viet_sinosphere",
                "bgm_plan": {"mode": "v15_flow_cinema_soundstage"},
                "beats": [
                    {
                        "beat_id": f"B{i:02d}",
                        "delivery_mode": ("punchy_hook", "tactical_breakdown", "dramatic_brake", "climax_heroic", "campfire_intrigue", "reflective_lesson")[i],
                        "flow_audio_mode": "flow_dialogue" if i == 1 else "flow_diegetic_bed",
                        "pre_foley_lead_sec": 2.0 if i == 1 else 0.0,
                        "prompt": "Armored East Asian warrior; zero Caucasian faces.",
                        "tts_text": [
                            "Thang gãy, tên rơi — nhưng ông thắng bằng đất!",
                            "Mùa đông năm ấy đại quân tiến về phía bắc rất nhanh chóng trong màn sương dày đặc.",
                            "Họ dừng lại.",
                            "Vì vậy tướng quân đổi sang đắp núi đất.",
                            "Từng thước cao dần.",
                            "Chính vì vậy thành đá sụp đổ chỉ sau một đêm.",
                        ][i],
                    }
                    for i in range(6)
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    res = subprocess.run(
        [str(SYS_DIR / ".venv" / "bin" / "python"), str(validator), "--spec", str(spec_p)],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"Validator failed: {res.stdout}\n{res.stderr}"
    rep = json.loads(res.stdout)
    assert rep["passed"] is True
    assert rep["metrics"]["foreground_flow_audio_beats"] == ["B01"]


def test_v16_anti_gong_midband_solemn_oath_chorus_doubler_and_clean_cuts(tmp_path: Path) -> None:
    import math

    from short_engine import TARGET_SR
    from short_engine.audio_epic import _assemble_single_beat
    from short_engine.neural_soundstage_v5 import (
        _apply_crowd_chorus_doubler,
        apply_anti_gong_spectral_guard,
        build_v15_flow_cinema_soundstage_mix,
    )
    from short_engine.render_single_pass import plan_chunked_render_timeline
    from voice_prosody import resolve_delivery_profile

    # 1. Dual-band anti-gong guard catches harsh 680Hz mid-band gong spike (520-2200Hz)
    sr = TARGET_SR
    rng = np.random.default_rng(16)
    tt = np.arange(sr, dtype=np.float32) / float(sr)
    mid_gong = (
        0.15 * np.sin(2.0 * math.pi * 110.0 * tt)
        + 0.02 * rng.normal(0.0, 1.0, sr).astype(np.float32)
        + 0.70 * np.sin(2.0 * math.pi * 680.0 * tt)
    ).astype(np.float32)
    guarded, stats = apply_anti_gong_spectral_guard(mid_gong, sr=sr, max_crest=38.0)
    assert stats["guarded"] is True
    assert stats["mid_crest_after"] < stats["mid_crest_before"]
    assert stats["band_rms_db_delta"] < -6.0

    # 2. solemn_oath delivery mode + max_atempo=1.16 prevents narrator rush
    prof = resolve_delivery_profile("solemn_oath")
    assert prof["omni_speed"] <= 1.0
    assert prof["atempo"] <= 1.06

    raw_dir = tmp_path / "raw"
    post_dir = tmp_path / "post"
    raw_dir.mkdir()
    post_dir.mkdir()
    wav_sig = (0.25 * np.sin(2.0 * math.pi * 190.0 * tt[: int(sr * 1.4)]) * 32767.0).astype(np.int16)
    with wave.open(str(raw_dir / "B02_seg00.wav"), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(wav_sig.tobytes())
    res_beat = _assemble_single_beat(
        {"beat_id": "B02", "delivery_mode": "solemn_oath", "tts_text": "Ngồi yên đợi giặc."},
        raw_dir=raw_dir,
        post_dir=post_dir,
        atempo_override=1.35,
        max_atempo=1.16,
    )
    assert res_beat["atempo_used"] <= 1.16

    # 3. Crowd chorus doubler creates wide stereo army chorus tail > 14ms
    dry_cry = np.zeros((int(sr * 0.5), 2), dtype=np.float32)
    dry_cry[1000:4000, :] = 0.35 * np.sin(2.0 * math.pi * 240.0 * tt[:3000])[:, None]
    doubled = _apply_crowd_chorus_doubler(dry_cry, sr=sr)
    assert float(np.max(np.abs(doubled[:, 0] - doubled[:, 1]))) > 0.01

    # 4. disable_synth_cut_whooshes skips per-cut noise whooshes & hud_tick pings, keeping Act-4 climax boost
    ffmpeg = subprocess.run(["which", "ffmpeg"], capture_output=True, text=True).stdout.strip()
    if ffmpeg:
        clips_dir = tmp_path / "clips2"
        clips_dir.mkdir()
        for ci in range(3):
            subprocess.run(
                [
                    ffmpeg, "-y",
                    "-f", "lavfi", "-i", "color=c=black:s=64x64:d=4.0:r=24",
                    "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=48000:duration=4.0",
                    "-af", "volume=0.12",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-ac", "2",
                    str(clips_dir / f"clip_{ci:02d}.mp4"),
                ],
                check=True,
                capture_output=True,
            )
        n_samp = int(round(12.2 * sr))
        vbuf = np.zeros((n_samp, 2), dtype=np.float32)
        tt_v = np.arange(int(2.0 * sr), dtype=np.float32) / float(sr)
        vbuf[int(1.8 * sr) : int(3.8 * sr), :] = 0.16 * np.sin(2.0 * math.pi * 180.0 * tt_v)[:, None]
        spec_mix = {
            "fps": 30,
            "poster_frames": 4,
            "disable_synth_cut_whooshes": True,
            "bgm_plan": {
                "mode": "v15_flow_cinema_soundstage",
                "pause_level_db": -6.0,
                "climax_boost_db": 4.5,
                "climax_beats": ["B02"],
            },
            "sfx_cues": [{"beat_id": "B02", "stem": "taiko_war_drum.wav", "offset_sec": 0.1}],
            "hud_stamps": [{"beat_id": "B00", "kind": "v7_hook_headline", "headline": "TEST"}],
            "beats": [
                {"beat_id": f"B{k:02d}", "act": (1 if k < 2 else 4), "flow_audio_mode": "flow_diegetic_bed", "transition_mode": "seam"}
                for k in range(3)
            ],
        }
        mbeats = [
            {"index": k, "beat_id": f"B{k:02d}", "act": (1 if k < 2 else 4), "role": "context", "start_sec": k * 4.0, "end_sec": (k + 1) * 4.0, "duration_sec": 4.0}
            for k in range(3)
        ]
        bgm_b, _, _, diag_b = build_v15_flow_cinema_soundstage_mix(
            vbuf, mbeats, spec_mix, clips_dir=clips_dir, work_dir=tmp_path / "w2",
        )
        kinds = {str(ev.get("kind")) for ev in diag_b["placed_events"]}
        assert "v7_cut_whoosh_hit" not in kinds
        assert "v7_hud_tick" not in kinds
        assert "v15_explicit_sfx" in kinds
        # Climax B02 [8..12s] should be noticeably louder than quiet B01 [4..8s]
        rms_b1 = float(np.sqrt(np.mean(bgm_b[int(4.4 * sr) : int(7.6 * sr)] ** 2)))
        rms_b2 = float(np.sqrt(np.mean(bgm_b[int(8.4 * sr) : int(11.6 * sr)] ** 2)))
        assert rms_b2 > rms_b1 * 1.25

    # 5. default_sub_cut_ratio=0.0 & cinema_clean_transitions disables white-flash zoom chops
    items, _, _ = plan_chunked_render_timeline(
        {
            "job_id": "v16_test",
            "viral_v7": True,
            "cinematic_v5": True,
            "default_sub_cut_ratio": 0.0,
            "cinema_clean_transitions": True,
            "beats": [
                {"beat_id": f"B{k:02d}", "beat_index": k, "act": 1, "role": "context", "duration_sec": 5.0, "exit_seam": "white_flash"}
                for k in range(3)
            ],
        },
        {"total_duration_sec": 15.0, "beats": [{"beat_id": f"B{k:02d}", "start_sec": k * 5.0, "end_sec": (k + 1) * 5.0, "duration_sec": 5.0} for k in range(3)]},
        visual_mode="smart_max_flow",
        require_media=False,
    )
    for item in items:
        assert item["sub_cut_ratio"] is None
        assert item["xfade_transition"] in ("hard_impact", "black_dip")

    # 6. Validator catches banned 'gong' prompt & stem
    validator = REPO_ROOT / ".agents" / "skills" / "vp-flow-short-cinema" / "scripts" / "validate_flow_short_cinema.py"
    bad_p = tmp_path / "bad_gong_spec.json"
    bad_p.write_text(
        json.dumps(
            {
                "ethnicity_lock": "east_asian_viet_sinosphere",
                "bgm_plan": {"mode": "v15_flow_cinema_soundstage", "orchestra_source": "cc0_epic_war"},
                "sfx_cues": [{"beat_id": "B00", "stem": "v5_bronze_temple_gong.wav"}],
                "beats": [
                    {
                        "beat_id": f"B{k:02d}",
                        "delivery_mode": ("punchy_hook", "tactical_breakdown", "dramatic_brake", "climax_heroic", "solemn_oath", "reflective_lesson")[k],
                        "flow_audio_mode": "flow_dialogue" if k == 0 else "flow_diegetic_bed",
                        "pre_foley_lead_sec": 2.0 if k == 0 else 0.0,
                        "sfx_prompt": "Distant iron watch gong" if k == 1 else "War drums",
                        "prompt": "East Asian commander; zero Caucasian faces.",
                        "tts_text": [
                            "Vì sao thành sụp?",
                            "Quân Tống đóng cửa thành đá rất kiên cố suốt nhiều ngày liền.",
                            "Mọi thứ dừng lại.",
                            "Nhưng ông đắp núi đất.",
                            "Đỉnh gò chạm thành.",
                            "Vì vậy quân ta phá vỡ vòng vây ngay trong bình minh.",
                        ][k],
                    }
                    for k in range(6)
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    bad_res = subprocess.run(
        [str(SYS_DIR / ".venv" / "bin" / "python"), str(validator), "--spec", str(bad_p)],
        capture_output=True,
        text=True,
    )
    assert bad_res.returncode == 1
    bad_rep = json.loads(bad_res.stdout)
    assert any("BANNED_METALLIC_GONG" in e for e in bad_rep["errors"])
    assert any("HOOK_DELAYED_BY_PRE_FOLEY_LEAD" in e for e in bad_rep["errors"])
    assert any("BANNED_COPYRIGHT_BGM_SOURCE" in e for e in bad_rep["errors"])


def test_v16_flow_cinema_short_scaffold_and_vp_cli_mode(tmp_path: Path, capsys) -> None:
    """Verify V16.0 scaffold builder, `./vp scaffold-short --mode flow_cinema`, and skill script pass all gates."""
    from short_engine.archetype_packs import build_flow_cinema_short_scaffold, validate_v4_short_spec
    from short_engine.storytelling_gate import audit_short_storytelling_cadence
    from vp_cli import main as vp_cli_main

    validator = REPO_ROOT / ".agents" / "skills" / "vp-flow-short-cinema" / "scripts" / "validate_flow_short_cinema.py"
    scaffolder = REPO_ROOT / ".agents" / "skills" / "vp-flow-short-cinema" / "scripts" / "scaffold_flow_short_cinema.py"
    assert scaffolder.is_file()

    # 1. Direct Python builder
    spec = build_flow_cinema_short_scaffold(
        "su_ke_lai",
        "Trận Chiến Quyết Tử Phá Thành Cổ Mùa Mưa Lũ",
    )
    assert spec["schema_version"] == "v16.0_goosebump_flow_short_cinema"
    assert spec["ethnicity_lock"] == "east_asian_viet_sinosphere"
    assert spec["visual_mode"] == "smart_max_flow"
    assert spec["default_sub_cut_ratio"] == 0.0
    assert spec["cinema_clean_transitions"] is True
    assert spec["max_atempo_cap"] == 1.16
    assert spec["bgm_plan"]["orchestra_source"] == "v5_original_royalty_free"
    assert spec["beats"][0]["flow_audio_mode"] == "flow_diegetic_bed"
    assert spec["beats"][0]["pre_foley_lead_sec"] == 0.0
    assert spec["beats"][1]["flow_audio_mode"] == "flow_dialogue"
    assert spec["publish_sop"]["mode"] == "scheduled_only"
    ns_src = (REPO_ROOT / "sys" / "short_engine" / "neural_soundstage_v5.py").read_text(encoding="utf-8")
    assert "act3_black_knight" not in ns_src
    assert "act4_epic_battle" not in ns_src
    assert len(spec["character_roster"]) == 3
    assert len(spec["beats"]) == 19
    assert len(spec["sfx_cues"]) == 15
    assert validate_v4_short_spec(spec) == []
    assert audit_short_storytelling_cadence(spec)["passed"] is True

    # 2. `./vp scaffold-short --mode flow_cinema`
    cli_out = tmp_path / "vp_flow_cinema_spec.json"
    rc = vp_cli_main([
        "scaffold-short",
        "--channel", "su_ke_lai",
        "--topic", "Bí Mật Thổ Sơn Hạ Thành Cổ Trong Một Đêm",
        "--mode", "flow_cinema",
        "--out", str(cli_out),
    ])
    assert rc == 0
    cli_payload = json.loads(capsys.readouterr().out)
    assert cli_payload["visual_mode"] == "smart_max_flow"
    assert cli_payload["schema_version"] == "v16.0_goosebump_flow_short_cinema"
    assert cli_payload["v4_violations"] == []
    assert cli_out.is_file()

    val_res = subprocess.run(
        [str(SYS_DIR / ".venv" / "bin" / "python"), str(validator), "--spec", str(cli_out)],
        capture_output=True,
        text=True,
    )
    assert val_res.returncode == 0, val_res.stdout + val_res.stderr
    val_rep = json.loads(val_res.stdout)
    assert val_rep["passed"] is True
    assert val_rep["errors"] == []
    assert val_rep["warnings"] == []

    # 3. Skill turnkey script `scaffold_flow_short_cinema.py`
    script_out = tmp_path / "skill_flow_cinema_spec.json"
    scr_res = subprocess.run(
        [
            str(SYS_DIR / ".venv" / "bin" / "python"),
            str(scaffolder),
            "--channel", "su_ke_lai",
            "--topic", "Vì Sao Ba Trăm Chiến Thuyền Không Thoát Nổi Cửa Biển?",
            "--out", str(script_out),
        ],
        capture_output=True,
        text=True,
    )
    assert scr_res.returncode == 0, scr_res.stdout + scr_res.stderr
    scr_rep = json.loads(scr_res.stdout)
    assert scr_rep["status"] == "ok"
    assert scr_rep["v16_validator"]["passed"] is True
    assert scr_rep["v16_validator"]["warnings"] == []
    assert len(scr_rep["pipeline_commands"]) == 5

    # 4. Enforce zero channel-slug leakage & 10-skill budget invariants
    for skill_name in ("vp-flow-short-cinema", "vp-production"):
        txt = (REPO_ROOT / ".agents" / "skills" / skill_name / "SKILL.md").read_text(encoding="utf-8")
        for slug in ("su_ke_lai", "co_the_ke", "ho_so_ky_la", "ban_do_quyen_luc", "chanh_niem_ke"):
            assert slug not in txt, f"Channel slug {slug!r} leaked into {skill_name}/SKILL.md"
    assert len(list((REPO_ROOT / ".agents" / "skills").glob("*/SKILL.md"))) == 10
