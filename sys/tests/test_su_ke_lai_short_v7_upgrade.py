"""Unit and FFmpeg execution tests for `@SuKeLaiVN` V7.0 Model-Twin Short Engine Upgrade."""
from __future__ import annotations

import math
import subprocess
from pathlib import Path

import numpy as np
import pytest
from flow_video.motion_library import build_timecoded_video_prompt
from fx_warehouse.audio_suspense_v2 import _write_wav_stereo
from PIL import Image
from short_engine import SYS_DIR, TARGET_SR, is_viral_v7_spec, measure_ebur128
from short_engine.audio_epic import (
    _parse_ass_ts,
    polish_lufs_true_peak,
    resolve_short_duration_bounds,
    resolve_short_format_profile,
    write_short_v7_kinetic_cinema_ass_2k,
)
from short_engine.neural_soundstage_v5 import build_v7_model_twin_soundstage_mix
from short_engine.render_single_pass import (
    REMOTE_PASS1_CHUNK_SCRIPT,
    REMOTE_SINGLE_PASS_CHUNK_SCRIPT,
    VALID_V7_TRANSITIONS,
    build_hud_stamps,
    has_dark_box_background,
    plan_chunked_render_timeline,
    probe_ffmpeg_xfade_transitions,
    render_v7_hook_headline_png,
    render_v7_stat_versus_png,
    resolve_beat_xfade_transition,
    resolve_v7_xfade_filter,
    sanitize_v12_ass_subtitles,
)
from short_engine.vn_phrase_grouper import group_words_into_vn_phrases


def _make_v7_spec_and_timings(n_beats: int = 16, beat_dur: float = 4.8) -> tuple[dict, dict]:
    beats: list[dict] = []
    t_beats: list[dict] = []
    cur = 4 / 30.0
    seams = ("edge_pass", "dark_opening", "leaves_wipe", "white_flash", "dust_smoke_cloud")
    moves = ("push_in", "truck_lateral", "crane_up", "orbit", "pull_back")
    for i in range(n_beats):
        bid = f"B{i:02d}"
        act = 1 if i < 3 else (2 if i < 7 else (3 if i < 11 else (4 if i < 14 else 5)))
        end_t = round(cur + (2.6 if i == 2 else beat_dur), 6)
        b_entry: dict = {
            "beat_index": i,
            "beat_id": bid,
            "act": act,
            "role": "silence_vacuum" if i == 10 else ("hook" if i == 0 else "context"),
            "scene_type": "live_action",
            "asset_mode_override": "flow_video",
            "transition_mode": "seam",
            "exit_seam": seams[i % len(seams)],
            "camera_move": moves[i % len(moves)],
            "clip_duration_seconds": 8.0,
            "foley_level": "high" if i in (0, 11, 12) else "medium",
        }
        if i == 2:
            # Explicit sub_cut_ratio=0 test + short <3.4s beat
            b_entry["sub_cut_ratio"] = 0
        if i == 7:
            b_entry["act_reset"] = True
        beats.append(b_entry)
        t_beats.append({
            "beat_id": bid,
            "start_sec": round(cur, 6),
            "end_sec": end_t,
            "duration_sec": round(end_t - cur, 6),
        })
        cur = end_t

    spec = {
        "job_id": "test_v7_short",
        "channel_id": "su_ke_lai",
        "viral_v7": True,
        "natural_realtime_seam": True,
        "subtitle_style": "v7_kinetic_cinema",
        "bgm_plan": {
            "mode": "v7_model_twin_soundstage",
            "silence_vacuum": {"beat_id": "B10"},
            "climax_beats": ["B11", "B12", "B13"],
            "proud_beats": ["B14", "B15"],
        },
        "hud_stamps": [
            {
                "beat_id": "B00",
                "kind": "v7_hook_headline",
                "kicker": "1288 • BẠCH ĐẰNG",
                "headline": "645 CHIẾN THUYỀN",
                "font_size": 140,
            },
            {
                "beat_id": "B04",
                "kind": "v7_stat_versus",
                "headline": "TƯƠNG QUAN THỰC CHIẾN",
                "left_label": "ĐẠI VIỆT",
                "left_stat": "10 VẠN",
                "right_label": "QUÂN NGUYÊN",
                "right_stat": "50 VẠN",
            },
            {
                "beat_id": "B08",
                "kind": "v7_stat_versus",
                "kicker": "BẰNG CHỨNG THỦY TRIỀU",
                "headline": "3 GIỜ RÚT",
                "subline": "645 CHIẾN THUYỀN",
            },
            {
                "beat_id": "B12",
                "kind": "chronicle_stamp",
                "headline": "ĐẠI VIỆT SỬ KÝ TOÀN THƯ • 1288",
            },
        ],
        "beats": beats,
    }
    timings = {"total_duration_sec": round(cur, 6), "beats": t_beats}
    return spec, timings


