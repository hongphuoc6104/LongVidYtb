"""Unit tests for the Reborn Long Cinema engine.

Run:
    PYTHONPATH=sys sys/.venv/bin/pytest sys/tests/test_reborn_long_cinema.py -q
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from fx_warehouse.reborn_long_cinema import (
    BANNED_TRANSITIONS,
    COLD_OPEN_SFX_LEAD_IN_RANGE,
    DIEGETIC_SFX_CATALOG,
    ENGINE_ID,
    ENGINE_VERSION,
    FPS,
    HEIGHT,
    J_CUT_PRELAP_SEC,
    MACRO_PARALLAX_MAX_HOLD_SEC,
    MIX_STEM_COUNT,
    POST_HOOK_SILENCE_DROP_RANGE,
    SPATIAL_TERRAIN_MAX_CONSECUTIVE_SEC,
    TARGET_LRA_RANGE,
    TARGET_SR,
    WATERMARK_POS,
    WIDTH,
    WPM_MODULATION_RANGE,
    BeatSpec,
    ChapterSpec,
    CinemaMixStem,
    ForensicRevealSpec,
    MacroParallaxSpec,
    MovingCinemaSpec,
    PilotSpec,
    SpatialTerrainSpec,
    TransitionRules,
    VisualMode,
    build_5stem_cinema_mix,
    build_forensic_reveal_layout,
    build_nvenc_render_cmd,
    compute_beat_timing,
    compute_parallax_camera_keyframes,
    compute_terrain_camera_keyframes,
    export_pilot_spec_json,
    parse_pilot_spec,
    resolve_transition,
    synthesize_diegetic_sfx,
    validate_visual_choreography,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
def _make_beat(
    beat_id: str = "beat_001",
    visual_mode: str = "moving_cinema",
    tts_text: str = "Đây là câu thuyết minh mẫu.",
    is_silence_drop: bool = False,
    sfx_solo_id: str | None = None,
    pre_silence_sec: float = 0.0,
    post_sfx_hold_sec: float = 0.0,
    **kwargs: object,
) -> BeatSpec:
    defaults: dict = {
        "beat_id": beat_id,
        "visual_mode": visual_mode,
        "tts_text": tts_text,
        "is_silence_drop": is_silence_drop,
        "sfx_solo_id": sfx_solo_id,
        "pre_silence_sec": pre_silence_sec,
        "post_sfx_hold_sec": post_sfx_hold_sec,
    }
    defaults.update(kwargs)
    return BeatSpec(**defaults)


def _make_moving_cinema_beat(beat_id: str = "beat_mc_001", **kwargs: object) -> BeatSpec:
    return _make_beat(
        beat_id=beat_id,
        visual_mode="moving_cinema",
        moving_cinema=MovingCinemaSpec(
            prompt="A vast battlefield at dawn, smoke rising, 16:9 cinematic",
            model="veo_3_1_lite",
        ),
        **kwargs,
    )


def _make_terrain_beat(beat_id: str = "beat_st_001") -> BeatSpec:
    return _make_beat(
        beat_id=beat_id,
        visual_mode="spatial_terrain_ops",
        spatial_terrain_ops=SpatialTerrainSpec(
            region_key="east_asia_vietnam",
            camera_start_zoom=1.0,
            camera_end_zoom=3.5,
            camera_fly_duration_sec=4.0,
            sovereignty_markers=True,
        ),
    )


def _make_forensic_beat(beat_id: str = "beat_fr_001") -> BeatSpec:
    return _make_beat(
        beat_id=beat_id,
        visual_mode="forensic_evidence_reveal",
        forensic_evidence_reveal=ForensicRevealSpec(
            layout="countdown_clock",
            timestamp_text="02:15 RẠNG SÁNG — CÒN 45 PHÚT",
        ),
    )


def _make_parallax_beat(beat_id: str = "beat_mp_001") -> BeatSpec:
    return _make_beat(
        beat_id=beat_id,
        visual_mode="macro_parallax_still",
        macro_parallax_still=MacroParallaxSpec(
            prompt="Ancient fortress walls at sunset, 16:9",
            max_hold_sec=3.0,
            camera_motion="parallax_push_in",
        ),
    )


def _make_silence_beat(beat_id: str = "beat_sil_001") -> BeatSpec:
    return _make_beat(
        beat_id=beat_id,
        visual_mode="moving_cinema",
        tts_text="",
        is_silence_drop=True,
        sfx_solo_id="cannon_thunder",
        pre_silence_sec=0.5,
        post_sfx_hold_sec=1.0,
        moving_cinema=MovingCinemaSpec(
            prompt="Cannon fire illuminating night sky, 16:9",
            model="veo_3_1_lite",
        ),
    )


def _make_pilot_spec(beats: list[BeatSpec] | None = None) -> PilotSpec:
    if beats is None:
        beats = [
            _make_moving_cinema_beat("beat_001"),
            _make_terrain_beat("beat_002"),
            _make_forensic_beat("beat_003"),
            _make_silence_beat("beat_004"),
            _make_parallax_beat("beat_005"),
            _make_moving_cinema_beat("beat_006"),
        ]
    return PilotSpec(
        chapters=[
            ChapterSpec(
                chapter_idx=1,
                chapter_header="CHƯƠNG I",
                chapter_title="TRẬN MỞ MÀN",
                beats=beats,
            ),
        ],
    )


# ===========================================================================
# TEST: Constants & Enums
# ===========================================================================
class TestConstants:
    def test_engine_id(self) -> None:
        assert ENGINE_ID == "reborn_long_cinema"

    def test_engine_version(self) -> None:
        assert ENGINE_VERSION == "1.0.0"

    def test_resolution(self) -> None:
        assert WIDTH == 1920
        assert HEIGHT == 1080
        assert FPS == 30

    def test_audio_specs(self) -> None:
        assert TARGET_SR == 48000
        assert J_CUT_PRELAP_SEC == -0.24

    def test_watermark_position(self) -> None:
        assert WATERMARK_POS == "W-w-36:H-h-36"

    def test_mix_stem_count(self) -> None:
        assert MIX_STEM_COUNT == 5

    def test_visual_modes(self) -> None:
        modes = {m.value for m in VisualMode}
        assert modes == {
            "moving_cinema",
            "spatial_terrain_ops",
            "forensic_evidence_reveal",
            "macro_parallax_still",
        }

    def test_banned_transitions(self) -> None:
        """Must include all harmful transitions from PLAYBOOK.md."""
        assert "dust_smoke_cloud" in BANNED_TRANSITIONS
        assert "river_mist_map_dive" in BANNED_TRANSITIONS
        assert "directional_flow_chain_transition" in BANNED_TRANSITIONS
        assert "smoothleft" in BANNED_TRANSITIONS

    def test_diegetic_sfx_catalog(self) -> None:
        assert len(DIEGETIC_SFX_CATALOG) >= 6
        for _sfx_id, spec in DIEGETIC_SFX_CATALOG.items():
            assert "duration_sec" in spec
            assert "stereo_width" in spec
            assert spec["duration_sec"] > 0.0

    def test_radar_benchmark_cold_open_sfx_range(self) -> None:
        """Foreign documentary benchmark: 2.5–4.0s SFX before Beat 0."""
        assert COLD_OPEN_SFX_LEAD_IN_RANGE == (2.5, 4.0)

    def test_radar_benchmark_lra_range(self) -> None:
        """LRA 5.5–10.5 LU breaks flat ~2 LU TTS monotony."""
        assert TARGET_LRA_RANGE == (5.5, 10.5)

    def test_radar_benchmark_wpm_modulation(self) -> None:
        """Non-uniform cadence swings: 75–165 WPM."""
        assert WPM_MODULATION_RANGE == (75, 165)

    def test_radar_benchmark_post_hook_silence(self) -> None:
        """1.5–3.0s silence after the central paradox question."""
        assert POST_HOOK_SILENCE_DROP_RANGE == (1.5, 3.0)


# ===========================================================================
# TEST: BeatSpec Validation
# ===========================================================================
class TestBeatSpecValidation:
    def test_valid_moving_cinema(self) -> None:
        beat = _make_moving_cinema_beat()
        assert beat.validate() == []

    def test_valid_terrain(self) -> None:
        beat = _make_terrain_beat()
        assert beat.validate() == []

    def test_valid_forensic(self) -> None:
        beat = _make_forensic_beat()
        assert beat.validate() == []

    def test_valid_parallax(self) -> None:
        beat = _make_parallax_beat()
        assert beat.validate() == []

    def test_valid_silence_drop(self) -> None:
        beat = _make_silence_beat()
        assert beat.validate() == []

    def test_empty_beat_id_fails(self) -> None:
        beat = _make_beat(beat_id="")
        errors = beat.validate()
        assert any("beat_id" in e for e in errors)

    def test_non_silence_empty_tts_fails(self) -> None:
        beat = _make_beat(tts_text="", is_silence_drop=False)
        errors = beat.validate()
        assert any("tts_text" in e for e in errors)

    def test_invalid_visual_mode_fails(self) -> None:
        beat = _make_beat(visual_mode="slideshow")
        errors = beat.validate()
        assert any("visual_mode" in e for e in errors)

    def test_pre_silence_exceeds_max_fails(self) -> None:
        beat = _make_beat(pre_silence_sec=5.0)
        errors = beat.validate()
        assert any("pre_silence_sec" in e for e in errors)

    def test_invalid_sfx_solo_id_fails(self) -> None:
        beat = _make_beat(
            is_silence_drop=True,
            tts_text="",
            sfx_solo_id="nonexistent_sfx",
        )
        errors = beat.validate()
        assert any("sfx_solo_id" in e for e in errors)

    def test_parallax_exceeds_max_hold_fails(self) -> None:
        beat = _make_beat(
            visual_mode="macro_parallax_still",
            macro_parallax_still=MacroParallaxSpec(
                prompt="Test scene",
                max_hold_sec=5.0,
            ),
        )
        errors = beat.validate()
        assert any("max_hold_sec" in e for e in errors)

    def test_moving_cinema_invalid_model_fails(self) -> None:
        beat = _make_beat(
            visual_mode="moving_cinema",
            moving_cinema=MovingCinemaSpec(
                prompt="Test scene",
                model="veo_3_1_fast",  # Retired model!
            ),
        )
        errors = beat.validate()
        assert any("model" in e for e in errors)

    def test_forensic_non_zero_rectangles_fails(self) -> None:
        beat = _make_beat(
            visual_mode="forensic_evidence_reveal",
            forensic_evidence_reveal=ForensicRevealSpec(
                layout="countdown_clock",
                zero_rectangles=False,
            ),
        )
        errors = beat.validate()
        assert any("zero_rectangles" in e for e in errors)


# ===========================================================================
# TEST: PilotSpec Validation
# ===========================================================================
class TestPilotSpecValidation:
    def test_valid_spec(self) -> None:
        spec = _make_pilot_spec()
        errors = spec.validate()
        assert errors == [], f"Unexpected errors: {errors}"

    def test_nam_minh_neural_blocked(self) -> None:
        """ERR-20261108-03: vi-VN-NamMinhNeural is permanently banned."""
        spec = _make_pilot_spec()
        spec.voice_id = "vi-VN-NamMinhNeural"
        errors = spec.validate()
        assert any("NamMinh" in e for e in errors)

    def test_wrong_engine_fails(self) -> None:
        spec = _make_pilot_spec()
        spec.engine = "old_slideshow"
        errors = spec.validate()
        assert any("engine" in e for e in errors)

    def test_positive_j_cut_fails(self) -> None:
        spec = _make_pilot_spec()
        spec.j_cut_prelap_sec = 0.5
        errors = spec.validate()
        assert any("j_cut" in e for e in errors)

    def test_wrong_stem_count_fails(self) -> None:
        spec = _make_pilot_spec()
        spec.mix_stems = ["narration", "bgm"]
        errors = spec.validate()
        assert any("stem" in e.lower() for e in errors)

    def test_wrong_watermark_position_fails(self) -> None:
        spec = _make_pilot_spec()
        spec.watermark_position = "top-left"
        errors = spec.validate()
        assert any("watermark" in e.lower() for e in errors)

    def test_banned_transition_fails(self) -> None:
        spec = _make_pilot_spec()
        spec.transitions.scene_boundary = "dust_smoke_cloud"
        errors = spec.validate()
        assert any("BANNED" in e for e in errors)

    def test_no_chapters_fails(self) -> None:
        spec = PilotSpec(chapters=[])
        errors = spec.validate()
        assert any("chapter" in e.lower() for e in errors)

    def test_cold_open_too_short_fails(self) -> None:
        """Radar: 0/10 breakout channels start TTS at 0.0s."""
        spec = _make_pilot_spec()
        spec.cold_open_sfx_lead_in_sec = 1.0
        errors = spec.validate()
        assert any("cold_open" in e for e in errors)

    def test_cold_open_valid(self) -> None:
        spec = _make_pilot_spec()
        spec.cold_open_sfx_lead_in_sec = 3.2
        errors = spec.validate()
        assert not any("cold_open" in e for e in errors)


# ===========================================================================
# TEST: Visual Choreography Validator
# ===========================================================================
class TestVisualChoreography:
    def test_mixed_modes_pass(self) -> None:
        spec = _make_pilot_spec()
        errors = validate_visual_choreography(spec)
        assert errors == []

    def test_single_mode_fails(self) -> None:
        """Must use at least 2 visual modes."""
        beats = [_make_moving_cinema_beat(f"b_{i}") for i in range(6)]
        spec = _make_pilot_spec(beats)
        errors = validate_visual_choreography(spec)
        assert any("at least 2" in e for e in errors)

    def test_four_consecutive_same_mode_warns(self) -> None:
        beats = [
            _make_moving_cinema_beat("b_1"),
            _make_moving_cinema_beat("b_2"),
            _make_moving_cinema_beat("b_3"),
            _make_moving_cinema_beat("b_4"),
            _make_terrain_beat("b_5"),
        ]
        spec = _make_pilot_spec(beats)
        errors = validate_visual_choreography(spec)
        assert any("4+ consecutive" in e for e in errors)

    def test_moving_cinema_cap_70pct(self) -> None:
        # 8 moving cinema + 2 terrain = 80% MC -> should warn
        beats = [_make_moving_cinema_beat(f"mc_{i}") for i in range(8)]
        beats.extend([_make_terrain_beat(f"st_{i}") for i in range(2)])
        spec = _make_pilot_spec(beats)
        errors = validate_visual_choreography(spec)
        assert any("70%" in e for e in errors)

    def test_spatial_terrain_max_consecutive_constant(self) -> None:
        """radar-user4: never pure map >14s."""
        assert SPATIAL_TERRAIN_MAX_CONSECUTIVE_SEC == 14.0


# ===========================================================================
# TEST: Beat Timing Computation
# ===========================================================================
class TestBeatTiming:
    def test_basic_timing(self) -> None:
        spec = _make_pilot_spec()
        durations = {
            "beat_001": 4.0,
            "beat_002": 5.0,
            "beat_003": 3.5,
            "beat_004": 0.0,  # silence drop
            "beat_005": 3.0,
            "beat_006": 4.5,
        }
        timeline = compute_beat_timing(spec, durations)
        assert len(timeline) == 6
        assert timeline[0]["out_start"] == 0.0
        # All out_starts should be monotonically increasing
        for i in range(1, len(timeline)):
            assert timeline[i]["out_start"] >= timeline[i - 1]["out_start"]

    def test_silence_drop_has_sfx_duration(self) -> None:
        spec = _make_pilot_spec()
        durations = {"beat_004": 0.0}
        for b in spec.all_beats():
            if b.beat_id not in durations:
                durations[b.beat_id] = 3.0
        timeline = compute_beat_timing(spec, durations)
        sil_beat = [t for t in timeline if t["beat_id"] == "beat_004"][0]
        assert sil_beat["is_silence_drop"] is True
        assert sil_beat["narration_duration_sec"] == 0.0
        assert sil_beat["duration_sec"] > 0.0

    def test_pre_silence_adds_to_duration(self) -> None:
        beat = _make_beat(
            beat_id="b1",
            pre_silence_sec=1.0,
            post_sfx_hold_sec=0.5,
        )
        spec = PilotSpec(
            chapters=[ChapterSpec(chapter_title="TEST", beats=[beat])],
        )
        durations = {"b1": 3.0}
        timeline = compute_beat_timing(spec, durations)
        assert len(timeline) == 1
        expected = 1.0 + 3.0 + 0.5  # pre + narration + post
        assert abs(timeline[0]["duration_sec"] - expected) < 0.01

    def test_j_cut_offset(self) -> None:
        beats = [_make_beat(beat_id=f"b{i}") for i in range(3)]
        spec = PilotSpec(
            chapters=[ChapterSpec(chapter_title="TEST", beats=beats)],
        )
        durations = {f"b{i}": 2.0 for i in range(3)}
        timeline = compute_beat_timing(spec, durations)
        # First beat has no j-cut
        assert timeline[0]["j_cut_offset"] == 0.0
        # Subsequent beats have j-cut
        assert timeline[1]["j_cut_offset"] == J_CUT_PRELAP_SEC


# ===========================================================================
# TEST: Transition Resolution
# ===========================================================================
class TestTransitions:
    def test_no_prev_beat(self) -> None:
        beat = _make_moving_cinema_beat()
        result = resolve_transition(None, beat, TransitionRules())
        assert result["type"] == "none"

    def test_intra_chain_moving_cinema(self) -> None:
        a = _make_moving_cinema_beat("a")
        b = _make_moving_cinema_beat("b")
        result = resolve_transition(a, b, TransitionRules())
        assert result["type"] == "continuous_cut"
        assert result["duration_sec"] == 0.0

    def test_map_entry_transition(self) -> None:
        a = _make_moving_cinema_beat("a")
        b = _make_terrain_beat("b")
        result = resolve_transition(a, b, TransitionRules())
        assert result["type"] == "map_camera_zoom_match"
        assert result["duration_sec"] == 0.55

    def test_cross_mode_scene_boundary(self) -> None:
        a = _make_moving_cinema_beat("a")
        b = _make_forensic_beat("b")
        result = resolve_transition(a, b, TransitionRules())
        assert result["type"] == "optical_anamorphic_dissolve"
        assert result["duration_sec"] == 0.45


# ===========================================================================
# TEST: Diegetic SFX Synthesizer
# ===========================================================================
class TestDiegeticSFX:
    @pytest.mark.parametrize("sfx_id", list(DIEGETIC_SFX_CATALOG.keys()))
    def test_synthesize_all_sfx(self, sfx_id: str) -> None:
        wav = synthesize_diegetic_sfx(sfx_id)
        assert wav.ndim == 2
        assert wav.shape[1] == 2  # stereo
        assert wav.dtype == np.float32
        assert len(wav) > 0
        # Check no NaN/Inf
        assert np.isfinite(wav).all()
        # Check peak normalized
        assert float(np.max(np.abs(wav))) <= 1.0

    def test_unknown_sfx_raises(self) -> None:
        with pytest.raises(ValueError, match="Unknown diegetic SFX"):
            synthesize_diegetic_sfx("nonexistent_sfx")

    def test_custom_duration(self) -> None:
        wav = synthesize_diegetic_sfx("cannon_thunder", duration_sec=1.0)
        expected_samples = int(1.0 * TARGET_SR)
        assert abs(len(wav) - expected_samples) < 10


# ===========================================================================
# TEST: 5-Stem Cinema Mix
# ===========================================================================
class TestCinemaMix:
    def test_valid_5stem_mix(self) -> None:
        n = TARGET_SR * 2  # 2 seconds
        stems = [
            CinemaMixStem("narration", np.random.randn(n, 2).astype(np.float32) * 0.3),
            CinemaMixStem("diegetic_sfx", np.zeros((n, 2), dtype=np.float32)),
            CinemaMixStem("silence_bed", np.zeros((n, 2), dtype=np.float32)),
            CinemaMixStem("bgm_tension", np.random.randn(n, 2).astype(np.float32) * 0.1, gain_db=-6.0),
            CinemaMixStem("room_tone", np.random.randn(n, 2).astype(np.float32) * 0.02),
        ]
        result = build_5stem_cinema_mix(stems, n)
        assert "master" in result
        assert result["master"].shape == (n, 2)
        assert result["master"].dtype == np.float32
        assert np.isfinite(result["master"]).all()
        assert len(result["stem_peaks"]) == 5

    def test_wrong_stem_count_raises(self) -> None:
        n = TARGET_SR
        stems = [
            CinemaMixStem("narration", np.zeros((n, 2), dtype=np.float32)),
            CinemaMixStem("bgm", np.zeros((n, 2), dtype=np.float32)),
        ]
        with pytest.raises(ValueError, match="Expected 5 stems"):
            build_5stem_cinema_mix(stems, n)


# ===========================================================================
# TEST: Camera Keyframes (Terrain & Parallax)
# ===========================================================================
class TestCameraKeyframes:
    def test_terrain_keyframes(self) -> None:
        terrain = SpatialTerrainSpec(
            camera_start_zoom=1.0,
            camera_end_zoom=4.0,
            camera_fly_duration_sec=3.0,
        )
        kf = compute_terrain_camera_keyframes(terrain)
        assert len(kf) == 3 * FPS  # 3 seconds * 30fps
        # First frame at start zoom, last at end zoom
        assert abs(kf[0]["zoom"] - 1.0) < 0.01
        assert abs(kf[-1]["zoom"] - 4.0) < 0.01
        # All zoom values are float (sub-pixel precision)
        for k in kf:
            assert isinstance(k["zoom"], float)

    def test_parallax_keyframes(self) -> None:
        parallax = MacroParallaxSpec(
            prompt="Test",
            max_hold_sec=2.0,
            camera_motion="parallax_push_in",
        )
        kf = compute_parallax_camera_keyframes(parallax)
        assert len(kf) == 2 * FPS  # 2 seconds
        # Zoom should increase (push in)
        assert kf[-1]["zoom"] >= kf[0]["zoom"]
        # Sub-pixel float precision
        for k in kf:
            assert isinstance(k["cx"], float)
            assert isinstance(k["cy"], float)

    def test_parallax_max_hold_clamped(self) -> None:
        """Max hold at 3.5s per ERR-20261109-01."""
        parallax = MacroParallaxSpec(prompt="Test", max_hold_sec=5.0)
        kf = compute_parallax_camera_keyframes(parallax)
        dur = len(kf) / FPS
        assert dur <= MACRO_PARALLAX_MAX_HOLD_SEC + 0.1


# ===========================================================================
# TEST: Forensic Reveal Layout
# ===========================================================================
class TestForensicRevealLayout:
    def test_countdown_clock(self) -> None:
        spec = ForensicRevealSpec(
            layout="countdown_clock",
            timestamp_text="02:15 RẠNG SÁNG",
        )
        layout = build_forensic_reveal_layout(spec)
        assert layout["type"] == "countdown_clock"
        assert layout["constraints"]["zero_rectangular_boxes"] is True
        assert "clock" in layout

    def test_force_comparison(self) -> None:
        spec = ForensicRevealSpec(layout="force_comparison")
        layout = build_forensic_reveal_layout(spec)
        assert layout["type"] == "force_comparison"
        assert "split" in layout

    def test_non_zero_rectangles_raises(self) -> None:
        spec = ForensicRevealSpec(zero_rectangles=False)
        with pytest.raises(ValueError, match="zero_rectangles"):
            build_forensic_reveal_layout(spec)


# ===========================================================================
# TEST: FFmpeg Render Command Builder
# ===========================================================================
class TestNvencRenderCmd:
    def test_basic_cmd(self) -> None:
        cmd = build_nvenc_render_cmd(
            "frames/%04d.png",
            "audio/master.wav",
            "out.mp4",
        )
        assert "ffmpeg" in cmd
        assert "h264_nvenc" in cmd
        assert "-preset" in cmd
        assert "p4" in cmd[cmd.index("-preset") + 1]
        assert "-b:v" in cmd
        assert "10M" in cmd[cmd.index("-b:v") + 1]

    def test_watermark_overlay(self) -> None:
        cmd = build_nvenc_render_cmd(
            "frames/%04d.png",
            "audio/master.wav",
            "out.mp4",
            watermark_path="logo.png",
        )
        assert "logo.png" in cmd
        assert "W-w-36:H-h-36" in " ".join(cmd)

    def test_delogo_in_cmd(self) -> None:
        cmd = build_nvenc_render_cmd(
            "frames/%04d.png",
            "audio/master.wav",
            "out.mp4",
            delogo=True,
        )
        assert "delogo" in " ".join(cmd)

    def test_48khz_audio(self) -> None:
        cmd = build_nvenc_render_cmd("f.png", "a.wav", "o.mp4")
        ar_idx = cmd.index("-ar")
        assert cmd[ar_idx + 1] == str(TARGET_SR)


# ===========================================================================
# TEST: Spec Serialization Round-Trip
# ===========================================================================
class TestSpecSerialization:
    def test_export_roundtrip(self) -> None:
        spec = _make_pilot_spec()
        exported = export_pilot_spec_json(spec)
        # Verify it's JSON-serializable
        json_str = json.dumps(exported, ensure_ascii=False)
        # Parse it back
        parsed = parse_pilot_spec(json.loads(json_str))
        assert parsed.engine == ENGINE_ID
        assert parsed.channel_id == "su_ke_lai"
        assert parsed.beat_count() == spec.beat_count()
        assert parsed.voice_id == spec.voice_id

    def test_export_contains_banned_transitions(self) -> None:
        spec = _make_pilot_spec()
        exported = export_pilot_spec_json(spec)
        assert "banned" in exported["transitions"]
        assert "dust_smoke_cloud" in exported["transitions"]["banned"]

    def test_export_all_visual_modes_present(self) -> None:
        spec = _make_pilot_spec()
        exported = export_pilot_spec_json(spec)
        all_modes = set()
        for ch in exported["chapters"]:
            for b in ch["beats"]:
                all_modes.add(b["visual_mode"])
        assert len(all_modes) >= 3  # moving_cinema, spatial, forensic, parallax


# ===========================================================================
# TEST: Integration — Full Pipeline Validation
# ===========================================================================
class TestFullPipelineValidation:
    def test_pilot_spec_validates_fully(self) -> None:
        """The standard pilot spec must pass all validation gates."""
        spec = _make_pilot_spec()
        errors = spec.validate()
        assert errors == [], f"Validation errors: {errors}"
        choreo_errors = validate_visual_choreography(spec)
        assert choreo_errors == [], f"Choreography errors: {choreo_errors}"

    def test_timing_total_non_zero(self) -> None:
        spec = _make_pilot_spec()
        durations = {b.beat_id: 3.0 for b in spec.all_beats()}
        durations["beat_004"] = 0.0  # silence drop
        timeline = compute_beat_timing(spec, durations)
        total_dur = timeline[-1]["out_end"]
        assert total_dur > 0.0

    def test_all_diegetic_sfx_synthesize(self) -> None:
        """Every SFX in the catalog must synthesize without error."""
        for sfx_id in DIEGETIC_SFX_CATALOG:
            wav = synthesize_diegetic_sfx(sfx_id)
            assert wav.shape[1] == 2
            assert np.isfinite(wav).all()


# ===========================================================================
# TEST: Stage 1–3 Real API Wiring, Sharded Asset Resolution & Colab Script
# ===========================================================================
class TestStageWiringAndShardedPipeline:
    def test_real_repo_imports_resolve_without_error(self) -> None:
        """Every repo symbol wired in produce_reborn_long_pilot.py must exist."""
        from flow_cdp import stop_all_profiles
        from flow_cdp.persistent_pool import PersistentWorkerPool
        from flow_cdp.resource_locks import GlobalFlowProductionLock
        from flow_video.models import ChainMode, ScenePairSpec, VideoChainSpec
        from flow_video.orchestrator import FlowVideoChainOrchestrator
        from fx_warehouse.geo_empire_clash_3d import (
            get_geo_empire_preset,
            render_geo_empire_clash_frame,
        )
        from short_engine import (
            ffprobe_json,
            measure_ebur128,
            select_idle_colab_accounts,
        )
        from short_engine.audio_epic import _run_colab_tts_shards, polish_lufs_true_peak
        from short_engine.flow_stage import (
            _clean_beluga_sparkle_adaptive,
            _cleanup_all_chrome,
            _ordered_stage_a_profiles,
            _valid_png,
        )
        from short_engine.render_single_pass import encode_calibrated_m4a
        from tools.produce_vn_dual_mode import (
            _compute_bottom_right_delogo_filter,
            make_rounded_watermark,
            resolve_channel_logo_source,
        )

        for sym in (
            stop_all_profiles,
            PersistentWorkerPool,
            GlobalFlowProductionLock,
            ChainMode,
            ScenePairSpec,
            VideoChainSpec,
            FlowVideoChainOrchestrator,
            get_geo_empire_preset,
            render_geo_empire_clash_frame,
            ffprobe_json,
            measure_ebur128,
            select_idle_colab_accounts,
            _run_colab_tts_shards,
            polish_lufs_true_peak,
            _clean_beluga_sparkle_adaptive,
            _cleanup_all_chrome,
            _ordered_stage_a_profiles,
            _valid_png,
            encode_calibrated_m4a,
            _compute_bottom_right_delogo_filter,
            make_rounded_watermark,
            resolve_channel_logo_source,
        ):
            assert sym is not None

    def test_live_pilot_spec_v3_parses_cleanly(self) -> None:
        """Verify live pilot_spec.json v3 parses thumbnail, prompts, null timestamp, and presets."""
        from pathlib import Path

        from fx_warehouse.reborn_long_cinema import load_pilot_spec
        from tools.produce_reborn_long_pilot import _resolve_geo_scene_spec_for_beat, validate_spec

        live_path = Path(__file__).resolve().parents[1] / "runs" / "vn_su_ke_lai_reborn_pilot" / "pilot_spec.json"
        if not live_path.is_file():
            pytest.skip("pilot_spec.json not present")

        spec = load_pilot_spec(live_path)
        assert validate_spec(spec) == []
        assert 2.5 <= spec.cold_open_sfx_lead_in_sec <= 4.0
        assert "CỌC SẮT BẠCH ĐẰNG" in spec.thumbnail_prompt

        beats_by_id = {b.beat_id: b for b in spec.all_beats()}
        assert beats_by_id["beat_004"].forensic_evidence_reveal is not None
        assert "parchment" in beats_by_id["beat_004"].forensic_evidence_reveal.prompt
        assert beats_by_id["beat_005b"].forensic_evidence_reveal is not None
        assert beats_by_id["beat_005b"].forensic_evidence_reveal.timestamp_text != "None"
        # Verify explicit JSON null still parses as empty string, never "None"
        from fx_warehouse.reborn_long_cinema import _parse_forensic_reveal
        parsed_null = _parse_forensic_reveal({"layout": "force_comparison", "timestamp_text": None})
        assert parsed_null is not None and parsed_null.timestamp_text == ""

        for bid in ("beat_006", "beat_007", "beat_008", "beat_010", "beat_011"):
            b_obj = beats_by_id[bid]
            if b_obj.visual_mode == VisualMode.SPATIAL_TERRAIN_OPS.value:
                geo_scene = _resolve_geo_scene_spec_for_beat(b_obj)
                assert isinstance(geo_scene, dict)
                assert "camera" in geo_scene
            else:
                assert b_obj.visual_mode == VisualMode.MOVING_CINEMA.value
                assert b_obj.moving_cinema is not None and b_obj.moving_cinema.prompt.strip()

    def test_parse_audio_timings_exact_frame_sum(self) -> None:
        """Frame counts must sum strictly to round(total_audio_dur * fps) with cold-open absorbed."""
        from fx_warehouse.reborn_long_cinema import parse_audio_timings_to_render_segments

        spec = _make_pilot_spec()
        all_beats = spec.all_beats()
        timings = {
            "cold_open": {"t_start": 0.0, "t_end": 3.2, "duration_sec": 3.2},
            "beats": [
                {
                    "beat_id": b.beat_id,
                    "t_start": 3.2 + i * 4.1,
                    "t_end": 3.2 + (i + 1) * 4.1,
                    "duration_sec": 4.1,
                }
                for i, b in enumerate(all_beats)
            ],
        }
        total_dur = 3.2 + len(all_beats) * 4.1
        segs = parse_audio_timings_to_render_segments(spec, timings, total_audio_dur=total_dur, fps=30)
        assert len(segs) == len(all_beats)
        assert segs[0]["visual_start_sec"] == 0.0
        assert sum(s["base_frames"] for s in segs) == int(round(total_dur * 30))
        assert segs[-1]["overhang_frames"] == 0

    def test_resolve_beat_asset_source_sharded_dirs(self, tmp_path) -> None:
        """Verify sharded `flow_clips/`, `geo_seqs/`, and `forensic/` discovery."""
        from fx_warehouse.reborn_long_cinema import resolve_beat_asset_source

        mc_beat = _make_moving_cinema_beat("beat_001")
        (tmp_path / "flow_clips").mkdir()
        mp4_p = tmp_path / "flow_clips" / "beat_001.mp4"
        mp4_p.write_bytes(b"0" * 25_000)
        res_mc = resolve_beat_asset_source(mc_beat, tmp_path)
        assert res_mc["source_kind"] == "video_mp4"
        assert res_mc["path"] == mp4_p

        geo_beat = _make_terrain_beat("beat_006")
        gdir = tmp_path / "geo_seqs" / "beat_006"
        gdir.mkdir(parents=True)
        for fi in range(3):
            (gdir / f"frame_{fi:04d}.jpg").write_bytes(b"jpgdata")
        res_geo = resolve_beat_asset_source(geo_beat, tmp_path)
        assert res_geo["source_kind"] == "frame_seq"
        assert len(res_geo["frames"]) == 3

    def test_forensic_sequence_renders_typography_without_boxes(self, tmp_path) -> None:
        """Verify forensic compositor renders readable Vietnamese typography and non-blank pixels."""
        import cv2
        from fx_warehouse.reborn_long_cinema import build_forensic_reveal_layout
        from tools.produce_reborn_long_pilot import _render_forensic_sequence

        f_beat = BeatSpec(
            beat_id="f_test",
            visual_mode=VisualMode.FORENSIC_EVIDENCE_REVEAL.value,
            tts_text="1000 năm Bắc thuộc chấm dứt",
            forensic_evidence_reveal=ForensicRevealSpec(
                layout="countdown_clock",
                timestamp_text="938 SCN · KET THUC BAC THUOC",
            ),
        )
        assert f_beat.forensic_evidence_reveal is not None
        layout = build_forensic_reveal_layout(f_beat.forensic_evidence_reveal, width=640, height=360)
        layout["headline_text"] = f_beat.tts_text
        _render_forensic_sequence(layout, tmp_path, n_frames=5, width=640, height=360)
        last_f = tmp_path / "frame_0004.jpg"
        assert last_f.is_file()
        arr = cv2.imread(str(last_f))
        assert arr is not None and arr.shape == (360, 640, 3)
        assert float(arr.max()) > 150.0  # bright ivory text present

    def test_remote_reborn_nvenc_script_ast_and_contracts(self) -> None:
        """Remote Colab T4 script must parse cleanly and enforce T4 + nvenc + watermark."""
        import ast

        from fx_warehouse.reborn_long_cinema import REMOTE_REBORN_NVENC_SCRIPT

        ast.parse(REMOTE_REBORN_NVENC_SCRIPT)
        assert "h264_nvenc" in REMOTE_REBORN_NVENC_SCRIPT
        assert "libx264" not in REMOTE_REBORN_NVENC_SCRIPT
        assert "W-w-36:H-h-36" in REMOTE_REBORN_NVENC_SCRIPT
        assert "trim=end_frame=" in REMOTE_REBORN_NVENC_SCRIPT
        assert "REBORN_RENDER_COMPLETE_SUCCESS" in REMOTE_REBORN_NVENC_SCRIPT

    def test_sharded_render_bundles_respect_max_part_bytes(self, tmp_path) -> None:
        """Multi-part ZIP_STORED sharding must cap part size and extract 100% losslessly."""
        import zipfile

        from fx_warehouse.reborn_long_cinema import build_sharded_render_bundles

        src_dir = tmp_path / "src"
        src_dir.mkdir()
        file_entries = []
        for idx in range(7):
            fp = src_dir / f"blob_{idx}.bin"
            fp.write_bytes(bytes([idx + 1]) * 40_000)
            file_entries.append((fp, f"assets/blob_{idx}.bin"))

        parts = build_sharded_render_bundles(
            file_entries=file_entries,
            inline_entries=[("manifest.json", '{"ok": true}'), ("run_reborn_nvenc.py", "print(1)")],
            bundle_dir=tmp_path / "bundles",
            max_part_bytes=100_000,
        )
        assert len(parts) >= 3
        for zp in parts:
            assert zp.name.startswith("bundle_") and zp.name.endswith(".zip")
            assert zp.stat().st_size <= 105_000

        unpack_dir = tmp_path / "unpacked"
        unpack_dir.mkdir()
        for zp in sorted(parts):
            with zipfile.ZipFile(zp, "r") as zf:
                zf.extractall(unpack_dir)
        assert (unpack_dir / "manifest.json").is_file()
        assert (unpack_dir / "run_reborn_nvenc.py").is_file()
        for idx in range(7):
            assert (unpack_dir / "assets" / f"blob_{idx}.bin").stat().st_size == 40_000

    def test_live_audio_timings_from_audio_mixer_syncs_2534_frames(self) -> None:
        """Verify exact 2534-frame alignment with live audio_timings.json from @audio-mixer."""
        from pathlib import Path

        from fx_warehouse.reborn_long_cinema import (
            load_pilot_spec,
            parse_audio_timings_to_render_segments,
        )

        repo_root = Path(__file__).resolve().parents[2]
        spec_p = repo_root / "sys" / "runs" / "vn_su_ke_lai_reborn_pilot" / "pilot_spec.json"
        timings_p = repo_root / "video" / "vn_su_ke_lai_reborn_pilot" / "audio" / "audio_timings.json"
        if not spec_p.is_file() or not timings_p.is_file():
            pytest.skip("live pilot_spec.json or audio_timings.json not present")

        spec = load_pilot_spec(spec_p)
        tdata = json.loads(timings_p.read_text(encoding="utf-8"))
        total_dur = float(tdata["total_duration_sec"])
        segs = parse_audio_timings_to_render_segments(spec, tdata, total_audio_dur=total_dur, fps=30)
        assert len(segs) == 19
        assert sum(s["base_frames"] for s in segs) == int(tdata["total_frames_30fps"])

    def test_omni_1_2_variable_duration_tiers_and_frame_link(self) -> None:
        """Verify 4s/6s/8s/10s Omni 1.2 Flash (macaron_cookie) routing & 3-phase 10s choreography."""
        from fx_warehouse.reborn_long_cinema import plan_omni_1_2_variable_duration_shot

        beat = _make_moving_cinema_beat("beat_001")

        # 4s kinetic cut (start-frame & frame-link)
        s4 = plan_omni_1_2_variable_duration_shot(beat, 1.8, next_beat_frame=None)
        assert s4["duration_seconds"] == 4
        assert s4["model_alias"] == "OMNI_1_2_FLASH_4S"
        assert s4["resolved_model"] == "macaron_cookie_i2v_4s"
        assert s4["transition_mode"] == "seam"
        assert s4["expected_playback_speed"] == 1.0

        s4_fl = plan_omni_1_2_variable_duration_shot(beat, 3.7, next_beat_frame="/tmp/beat_002.png")
        assert s4_fl["duration_seconds"] == 4
        assert s4_fl["resolved_model"] == "macaron_cookie_i2v_fl_4s"
        assert s4_fl["transition_mode"] == "frame_link"

        # 6s medium POV
        s6 = plan_omni_1_2_variable_duration_shot(beat, 5.44, next_beat_frame="/tmp/beat_002.png")
        assert s6["duration_seconds"] == 6
        assert s6["model_alias"] == "OMNI_1_2_FLASH_6S"
        assert s6["resolved_model"] == "macaron_cookie_i2v_fl_6s"

        # 8s continuous trajectory glide
        s8 = plan_omni_1_2_variable_duration_shot(beat, 6.58, next_beat_frame=None)
        assert s8["duration_seconds"] == 8
        assert s8["model_alias"] == "OMNI_1_2_FLASH_8S"
        assert s8["resolved_model"] == "macaron_cookie_i2v_8s"

        # 10s epic unbroken long-take (> 7.8s, e.g. 8.64s cold-open or 8.05s commander hold)
        s10 = plan_omni_1_2_variable_duration_shot(beat, 8.64, next_beat_frame=None)
        assert s10["duration_seconds"] == 10
        assert s10["model_alias"] == "OMNI_1_2_FLASH_10S"
        assert s10["resolved_model"] == "macaron_cookie_i2v_10s"
        assert s10["expected_playback_speed"] == 1.0
        assert "[0-3.2s]" in s10["motion_prompt"]
        assert "[3.2-7.0s]" in s10["motion_prompt"]
        assert "[7.0-10.0s]" in s10["motion_prompt"]

        s10_fl = plan_omni_1_2_variable_duration_shot(beat, 8.64, next_beat_frame="/tmp/beat_002.png")
        assert s10_fl["resolved_model"] == "macaron_cookie_i2v_fl_10s"

    def test_omni_1_2_end_to_end_chain_planner_and_flow_rpc_resolution(self, tmp_path) -> None:
        """ScenePairSpec -> build_scene_pair_tasks -> resolve_video_model must preserve exact 4/6/8/10s."""
        import sys as _sys
        from pathlib import Path

        sys_dir = Path(__file__).resolve().parents[1]
        if not hasattr(_sys, "__path__"):
            _sys.__path__ = [str(sys_dir)]

        from flow_cdp.flow_rpc import resolve_video_model
        from flow_video.chain_planner import build_scene_pair_tasks
        from flow_video.models import ScenePairSpec
        from fx_warehouse.reborn_long_cinema import plan_omni_1_2_variable_duration_shot

        cases = [
            ("b_4_sf", 3.3, None, 4, "macaron_cookie_i2v_4s"),
            ("b_4_fl", 3.7, str(tmp_path / "end4.png"), 4, "macaron_cookie_i2v_fl_4s"),
            ("b_6_sf", 4.6, None, 6, "macaron_cookie_i2v_6s"),
            ("b_6_fl", 5.4, str(tmp_path / "end6.png"), 6, "macaron_cookie_i2v_fl_6s"),
            ("b_8_sf", 6.6, None, 8, "macaron_cookie_i2v_8s"),
            ("b_8_fl", 7.4, str(tmp_path / "end8.png"), 8, "macaron_cookie_i2v_fl_8s"),
            ("b_10_sf", 8.05, None, 10, "macaron_cookie_i2v_10s"),
            ("b_10_fl", 8.64, str(tmp_path / "end10.png"), 10, "macaron_cookie_i2v_fl_10s"),
        ]
        pairs = []
        expected = []
        for cid, dur_s, end_p, exp_dur, exp_rpc in cases:
            shot = plan_omni_1_2_variable_duration_shot(_make_moving_cinema_beat(cid), dur_s, end_p)
            pairs.append(
                ScenePairSpec(
                    id=cid,
                    start_image_path=str(tmp_path / f"{cid}.png"),
                    end_image_path=shot["end_image_path"],
                    motion_prompt=shot["motion_prompt"],
                    video_model=shot["model_alias"],
                    transition_mode=shot["transition_mode"],
                    target_duration=float(shot["duration_seconds"]),
                )
            )
            expected.append((exp_dur, exp_rpc))

        tasks = build_scene_pair_tasks(
            pairs,
            work_dir=tmp_path,
            aspect="16:9",
            video_model="OMNI_1_2_FLASH",
            duration_seconds=6,
            auto_duration=True,
        )
        assert len(tasks) == len(cases)
        for task, (exp_dur, exp_rpc) in zip(tasks, expected, strict=True):
            assert task.duration_seconds == exp_dur
            rpc_key = resolve_video_model(
                task.video_model,
                has_end_frame=bool(task.end_frame_path),
                duration_seconds=task.duration_seconds,
            )
            assert rpc_key == exp_rpc

    def test_live_pilot_omni_1_2_manifest_covers_all_4_durations(self) -> None:
        """Live pilot_spec.json + audio_timings.json must span 4s/6s/8s/10s + Frame-Link at 1.0x."""
        from pathlib import Path

        from fx_warehouse.reborn_long_cinema import (
            load_pilot_spec,
            plan_pilot_omni_1_2_manifest,
        )

        repo_root = Path(__file__).resolve().parents[2]
        spec_p = repo_root / "sys" / "runs" / "vn_su_ke_lai_reborn_pilot" / "pilot_spec.json"
        timings_p = repo_root / "video" / "vn_su_ke_lai_reborn_pilot" / "audio" / "audio_timings.json"
        frames_p = repo_root / "video" / "vn_su_ke_lai_reborn_pilot" / "frames"
        if not spec_p.is_file() or not timings_p.is_file():
            pytest.skip("live pilot_spec.json or audio_timings.json not present")

        spec = load_pilot_spec(spec_p)
        tdata = json.loads(timings_p.read_text(encoding="utf-8"))
        dur_map = {str(b["beat_id"]): float(b["duration_sec"]) for b in tdata["beats"]}
        manifest = plan_pilot_omni_1_2_manifest(spec, dur_map, frames_dir=frames_p)
        mc_expected = sum(1 for b in spec.all_beats() if b.visual_mode == VisualMode.MOVING_CINEMA.value)
        assert len(manifest) == mc_expected and mc_expected >= 10
        used_durs = {m["duration_seconds"] for m in manifest}
        assert used_durs.issubset({4, 6, 8, 10}) and len(used_durs) >= 2
        fl_clips = [m for m in manifest if m["has_end_frame"]]
        assert len(fl_clips) >= 2
        assert all(m["expected_playback_speed"] == 1.0 for m in manifest)

    def test_delogo_strictly_inside_116px_watermark_badge(self) -> None:
        """Delogo box must sit strictly inside [1768..1884, 928..1044] to prevent blur halo."""
        from pathlib import Path

        from fx_warehouse.reborn_long_cinema import build_nvenc_render_cmd

        cmd = build_nvenc_render_cmd(
            "f_%05d.png", "a.wav", "o.mp4",
            width=1920, height=1080, watermark_path="wm.png", delogo=True,
        )
        fc_str = cmd[cmd.index("-filter_complex") + 1]
        assert "delogo=x=1772:y=932:w=108:h=108" in fc_str

        cli_src = (Path(__file__).resolve().parents[1] / "tools" / "produce_reborn_long_pilot.py").read_text(
            encoding="utf-8"
        )
        assert 'delogo=x={WIDTH - 148}:y={HEIGHT - 148}:w=108:h=108' in cli_src

    def test_round3_flow_tactical_overlays_and_seekbar_safe_choreography(self, tmp_path) -> None:
        """Round-3: 15 moving Flow clips (5 tactical aerial + RGBA overlay) + 4 forensic pass validation."""
        import ast

        from fx_warehouse.reborn_long_cinema import (
            REMOTE_REBORN_NVENC_SCRIPT,
            resolve_beat_asset_source,
        )

        # Build 19-beat Round-3 layout: 10 POV + 5 tactical aerial moving_cinema + 4 forensic
        beats: list[BeatSpec] = []
        tactical_ids = {"beat_006", "beat_007", "beat_008", "beat_010", "beat_011"}
        forensic_ids = {"beat_004", "beat_005", "beat_005b", "beat_015"}
        ordered_ids = [
            "beat_001", "beat_002", "beat_003",
            "beat_004", "beat_005", "beat_005b",
            "beat_006", "beat_007", "beat_008",
            "beat_009", "beat_010", "beat_011",
            "beat_012", "beat_013", "beat_014",
            "beat_015", "beat_016", "beat_017b", "beat_018",
        ]
        for idx, bid in enumerate(ordered_ids):
            if bid in forensic_ids:
                beats.append(
                    BeatSpec(
                        beat_id=bid,
                        beat_index=idx,
                        visual_mode=VisualMode.FORENSIC_EVIDENCE_REVEAL.value,
                        tts_text="" if bid == "beat_005b" else f"Forensic {bid}",
                        is_silence_drop=(bid == "beat_005b"),
                        sfx_solo_id="sub_bass_drop" if bid == "beat_005b" else None,
                        forensic_evidence_reveal=ForensicRevealSpec(layout="primary_chronicle"),
                    )
                )
            elif bid in tactical_ids:
                beats.append(
                    BeatSpec(
                        beat_id=bid,
                        beat_index=idx,
                        visual_mode=VisualMode.MOVING_CINEMA.value,
                        tts_text=f"Tactical aerial {bid}",
                        hud_callout={"label": "CỬA SÔNG BẠCH ĐẰNG", "anchor_xy": [0.5, 0.28]},
                        moving_cinema=MovingCinemaSpec(prompt="16:9 aerial Bach Dang estuary"),
                    )
                )
            else:
                beats.append(
                    BeatSpec(
                        beat_id=bid,
                        beat_index=idx,
                        visual_mode=VisualMode.MOVING_CINEMA.value,
                        tts_text="" if bid == "beat_017b" else f"POV {bid}",
                        is_silence_drop=(bid == "beat_017b"),
                        sfx_solo_id="war_drum_impact" if bid == "beat_017b" else None,
                        moving_cinema=MovingCinemaSpec(prompt="16:9 35mm POV Bach Dang"),
                    )
                )

        spec = _make_pilot_spec(beats)
        assert spec.validate() == []
        assert validate_visual_choreography(spec) == []

        # Seekbar hazard check: y > 0.76 must fail validation
        bad_beat = BeatSpec(
            beat_id="bad_hud",
            visual_mode=VisualMode.MOVING_CINEMA.value,
            tts_text="Test",
            hud_callout={"label": "TOO LOW", "anchor_xy": [0.5, 0.88]},
            moving_cinema=MovingCinemaSpec(prompt="16:9 aerial"),
        )
        assert any("seekbar" in e for e in bad_beat.validate())

        # Asset discovery: Flow mp4 + tactical_overlays/<beat_id>.png wins over legacy geo_seqs/
        (tmp_path / "flow_clips").mkdir()
        (tmp_path / "tactical_overlays").mkdir()
        (tmp_path / "geo_seqs" / "beat_006").mkdir(parents=True)
        (tmp_path / "geo_seqs" / "beat_006" / "frame_0000.jpg").write_bytes(b"old_blob")
        mp4_p = tmp_path / "flow_clips" / "beat_006.mp4"
        mp4_p.write_bytes(b"0" * 30_000)
        ovl_p = tmp_path / "tactical_overlays" / "beat_006.png"
        ovl_p.write_bytes(b"P" * 2_000)

        tact_beat = next(b for b in beats if b.beat_id == "beat_006")
        resolved = resolve_beat_asset_source(tact_beat, tmp_path)
        assert resolved["source_kind"] == "video_mp4"
        assert resolved["path"] == mp4_p
        assert resolved["overlay_path"] == ovl_p

        # Even if a beat still has visual_mode="spatial_terrain_ops", Flow mp4 + overlay wins over geo_seqs!
        legacy_beat = _make_terrain_beat("beat_006")
        resolved_legacy = resolve_beat_asset_source(legacy_beat, tmp_path)
        assert resolved_legacy["source_kind"] == "video_mp4"
        assert resolved_legacy["path"] == mp4_p
        assert resolved_legacy["overlay_path"] == ovl_p

        # Remote NVENC script compiles cleanly and includes RGBA overlay alpha compositing
        ast.parse(REMOTE_REBORN_NVENC_SCRIPT)
        assert "overlay_arc_path" in REMOTE_REBORN_NVENC_SCRIPT
        assert "overlay=0:0:shortest=1" in REMOTE_REBORN_NVENC_SCRIPT

    def test_full_90beat_6act_chunked_partitioning_exact_frame_sum(self) -> None:
        """90-beat 6-Act (9m45s = 17,550 frames) episode must validate & chunk cleanly <= 16 beats/chunk."""
        from fx_warehouse.reborn_long_cinema import (
            FULL_MAX_DURATION_SEC,
            FULL_MIN_DURATION_SEC,
            parse_audio_timings_to_render_segments,
            partition_segments_into_chunks,
        )

        act_sizes = [12, 14, 16, 16, 18, 14]  # 90 beats total, Act V = 18 -> splits 9+9
        chapters: list[ChapterSpec] = []
        g_idx = 0
        for act_i, sz in enumerate(act_sizes, start=1):
            ch_beats: list[BeatSpec] = []
            for local_i in range(sz):
                bid = f"beat_{g_idx + 1:03d}"
                if local_i == sz - 1 and act_i <= 5:
                    ch_beats.append(
                        BeatSpec(
                            beat_id=bid,
                            beat_index=g_idx,
                            visual_mode=VisualMode.FORENSIC_EVIDENCE_REVEAL.value,
                            tts_text="",
                            is_silence_drop=True,
                            sfx_solo_id="sub_bass_drop",
                            post_sfx_hold_sec=1.8,
                            forensic_evidence_reveal=ForensicRevealSpec(layout="primary_chronicle"),
                        )
                    )
                elif local_i % 5 == 3:
                    ch_beats.append(
                        BeatSpec(
                            beat_id=bid,
                            beat_index=g_idx,
                            visual_mode=VisualMode.FORENSIC_EVIDENCE_REVEAL.value,
                            tts_text=f"Chi tiết sử liệu hồi {act_i} nhịp {local_i}",
                            forensic_evidence_reveal=ForensicRevealSpec(layout="countdown_clock"),
                        )
                    )
                elif local_i % 4 == 2:
                    ch_beats.append(
                        BeatSpec(
                            beat_id=bid,
                            beat_index=g_idx,
                            visual_mode=VisualMode.MOVING_CINEMA.value,
                            tts_text=f"Toàn cảnh chiến thuật hồi {act_i} nhịp {local_i}",
                            hud_callout={"label": "BẠCH ĐẰNG", "anchor_xy": [0.5, 0.35]},
                            moving_cinema=MovingCinemaSpec(prompt="16:9 aerial Bach Dang"),
                        )
                    )
                else:
                    ch_beats.append(
                        BeatSpec(
                            beat_id=bid,
                            beat_index=g_idx,
                            visual_mode=VisualMode.MOVING_CINEMA.value,
                            tts_text=f"Cảnh hành động POV hồi {act_i} nhịp {local_i}",
                            reuse_pilot_clip="beat_001" if g_idx == 0 else None,
                            moving_cinema=MovingCinemaSpec(prompt="16:9 35mm POV warrior"),
                        )
                    )
                g_idx += 1
            chapters.append(
                ChapterSpec(
                    chapter_idx=act_i,
                    chapter_header=f"CHƯƠNG {act_i}",
                    chapter_title=f"Hồi {act_i}",
                    beats=ch_beats,
                )
            )

        spec = PilotSpec(
            job_id="vn_su_ke_lai_bach_dang_938_reborn_full",
            target_duration_range=(FULL_MIN_DURATION_SEC, FULL_MAX_DURATION_SEC),
            output_mp4_name="video/vn_su_ke_lai_bach_dang_938_reborn_full/bach_dang_938_full_1080p.mp4",
            chapters=chapters,
        )
        assert spec.validate() == []
        assert validate_visual_choreography(spec) == []

        total_dur = 585.0  # 9m45s -> 17,550 frames
        all_beats = spec.all_beats()
        per_beat = total_dur / len(all_beats)
        timings = {
            "cold_open_sec": 2.6,
            "beats": [
                {
                    "beat_id": b.beat_id,
                    "t_start": round(i * per_beat, 4),
                    "t_end": round((i + 1) * per_beat, 4),
                    "duration_sec": round(per_beat, 4),
                }
                for i, b in enumerate(all_beats)
            ],
        }
        segs = parse_audio_timings_to_render_segments(spec, timings, total_audio_dur=total_dur, fps=30)
        chunks = partition_segments_into_chunks(segs, max_chunk_beats=16, fps=30)

        assert len(chunks) == 7  # Acts 1,2,3,4,6 + Act 5 split 9+9
        assert all(len(c["segments"]) <= 16 for c in chunks)
        assert all(c["segments"][-1]["overhang_frames"] == 0 for c in chunks)
        assert sum(c["chunk_frames"] for c in chunks) == 17550
        # Act boundary chunks get smooth obsidian fades
        assert chunks[0]["fade_out_sec"] == 0.30
        assert chunks[1]["fade_in_sec"] == 0.25

    def test_lightweight_forensic_dual_plate_and_single_plate_priority(self, tmp_path) -> None:
        """Lightweight dual-plate & single-plate forensic formats must take priority over heavy JPEG seqs."""
        from fx_warehouse.reborn_long_cinema import resolve_beat_asset_source

        fb = BeatSpec(
            beat_id="beat_020",
            visual_mode=VisualMode.FORENSIC_EVIDENCE_REVEAL.value,
            tts_text="Sử liệu",
            forensic_evidence_reveal=ForensicRevealSpec(layout="primary_chronicle"),
        )
        # 1) Legacy sequence only
        seq_d = tmp_path / "forensic" / "beat_020"
        seq_d.mkdir(parents=True)
        (seq_d / "frame_0000.jpg").write_bytes(b"J" * 2_000)
        assert resolve_beat_asset_source(fb, tmp_path)["source_kind"] == "frame_seq"

        # 2) Single plate beats legacy sequence
        single_p = tmp_path / "forensic" / "beat_020.png"
        single_p.write_bytes(b"P" * 3_000)
        res_single = resolve_beat_asset_source(fb, tmp_path)
        assert res_single["source_kind"] == "single_image"
        assert res_single["path"] == single_p

        # 3) Dual animated plate (backdrop.jpg + spotlight_text.png) takes top priority
        (seq_d / "backdrop.jpg").write_bytes(b"B" * 3_000)
        (seq_d / "spotlight_text.png").write_bytes(b"T" * 1_500)
        res_dual = resolve_beat_asset_source(fb, tmp_path)
        assert res_dual["source_kind"] == "forensic_dual_plate"
        assert res_dual["backdrop_path"] == seq_d / "backdrop.jpg"
        assert res_dual["text_path"] == seq_d / "spotlight_text.png"

    def test_load_clean_windows_map_merges_part1_part2_and_live_audit(self, tmp_path) -> None:
        """--clean-windows-json must merge part1+part2 audits and attach clean_window_sec to segments."""
        from pathlib import Path

        from fx_warehouse.reborn_long_cinema import (
            load_clean_windows_map,
            parse_audio_timings_to_render_segments,
        )

        p1 = tmp_path / "motion_audit_part1.json"
        p2 = tmp_path / "motion_audit_part2.json"
        p1.write_text(json.dumps({"clean_window_sec_map": {"beat_001": [0.0, 7.5], "beat_002": [0.1, 5.4]}}), encoding="utf-8")
        p2.write_text(json.dumps({"clips": [{"beat_id": "beat_003", "clean_window_sec": [0.0, 5.3]}]}), encoding="utf-8")

        merged = load_clean_windows_map([p1, p2])
        assert merged == {"beat_001": (0.0, 7.5), "beat_002": (0.1, 5.4), "beat_003": (0.0, 5.3)}

        spec = _make_pilot_spec()
        segs = parse_audio_timings_to_render_segments(spec, {}, total_audio_dur=24.0, fps=30, clean_windows=merged)
        assert segs[0]["clean_window_sec"] == [0.0, 7.5]

        # Also check live pilot audit if present
        live_audit = Path(__file__).resolve().parents[1] / "runs" / "vn_su_ke_lai_reborn_pilot" / "motion_action_audit.json"
        if live_audit.is_file():
            live_cw = load_clean_windows_map([live_audit])
            assert live_cw["beat_011"] == (0.0, 5.3)

    def test_remote_nvenc_chunked_script_ast_and_contracts(self) -> None:
        """Upgraded chunked NVENC script must compile cleanly with lossless concat + piped forensic plates."""
        import ast

        from fx_warehouse.reborn_long_cinema import REMOTE_REBORN_NVENC_SCRIPT

        ast.parse(REMOTE_REBORN_NVENC_SCRIPT)
        assert "libx264" not in REMOTE_REBORN_NVENC_SCRIPT
        assert "chunks_concat.txt" in REMOTE_REBORN_NVENC_SCRIPT
        assert '"-c:v", "copy"' in REMOTE_REBORN_NVENC_SCRIPT
        assert "forensic_dual_plate" in REMOTE_REBORN_NVENC_SCRIPT
        assert "clean_window_sec" in REMOTE_REBORN_NVENC_SCRIPT
        assert "pipe:0" in REMOTE_REBORN_NVENC_SCRIPT
        assert "REBORN_RENDER_COMPLETE_SUCCESS" in REMOTE_REBORN_NVENC_SCRIPT


# ===========================================================================
# TEST: Parallel Multi-Colab-T4 Stage 3 Chunk Renderer (--colab-render-workers)
# ===========================================================================
class TestParallelMultiColabStage3:
    def test_colab_render_workers_cli_and_resolution(self) -> None:
        """--colab-render-workers defaults to 4 for >=2 chunks, 1 for 1 chunk, validates 1..6."""
        import argparse

        from tools.produce_reborn_long_pilot import (
            DEFAULT_COLAB_RENDER_WORKERS,
            _parse_colab_render_workers,
            resolve_colab_render_workers,
        )

        assert DEFAULT_COLAB_RENDER_WORKERS == 4
        assert _parse_colab_render_workers("1") == 1
        assert _parse_colab_render_workers("4") == 4
        assert _parse_colab_render_workers("6") == 6
        with pytest.raises(argparse.ArgumentTypeError):
            _parse_colab_render_workers("0")
        with pytest.raises(argparse.ArgumentTypeError):
            _parse_colab_render_workers("7")

        # Default behavior: 4 when >=2 chunks, 1 when single chunk
        assert resolve_colab_render_workers(None, num_chunks=1) == 1
        assert resolve_colab_render_workers(None, num_chunks=6) == 4
        assert resolve_colab_render_workers(None, num_chunks=2) == 2
        # Backward compatibility: explicit 1 stays 1
        assert resolve_colab_render_workers(1, num_chunks=6, available_accounts=8) == 1
        # Respects min(workers, chunks, idle_accounts)
        assert resolve_colab_render_workers(6, num_chunks=5, available_accounts=3) == 3
        assert resolve_colab_render_workers(4, num_chunks=6, available_accounts=6) == 4
        assert resolve_colab_render_workers(4, num_chunks=6, available_accounts=0) == 0

    def test_multi_worker_chunk_assignment_balances_distinct_accounts(self) -> None:
        """Chunks are distributed across distinct idle accounts with balanced LPT load."""
        from tools.produce_reborn_long_pilot import assign_chunks_to_workers

        chunks = [
            {"chunk_index": 0, "chunk_frames": 2400, "segments": []},
            {"chunk_index": 1, "chunk_frames": 3100, "segments": []},
            {"chunk_index": 2, "chunk_frames": 3400, "segments": []},
            {"chunk_index": 3, "chunk_frames": 3200, "segments": []},
            {"chunk_index": 4, "chunk_frames": 3500, "segments": []},
            {"chunk_index": 5, "chunk_frames": 2677, "segments": []},
        ]
        # Duplicate entries must be deduplicated so each worker gets a distinct account
        accounts = ["account-01", "account-02", "account-01", "account-03", "account-04", "account-05"]
        assignments = assign_chunks_to_workers(chunks, accounts, max_workers=4)

        assert len(assignments) == 4
        assigned_accounts = [acc for acc, _ in assignments]
        assert len(set(assigned_accounts)) == 4
        assert assigned_accounts == ["account-01", "account-02", "account-03", "account-04"]

        all_chunk_ids: list[int] = []
        for _acc, c_list in assignments:
            c_ids = [c["chunk_index"] for c in c_list]
            assert c_ids == sorted(c_ids)  # ascending chunk order per worker
            all_chunk_ids.extend(c_ids)
        assert sorted(all_chunk_ids) == [0, 1, 2, 3, 4, 5]

        # Fewer idle accounts than workers -> caps cleanly to available accounts
        two_acc = assign_chunks_to_workers(chunks, ["acc-a", "acc-b"], max_workers=4)
        assert len(two_acc) == 2
        assert sorted(c["chunk_index"] for _, cs in two_acc for c in cs) == [0, 1, 2, 3, 4, 5]

    def test_per_chunk_mini_bundle_isolation_and_sharding(self, tmp_path) -> None:
        """Each chunk_bundle_XX.zip must include ONLY chunk_XX assets (never other chunks or master audio)."""
        import zipfile

        from tools.produce_reborn_long_pilot import build_chunk_mini_bundles

        wm = tmp_path / "watermark_150x150.png"
        wm.write_bytes(b"WM" * 512)
        m4a = tmp_path / "master_audio.m4a"
        m4a.write_bytes(b"AU" * 50_000)

        arc_to_local = {
            "watermark_150x150.png": wm,
            "master_audio.m4a": m4a,
        }
        chunks = []
        for c_idx in range(3):
            clip = tmp_path / f"clip_{c_idx}.mp4"
            clip.write_bytes(bytes([c_idx + 1]) * 30_000)
            ovl = tmp_path / f"ovl_{c_idx}.png"
            ovl.write_bytes(bytes([c_idx + 10]) * 4_000)
            bd = tmp_path / f"fbd_{c_idx}.jpg"
            bd.write_bytes(bytes([c_idx + 20]) * 12_000)
            txt = tmp_path / f"ftxt_{c_idx}.png"
            txt.write_bytes(bytes([c_idx + 30]) * 5_000)
            seq_f0 = tmp_path / f"seq_{c_idx}_0.jpg"
            seq_f1 = tmp_path / f"seq_{c_idx}_1.jpg"
            seq_f0.write_bytes(b"S0" * 3_000)
            seq_f1.write_bytes(b"S1" * 3_000)

            arc_clip = f"assets/seg_{c_idx * 3:03d}_b{c_idx}_0.mp4"
            arc_ovl = f"assets/ovl_{c_idx * 3:03d}_b{c_idx}_0.png"
            arc_bd = f"assets/fbd_{c_idx * 3 + 1:03d}_b{c_idx}_1.jpg"
            arc_txt = f"assets/ftxt_{c_idx * 3 + 1:03d}_b{c_idx}_1.png"
            arc_dir = f"assets/seq_{c_idx * 3 + 2:03d}_b{c_idx}_2"
            arc_to_local.update({
                arc_clip: clip,
                arc_ovl: ovl,
                arc_bd: bd,
                arc_txt: txt,
                f"{arc_dir}/f_00000.jpg": seq_f0,
                f"{arc_dir}/f_00001.jpg": seq_f1,
            })
            chunks.append({
                "chunk_index": c_idx,
                "chunk_frames": 300,
                "fade_in_sec": 0.25 if c_idx > 0 else 0.0,
                "fade_out_sec": 0.30 if c_idx < 2 else 0.0,
                "segments": [
                    {
                        "index": c_idx * 3,
                        "beat_id": f"b{c_idx}_0",
                        "source_kind": "video_mp4",
                        "arc_path": arc_clip,
                        "overlay_arc_path": arc_ovl,
                        "base_frames": 100,
                        "overhang_frames": 0,
                        "encode_frames": 100,
                    },
                    {
                        "index": c_idx * 3 + 1,
                        "beat_id": f"b{c_idx}_1",
                        "source_kind": "forensic_dual_plate",
                        "backdrop_arc_path": arc_bd,
                        "text_arc_path": arc_txt,
                        "base_frames": 100,
                        "overhang_frames": 0,
                        "encode_frames": 100,
                    },
                    {
                        "index": c_idx * 3 + 2,
                        "beat_id": f"b{c_idx}_2",
                        "source_kind": "frame_seq",
                        "arc_dir": arc_dir,
                        "base_frames": 100,
                        "overhang_frames": 0,
                        "encode_frames": 100,
                    },
                ],
            })

        manifest_base = {
            "job_id": "test_parallel_job",
            "channel_id": "su_ke_lai",
            "fps": 30,
            "width": 1920,
            "height": 1080,
            "watermark_position": WATERMARK_POS,
            "delogo": True,
            "delogo_filter": "delogo=x=1772:y=932:w=108:h=108",
        }

        # 1) Single-part per-chunk bundle naming & strict isolation
        for c_idx, chk in enumerate(chunks):
            parts = build_chunk_mini_bundles(
                chk,
                arc_to_local=arc_to_local,
                watermark_png=wm,
                manifest_base=manifest_base,
                bundle_dir=tmp_path / f"out_c{c_idx}",
                max_part_bytes=1_000_000,
            )
            assert len(parts) == 1
            assert parts[0].name == f"chunk_bundle_{c_idx:02d}.zip"
            with zipfile.ZipFile(parts[0], "r") as zf:
                names = set(zf.namelist())
                # Verify ZIP_STORED (zero CPU compression waste)
                assert all(info.compress_type == zipfile.ZIP_STORED for info in zf.infolist())
                assert "chunk_manifest.json" in names
                assert "run_reborn_chunk_nvenc.py" in names
                assert "watermark_150x150.png" in names
                assert "master_audio.m4a" not in names  # audio is muxed locally!
                # Own assets present
                assert f"assets/seg_{c_idx * 3:03d}_b{c_idx}_0.mp4" in names
                assert f"assets/ovl_{c_idx * 3:03d}_b{c_idx}_0.png" in names
                assert f"assets/fbd_{c_idx * 3 + 1:03d}_b{c_idx}_1.jpg" in names
                assert f"assets/ftxt_{c_idx * 3 + 1:03d}_b{c_idx}_1.png" in names
                assert f"assets/seq_{c_idx * 3 + 2:03d}_b{c_idx}_2/f_00000.jpg" in names
                # Other chunks' assets MUST NOT leak into this worker's bundle
                for other_i in range(3):
                    if other_i != c_idx:
                        assert f"assets/seg_{other_i * 3:03d}_b{other_i}_0.mp4" not in names
                        assert f"assets/fbd_{other_i * 3 + 1:03d}_b{other_i}_1.jpg" not in names

        # 2) Multi-part sharding when a chunk exceeds max_part_bytes (< 35MB Colab HTTP cap)
        sharded = build_chunk_mini_bundles(
            chunks[0],
            arc_to_local=arc_to_local,
            watermark_png=wm,
            manifest_base=manifest_base,
            bundle_dir=tmp_path / "out_sharded",
            max_part_bytes=35_000,
        )
        assert len(sharded) >= 2
        assert all(p.name.startswith("chunk_bundle_00_part") and p.name.endswith(".zip") for p in sharded)
        unpacked_names: set[str] = set()
        for zp in sharded:
            with zipfile.ZipFile(zp, "r") as zf:
                unpacked_names.update(zf.namelist())
        assert "assets/seg_000_b0_0.mp4" in unpacked_names
        assert "assets/fbd_001_b0_1.jpg" in unpacked_names
        assert "chunk_manifest.json" in unpacked_names

    def test_remote_reborn_chunk_nvenc_script_ast_and_contracts(self) -> None:
        """Per-chunk remote T4 script must parse cleanly and enforce T4 + nvenc + timescale + watermark."""
        import ast

        from tools.produce_reborn_long_pilot import REMOTE_REBORN_CHUNK_NVENC_SCRIPT

        ast.parse(REMOTE_REBORN_CHUNK_NVENC_SCRIPT)
        assert "h264_nvenc" in REMOTE_REBORN_CHUNK_NVENC_SCRIPT
        assert "libx264" not in REMOTE_REBORN_CHUNK_NVENC_SCRIPT
        assert "W-w-36:H-h-36" in REMOTE_REBORN_CHUNK_NVENC_SCRIPT
        assert "-video_track_timescale" in REMOTE_REBORN_CHUNK_NVENC_SCRIPT
        assert "clean_window_sec" in REMOTE_REBORN_CHUNK_NVENC_SCRIPT
        assert "overlay=0:0:shortest=1" in REMOTE_REBORN_CHUNK_NVENC_SCRIPT
        assert "forensic_dual_plate" in REMOTE_REBORN_CHUNK_NVENC_SCRIPT
        assert "REBORN_CHUNK_COMPLETE_SUCCESS" in REMOTE_REBORN_CHUNK_NVENC_SCRIPT

    def test_parallel_dispatch_distinct_accounts_and_finally_teardown(self, tmp_path) -> None:
        """4 workers render 6 chunks across 4 distinct idle accounts and tear down EVERY session in finally:."""
        import threading
        import time
        import zipfile

        from tools.produce_reborn_long_pilot import _dispatch_reborn_chunks_parallel

        wm = tmp_path / "watermark_150x150.png"
        wm.write_bytes(b"WM" * 256)
        arc_to_local = {"watermark_150x150.png": wm}
        chunks = []
        for c_idx in range(6):
            clip = tmp_path / f"clip_{c_idx}.mp4"
            clip.write_bytes(bytes([c_idx + 1]) * 16_000)
            arc = f"assets/seg_{c_idx:03d}_b{c_idx}.mp4"
            arc_to_local[arc] = clip
            chunks.append({
                "chunk_index": c_idx,
                "chunk_frames": 600 + c_idx * 50,
                "fade_in_sec": 0.0,
                "fade_out_sec": 0.0,
                "segments": [{
                    "index": c_idx,
                    "beat_id": f"b{c_idx}",
                    "source_kind": "video_mp4",
                    "arc_path": arc,
                    "base_frames": 600 + c_idx * 50,
                    "overhang_frames": 0,
                    "encode_frames": 600 + c_idx * 50,
                }],
            })

        state_lock = threading.Lock()
        active_now = 0
        peak_concurrency = 0
        started_clients: list[str] = []
        stopped_clients: list[str] = []
        uploaded_by_account: dict[str, list[set[str]]] = {}
        pm_stop_calls: list[tuple[list[str], bool]] = []

        class FakeClient:
            def __init__(self, _sys_dir, cfg):
                self.account = cfg["colab_tts"]["account"]
                self.session = cfg["colab_tts"]["session"]
                self._runtime_role = "render"

            def ensure_authenticated(self):
                return None

            def start(self):
                with state_lock:
                    started_clients.append(self.account)

            def exec(self, code: str, timeout: int = 60) -> str:
                nonlocal active_now, peak_concurrency
                if "run_reborn_chunk_nvenc.py" in code:
                    with state_lock:
                        active_now += 1
                        peak_concurrency = max(peak_concurrency, active_now)
                    time.sleep(0.06)
                    with state_lock:
                        active_now -= 1
                    return "REBORN_CHUNK_COMPLETE_SUCCESS chunk=ok"
                return "ok"

            def call(self, action: str, *args, timeout: int = 60) -> str:
                if action == "upload":
                    local_zip = Path(args[2])
                    with zipfile.ZipFile(local_zip, "r") as zf:
                        names = set(zf.namelist())
                    with state_lock:
                        uploaded_by_account.setdefault(self.account, []).append(names)
                elif action == "download":
                    remote_path = str(args[2])
                    local_dst = Path(args[3])
                    local_dst.write_bytes(f"MP4:{self.account}:{remote_path}".encode())
                return "ok"

            def stop(self):
                with state_lock:
                    stopped_clients.append(self.account)

        class FakePoolManager:
            def __init__(self, accounts_config=None, session_name="test"):
                self.accounts_config = accounts_config or []
                self.session_name = session_name

            def stop_pool(self, account_ids=None, *, unassign_server=True):
                with state_lock:
                    pm_stop_calls.append((list(account_ids or []), bool(unassign_server)))
                return {"stopped": list(account_ids or [])}

        spec = _make_pilot_spec()
        res = _dispatch_reborn_chunks_parallel(
            spec=spec,
            chunks=chunks,
            arc_to_local=arc_to_local,
            watermark_png=wm,
            manifest_base={"job_id": spec.job_id, "channel_id": spec.channel_id},
            work_dir=tmp_path / "work",
            colab_render_workers=4,
            idle_accounts=["acc-1", "acc-2", "acc-3", "acc-4", "acc-5"],
            cfg_base={},
            boot_stagger_sec=0.0,
            client_factory=FakeClient,
            pool_manager_factory=FakePoolManager,
        )

        # All 6 chunks downloaded in ascending order
        assert [p.name for p in res["chunk_mp4s"]] == [f"chunk_{i:02d}.mp4" for i in range(6)]
        assert all(p.is_file() and p.stat().st_size > 10 for p in res["chunk_mp4s"])
        # Ran across 4 distinct accounts in parallel
        assert res["workers_used"] == 4
        assert len(res["colab_accounts"]) == 4
        assert peak_concurrency >= 2
        # Every uploaded bundle contained ONLY 1 chunk's clip (never all 6!)
        for _acc, zip_sets in uploaded_by_account.items():
            for znames in zip_sets:
                asset_mp4s = [n for n in znames if n.endswith(".mp4")]
                assert len(asset_mp4s) == 1
                assert "master_audio.m4a" not in znames
        # Every started client stopped AND pm.stop_pool torn down in finally:
        assert sorted(stopped_clients) == sorted(started_clients)
        assert len(pm_stop_calls) == 1
        assert sorted(pm_stop_calls[0][0]) == sorted(set(started_clients))
        assert pm_stop_calls[0][1] is True

    def test_parallel_dispatch_failover_and_finally_teardown_on_abort(self, tmp_path) -> None:
        """Failover recovers via spare account, and 2x COLAB_EXEC_UNCONFIRMED aborts with full finally: teardown."""
        import threading

        from tools.produce_reborn_long_pilot import _dispatch_reborn_chunks_parallel

        wm = tmp_path / "watermark_150x150.png"
        wm.write_bytes(b"WM" * 128)
        arc_to_local = {"watermark_150x150.png": wm}
        chunks = []
        for c_idx in range(3):
            clip = tmp_path / f"clip_{c_idx}.mp4"
            clip.write_bytes(b"V" * 4_096)
            arc = f"assets/seg_{c_idx:03d}_b{c_idx}.mp4"
            arc_to_local[arc] = clip
            chunks.append({
                "chunk_index": c_idx,
                "chunk_frames": 300,
                "fade_in_sec": 0.0,
                "fade_out_sec": 0.0,
                "segments": [{
                    "index": c_idx,
                    "beat_id": f"b{c_idx}",
                    "source_kind": "video_mp4",
                    "arc_path": arc,
                    "base_frames": 300,
                    "overhang_frames": 0,
                    "encode_frames": 300,
                }],
            })

        spec = _make_pilot_spec()

        # --- Case A: acc-1 fails transiently, spare acc-4 takes over, ALL 4 accounts torn down ---
        import time

        lock_a = threading.Lock()
        start_barrier = threading.Barrier(3, timeout=5.0)
        stopped_a: list[str] = []
        pm_stops_a: list[list[str]] = []

        class FailOnceClient:
            def __init__(self, _sys_dir, cfg):
                self.account = cfg["colab_tts"]["account"]
                self.session = cfg["colab_tts"]["session"]
                self._runtime_role = "render"

            def ensure_authenticated(self):
                return None

            def start(self):
                if self.account in ("acc-1", "acc-2", "acc-3"):
                    start_barrier.wait()
                if self.account == "acc-1":
                    raise RuntimeError("transient T4 disconnect")

            def exec(self, code: str, timeout: int = 60) -> str:
                if "run_reborn_chunk_nvenc.py" in code:
                    time.sleep(0.05)
                    return "REBORN_CHUNK_COMPLETE_SUCCESS"
                return "ok"

            def call(self, action: str, *args, timeout: int = 60) -> str:
                if action == "download":
                    Path(args[3]).write_bytes(b"OK_MP4")
                return "ok"

            def stop(self):
                with lock_a:
                    stopped_a.append(self.account)

        class FakePM:
            def __init__(self, accounts_config=None, session_name="test"):
                self.accounts_config = accounts_config

            def stop_pool(self, account_ids=None, *, unassign_server=True):
                with lock_a:
                    pm_stops_a.append(sorted(account_ids or []))
                return {"stopped": list(account_ids or [])}

        res_a = _dispatch_reborn_chunks_parallel(
            spec=spec,
            chunks=chunks,
            arc_to_local=arc_to_local,
            watermark_png=wm,
            manifest_base={"job_id": spec.job_id, "channel_id": spec.channel_id},
            work_dir=tmp_path / "work_a",
            colab_render_workers=3,
            idle_accounts=["acc-1", "acc-2", "acc-3", "acc-4"],
            cfg_base={},
            boot_stagger_sec=0.0,
            client_factory=FailOnceClient,
            pool_manager_factory=FakePM,
        )
        assert len(res_a["chunk_mp4s"]) == 3
        assert "acc-4" in res_a["colab_accounts"]
        assert "acc-1" not in res_a["colab_accounts"]
        # Both failed acc-1 AND healthy acc-2/3/4 MUST be torn down in finally:
        assert pm_stops_a == [["acc-1", "acc-2", "acc-3", "acc-4"]]
        assert set(stopped_a) == {"acc-1", "acc-2", "acc-3", "acc-4"}

        # --- Case B: 2 consecutive COLAB_EXEC_UNCONFIRMED aborts cleanly & still tears down all sessions ---
        pm_stops_b: list[list[str]] = []
        stopped_b: list[str] = []

        class UnconfirmedClient:
            def __init__(self, _sys_dir, cfg):
                self.account = cfg["colab_tts"]["account"]
                self.session = cfg["colab_tts"]["session"]
                self._runtime_role = "render"

            def ensure_authenticated(self):
                return None

            def start(self):
                return None

            def exec(self, code: str, timeout: int = 60) -> str:
                raise RuntimeError("COLAB_EXEC_UNCONFIRMED: websocket lost")

            def call(self, action: str, *args, timeout: int = 60) -> str:
                return "ok"

            def stop(self):
                with lock_a:
                    stopped_b.append(self.account)

        class FakePMB:
            def __init__(self, accounts_config=None, session_name="test"):
                self.accounts_config = accounts_config

            def stop_pool(self, account_ids=None, *, unassign_server=True):
                with lock_a:
                    pm_stops_b.append(sorted(account_ids or []))
                return {"stopped": list(account_ids or [])}

        with pytest.raises(RuntimeError, match="COLAB_EXEC_UNCONFIRMED"):
            _dispatch_reborn_chunks_parallel(
                spec=spec,
                chunks=chunks,
                arc_to_local=arc_to_local,
                watermark_png=wm,
                manifest_base={"job_id": spec.job_id, "channel_id": spec.channel_id},
                work_dir=tmp_path / "work_b",
                colab_render_workers=2,
                idle_accounts=["acc-x1", "acc-x2", "acc-x3"],
                cfg_base={},
                boot_stagger_sec=0.0,
                client_factory=UnconfirmedClient,
                pool_manager_factory=FakePMB,
            )
        assert len(pm_stops_b) == 1
        assert len(pm_stops_b[0]) >= 2
        assert set(stopped_b) == set(pm_stops_b[0])

    def test_local_lossless_concat_mux_uses_stream_copy_only(self, tmp_path, monkeypatch) -> None:
        """Local concat+mux MUST use -f concat -safe 0 -c:v copy -c:a copy -movflags +faststart (0 CPU video encode)."""
        import subprocess

        from tools import produce_reborn_long_pilot as mod

        c0 = tmp_path / "chunk_00.mp4"
        c1 = tmp_path / "chunk_01.mp4"
        m4a = tmp_path / "master_audio.m4a"
        out = tmp_path / "final_1080p.mp4"
        for p in (c0, c1, m4a):
            p.write_bytes(b"0" * 64)

        captured_cmd: list[str] = []

        def fake_run(cmd, **kwargs):
            captured_cmd.extend(cmd)
            Path(cmd[-1]).write_bytes(b"FINAL_MUXED_MP4")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        monkeypatch.setattr(mod.subprocess, "run", fake_run)
        elapsed = mod._local_lossless_concat_mux_reborn([c0, c1], m4a, out, tmp_path)
        assert elapsed >= 0.0
        assert out.is_file() and out.read_bytes() == b"FINAL_MUXED_MP4"
        assert "-f" in captured_cmd and captured_cmd[captured_cmd.index("-f") + 1] == "concat"
        assert "-safe" in captured_cmd and captured_cmd[captured_cmd.index("-safe") + 1] == "0"
        assert "-c:v" in captured_cmd and captured_cmd[captured_cmd.index("-c:v") + 1] == "copy"
        assert "-c:a" in captured_cmd and captured_cmd[captured_cmd.index("-c:a") + 1] == "copy"
        assert "-movflags" in captured_cmd and captured_cmd[captured_cmd.index("-movflags") + 1] == "+faststart"
        assert "libx264" not in captured_cmd
        concat_txt = (tmp_path / "chunks_concat.txt").read_text(encoding="utf-8")
        assert c0.resolve().as_posix() in concat_txt and c1.resolve().as_posix() in concat_txt


class TestV115AntiAICinemaEngine:
    """Tests for V11.5 Character Reference Lock, Kodak 2383 35mm Anti-AI Color Grade, and QA Gates."""

    def _sample_roster(self):
        from fx_warehouse.reborn_long_cinema import CharacterAnchorSpec

        return [
            CharacterAnchorSpec(
                character_id="ngo_quyen",
                name_vi="Ngô Quyền",
                faction="dai_viet",
                dynasty_era="10th century Dai Viet (938 AD)",
                face_and_age_dna=(
                    "Weathered 40-year-old Vietnamese commander with angular cheekbones, "
                    "deep-set resolute dark eyes, neat short beard, tied dark hair"
                ),
                armor_and_wardrobe_lock=(
                    "Dark lacquered leather lamellar armor over muted indigo-brown hemp battle tunic, "
                    "forged iron bracers, plain unmarked dark bronze sash"
                ),
                signature_props=["forged iron straight command sword"],
                color_palette_hex=["#3A2D22", "#6E2B1E", "#A68854"],
                anti_anachronism_bans=["zero modern national flags or yellow stars"],
                aliases=["Ngo Quyen", "Vương Ngô Quyền"],
            ),
            CharacterAnchorSpec(
                character_id="luu_hoang_thao",
                name_vi="Lưu Hoằng Thao",
                faction="southern_han",
                dynasty_era="10th century Southern Han (938 AD)",
                face_and_age_dna=(
                    "Stern 32-year-old Southern Han naval prince with sharp narrow eyebrows, "
                    "haughty gaze, neat court mustache"
                ),
                armor_and_wardrobe_lock=(
                    "Burnished dark bronze mountain-pattern lamellar armor over faded crimson silk robe, "
                    "iron-crested helmet"
                ),
                signature_props=["curved bronze-hilted command blade"],
                color_palette_hex=["#592522", "#8C7146", "#2A2B2E"],
                anti_anachronism_bans=["zero modern flags", "no Japanese samurai armor"],
                aliases=["Luu Hoang Thao", "Hoang Thao"],
            ),
        ]

    def test_character_roster_spec_validation_and_roundtrip(self):
        from fx_warehouse.reborn_long_cinema import (
            DEFAULT_COLOR_GRADE,
            CharacterAnchorSpec,
            export_pilot_spec_json,
            parse_pilot_spec,
        )

        spec = _make_pilot_spec()
        spec.character_roster = self._sample_roster()
        spec.color_grade = DEFAULT_COLOR_GRADE
        spec.chapters[0].beats[0].character_ids = ["ngo_quyen"]
        spec.chapters[0].beats[0].act_palette = "night_torch_ambush"

        assert spec.validate() == []

        exported = export_pilot_spec_json(spec)
        assert exported["color_grade"] == DEFAULT_COLOR_GRADE
        assert len(exported["character_roster"]) == 2
        assert exported["chapters"][0]["beats"][0]["character_ids"] == ["ngo_quyen"]

        reparsed = parse_pilot_spec(exported)
        assert reparsed.validate() == []
        assert [c.character_id for c in reparsed.character_roster] == ["ngo_quyen", "luu_hoang_thao"]
        assert reparsed.chapters[0].beats[0].character_ids == ["ngo_quyen"]
        assert reparsed.chapters[0].beats[0].act_palette == "night_torch_ambush"

        # Unknown character_id must fail validation
        reparsed.chapters[0].beats[0].character_ids = ["ghost_commander"]
        errs = reparsed.validate()
        assert any("unknown character_id" in e for e in errs)

        # Celebrity likeness or modern flag in character DNA must fail validation
        bad_char = CharacterAnchorSpec(
            character_id="bad_hero",
            name_vi="Bad",
            face_and_age_dna="looks like a celebrity movie star holding red flag with yellow star",
            armor_and_wardrobe_lock="lacquered leather",
        )
        assert any("prohibited" in e for e in bad_char.validate())

    def test_build_character_anchor_prompt_and_reference_injection(self):
        from fx_warehouse.reborn_long_cinema import (
            CharacterAnchorSpec,
            build_character_anchor_prompt,
            inject_character_reference_prompt,
        )

        roster = self._sample_roster()
        anchor_prompt = build_character_anchor_prompt(roster[0])
        assert "16:9" in anchor_prompt
        assert "35mm" in anchor_prompt
        assert "zero modern national flags" in anchor_prompt.lower()
        assert "zero plastic waxy cgi skin" in anchor_prompt.lower()
        assert "no text" in anchor_prompt.lower()

        # Celebrity trigger and CJK ideographs get sanitized cleanly
        dirty_char = CharacterAnchorSpec(
            character_id="test_gen",
            name_vi="Test",
            face_and_age_dna="Commander resembling Donnie Yen with 漢 armor crest",
            armor_and_wardrobe_lock="Dark bronze lamellar armor",
        )
        cleaned_prompt = build_character_anchor_prompt(dirty_char)
        assert "Donnie Yen" not in cleaned_prompt
        assert "漢" not in cleaned_prompt

        scene_prompt = "16:9 35mm night river ambush, commander gripping wooden gunwale, no text"
        injected = inject_character_reference_prompt(scene_prompt, [roster[0]], has_reference_images=True)
        assert injected.startswith(
            "Using the attached reference image(s), maintain the exact same face, age, costume, armor palette, and 35mm cinema realism"
        )
        assert "ngo_quyen" in injected
        assert "zero modern national flags" in injected.lower()
        # Idempotent on double call
        assert inject_character_reference_prompt(injected, [roster[0]], has_reference_images=True) == injected

        text_only = inject_character_reference_prompt(scene_prompt, [roster[0]], has_reference_images=False)
        assert "Maintain strict 35mm character continuity" in text_only
        assert "Using the attached reference image" not in text_only

    def test_harvest_character_anchors_idempotent_and_caches_profile_media_ids(self, tmp_path):
        import cv2
        from tools.produce_reborn_long_pilot import harvest_character_anchors

        spec = _make_pilot_spec()
        spec.character_roster = self._sample_roster()

        pool_calls: list[dict] = []
        submitted_tasks: list[dict] = []

        class FakeAnchorPool:
            def __init__(self, **kwargs):
                pool_calls.append(kwargs)
                self.results: dict[str, dict] = {}
                self._tasks: list[dict] = []

            def start(self):
                pass

            def submit_task(self, task, priority=10):
                submitted_tasks.append(dict(task))
                self._tasks.append(dict(task))

            def wait_completion(self, timeout=60.0):
                rng = np.random.default_rng(123)
                for idx, t in enumerate(self._tasks):
                    out_p = Path(t["output_path"])
                    out_p.parent.mkdir(parents=True, exist_ok=True)
                    img = rng.integers(30, 210, size=(720, 1280, 3), dtype=np.uint8)
                    cv2.imwrite(str(out_p), img)
                    mid = f"media-anchor-{idx:02d}"
                    out_p.with_suffix(".json").write_text(
                        json.dumps({"forgeId": mid, "profile_id": "profile_1"}),
                        encoding="utf-8",
                    )
                    self.results[t["id"]] = {
                        "path": str(out_p),
                        "media_id": mid,
                        "profile_id": "profile_1",
                    }
                return True

            def shutdown(self):
                pass

        def fake_postprocess(raw_p, dst_p, target_size, **kwargs):
            im = cv2.imread(str(raw_p))
            resized = cv2.resize(im, target_size, interpolation=cv2.INTER_LANCZOS4)
            dst_p.parent.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(dst_p), resized)

        out1 = harvest_character_anchors(
            spec,
            tmp_path,
            profiles=[{"name": "profile_1", "cdp_port": 9222}, {"name": "profile_2", "cdp_port": 9223}],
            pool_factory=FakeAnchorPool,
            postprocess_fn=fake_postprocess,
        )
        assert len(pool_calls) == 1
        assert pool_calls[0]["target_workers"] == 1
        assert pool_calls[0]["enable_rpc_batching"] is False
        assert len(submitted_tasks) == 2
        assert out1["ngo_quyen"]["profile_media_ids"] == {"profile_1": "media-anchor-00"}
        assert out1["luu_hoang_thao"]["profile_media_ids"] == {"profile_1": "media-anchor-01"}
        assert (tmp_path / "character_anchors" / "ngo_quyen.png").is_file()
        assert (tmp_path / "character_anchors" / "anchor_manifest.json").is_file()

        # Second call MUST reuse cached PNGs & profile_media_ids without invoking pool again
        out2 = harvest_character_anchors(
            spec,
            tmp_path,
            profiles=[{"name": "profile_1", "cdp_port": 9222}],
            pool_factory=FakeAnchorPool,
            postprocess_fn=fake_postprocess,
        )
        assert len(pool_calls) == 1
        assert out2["ngo_quyen"]["profile_media_ids"]["profile_1"] == "media-anchor-00"

    def test_match_frame_to_act_palette_reduces_lab_drift_and_damps_chroma(self):
        import cv2
        from fx_warehouse.reborn_long_cinema import (
            compute_act_reference_lab,
            match_frame_to_act_palette,
        )

        # Shot A: harsh bright AI neon-cyan frame; Shot B: very dark warm amber frame
        rng = np.random.default_rng(42)
        shot_a = np.clip(
            np.full((180, 320, 3), (245, 235, 35), dtype=np.float32) + rng.normal(0, 8, (180, 320, 3)),
            0, 255,
        ).astype(np.uint8)
        shot_b = np.clip(
            np.full((180, 320, 3), (28, 46, 95), dtype=np.float32) + rng.normal(0, 8, (180, 320, 3)),
            0, 255,
        ).astype(np.uint8)

        def _cie_lab_mean(img: np.ndarray) -> np.ndarray:
            lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
            return np.array([
                lab[..., 0].mean() * 100.0 / 255.0,
                lab[..., 1].mean() - 128.0,
                lab[..., 2].mean() - 128.0,
            ])

        de_before = float(np.linalg.norm(_cie_lab_mean(shot_a) - _cie_lab_mean(shot_b)))
        matched_a = match_frame_to_act_palette(shot_a, "storm_clash_climax", blend=0.75, chroma_damp=0.82)
        matched_b = match_frame_to_act_palette(shot_b, "storm_clash_climax", blend=0.75, chroma_damp=0.82)
        assert matched_a.shape == shot_a.shape and matched_a.dtype == np.uint8
        de_after = float(np.linalg.norm(_cie_lab_mean(matched_a) - _cie_lab_mean(matched_b)))
        assert de_after < de_before * 0.45

        # Saturation on neon shot A must drop noticeably
        sat_before = float(cv2.cvtColor(shot_a, cv2.COLOR_BGR2HSV)[..., 1].mean())
        sat_after = float(cv2.cvtColor(matched_a, cv2.COLOR_BGR2HSV)[..., 1].mean())
        assert sat_after < sat_before * 0.70

        # Median Act Lab computation ignores single bright outlier
        ref_mean, ref_std = compute_act_reference_lab([shot_b, shot_b, shot_a])
        assert ref_mean[0] < 100.0 and all(s > 0.0 for s in ref_std)

    def test_build_35mm_anti_ai_grade_filter_compiles_in_real_ffmpeg(self):
        import subprocess

        from fx_warehouse.reborn_long_cinema import build_35mm_anti_ai_grade_filter

        flt = build_35mm_anti_ai_grade_filter("kodak_2383_anti_ai", include_grain=True, chapter_idx=5)
        for token in ("unsharp=", "selectivecolor=", "hue=", "eq=", "colorbalance=", "curves=", "noise=alls=4:allf=t+u"):
            assert token in flt

        flt_nograin = build_35mm_anti_ai_grade_filter("kodak_2383_anti_ai", include_grain=False)
        assert "noise=" not in flt_nograin
        assert build_35mm_anti_ai_grade_filter("none") == ""

        with pytest.raises(ValueError, match="Unsupported color_grade"):
            build_35mm_anti_ai_grade_filter("neon_tiktok_lut")

        # Execute against real FFmpeg to guarantee filter_complex syntax compiles cleanly
        res = subprocess.run(
            [
                "ffmpeg", "-v", "error", "-y",
                "-f", "lavfi", "-i", "testsrc2=s=320x180:d=0.2:r=30",
                "-filter_complex", f"[0:v]{flt}[vout]",
                "-map", "[vout]", "-f", "null", "-",
            ],
            capture_output=True, text=True,
        )
        assert res.returncode == 0, f"FFmpeg rejected Kodak 2383 filter: {res.stderr}"

    def test_color_grade_wired_into_single_and_parallel_nvenc_scripts_and_bundles(self, tmp_path):
        import ast
        import zipfile

        from fx_warehouse.reborn_long_cinema import (
            REMOTE_REBORN_NVENC_SCRIPT,
            build_35mm_anti_ai_grade_filter,
        )
        from tools.produce_reborn_long_pilot import (
            REMOTE_REBORN_CHUNK_NVENC_SCRIPT,
            build_chunk_mini_bundles,
        )

        ast.parse(REMOTE_REBORN_NVENC_SCRIPT)
        ast.parse(REMOTE_REBORN_CHUNK_NVENC_SCRIPT)

        for script in (REMOTE_REBORN_NVENC_SCRIPT, REMOTE_REBORN_CHUNK_NVENC_SCRIPT):
            assert "color_grade_filter" in script
            grade_pos = script.index("color_grade_filter")
            overlay_pos = script.index("overlay={wm_pos}")
            assert grade_pos < overlay_pos

        wm = tmp_path / "wm.png"
        clip = tmp_path / "beat_001.mp4"
        wm.write_bytes(b"PNG" * 64)
        clip.write_bytes(b"MP4" * 256)
        grade_flt = build_35mm_anti_ai_grade_filter("kodak_2383_anti_ai", chapter_idx=1)
        chunk = {
            "chunk_index": 0,
            "chapter_idx": 1,
            "chunk_frames": 90,
            "fade_in_sec": 0.0,
            "fade_out_sec": 0.3,
            "color_grade_filter": grade_flt,
            "segments": [{"index": 0, "beat_id": "beat_001", "arc_path": "assets/seg_000.mp4"}],
        }
        parts = build_chunk_mini_bundles(
            chunk,
            arc_to_local={"assets/seg_000.mp4": clip},
            watermark_png=wm,
            manifest_base={
                "job_id": "v115_test",
                "channel_id": "su_ke_lai",
                "color_grade": "kodak_2383_anti_ai",
                "color_grade_filter": grade_flt,
            },
            bundle_dir=tmp_path / "bundles",
        )
        assert len(parts) == 1
        with zipfile.ZipFile(parts[0], "r") as zf:
            cm = json.loads(zf.read("chunk_manifest.json").decode("utf-8"))
        assert cm["color_grade"] == "kodak_2383_anti_ai"
        assert "selectivecolor=" in cm["color_grade_filter"]

    def test_validate_beat_anti_ai_contract_catches_flags_plastic_physics_and_missing_char_lock(self):
        from fx_warehouse.reborn_long_cinema import (
            ANTI_AI_QA_RULES,
            BeatSpec,
            MovingCinemaSpec,
            validate_beat_anti_ai_contract,
        )

        roster = self._sample_roster()
        assert "historical_flag_anachronisms" in ANTI_AI_QA_RULES
        assert "anti_plastic_cgi_bans" in ANTI_AI_QA_RULES
        assert "physics_and_motion_bans" in ANTI_AI_QA_RULES

        # Clean beat with negated guardrails + declared character_ids PASSES
        clean_beat = BeatSpec(
            beat_id="beat_001",
            visual_mode="moving_cinema",
            tts_text="Ngô Quyền hạ lệnh tiến quân trên sông Bạch Đằng.",
            character_ids=["ngo_quyen"],
            moving_cinema=MovingCinemaSpec(
                prompt=(
                    "16:9 35mm Kodak Vision3 night river battle, Ngô Quyền in dark lacquered armor, "
                    "plain weathered bronze pennants, zero modern national flags, no red flag with yellow star, "
                    "zero plastic skin, no text, no watermarks"
                ),
            ),
        )
        assert validate_beat_anti_ai_contract(clean_beat, character_roster=roster, historical_era_year=938) == []

        # Modern flag anachronism (both EN and VI) MUST fail
        flag_beat = {
            "beat_id": "beat_bad_flag",
            "visual_mode": "moving_cinema",
            "moving_cinema": {
                "prompt": "16:9 ancient wooden war boat flying red flag with yellow star across Bach Dang river, no text",
            },
        }
        v_flag = validate_beat_anti_ai_contract(flag_beat, historical_era_year=938)
        assert any("historical_flag_anachronism" in v for v in v_flag)

        # Plastic CGI + tilt-shift + floating oars + missing no-text MUST fail
        plastic_beat = {
            "beat_id": "beat_bad_cgi",
            "visual_mode": "moving_cinema",
            "moving_cinema": {
                "prompt": "Unreal Engine glossy tilt-shift miniature wooden boat with waxy skin warriors and floating oars",
            },
        }
        v_cgi = validate_beat_anti_ai_contract(plastic_beat, historical_era_year=938)
        assert any("anti_plastic_cgi_violation" in v for v in v_cgi)
        assert any("physics_motion_red_flag" in v for v in v_cgi)
        assert any("no text" in v for v in v_cgi)

        # Named roster character in prompt without declaring character_ids MUST fail
        missing_char_beat = BeatSpec(
            beat_id="beat_no_ref",
            visual_mode="moving_cinema",
            tts_text="Ngô Quyền đứng trên mũi thuyền.",
            character_ids=[],
            moving_cinema=MovingCinemaSpec(
                prompt="16:9 35mm close-up of Ngo Quyen standing on wooden prow at dawn, no text",
            ),
        )
        v_char = validate_beat_anti_ai_contract(missing_char_beat, character_roster=roster, historical_era_year=938)
        assert any("character_continuity_missing" in v for v in v_char)

    def test_audit_color_continuity_detects_lab_jump_and_neon_oversaturation(self, tmp_path):
        import cv2
        from fx_warehouse.reborn_long_cinema import (
            audit_color_continuity,
            match_frame_to_act_palette,
        )

        # 1) Wild mismatch: dark muted frame -> glaring neon-cyan frame
        f1 = tmp_path / "f1.png"
        f2 = tmp_path / "f2.png"
        img1 = np.full((180, 320, 3), (38, 42, 50), dtype=np.uint8)
        img2 = np.full((180, 320, 3), (245, 240, 20), dtype=np.uint8)  # bright neon cyan in BGR
        cv2.imwrite(str(f1), img1)
        cv2.imwrite(str(f2), img2)

        bad_audit = audit_color_continuity([f1, f2])
        assert bad_audit["passed"] is False
        assert bad_audit["max_delta_e"] > 22.0
        assert bad_audit["max_luma_jump"] > 38.0
        assert bad_audit["max_sat_p95"] > 185.0
        assert bad_audit["max_neon_ratio"] > 0.08
        assert len(bad_audit["violations"]) >= 3

        # 2) Harmonizing both shots to the same Act palette resolves violations cleanly
        h1 = tmp_path / "h1.png"
        h2 = tmp_path / "h2.png"
        cv2.imwrite(str(h1), match_frame_to_act_palette(img1, "night_torch_ambush", blend=0.85, chroma_damp=0.80))
        cv2.imwrite(str(h2), match_frame_to_act_palette(img2, "night_torch_ambush", blend=0.85, chroma_damp=0.80))

        good_audit = audit_color_continuity([h1, h2])
        assert good_audit["passed"] is True, f"Unexpected violations: {good_audit['violations']}"
        assert good_audit["max_delta_e"] <= 22.0
        assert good_audit["max_neon_ratio"] <= 0.08

    def test_cli_v115_flags_and_live_full_spec_validate(self):
        import os
        import subprocess
        import sys

        repo_root = Path(__file__).resolve().parents[2]
        help_res = subprocess.run(
            [sys.executable, "-m", "tools.produce_reborn_long_pilot", "--help"],
            cwd=str(repo_root),
            env={**os.environ, "PYTHONPATH": str(repo_root / "sys")},
            capture_output=True, text=True,
        )
        assert help_res.returncode == 0
        for flag in ("--color-grade", "kodak_2383_anti_ai", "--colab-render-workers", "--strict-anti-ai", "anchors"):
            assert flag in help_res.stdout

        full_spec = repo_root / "sys/runs/vn_su_ke_lai_bach_dang_938_reborn_full/full_spec.json"
        if full_spec.is_file():
            val_res = subprocess.run(
                [
                    sys.executable, "-m", "tools.produce_reborn_long_pilot",
                    "--spec", str(full_spec),
                    "--out-dir", str(repo_root / "video/vn_su_ke_lai_bach_dang_938_reborn_full"),
                    "--stage", "validate",
                    "--color-grade", "kodak_2383_anti_ai",
                ],
                cwd=str(repo_root),
                env={**os.environ, "PYTHONPATH": str(repo_root / "sys")},
                capture_output=True, text=True,
            )
            assert val_res.returncode == 0, val_res.stderr
            payload = json.loads(val_res.stdout)
            assert payload["status"] == "VALID"
            assert payload["color_grade"] == "kodak_2383_anti_ai"


# ===========================================================================
# TEST: Dual Style Modes (pure_ai_film & hybrid_85_15), Multi-Role Audio,
#       POV/Macro Gate, Compress-then-Explode Pacing & Expanded Anti-AI
# ===========================================================================
class TestDualStyleModesAndDocudramaV12:
    """Tests for Phương án 1 (pure_ai_film) and Phương án 2 (hybrid_85_15)."""

    def _make_cinema_beat(
        self,
        beat_id: str,
        *,
        shot_class: str = "wide_establishing",
        speaker_role: str = "narrator",
        subtitle_vi: str = "",
        pacing_phase: str = "",
        target_duration_sec: float | None = None,
        prompt: str = "16:9 35mm Kodak Vision3 ancient river battle, plain hemp pennants, no text",
    ) -> BeatSpec:
        return BeatSpec(
            beat_id=beat_id,
            visual_mode=VisualMode.MOVING_CINEMA.value,
            tts_text="Ngô Quyền chỉ huy trận địa sông Bạch Đằng." if not subtitle_vi else "Truy kích thuyền nhỏ Giao Châu!",
            speaker_role=speaker_role,
            subtitle_vi=subtitle_vi,
            shot_class=shot_class,
            pacing_phase=pacing_phase,
            target_duration_sec=target_duration_sec,
            moving_cinema=MovingCinemaSpec(
                prompt=prompt,
                model="veo_3_1_lite",
                clip_duration_range=(7.0, 9.0) if pacing_phase == "compression" else (3.5, 4.6) if pacing_phase == "climax_explode" else (4.0, 5.5),
            ),
        )

    def _build_14beat_pure_ai_spec(self) -> PilotSpec:
        # 14 moving_cinema beats rotating 1st_person_pov (>=18%), macro_prop (>=15%), frame_within_frame, etc.
        layout = [
            ("b01", "1st_person_pov", "scout_messenger", "", "cold_open", 4.5),
            ("b02", "over_the_shoulder", "commander_field", "", "cold_open", 5.0),
            ("b03", "wide_establishing", "narrator", "", "cold_open", 5.0),
            ("b04", "macro_prop", "narrator", "", "compression", 8.0),
            ("b05", "1st_person_pov", "narrator", "", "compression", 8.2),
            ("b06", "frame_within_frame", "enemy_subtitled", "Đuổi theo! Đập tan bọn thuyền nhỏ Giao Châu!", "compression", 7.8),
            ("b07", "council_blocking", "narrator", "", "compression", 7.5),
            ("b08", "high_angle_drone", "narrator", "", "compression", 8.5),
            ("b09", "macro_prop", "narrator", "", "climax_explode", 4.0),
            ("b10", "1st_person_pov", "commander_field", "", "climax_explode", 4.2),
            ("b11", "frame_within_frame", "narrator", "", "climax_explode", 3.8),
            ("b12", "macro_prop", "narrator", "", "climax_explode", 4.4),
            ("b13", "high_angle_drone", "narrator", "", "resolution", 5.2),
            ("b14", "wide_establishing", "narrator", "", "resolution", 5.5),
        ]
        beats = [
            self._make_cinema_beat(
                bid,
                shot_class=sc,
                speaker_role=sr,
                subtitle_vi=sub,
                pacing_phase=pp,
                target_duration_sec=dur,
            )
            for bid, sc, sr, sub, pp, dur in layout
        ]
        return PilotSpec(
            job_id="test_pa1_pure_ai_938",
            style_mode="pure_ai_film",
            chapters=[ChapterSpec(chapter_idx=1, chapter_title="ĐẠI CHIẾN BẠCH ĐẰNG", beats=beats)],
        )

    def _build_14beat_hybrid_spec(self) -> PilotSpec:
        # 11 moving_cinema (~82% runtime) + 2 spatial_terrain_ops + 1 forensic_evidence_reveal (~18% runtime)
        spec = self._build_14beat_pure_ai_spec()
        spec.job_id = "test_pa2_hybrid_85_15_938"
        spec.style_mode = "hybrid_85_15"
        beats = spec.chapters[0].beats
        beats[6] = BeatSpec(
            beat_id="b07",
            visual_mode=VisualMode.SPATIAL_TERRAIN_OPS.value,
            tts_text="Cửa sông Bạch Đằng hẹp, thủy triều lên xuống mạnh.",
            target_duration_sec=4.8,
            spatial_terrain_ops=SpatialTerrainSpec(
                region_key="east_asia_vietnam",
                preset="bach_dang_938_ngo_quyen",
                peripheral_vignette_darkness=0.75,
            ),
        )
        beats[7] = BeatSpec(
            beat_id="b08",
            visual_mode=VisualMode.SPATIAL_TERRAIN_OPS.value,
            tts_text="Thế trận bãi cọc gỗ lim bịt kín lòng sông khi triều rút.",
            target_duration_sec=4.8,
            spatial_terrain_ops=SpatialTerrainSpec(
                region_key="east_asia_vietnam",
                preset="tide_ebbing",
                peripheral_vignette_darkness=0.75,
            ),
        )
        beats[12] = BeatSpec(
            beat_id="b13",
            visual_mode=VisualMode.FORENSIC_EVIDENCE_REVEAL.value,
            tts_text="Đại Việt Sử Ký Toàn Thư chép: quân Nam Hán đại bại.",
            target_duration_sec=4.6,
            forensic_evidence_reveal=ForensicRevealSpec(
                layout="primary_chronicle",
                headline_text="Quân Nam Hán chết quá nửa, Hoằng Tháo tử trận.",
                chronicle_source="Đại Việt Sử Ký Toàn Thư",
                text_color_hex="#FFF5D6",
                zero_rectangles=True,
                zero_left_stripes=True,
            ),
        )
        return spec

    def test_style_mode_constants_and_backward_compatibility(self) -> None:
        from fx_warehouse.reborn_long_cinema import DEFAULT_STYLE_MODE, VALID_STYLE_MODES

        assert VALID_STYLE_MODES == ("v11_5_reborn", "pure_ai_film", "hybrid_85_15")
        assert DEFAULT_STYLE_MODE == "v11_5_reborn"
        legacy = _make_pilot_spec()
        assert legacy.style_mode == "v11_5_reborn"
        assert legacy.validate() == []
        assert validate_visual_choreography(legacy) == []

        bad = _make_pilot_spec()
        bad.style_mode = "tiktok_slideshow"
        assert any("style_mode" in e for e in bad.validate())

    def test_pure_ai_film_allows_100pct_diegetic_and_forbids_maps_or_forensic(self) -> None:
        spec = self._build_14beat_pure_ai_spec()
        assert spec.validate() == []
        assert validate_visual_choreography(spec) == []

        # Exporting & re-parsing preserves style_mode, speaker_role, subtitle_vi, shot_class, pacing_phase
        exported = export_pilot_spec_json(spec)
        assert exported["style_mode"] == "pure_ai_film"
        reparsed = parse_pilot_spec(exported)
        assert reparsed.style_mode == "pure_ai_film"
        b6 = next(b for b in reparsed.all_beats() if b.beat_id == "b06")
        assert b6.speaker_role == "enemy_subtitled"
        assert b6.subtitle_vi == "Đuổi theo! Đập tan bọn thuyền nhỏ Giao Châu!"
        assert b6.shot_class == "frame_within_frame"
        assert b6.pacing_phase == "compression"
        assert b6.target_duration_sec == 7.8

        # Adding non-diegetic map or forensic plate into pure_ai_film MUST fail
        spec_with_map = self._build_14beat_pure_ai_spec()
        spec_with_map.chapters[0].beats[4] = _make_terrain_beat("b05_map")
        errs = validate_visual_choreography(spec_with_map)
        assert any("pure_ai_film forbids non-diegetic" in e for e in errs)

    def test_hybrid_85_15_pilot_and_full_episode_choreography(self) -> None:
        pilot = self._build_14beat_hybrid_spec()
        assert pilot.validate() == []
        assert validate_visual_choreography(pilot) == []

        # Missing forensic_evidence_reveal fails hybrid_85_15
        no_forensic = self._build_14beat_hybrid_spec()
        no_forensic.chapters[0].beats[12] = self._make_cinema_beat("b13", shot_class="high_angle_drone")
        assert any("forensic_evidence_reveal" in e for e in validate_visual_choreography(no_forensic))

        # Missing spatial_terrain_ops fails hybrid_85_15
        no_map = self._build_14beat_hybrid_spec()
        no_map.chapters[0].beats[6] = self._make_cinema_beat("b07", shot_class="council_blocking")
        no_map.chapters[0].beats[7] = self._make_cinema_beat("b08", shot_class="high_angle_drone")
        assert any("spatial_terrain_ops" in e for e in validate_visual_choreography(no_map))

        # Wrong map_entry transition fails hybrid_85_15
        bad_tr = self._build_14beat_hybrid_spec()
        bad_tr.transitions.map_entry = "hard_cut_j_cut"
        assert any("map_camera_zoom_match" in e for e in validate_visual_choreography(bad_tr))

        # Full 40-beat 10m episode with 34 cinema (85%) + 3 spatial + 3 forensic (15%) passes
        full_beats: list[BeatSpec] = []
        shot_cycle = ("1st_person_pov", "macro_prop", "frame_within_frame", "over_the_shoulder", "high_angle_drone")
        cinema_idx = 0
        for i in range(40):
            bid = f"fb_{i:02d}"
            if i in (10, 20, 30):
                full_beats.append(
                    BeatSpec(
                        beat_id=bid,
                        visual_mode=VisualMode.SPATIAL_TERRAIN_OPS.value,
                        tts_text=f"Bản đồ chiến thuật {i}",
                        spatial_terrain_ops=SpatialTerrainSpec(peripheral_vignette_darkness=0.75),
                    )
                )
            elif i in (14, 24, 34):
                full_beats.append(
                    BeatSpec(
                        beat_id=bid,
                        visual_mode=VisualMode.FORENSIC_EVIDENCE_REVEAL.value,
                        tts_text=f"Chính sử trích dẫn {i}",
                        forensic_evidence_reveal=ForensicRevealSpec(
                            layout="primary_chronicle",
                            chronicle_source="Đại Việt Sử Ký Toàn Thư",
                            text_color_hex="#FFF5D6",
                        ),
                    )
                )
            else:
                full_beats.append(self._make_cinema_beat(bid, shot_class=shot_cycle[cinema_idx % len(shot_cycle)]))
                cinema_idx += 1

        full_spec = PilotSpec(
            job_id="test_full_hybrid",
            style_mode="hybrid_85_15",
            chapters=[ChapterSpec(chapter_idx=1, chapter_title="FULL", beats=full_beats)],
        )
        assert full_spec.validate() == []
        assert validate_visual_choreography(full_spec) == []

    def test_multi_role_speaker_filters_and_enemy_subtitle_overlay(self, tmp_path) -> None:
        import subprocess

        import cv2
        from fx_warehouse.reborn_long_cinema import VALID_SPEAKER_ROLES, build_speaker_role_audio_filter
        from tools.produce_reborn_long_pilot import _render_enemy_subtitle_overlay_png

        assert set(VALID_SPEAKER_ROLES) == {
            "narrator",
            "commander_field",
            "scout_messenger",
            "imperial_edict",
            "enemy_subtitled",
        }
        chains = {}
        for role in VALID_SPEAKER_ROLES:
            af = build_speaker_role_audio_filter(role)
            assert af
            chains[role] = af
            # Verify each acoustic filter compiles and runs cleanly in real FFmpeg
            res = subprocess.run(
                [
                    "ffmpeg", "-v", "error", "-y",
                    "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=0.2",
                    "-af", af, "-f", "null", "-",
                ],
                capture_output=True, text=True,
            )
            assert res.returncode == 0, f"FFmpeg rejected speaker_role={role} filter {af!r}: {res.stderr}"

        assert len(set(chains.values())) == 5

        with pytest.raises(ValueError, match="Unsupported speaker_role"):
            build_speaker_role_audio_filter("robot_tts")

        # enemy_subtitled without subtitle_vi fails BeatSpec validation
        bad_enemy = self._make_cinema_beat("e1", speaker_role="enemy_subtitled", subtitle_vi="")
        assert any("subtitle_vi" in e for e in bad_enemy.validate())

        # Render crisp bottom-center white black-stroked zero-box Vietnamese subtitle PNG
        sub_png = tmp_path / "enemy_sub.png"
        _render_enemy_subtitle_overlay_png("Đuổi theo! Đập tan bọn thuyền nhỏ Giao Châu!", sub_png, width=640, height=360)
        assert sub_png.is_file()
        rgba = cv2.imread(str(sub_png), cv2.IMREAD_UNCHANGED)
        assert rgba is not None and rgba.shape == (360, 640, 4)
        # Top 60% of frame must remain completely transparent (zero boxes)
        assert int(rgba[:216, :, 3].max()) == 0
        # Bottom-center contains opaque white stroked subtitle pixels
        assert int(rgba[250:340, 100:540, 3].max()) == 255
        assert int(rgba[250:340, 100:540, 0].max()) == 255

    def test_pov_macro_cinematography_gate_and_inference(self) -> None:
        from fx_warehouse.reborn_long_cinema import infer_beat_shot_class, validate_pov_macro_cinematography

        # Inference works from prompt cues when shot_class is empty
        b_pov = self._make_cinema_beat("p1", shot_class="", prompt="1st-person POV wooden decoy prow gliding through river mist, no text")
        b_mac = self._make_cinema_beat("m1", shot_class="", prompt="Macro close-up hands driving ironwood stake into riverbed mud, no text")
        b_fwf = self._make_cinema_beat("f1", shot_class="", prompt="Frame-within-frame looking through reed bank at war-junks, no text")
        assert infer_beat_shot_class(b_pov) == "1st_person_pov"
        assert infer_beat_shot_class(b_mac) == "macro_prop"
        assert infer_beat_shot_class(b_fwf) == "frame_within_frame"

        # Missing core shot classes fails gate
        flat_beats = [self._make_cinema_beat(f"w_{i}", shot_class="wide_establishing") for i in range(6)]
        flat_spec = PilotSpec(
            style_mode="pure_ai_film",
            chapters=[ChapterSpec(chapter_idx=1, chapter_title="FLAT", beats=flat_beats)],
        )
        errs = validate_pov_macro_cinematography(flat_spec)
        assert any("1st_person_pov" in e for e in errs)
        assert any("macro_prop" in e for e in errs)
        assert any("frame_within_frame" in e for e in errs)
        assert any("4+ consecutive" in e for e in errs)

    def test_compress_then_explode_pacing_helper_and_validator(self) -> None:
        from fx_warehouse.reborn_long_cinema import (
            plan_compress_then_explode_pacing,
            validate_compress_then_explode_pacing,
        )

        spec = self._build_14beat_pure_ai_spec()
        assert validate_compress_then_explode_pacing(spec) == []
        plan = plan_compress_then_explode_pacing(spec)
        assert plan["compression_count"] == 5
        assert plan["climax_explode_count"] == 4
        assert 7.0 <= plan["compression_avg_sec"] <= 9.0
        assert 3.5 <= plan["climax_avg_sec"] <= 4.6
        assert plan["compression_to_explode_ratio"] >= 1.5
        assert plan["has_compress_explode_contrast"] is True

        # Too-fast compression beat (5.0s) or too-slow climax beat (6.5s) fails
        bad_spec = self._build_14beat_pure_ai_spec()
        bad_spec.chapters[0].beats[4].target_duration_sec = 5.0  # compression < 7.0s
        bad_spec.chapters[0].beats[9].target_duration_sec = 6.5  # climax > 4.6s
        errs = validate_compress_then_explode_pacing(bad_spec)
        assert any("compression pacing duration" in e for e in errs)
        assert any("climax_explode pacing duration" in e for e in errs)

    def test_expanded_anti_ai_rules_timestamps_modern_military_flags_and_sparkle(self) -> None:
        from fx_warehouse.reborn_long_cinema import (
            ANTI_AI_QA_RULES,
            REMOTE_REBORN_NVENC_SCRIPT,
            validate_beat_anti_ai_contract,
            validate_sparkle_cleanup_contract,
        )
        from tools.produce_reborn_long_pilot import REMOTE_REBORN_CHUNK_NVENC_SCRIPT, validate_spec

        assert "camera_hud_timestamp_hallucinations" in ANTI_AI_QA_RULES
        assert "modern_military_anachronisms" in ANTI_AI_QA_RULES
        assert "flow_sparkle_cleanup" in ANTI_AI_QA_RULES

        # 1) Corner camera timestamp hallucinations (MAR 1979, REC, camcorder HUD) blocked
        ts_beat = {
            "beat_id": "b_ts",
            "visual_mode": "moving_cinema",
            "moving_cinema": {
                "prompt": "16:9 35mm bunker scene with MAR 1979 corner timestamp and REC indicator, no text",
            },
        }
        v_ts = validate_beat_anti_ai_contract(ts_beat, historical_era_year=1979)
        assert len([v for v in v_ts if "camera_hud_timestamp_hallucination" in v]) >= 2

        # Negated camera HUD guardrail is allowed
        clean_hud_beat = {
            "beat_id": "b_clean_hud",
            "visual_mode": "moving_cinema",
            "moving_cinema": {
                "prompt": "16:9 35mm bunker scene, no camcorder HUD, zero REC, no corner timestamp, no text",
            },
        }
        assert validate_beat_anti_ai_contract(clean_hud_beat, historical_era_year=1979) == []

        # 2) Modern military aircraft/ships & red-yellow-star flags blocked in ancient 938 AD
        anach_beat = {
            "beat_id": "b_anach",
            "visual_mode": "moving_cinema",
            "moving_cinema": {
                "prompt": "16:9 C-130J cargo plane and destroyer warship with red-yellow-star flag over river, no text",
            },
        }
        v_an = validate_beat_anti_ai_contract(anach_beat, historical_era_year=938)
        assert any("modern_military_anachronism" in v for v in v_an)
        assert any("historical_flag_anachronism" in v for v in v_an)

        # 3) Sparkle cleanup contract enforces delogo + W-w-36:H-h-36 + overscan >= 1.08
        spec = self._build_14beat_pure_ai_spec()
        assert validate_sparkle_cleanup_contract(spec, mp4_overscan=1.10, png_overscan=1.03) == []
        spec.delogo = False
        assert any("delogo" in e for e in validate_sparkle_cleanup_contract(spec))
        assert any("delogo" in e for e in validate_spec(spec))
        assert any("mp4_overscan" in e for e in validate_sparkle_cleanup_contract(spec, mp4_overscan=1.02))

        for script in (REMOTE_REBORN_NVENC_SCRIPT, REMOTE_REBORN_CHUNK_NVENC_SCRIPT):
            assert "1.12" in script
            assert "delogo_filter" in script

    def test_hybrid_vignette_and_fff5d6_chronicle_rendering_plus_cli_style_mode(self, tmp_path) -> None:
        import os
        import subprocess
        import sys

        import cv2
        from fx_warehouse.reborn_long_cinema import build_forensic_reveal_layout
        from tools.produce_reborn_long_pilot import (
            _apply_peripheral_spotlight_vignette,
            _render_forensic_sequence,
            build_production_plan,
        )

        # 1) 75% dark peripheral spotlight vignette keeps center bright and darkens corners ~75%
        bright_map = np.full((360, 640, 3), 200, dtype=np.uint8)
        vig_map = _apply_peripheral_spotlight_vignette(bright_map, darkness=0.75)
        center_luma = float(vig_map[180, 320].mean())
        corner_luma = float(vig_map[0, 0].mean())
        assert center_luma > 190.0
        assert 40.0 <= corner_luma <= 65.0  # ~25% of 200 = 50

        # 2) Zero-Box #FFF5D6 Primary Chronicle spotlight renders ivory-gold text + source citation
        fr = ForensicRevealSpec(
            layout="primary_chronicle",
            headline_text="Quân Nam Hán đại bại trên sông Bạch Đằng.",
            chronicle_source="Đại Việt Sử Ký Toàn Thư",
            text_color_hex="#FFF5D6",
            zero_rectangles=True,
            zero_left_stripes=True,
        )
        layout = build_forensic_reveal_layout(fr, width=640, height=360)
        assert layout["chronicle"]["text_color_hex"] == "#FFF5D6"
        assert layout["chronicle"]["zero_boxes"] is True
        seq_dir = tmp_path / "chronicle_seq"
        _render_forensic_sequence(layout, seq_dir, n_frames=4, width=640, height=360)
        arr = cv2.imread(str(seq_dir / "frame_0003.jpg"))
        assert arr is not None and arr.shape == (360, 640, 3)
        assert float(arr.max()) > 200.0

        # 3) build_production_plan + CLI --style-mode validation
        hybrid_spec = self._build_14beat_hybrid_spec()
        plan = build_production_plan(hybrid_spec)
        assert plan["style_mode"] == "hybrid_85_15"
        assert any(b["speaker_role"] == "enemy_subtitled" for b in plan["stages"]["stage_1_audio"]["beats"])

        spec_file = tmp_path / "hybrid_spec.json"
        spec_file.write_text(json.dumps(export_pilot_spec_json(hybrid_spec), ensure_ascii=False), encoding="utf-8")
        repo_root = Path(__file__).resolve().parents[2]
        res = subprocess.run(
            [
                sys.executable, "-m", "tools.produce_reborn_long_pilot",
                "--spec", str(spec_file),
                "--out-dir", str(tmp_path / "out"),
                "--style-mode", "hybrid_85_15",
                "--stage", "validate",
            ],
            cwd=str(repo_root),
            env={**os.environ, "PYTHONPATH": str(repo_root / "sys")},
            capture_output=True, text=True,
        )
        assert res.returncode == 0, res.stderr
        payload = json.loads(res.stdout)
        assert payload["status"] == "VALID"
        assert payload["style_mode"] == "hybrid_85_15"


class TestDualSourceVoiceContract:
    """Tests for Dual-Source Voice Contract (Google Flow native character dialogue vs Narrator-only OmniVoice)."""

    def test_dialogue_source_constants_and_voice_dna_presets(self) -> None:
        from fx_warehouse.reborn_long_cinema import (
            DEFAULT_FLOW_CHARACTER_VOICE_PRESETS,
            VALID_DIALOGUE_SOURCES,
        )

        assert VALID_DIALOGUE_SOURCES == ("", "omnivoice_narrator", "flow_native", "silence")
        for role in ("commander_field", "scout_messenger", "imperial_edict", "enemy_subtitled"):
            preset = DEFAULT_FLOW_CHARACTER_VOICE_PRESETS[role]
            assert "year-old" in preset
            assert "Hz" in preset
            assert ("baritone" in preset) or ("tenor" in preset)
            assert "lips moving in exact natural sync, realistic outdoor acoustics, zero background music" in preset

    def test_beat_dialogue_source_validation_and_roundtrip(self) -> None:
        from fx_warehouse.reborn_long_cinema import CharacterAnchorSpec

        anchor_locked = CharacterAnchorSpec(
            character_id="ngo_quyen",
            name_vi="Ngô Quyền",
            face_and_age_dna="Vietnamese commander in his late 30s, sharp brow, weathered skin",
            armor_and_wardrobe_lock="10th century Dai Viet crimson cloak over dark iron lamellar armor",
            voice_dna_lock="male, 39-year-old, deep baritone 105Hz, calm Northern Vietnamese cadence",
        )
        anchor_plain = CharacterAnchorSpec(
            character_id="dai_viet_scout",
            name_vi="Trinh sát Đại Việt",
            face_and_age_dna="Young Vietnamese river scout in his early 20s",
            armor_and_wardrobe_lock="Dark indigo linen tunic and bamboo rain cloak",
        )

        beat_cmd = _make_moving_cinema_beat(
            "b_cmd",
            speaker_role="commander_field",
            dialogue_source="flow_native",
            character_ids=["ngo_quyen"],
            tts_text="Rút thuyền nhỏ vào lạch sậy, đợi nước ròng!",
        )
        beat_nar = _make_moving_cinema_beat(
            "b_nar",
            speaker_role="narrator",
            dialogue_source="omnivoice_narrator",
            tts_text="Đó là khoảnh khắc định đoạt toàn cục.",
        )
        beat_default = _make_moving_cinema_beat("b_def", speaker_role="narrator", dialogue_source="")
        assert beat_cmd.validate() == []
        assert beat_nar.validate() == []

        bad_beat = _make_moving_cinema_beat("b_bad", dialogue_source="elevenlabs_clone")
        errs = bad_beat.validate()
        assert any("dialogue_source" in e for e in errs)

        spec = PilotSpec(
            job_id="test_dual_voice_roundtrip",
            style_mode="hybrid_85_15",
            character_roster=[anchor_locked, anchor_plain],
            chapters=[
                ChapterSpec(
                    chapter_idx=1,
                    chapter_title="CHƯƠNG I",
                    beats=[beat_cmd, beat_nar, beat_default],
                )
            ],
        )
        exported = export_pilot_spec_json(spec)
        roster_by_id = {c["character_id"]: c for c in exported["character_roster"]}
        assert roster_by_id["ngo_quyen"]["voice_dna_lock"] == anchor_locked.voice_dna_lock
        assert "voice_dna_lock" not in roster_by_id["dai_viet_scout"]

        beats_by_id = {b["beat_id"]: b for b in exported["chapters"][0]["beats"]}
        assert beats_by_id["b_cmd"]["dialogue_source"] == "flow_native"
        assert beats_by_id["b_nar"]["dialogue_source"] == "omnivoice_narrator"
        assert "dialogue_source" not in beats_by_id["b_def"]

        reparsed = parse_pilot_spec(exported)
        rep_roster = {c.character_id: c for c in reparsed.character_roster}
        assert rep_roster["ngo_quyen"].voice_dna_lock == anchor_locked.voice_dna_lock
        assert rep_roster["dai_viet_scout"].voice_dna_lock == ""
        rep_beats = {b.beat_id: b for b in reparsed.all_beats()}
        assert rep_beats["b_cmd"].dialogue_source == "flow_native"
        assert rep_beats["b_nar"].dialogue_source == "omnivoice_narrator"
        assert rep_beats["b_def"].dialogue_source == ""

    def test_resolve_beat_dialogue_source(self) -> None:
        from fx_warehouse.reborn_long_cinema import resolve_beat_dialogue_source

        assert resolve_beat_dialogue_source(_make_silence_beat("s1"), "pure_ai_film") == "silence"
        assert (
            resolve_beat_dialogue_source(
                _make_moving_cinema_beat("b_exp", speaker_role="commander_field", dialogue_source="omnivoice_narrator"),
                "pure_ai_film",
            )
            == "omnivoice_narrator"
        )
        assert resolve_beat_dialogue_source(_make_moving_cinema_beat("b_nar", speaker_role="narrator"), "hybrid_85_15") == "omnivoice_narrator"
        for role in ("commander_field", "scout_messenger", "imperial_edict", "enemy_subtitled"):
            extra = {"subtitle_vi": "Tiến lên!"} if role == "enemy_subtitled" else {}
            b = _make_moving_cinema_beat(f"b_{role}", speaker_role=role, **extra)
            assert resolve_beat_dialogue_source(b, "pure_ai_film") == "flow_native"
            assert resolve_beat_dialogue_source(b, "hybrid_85_15") == "flow_native"
            assert resolve_beat_dialogue_source(b, "v11_5_reborn") == "flow_native"

    def test_build_flow_character_dialogue_prompt_flow_native_and_silent_guards(self) -> None:
        from fx_warehouse.reborn_long_cinema import (
            DEFAULT_FLOW_CHARACTER_VOICE_PRESETS,
            CharacterAnchorSpec,
            build_flow_character_dialogue_prompt,
        )

        anchor = CharacterAnchorSpec(
            character_id="ngo_quyen",
            name_vi="Ngô Quyền",
            face_and_age_dna="Vietnamese commander in his late 30s",
            armor_and_wardrobe_lock="Crimson cloak and dark lamellar armor",
            voice_dna_lock="male, 39-year-old, resonant baritone 106Hz, gritty steady timbre, crisp Northern Vietnamese cadence",
        )

        # 1) flow_native strips silent guards, preserves `no text`, injects Voice-DNA & spoken quote
        cmd_beat = BeatSpec(
            beat_id="b_cmd_sync",
            visual_mode="moving_cinema",
            speaker_role="commander_field",
            character_ids=["ngo_quyen"],
            tts_text="Chờ thủy triều rút rồi mới phát hỏa hiệu!",
            moving_cinema=MovingCinemaSpec(
                prompt="16:9 35mm OTS shot of commander on wooden prow, mouth closed, zero speech, no talking, zero English speech, no text.",
                model="macaron_cookie",
            ),
        )
        res_cmd = build_flow_character_dialogue_prompt(cmd_beat, [anchor], style_mode="pure_ai_film")
        assert res_cmd["dialogue_source"] == "flow_native"
        assert res_cmd["voice_dna_lock"] == anchor.voice_dna_lock
        assert res_cmd["no_talking_prompt_guard"] is False
        assert res_cmd["keep_veo_audio"] is True
        assert res_cmd["omit_omnivoice_tts"] is True
        p_low = res_cmd["prompt"].lower()
        assert "no talking" not in p_low
        assert "mouth closed" not in p_low
        assert "zero speech" not in p_low
        assert "zero english speech" not in p_low
        assert "no text" in p_low
        assert anchor.voice_dna_lock in res_cmd["prompt"]
        assert '"Chờ thủy triều rút rồi mới phát hỏa hiệu!"' in res_cmd["prompt"]
        assert "lips moving in exact natural sync with speech, realistic diegetic outdoor acoustics, zero background music" in res_cmd["prompt"]

        # 2) Fallback to DEFAULT_FLOW_CHARACTER_VOICE_PRESETS when roster has no voice_dna_lock
        scout_beat = BeatSpec(
            beat_id="b_scout_sync",
            visual_mode="moving_cinema",
            speaker_role="scout_messenger",
            character_ids=["unknown_scout"],
            tts_text="Thưa tướng quân, chiến thuyền Nam Hán đã vào cửa sông!",
            moving_cinema=MovingCinemaSpec(
                prompt="16:9 35mm frame-within-frame through bamboo reeds, no talking, no text",
                model="veo_3_1_lite",
            ),
        )
        res_scout = build_flow_character_dialogue_prompt(scout_beat, {"ngo_quyen": anchor}, style_mode="hybrid_85_15")
        assert res_scout["dialogue_source"] == "flow_native"
        assert res_scout["voice_dna_lock"] == DEFAULT_FLOW_CHARACTER_VOICE_PRESETS["scout_messenger"]
        assert res_scout["no_talking_prompt_guard"] is False
        assert res_scout["omit_omnivoice_tts"] is True
        assert "no talking" not in res_scout["prompt"].lower()

        # 3) omnivoice_narrator enforces silent-mouth guard and keeps OmniVoice active
        nar_beat = BeatSpec(
            beat_id="b_nar_guard",
            visual_mode="moving_cinema",
            speaker_role="narrator",
            tts_text="Đêm trước trận đánh, mặt sông tĩnh lặng đến rợn người.",
            moving_cinema=MovingCinemaSpec(
                prompt="16:9 35mm wide establishing shot of dark river estuary, no text",
                model="macaron_cookie",
            ),
        )
        res_nar = build_flow_character_dialogue_prompt(nar_beat, [anchor], style_mode="hybrid_85_15")
        assert res_nar["dialogue_source"] == "omnivoice_narrator"
        assert res_nar["voice_dna_lock"] == ""
        assert res_nar["no_talking_prompt_guard"] is True
        assert res_nar["keep_veo_audio"] is True
        assert res_nar["omit_omnivoice_tts"] is False
        assert "mouth closed, zero speech, no talking" in res_nar["prompt"].lower()

        # 4) silence drop enforces silent-mouth guard and omits OmniVoice
        sil_beat = _make_silence_beat("b_sil_guard")
        res_sil = build_flow_character_dialogue_prompt(sil_beat, [anchor], style_mode="pure_ai_film")
        assert res_sil["dialogue_source"] == "silence"
        assert res_sil["voice_dna_lock"] == ""
        assert res_sil["no_talking_prompt_guard"] is True
        assert res_sil["keep_veo_audio"] is True
        assert res_sil["omit_omnivoice_tts"] is True
        assert "mouth closed, zero speech, no talking" in res_sil["prompt"].lower()

    def test_omni_flash_default_model_and_unlimited_colab_worker_scaling(self) -> None:
        from fx_warehouse.reborn_long_cinema import (
            _parse_moving_cinema,
            resolve_colab_render_workers,
        )

        # Omni 1.2 Flash (macaron_cookie) is the default model; veo_3_1_lite remains valid fallback
        default_mc = MovingCinemaSpec(prompt="16:9 35mm river fleet advancing, no text")
        assert default_mc.model == "macaron_cookie"
        assert default_mc.validate() == []

        parsed_default = _parse_moving_cinema({"prompt": "16:9 35mm night ambush, no text"})
        assert parsed_default is not None
        assert parsed_default.model == "macaron_cookie"

        fallback_mc = MovingCinemaSpec(prompt="16:9 35mm fallback shot, no text", model="veo_3_1_lite")
        assert fallback_mc.validate() == []

        # resolve_colab_render_workers scales freely to max(1, available_unique_accounts) with zero <=6 cap
        assert resolve_colab_render_workers(None, 15) == 15
        assert resolve_colab_render_workers("auto", 24) == 24
        assert resolve_colab_render_workers("max", 12) == 12
        assert resolve_colab_render_workers(10, 15) == 10
        assert resolve_colab_render_workers("12", 10) == 10
        assert resolve_colab_render_workers(8, 0) == 1
        with pytest.raises(ValueError):
            resolve_colab_render_workers(0, 8)