def test_v7_opt_in_detection_and_duration_bounds() -> None:
    assert is_viral_v7_spec({"viral_v7": True}) is True
    assert is_viral_v7_spec({"viral_protocol": "su_ke_lai_viral_v7_model_twin"}) is True
    assert is_viral_v7_spec({"cinematic_v5": True}) is False
    assert is_viral_v7_spec(None) is False

    assert resolve_short_format_profile({"viral_v7": True, "beats": [{}] * 16}) == "v7_model_twin_short"
    assert resolve_short_format_profile({"beats": [{}] * 20}) == "serialized_detail_short"
    assert resolve_short_duration_bounds("v7_model_twin_short") == (64.0, 115.0)
    assert resolve_short_duration_bounds("serialized_detail_short", viral_v7=False) == (90.0, 175.0)
    assert resolve_short_duration_bounds("serialized_detail_short", viral_v7=True) == (68.0, 175.0)


def test_v7_timeline_subcut_auto_enable_tail_sampling_and_frame_invariance(tmp_path: Path) -> None:
    spec, timings = _make_v7_spec_and_timings(n_beats=16, beat_dur=4.8)
    items, chunks, total_frames = plan_chunked_render_timeline(
        spec,
        timings,
        visual_mode="full_video",
        render_mode="single_pass",
        fps=30,
        poster_frames=4,
        require_media=False,
    )
    assert sum(chk["chunk_base_frames"] for chk in chunks) == total_frames
    assert all(chk["overhang_frames"] == 0 for chk in chunks)
    assert sum(chk["expected_frames"] for chk in chunks) == total_frames

    # B02 explicitly set sub_cut_ratio=0 and is <3.4s -> disabled
    assert items[2]["sub_cut_ratio"] is None
    # All >=3.4s beats auto-populate sub_cut_ratio=0.48, safe focus_cy >= 0.20, focus_zoom in 1.28..1.36
    auto_items = [it for idx, it in enumerate(items) if idx != 2]
    assert all(it["sub_cut_ratio"] == pytest.approx(0.48) for it in auto_items)
    assert all(1.28 <= it["focus_zoom"] <= 1.36 for it in auto_items)
    assert all(0.20 <= it["focus_cy"] <= 0.38 for it in auto_items)
    assert all(it["sub_cut_luma_flash"] == pytest.approx(0.14) for it in auto_items)
    assert all(it["push_in_scale"] == pytest.approx(1.07) for it in auto_items)
    assert all(it["time_warp_tail"] is True for it in auto_items)
    assert all(
        it["tail_sample_start_sec"] is not None and 2.2 <= it["tail_sample_start_sec"] <= 4.5
        for it in auto_items
    )

    # Verify motion_library V7 timecodes move peak action into [0-5.2s] instead of [6.5-8s]
    prompt_v7 = build_timecoded_video_prompt(
        camera_move="push_in",
        hero_subject="wooden war barge",
        setting="Bach Dang river",
        model="veo_3_1_lite",
        clip_duration_sec=8,
        viral_v7=True,
    )
    assert "[0-5.2s]" in prompt_v7 and "[5.2-6.5s]" in prompt_v7
    assert "[6.5-8s]" not in prompt_v7

    # Execute actual FFmpeg V7 time_warp_tail + zoompan d=1 + sub_cut_luma_flash filtergraph on synthetic clip
    clip_00 = tmp_path / "clip_00.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi",
            "-i", "testsrc2=s=360x640:d=8.0:r=24",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip_00),
        ],
        check=True,
        capture_output=True,
    )
    ce = items[0]
    rf = int(ce["render_frames"])
    f_a = int(round(rf * float(ce["sub_cut_ratio"])))
    w, h, fps = 360, 640, 30
    fw, fh = 392, 698
    fw1, fh1 = 476, 844
    a_dur = f_a / float(fps)
    body_end = min(8.0, max(0.8, a_dur * 1.10))
    ptsf_a = a_dur / body_end
    b_dur = (rf - f_a) / float(fps)
    ts_b, te_b = float(ce["tail_sample_start_sec"]), float(ce["tail_sample_end_sec"])
    ptsf_b = b_dur / (te_b - ts_b)
    na, nb = max(1, f_a - 1), max(1, (rf - f_a) - 1)
    fc = (
        f"[0:v]split=2[ra][rb];"
        f"[ra]trim=start=0:end={body_end:.6f},setpts={ptsf_a:.8f}*PTS,tpad=stop_mode=clone:stop_duration=0.4,fps={fps},settb=1/{fps},"
        f"trim=end_frame={f_a},setpts=PTS-STARTPTS,scale={fw}:{fh}:flags=bicubic,"
        f"zoompan=z='1.0+0.04*(in/{na})':x='(iw-iw/zoom)*0.5':y='(ih-ih/zoom)*0.34':d=1:s={w}x{h}:fps={fps},setsar=1[vca];"
        f"[rb]trim=start={ts_b:.6f}:end={te_b:.6f},setpts=({ptsf_b:.8f})*(PTS-STARTPTS),tpad=stop_mode=clone:stop_duration=0.4,fps={fps},settb=1/{fps},"
        f"trim=end_frame={rf - f_a},setpts=PTS-STARTPTS,scale={fw1}:{fh1}:flags=bicubic,"
        f"zoompan=z='1.0+0.04*(in/{nb})':x='(iw-iw/zoom)*{ce['focus_cx']:.4f}':y='(ih-ih/zoom)*{ce['focus_cy']:.4f}':d=1:s={w}x{h}:fps={fps},setsar=1,"
        f"eq=brightness='if(lt(n,2),{ce['sub_cut_luma_flash']:.3f}*(1-n/2),0)':eval=frame[vcb];"
        f"[vca][vcb]concat=n=2:v=1:a=0,fps={fps},settb=1/{fps},trim=end_frame={rf},setpts=PTS-STARTPTS,"
        f"eq=brightness=0.16:contrast=1.12:saturation=1.15:enable='between(n,{rf - 2},{rf - 1})',format=yuv420p[vout]"
    )
    out_mp4 = tmp_path / "v7_subcut.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(clip_00), "-filter_complex", fc, "-map", "[vout]", "-c:v", "libx264", "-r", "30", str(out_mp4)],
        check=True,
        capture_output=True,
    )
    got_f = int(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries", "stream=nb_read_frames", "-of", "default=noprint_wrappers=1:nokey=1", str(out_mp4)],
            text=True,
        ).strip()
    )
    assert got_f == rf


def test_v7_cinema_transition_whitelist_and_safe_fallback_ffmpeg(tmp_path: Path) -> None:
    # V7 must NEVER pick smoothleft/smoothright even if exit_seam is edge_pass or explicit smoothleft
    for seam in ("edge_pass", "leaves_wipe", "dark_opening", "white_flash", "dust_smoke_cloud"):
        for idx in range(6):
            tr = resolve_beat_xfade_transition({"exit_seam": seam, "camera_move": "truck_lateral"}, idx, viral_v7=True)
            assert tr in VALID_V7_TRANSITIONS
            assert tr not in ("smoothleft", "smoothright")
            # dark_opening without act_reset/chronicle_reset does not spam black_dip
            if seam == "dark_opening":
                assert tr != "black_dip"

    assert resolve_beat_xfade_transition({"xfade_transition": "smoothleft"}, 0, viral_v7=True) == "whip_blur"
    assert resolve_beat_xfade_transition({"act_reset": True}, 0, viral_v7=True) == "black_dip"
    assert resolve_beat_xfade_transition({"role": "chronicle_reset"}, 0, viral_v7=True) == "black_dip"

    probed = probe_ffmpeg_xfade_transitions()
    assert {"fade", "fadeblack", "dissolve"}.issubset(probed)

    # Simulate an older Colab FFmpeg lacking hblur, fadewhite, zoomin
    old_xfades = {"fade", "fadeblack", "dissolve"}
    whip_fb = resolve_v7_xfade_filter("whip_blur", old_xfades, outgoing_frames=45, overlap_frames=4)
    assert whip_fb["xfade_name"] == "fade"
    assert "boxblur=lr=24:lp=2" in whip_fb["out_edge_filter"]
    assert "boxblur=lr=24:lp=2" in whip_fb["in_edge_filter"]

    flash_fb = resolve_v7_xfade_filter("luma_flash", old_xfades, outgoing_frames=45, overlap_frames=4)
    assert flash_fb["xfade_name"] == "dissolve"
    assert "eq=brightness=0.22" in flash_fb["out_edge_filter"]

    zoom_fb = resolve_v7_xfade_filter("zoom_through", old_xfades, outgoing_frames=45, overlap_frames=4)
    assert zoom_fb["xfade_name"] == "fade"
    assert zoom_fb["in_edge_filter"]

    # Execute fallback whip_blur + luma_flash graph in real FFmpeg
    c0 = tmp_path / "c0.mp4"
    c1 = tmp_path / "c1.mp4"
    for cp, col in ((c0, "navy"), (c1, "crimson")):
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c={col}:s=180x320:d=1.5:r=30", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(cp)],
            check=True,
            capture_output=True,
        )
    out_xf = tmp_path / "xf_fb.mp4"
    fc_xf = (
        f"[0:v]trim=end_frame=45,setpts=PTS-STARTPTS,fps=30,settb=1/30,{whip_fb['out_edge_filter']}[v0];"
        f"[1:v]trim=end_frame=45,setpts=PTS-STARTPTS,fps=30,settb=1/30,{whip_fb['in_edge_filter']}[v1];"
        f"[v0][v1]xfade=transition={whip_fb['xfade_name']}:duration={4 / 30:.6f}:offset={41 / 30:.6f},format=yuv420p[vo]"
    )
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(c0), "-i", str(c1), "-filter_complex", fc_xf, "-map", "[vo]", "-c:v", "libx264", "-r", "30", str(out_xf)],
        check=True,
        capture_output=True,
    )
    assert out_xf.is_file() and out_xf.stat().st_size > 1000

    for script in (REMOTE_SINGLE_PASS_CHUNK_SCRIPT, REMOTE_PASS1_CHUNK_SCRIPT):
        assert "_probe_xfades" in script
        assert "_resolve_v7_xfade" in script
        assert "boxblur=lr=24:lp=2" in script
        assert "eq=brightness=0.22" in script


def test_v7_hud_hook_and_stat_versus_animated_overlay(tmp_path: Path) -> None:
    hook_img, hook_sz = render_v7_hook_headline_png({
        "kicker": "1288 • BẠCH ĐẰNG",
        "headline": "645 CHIẾN THUYỀN",
        "font_size": 140,
    })
    assert hook_img.mode == "RGBA" and 128 <= hook_sz <= 156 and hook_img.width <= 1380
    assert has_dark_box_background(hook_img) is False

    with pytest.raises(ValueError, match="1..3 words"):
        render_v7_hook_headline_png({"headline": "MỘT HAI BA BỐN"})

    vs_img, _ = render_v7_stat_versus_png({
        "headline": "TƯƠNG QUAN LỰC LƯỢNG",
        "left_label": "ĐẠI VIỆT",
        "left_stat": "10 VẠN",
        "right_label": "NGUYÊN MÔNG",
        "right_stat": "50 VẠN",
    })
    assert vs_img.mode == "RGBA" and vs_img.width <= 1200
    assert has_dark_box_background(vs_img) is False
    # Zero red VS badge anywhere in RGBA array
    vs_rgba = np.asarray(vs_img, dtype=np.int16)
    red_pixels = int(np.sum((vs_rgba[:, :, 0] > 160) & (vs_rgba[:, :, 1] < 80) & (vs_rgba[:, :, 2] < 80) & (vs_rgba[:, :, 3] > 90)))
    assert red_pixels == 0

    cnt_img, _ = render_v7_stat_versus_png({
        "headline": "3 GIỜ RÚT",
        "subline": "645 CHIẾN THUYỀN",
    })
    assert cnt_img.mode == "RGBA" and cnt_img.height >= 150
    assert has_dark_box_background(cnt_img) is False

    spec, timings = _make_v7_spec_and_timings(n_beats=16, beat_dur=4.8)
    huds = build_hud_stamps(spec, timings, tmp_path / "hud", tmp_path / "preview.png")
    assert len(huds) == 4
    assert huds[0]["kind"] == "v7_hook_headline"
    assert huds[0]["hud_start"] < 0.25 and 2.5 <= huds[0]["hud_end"] <= 3.3
    assert all(h["motion_style"] == "pop_y" for h in huds)
    assert all(has_dark_box_background(Image.open(h["local_path"])) is False for h in huds)
    assert (tmp_path / "preview.png").is_file()

    # Execute animated pop_y FFmpeg overlay expression on real Zero-Box PNG and check motion delta
    hud_png = Path(huds[0]["local_path"])
    hs, he, hd, ay = huds[0]["hud_start"], huds[0]["hud_end"], huds[0]["hud_dur"], 80
    fc = (
        f"[1:v]scale=320:-1,format=rgba,fade=t=in:st=0:d=0.12:alpha=1,fade=t=out:st={max(0.1, hd - 0.12):.4f}:d=0.12:alpha=1,"
        f"setpts=PTS-STARTPTS+{hs:.4f}/TB[h];"
        f"[0:v][h]overlay=(W-w)/2:'{ay}+38*pow(max(0,1-(t-{hs:.4f})/0.16),2)':eof_action=pass:enable='between(t,{hs:.4f},{he:.4f})'[vo]"
    )
    f_early, f_late = tmp_path / "hud_early.png", tmp_path / "hud_late.png"
    for ts, dst in ((hs + 0.02, f_early), (hs + 0.22, f_late)):
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=360x640:d=1.0:r=30",
                "-loop", "1", "-framerate", "30", "-t", f"{hd:.4f}", "-i", str(hud_png),
                "-filter_complex", fc, "-map", "[vo]", "-ss", f"{ts:.4f}", "-frames:v", "1", str(dst),
            ],
            check=True,
            capture_output=True,
        )
    im_e = np.asarray(Image.open(f_early).convert("RGB"), dtype=np.int16)
    im_l = np.asarray(Image.open(f_late).convert("RGB"), dtype=np.int16)
    assert int(im_l.max()) > 180
    assert int(np.max(np.abs(im_l - im_e))) > 40


def test_v7_kinetic_cinema_ass_no_microflash_and_power_word_colors(tmp_path: Path) -> None:
    # Reproduce V6 failure cases: 0.10s "bộ", 0.14s "Ung", 0.26s "Văn" + spoken-to-digit normalization & <=3 words/card
    words = [
        {"beat_id": "B00", "seg_idx": 0, "word": "Mười", "start": 0.00, "end": 0.20, "seg_end": 1.65},
        {"beat_id": "B00", "seg_idx": 0, "word": "vạn", "start": 0.20, "end": 0.42, "seg_end": 1.65},
        {"beat_id": "B00", "seg_idx": 0, "word": "quân", "start": 0.42, "end": 0.68, "seg_end": 1.65},
        {"beat_id": "B00", "seg_idx": 0, "word": "đánh", "start": 0.68, "end": 0.96, "seg_end": 1.65},
        {"beat_id": "B00", "seg_idx": 0, "word": "thẳng", "start": 0.96, "end": 1.25, "seg_end": 1.65},
        {"beat_id": "B00", "seg_idx": 0, "word": "thành", "start": 1.25, "end": 1.50, "seg_end": 1.65},
        {"beat_id": "B00", "seg_idx": 0, "word": "bộ.", "start": 1.50, "end": 1.60, "seg_end": 1.65},
        {"beat_id": "B00", "seg_idx": 1, "word": "Ung", "start": 1.70, "end": 1.84, "seg_end": 3.00},
        {"beat_id": "B00", "seg_idx": 1, "word": "Châu", "start": 1.84, "end": 2.15, "seg_end": 3.00},
        {"beat_id": "B00", "seg_idx": 1, "word": "đốt", "start": 2.15, "end": 2.45, "seg_end": 3.00},
        {"beat_id": "B00", "seg_idx": 1, "word": "cháy", "start": 2.45, "end": 2.75, "seg_end": 3.00},
        {"beat_id": "B00", "seg_idx": 1, "word": "Văn!", "start": 2.75, "end": 2.95, "seg_end": 3.00},
    ]
    phrases = group_words_into_vn_phrases(words, min_duration_sec=0.40)
    assert all((p["end"] - p["start"]) >= 0.40 - 1e-6 for p in phrases), phrases
    assert all(1 <= len(p["text"].split()) <= 3 for p in phrases), phrases
    assert phrases[0]["text"] == "10 vạn quân"

    raw_ass = write_short_v7_kinetic_cinema_ass_2k(words, total_duration=3.4, out_ass=tmp_path / "v7_sub_raw.ass")
    clean_ass = tmp_path / "v7_sub.ass"
    sanitize_v12_ass_subtitles(raw_ass, clean_ass)
    ass_txt = clean_ass.read_text(encoding="utf-8")
    assert "660,1" in ass_txt
    assert r"{\c&H66E0FF&}" in ass_txt  # #FFE066 warm gold emphasis
    assert r"{\c&HFCFAF8&}" in ass_txt  # #F8FAFC crisp white base
    assert "&H303BFF" not in ass_txt    # zero dark red

    dialogues = [ln for ln in ass_txt.splitlines() if ln.startswith("Dialogue:")]
    assert len(dialogues) >= 3
    for d in dialogues:
        parts = d.split(",", 9)
        dur = _parse_ass_ts(parts[2]) - _parse_ass_ts(parts[1])
        assert dur >= 0.40 - 1e-6, f"Micro-flash <0.40s found: {d}"

    # Render via real FFmpeg libass to ensure valid ASS markup
    fonts_dir = SYS_DIR / "assets" / "fonts" / "su_ke_lai"
    rendered = tmp_path / "sub_render.png"
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=1440x2560:d=2.0:r=20",
            "-ss", "0.20", "-vf", f"ass=filename='{clean_ass.as_posix()}':fontsdir='{fonts_dir.as_posix()}'",
            "-frames:v", "1", str(rendered),
        ],
        check=True,
        capture_output=True,
    )
    assert int(np.asarray(Image.open(rendered).convert("RGB")).max()) > 180


def test_v7_model_twin_soundstage_hook_cut_lift_vacuum_and_lufs(tmp_path: Path) -> None:
    sr = TARGET_SR
    spec, timings = _make_v7_spec_and_timings(n_beats=12, beat_dur=4.0)
    # Adjust B10 (silence_vacuum) and total duration cleanly
    total_dur = float(timings["total_duration_sec"])
    n_samples = int(round(total_dur * sr))

    # Build clean synthetic speech voice_buf (active speech except B10 pause & brief gaps)
    rng = np.random.default_rng(42)
    voice_buf = np.zeros((n_samples, 2), dtype=np.float32)
    t_all = np.arange(n_samples, dtype=np.float32) / sr
    speech_sig = 0.14 * np.sin(2.0 * np.pi * 190.0 * t_all) + 0.05 * np.sin(2.0 * np.pi * 420.0 * t_all)
    for idx, tb in enumerate(timings["beats"]):
        s0 = int(round((tb["start_sec"] + 0.06) * sr))
        s1 = int(round((tb["end_sec"] - 0.14) * sr))
        if idx == 10:
            # Leave silence_vacuum silent in [s0+0.15s .. s1-0.12s]
            continue
        if s1 > s0:
            voice_buf[s0:s1, 0] = speech_sig[s0:s1]
            voice_buf[s0:s1, 1] = speech_sig[s0:s1]

    # Build synthetic Veo clips with brown-noise diegetic ambience
    clips_dir = tmp_path / "clips"
    clips_dir.mkdir(parents=True)
    for idx in range(12):
        cp = clips_dir / f"clip_{idx:02d}.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "color=c=black:s=64x64:d=5.5:r=24",
                "-f", "lavfi", "-i", "anoisesrc=color=brown:r=48000:a=0.09:d=5.5",
                "-shortest", "-c:v", "libx264", "-c:a", "aac", "-ar", "48000", "-ac", "2",
                str(cp),
            ],
            check=True,
            capture_output=True,
        )

    measured_beats = [
        {
            "index": i,
            "beat_id": b["beat_id"],
            "act": b["act"],
            "role": b["role"],
            "start_sec": tb["start_sec"],
            "end_sec": tb["end_sec"],
            "duration_sec": tb["duration_sec"],
        }
        for i, (b, tb) in enumerate(zip(spec["beats"], timings["beats"], strict=True))
    ]

    bgm_buf, amb_buf, sfx_buf, diag = build_v7_model_twin_soundstage_mix(
        voice_buf,
        measured_beats,
        spec,
        clips_dir=clips_dir,
        work_dir=tmp_path / "audio_work",
    )
    assert diag["mode"] == "v7_model_twin_soundstage"
    bed = bgm_buf + amb_buf + sfx_buf

    # 1. Hook transient at t=0.04s (-10..-12 dBFS peak over local bed)
    hook_pk = float(np.max(np.abs(bed[int(0.035 * sr) : int(0.12 * sr)])))
    hook_pk_db = 20.0 * math.log10(max(1e-8, hook_pk))
    assert -12.5 <= hook_pk_db <= -8.5, f"Unexpected hook peak {hook_pk_db:.2f} dBFS"

    # 2. Cut-coupled transient lift (> +2.5 dB across placed visual cuts)
    cut_events = [e for e in diag["placed_events"] if e["kind"] in ("v7_cut_whoosh_hit", "v7_chunk_whip_hit", "v7_climax_boom")]
    assert len(cut_events) >= int(0.75 * (len(measured_beats) - 1))
    lifts: list[float] = []
    for ev in cut_events:
        ct = float(ev["cut_sec"])
        pre = bed[max(0, int((ct - 0.30) * sr)) : max(1, int((ct - 0.08) * sr))]
        win = bed[max(0, int((ct - 0.04) * sr)) : min(n_samples, int((ct + 0.10) * sr))]
        pre_rms = float(np.sqrt(np.mean(pre**2))) + 1e-8
        win_rms = float(np.sqrt(np.mean(win**2))) + 1e-8
        lifts.append(20.0 * math.log10(win_rms / pre_rms))
    mean_lift_db = float(np.mean(lifts))
    assert mean_lift_db > 2.5, f"Cut mean lift too weak: {mean_lift_db:.2f} dB"

    # 3. HUD ticks synced
    hud_ticks = [e for e in diag["placed_events"] if e["kind"] == "v7_hud_tick"]
    assert len(hud_ticks) >= 3

    # 4. Pause >8.5kHz energy clean (near zero hiss) & silence_vacuum preserved
    b10 = measured_beats[10]
    vac_slice = bed[int((b10["start_sec"] + 0.25) * sr) : int((b10["end_sec"] - 0.20) * sr)]
    vac_rms_db = 20.0 * math.log10(max(1e-8, float(np.sqrt(np.mean(vac_slice**2)))))
    assert vac_rms_db < -45.0, f"Silence vacuum leaked audio: {vac_rms_db:.2f} dB"

    sfx_mono = 0.5 * (sfx_buf[:, 0] + sfx_buf[:, 1])
    spec_fft = np.abs(np.fft.rfft(sfx_mono)) ** 2
    freqs = np.fft.rfftfreq(len(sfx_mono), 1.0 / sr)
    hi_ratio = float(np.sum(spec_fft[freqs > 8500.0]) / max(1e-12, np.sum(spec_fft)))
    assert hi_ratio < 0.015, f"Unexpected >8.5kHz energy in V7 SFX: {hi_ratio:.4f}"

    # 5. Master to -11.0 LUFS / -1.0 dBTP
    pre_mix = voice_buf + bed
    max_pk = float(np.max(np.abs(pre_mix)))
    if max_pk > 0.88:
        pre_mix = pre_mix * (0.88 / max_pk)
    master_wav = tmp_path / "narration_master_v7.wav"
    _write_wav_stereo(master_wav, pre_mix, sr=sr)
    ebur = polish_lufs_true_peak(master_wav, target_lufs=-11.0, max_tp_db=-1.0, tp_guard_margin_db=0.25)
    direct = measure_ebur128(master_wav)
    assert abs(ebur["integrated_lufs"] - (-11.0)) <= 0.25
    assert direct["true_peak_dbtp"] <= -1.0
    _ = rng
