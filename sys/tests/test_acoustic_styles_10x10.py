"""Unit & DSP spectral verification tests for `sys/fx_warehouse/acoustic_styles_10x10.py`."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
from fx_warehouse.acoustic_styles_10x10 import (
    ACOUSTIC_STYLE_REGISTRY,
    ALL_20_CANONICAL_STYLE_IDS,
    ALL_20_STYLE_CODES,
    ALL_20_V12_GRAMMAR_IDS,
    BANNED_EDM_HOOK_TIMBRES,
    BANNED_FALLBACK_VOICES,
    HOOK_ONSET_SEC,
    HOOK_TRANSIENT_LIFT_MAX_DB,
    HOOK_TRANSIENT_LIFT_MIN_DB,
    LONG_STYLE_CODES,
    MASTER_LUFS_TOLERANCE_MAX,
    MASTER_LUFS_TOLERANCE_MIN,
    MASTER_MAX_TRUE_PEAK_DBTP,
    MASTER_SAMPLE_RATE_HZ,
    MASTER_TARGET_LUFS,
    MASTERING_SPEC_V12,
    MAX_HF_NOISE_RATIO,
    PRE_MASTER_MAX_DBFS,
    SHORT_STYLE_CODES,
    SHOT_CLASS_CODES,
    SHOT_CLASS_FOLEY_PRESETS,
    SILENCE_VACUUM_MAX_MS,
    SILENCE_VACUUM_MIN_MS,
    TARGET_SR,
    apply_j_cut_audio_prelap,
    get_v12_mastering_constants,
    is_j_cut_style,
    list_acoustic_styles,
    list_shot_class_foley_presets,
    measure_high_freq_noise_ratio,
    read_pcm16_stereo_wav,
    render_style_accent_track_with_report,
    resolve_acoustic_style,
    resolve_shot_class_foley,
    resolve_style_silence_vacuum,
    synth_bowstring_snap_release,
    synth_bronze_cannon_boom_ring,
    synth_cartographic_caliper_click,
    synth_cavalry_horn_cue,
    synth_crossbow_string_release,
    synth_diegetic_mud_step,
    synth_dong_son_bronze_bell,
    synth_forensic_noir_cello_pulse,
    synth_iron_helmet_breath_cadence,
    synth_iron_mallet_anvil_impact,
    synth_ironwood_stake_hull_crunch,
    synth_luma_flash_ignition_boom,
    synth_marching_boot_cadence,
    synth_pendulum_clock_tick,
    synth_pentatonic_flute_dan_bau_swell,
    synth_pov_heartbeat_lub_dub,
    synth_shot_class_micro_foley,
    synth_silence_vacuum_breath_cue,
    synth_water_plunge_submerge,
    synth_wax_seal_crack_and_stamp,
    synth_wax_seal_stamp_transient,
    synthesize_style_accent_track,
    synthesize_style_sound_element,
    write_pcm16_stereo_wav,
)


def _peak_dbfs(arr: np.ndarray) -> float:
    pk = float(np.max(np.abs(arr))) if len(arr) else 0.0
    return 20.0 * math.log10(max(1e-12, pk))


def _band_power_ratio(arr: np.ndarray, low_hz: float, high_hz: float, sr: int = TARGET_SR) -> float:
    mono = 0.5 * (arr[:, 0].astype(np.float64) + arr[:, 1].astype(np.float64))
    spec2 = np.abs(np.fft.rfft(mono * np.hanning(len(mono)))) ** 2
    freqs = np.fft.rfftfreq(len(mono), d=1.0 / float(sr))
    tot = float(np.sum(spec2)) + 1e-18
    band = float(np.sum(spec2[(freqs >= low_hz) & (freqs <= high_hz)]))
    return band / tot


def _build_sample_short_beats(total_dur: float = 12.0) -> list[dict]:
    # 6 beats over 12s (2.0s each), with B03 as silence_vacuum and explicit pauses
    edges = np.linspace(0.0, total_dur, 7)
    beats = []
    for i in range(6):
        t0, t1 = float(edges[i]), float(edges[i + 1])
        beats.append(
            {
                "beat_id": f"B{i:02d}",
                "start_sec": t0,
                "end_sec": t1,
                "role": "silence_vacuum" if i == 3 else ("hook" if i == 0 else "story"),
                "has_hud": i in (0, 2, 4),
                "pause_after_sec": 0.24,
                "parts": [
                    {"type": "speech", "global_start_sec": t0, "global_end_sec": t1 - 0.24},
                    {"type": "pause", "global_start_sec": t1 - 0.24, "global_end_sec": t1},
                ],
            }
        )
    return beats


def _build_sample_long_beats(total_dur: float = 16.0) -> list[dict]:
    # 8 beats over 16s with chapter boundaries & a re-hook + silence_vacuum
    edges = np.linspace(0.0, total_dur, 9)
    beats = []
    for i in range(8):
        t0, t1 = float(edges[i]), float(edges[i + 1])
        ch_num = 1 if i < 3 else (2 if i < 6 else 3)
        beats.append(
            {
                "beat_id": f"L_B{i:02d}",
                "start_sec": t0,
                "end_sec": t1,
                "chapter_id": f"CH0{ch_num}",
                "is_chapter_boundary": i in (3, 6),
                "is_rehook": i == 4,
                "role": "silence_vacuum" if i == 5 else "story",
                "has_hud": i in (0, 3, 4, 6),
                "pause_after_sec": 0.30,
            }
        )
    return beats


class TestStyleRegistry10x10:
    def test_all_20_style_ids_registered_and_resolvable(self) -> None:
        assert len(SHORT_STYLE_CODES) == 10
        assert len(LONG_STYLE_CODES) == 10
        assert len(ALL_20_STYLE_CODES) == 20
        assert len(ALL_20_CANONICAL_STYLE_IDS) == 20
        assert len(ACOUSTIC_STYLE_REGISTRY) == 20

        catalog = list_acoustic_styles()
        assert len(catalog) == 20

        for code, canonical in zip(ALL_20_STYLE_CODES, ALL_20_CANONICAL_STYLE_IDS, strict=True):
            p1 = resolve_acoustic_style(code)
            p2 = resolve_acoustic_style(code.lower())
            p3 = resolve_acoustic_style(canonical)
            p4 = resolve_acoustic_style(canonical.lower())
            assert p1 == p2 == p3 == p4
            assert p1.code == code
            assert p1.style_id == canonical
            assert p1.warm_lp_hz <= 8200.0

        with pytest.raises(ValueError, match="Unknown history acoustic style_id"):
            resolve_acoustic_style("S99_UNKNOWN")
        with pytest.raises(ValueError, match="Empty style_id"):
            resolve_acoustic_style("   ")

    def test_j_cut_enabled_matrix_matches_spec(self) -> None:
        for l_code in LONG_STYLE_CODES:
            assert is_j_cut_style(l_code) is True
            assert 180.0 <= resolve_acoustic_style(l_code).j_cut_prelap_ms <= 240.0

        assert is_j_cut_style("S04") is True
        assert is_j_cut_style("S08") is True
        for s_code in ("S01", "S02", "S03", "S05", "S06", "S07", "S09", "S10"):
            assert is_j_cut_style(s_code) is False


class TestBespokeAcousticElementsDSP:
    def test_s02_pov_survival_heartbeat_and_iron_helmet_breath(self) -> None:
        hb = synth_pov_heartbeat_lub_dub(dur_sec=1.2, bpm=75.0, sample_rate=TARGET_SR)
        assert hb.shape == (int(1.2 * TARGET_SR), 2)
        assert hb.dtype == np.float32
        assert not np.any(np.isnan(hb))

        # Dominant frequency strictly inside 55-95 Hz cardiac band
        mono = 0.5 * (hb[:, 0] + hb[:, 1])
        spec = np.abs(np.fft.rfft(mono * np.hanning(len(mono))))
        freqs = np.fft.rfftfreq(len(mono), d=1.0 / TARGET_SR)
        dom_freq = float(freqs[int(np.argmax(spec))])
        assert 55.0 <= dom_freq <= 95.0
        assert _band_power_ratio(hb, 50.0, 105.0) >= 0.80
        assert measure_high_freq_noise_ratio(hb) < 0.005

        # Dual lub-dub structure: both S1 (~0.04-0.16s) and S2 (~0.27-0.42s) carry distinct energy
        rms_lub = float(np.sqrt(np.mean(mono[int(0.035 * TARGET_SR) : int(0.15 * TARGET_SR)] ** 2)))
        rms_gap = float(np.sqrt(np.mean(mono[int(0.19 * TARGET_SR) : int(0.24 * TARGET_SR)] ** 2)))
        rms_dub = float(np.sqrt(np.mean(mono[int(0.27 * TARGET_SR) : int(0.39 * TARGET_SR)] ** 2)))
        assert rms_lub > rms_gap * 1.6
        assert rms_dub > rms_gap * 1.3

        # Muffled iron-helmet breath cadence strictly <= 1.8 kHz
        breath = synth_iron_helmet_breath_cadence(dur_sec=2.2, breaths=2, sample_rate=TARGET_SR)
        assert breath.shape == (int(2.2 * TARGET_SR), 2)
        assert _band_power_ratio(breath, 40.0, 1800.0) >= 0.995
        assert _band_power_ratio(breath, 1850.0, 24000.0) < 0.005
        assert measure_high_freq_noise_ratio(breath) < 0.002

    def test_s04_l02_forensic_noir_elements(self) -> None:
        cello = synth_forensic_noir_cello_pulse(dur_sec=2.4, sample_rate=TARGET_SR)
        assert cello.shape == (int(2.4 * TARGET_SR), 2)
        assert float(np.mean(np.abs(cello[:, 0] - cello[:, 1]))) > 1e-4  # true stereo width
        assert _band_power_ratio(cello, 25.0, 1900.0) >= 0.99
        assert measure_high_freq_noise_ratio(cello) < 0.002

        seal = synth_wax_seal_stamp_transient(dur_sec=0.46, target_peak_dbfs=-19.0, sample_rate=TARGET_SR)
        assert abs(_peak_dbfs(seal) - (-19.0)) < 0.06
        assert measure_high_freq_noise_ratio(seal) < 0.01

        clock = synth_pendulum_clock_tick(dur_sec=1.0, ticks=2, target_peak_dbfs=-20.0, sample_rate=TARGET_SR)
        assert abs(_peak_dbfs(clock) - (-20.0)) < 0.06
        # Mid-gap between tick 1 (0.03s) and tick 2 (0.53s) is clean silence
        mid_quiet = clock[int(0.25 * TARGET_SR) : int(0.45 * TARGET_SR)]
        assert float(np.sqrt(np.mean(mid_quiet**2))) < 1e-4
        assert measure_high_freq_noise_ratio(clock) < 0.01

    def test_s06_l10_weapon_and_engineering_lab_elements(self) -> None:
        xbow = synth_crossbow_string_release(dur_sec=0.68, sample_rate=TARGET_SR)
        cannon = synth_bronze_cannon_boom_ring(dur_sec=1.65, sample_rate=TARGET_SR)
        stake = synth_ironwood_stake_hull_crunch(dur_sec=1.35, sample_rate=TARGET_SR)

        for sig in (xbow, cannon, stake):
            assert sig.ndim == 2 and sig.shape[1] == 2 and sig.dtype == np.float32
            assert not np.any(np.isnan(sig))
            assert _peak_dbfs(sig) <= PRE_MASTER_MAX_DBFS
            assert measure_high_freq_noise_ratio(sig) < 0.015

        # Cannon combines deep <120Hz boom AND mid-band cast-bronze barrel ring lasting >0.4s
        assert _band_power_ratio(cannon, 25.0, 140.0) > 0.25
        tail_ring = cannon[int(0.35 * TARGET_SR) : int(0.95 * TARGET_SR)]
        assert _band_power_ratio(tail_ring, 320.0, 2500.0) > 0.15

    def test_s03_l03_tactical_war_room_elements(self) -> None:
        caliper = synth_cartographic_caliper_click(target_peak_dbfs=-20.0, sample_rate=TARGET_SR)
        assert abs(_peak_dbfs(caliper) - (-20.0)) < 0.06
        assert measure_high_freq_noise_ratio(caliper) < 0.01

        boots = synth_marching_boot_cadence(dur_sec=1.8, steps=4, step_hz=2.0, sample_rate=TARGET_SR)
        assert boots.shape == (int(1.8 * TARGET_SR), 2)
        assert measure_high_freq_noise_ratio(boots) < 0.01

        horn = synth_cavalry_horn_cue(dur_sec=1.75, f0_hz=146.83, sample_rate=TARGET_SR)
        assert horn.shape == (int(1.75 * TARGET_SR), 2)
        assert _band_power_ratio(horn, 100.0, 4200.0) >= 0.98
        assert measure_high_freq_noise_ratio(horn) < 0.005

    def test_s10_l04_eastern_legend_bell_and_pentatonic_ignition(self) -> None:
        bell = synth_dong_son_bronze_bell(dur_sec=2.5, f0_hz=130.81, sample_rate=TARGET_SR)
        assert bell.shape == (int(2.5 * TARGET_SR), 2)
        # Decay verification: initial strike RMS > late tail RMS, while warm harmonic sustain persists
        rms_head = float(np.sqrt(np.mean(bell[: int(0.4 * TARGET_SR)] ** 2)))
        rms_tail = float(np.sqrt(np.mean(bell[int(1.5 * TARGET_SR) : int(2.2 * TARGET_SR)] ** 2)))
        assert rms_head > rms_tail > 0.005
        assert measure_high_freq_noise_ratio(bell) < 0.005

        swell = synth_pentatonic_flute_dan_bau_swell(
            dur_sec=2.2, include_ignition_boom=True, sample_rate=TARGET_SR
        )
        rms_intro = float(np.sqrt(np.mean(swell[: int(0.45 * TARGET_SR)] ** 2)))
        rms_climax = float(np.sqrt(np.mean(swell[int(1.35 * TARGET_SR) : int(1.85 * TARGET_SR)] ** 2)))
        assert rms_climax > rms_intro * 1.35
        assert measure_high_freq_noise_ratio(swell) < 0.01

        boom = synth_luma_flash_ignition_boom(dur_sec=0.95, sample_rate=TARGET_SR)
        assert boom.shape == (int(0.95 * TARGET_SR), 2)
        assert measure_high_freq_noise_ratio(boom) < 0.01

    @pytest.mark.parametrize("code", ALL_20_STYLE_CODES)
    def test_polymorphic_element_dispatcher_all_20_styles(self, code: str) -> None:
        for role in ("signature", "hook", "cut_accent", "hud_tick", "climax"):
            arr = synthesize_style_sound_element(code, role=role, sample_rate=TARGET_SR)
            assert arr.ndim == 2 and arr.shape[1] == 2 and arr.dtype == np.float32
            assert len(arr) >= int(0.06 * TARGET_SR)
            assert not np.any(np.isnan(arr))
            assert _peak_dbfs(arr) <= PRE_MASTER_MAX_DBFS
            assert measure_high_freq_noise_ratio(arr) < MAX_HF_NOISE_RATIO


class TestJCutPrelapHelper:
    @pytest.mark.parametrize("style_code", (*LONG_STYLE_CODES, "S04", "S08"))
    def test_j_cut_leads_incoming_ambience_by_180_to_240ms(self, style_code: str) -> None:
        sr = TARGET_SR
        cut_sec = 2.0
        outgoing = np.zeros((int(2.0 * sr), 2), dtype=np.float32)
        tt = np.arange(int(2.0 * sr), dtype=np.float64) / sr
        incoming_tone = (0.25 * np.sin(2.0 * math.pi * 220.0 * tt)).astype(np.float32)
        incoming = np.column_stack([incoming_tone, incoming_tone])

        mixed = apply_j_cut_audio_prelap(
            outgoing,
            incoming,
            cut_sec=cut_sec,
            style_id=style_code,
            sample_rate=sr,
        )
        assert mixed.shape == (int(4.0 * sr), 2)
        assert mixed.dtype == np.float32
        assert _peak_dbfs(mixed) <= PRE_MASTER_MAX_DBFS
        assert measure_high_freq_noise_ratio(mixed) < 0.005

        # Find first sample where incoming ambience rises above -60 dBFS (0.001)
        env = np.max(np.abs(mixed), axis=1)
        active_idx = np.flatnonzero(env > 0.001)
        assert len(active_idx) > 0
        onset_sec = float(active_idx[0]) / float(sr)
        lead_ms = (cut_sec - onset_sec) * 1000.0
        # Accounting for cosine-sine ramp rise to 0.001, lead is tightly within [165ms, 245ms]
        assert 165.0 <= lead_ms <= 245.0
        # Before cut_sec - 0.25s, signal is completely silent
        assert float(np.max(env[: int((cut_sec - 0.255) * sr)])) < 1e-5
        # At cut_sec itself, incoming ambience is already well underway
        rms_prelap_win = float(np.sqrt(np.mean(mixed[int(1.84 * sr) : int(2.00 * sr)] ** 2)))
        assert rms_prelap_win > 0.02

    def test_j_cut_clamps_prelap_bounds_and_skips_hard_cut_shorts(self) -> None:
        sr = TARGET_SR
        cut_sec = 1.5
        outgoing = np.zeros((int(1.5 * sr), 2), dtype=np.float32)
        tt = np.arange(int(1.5 * sr), dtype=np.float64) / sr
        tone = np.column_stack([0.22 * np.sin(2.0 * math.pi * 240.0 * tt)] * 2).astype(np.float32)

        # Even if caller passes 50ms or 500ms on L01, helper clamps strictly to [180, 240] ms
        low_clamped = apply_j_cut_audio_prelap(outgoing, tone, cut_sec=cut_sec, style_id="L01", prelap_ms=50.0)
        onset_lo = float(np.flatnonzero(np.max(np.abs(low_clamped), axis=1) > 0.001)[0]) / sr
        assert 165.0 <= (cut_sec - onset_lo) * 1000.0 <= 190.0

        hi_clamped = apply_j_cut_audio_prelap(outgoing, tone, cut_sec=cut_sec, style_id="L01", prelap_ms=500.0)
        onset_hi = float(np.flatnonzero(np.max(np.abs(hi_clamped), axis=1) > 0.001)[0]) / sr
        assert 220.0 <= (cut_sec - onset_hi) * 1000.0 <= 245.0

        # Non-J-cut Short (e.g., S01) aligns right at cut_sec with zero premature pre-lap at cut_sec - 100ms
        s01_mixed = apply_j_cut_audio_prelap(outgoing, tone, cut_sec=cut_sec, style_id="S01")
        assert float(np.max(np.abs(s01_mixed[: int((cut_sec - 0.03) * sr)]))) < 1e-5


class TestUnifiedStyleSoundstageRenderer:
    @pytest.mark.parametrize("style_id", ALL_20_STYLE_CODES)
    def test_synthesize_style_accent_track_all_20_styles(self, style_id: str) -> None:
        prof = resolve_acoustic_style(style_id)
        is_short = prof.format_kind == "short_9x16"
        dur = 12.0 if is_short else 16.0
        beats = _build_sample_short_beats(dur) if is_short else _build_sample_long_beats(dur)

        track, report = render_style_accent_track_with_report(
            style_id=style_id,
            beat_timings=beats,
            total_duration_sec=dur,
            sample_rate=TARGET_SR,
        )

        # 1. Shape, dtype, NaN/Inf & pre-master headroom <= -1.5 dBFS
        assert track.shape == (int(dur * TARGET_SR), 2)
        assert track.dtype == np.float32
        assert not np.any(np.isnan(track))
        assert not np.any(np.isinf(track))
        pk_db = _peak_dbfs(track)
        assert pk_db <= PRE_MASTER_MAX_DBFS, f"{style_id} exceeded -1.5 dBFS headroom: {pk_db:.2f} dBFS"

        # 2. Zero white-noise hiss: full track & pause >8.5 kHz ratio < 0.05
        hf_ratio = measure_high_freq_noise_ratio(track, sample_rate=TARGET_SR)
        assert hf_ratio < MAX_HF_NOISE_RATIO, f"{style_id} HF ratio {hf_ratio:.4f} >= 0.05"
        assert report["max_pause_hf_noise_ratio"] < MAX_HF_NOISE_RATIO

        # 3. Hook t=0.04s transient energy significantly lifts opening window over pre-hook & mid-beat bed
        pre_hook_rms = float(np.sqrt(np.mean(track[: int(0.030 * TARGET_SR)] ** 2)))
        hook_win_rms = float(np.sqrt(np.mean(track[int(0.040 * TARGET_SR) : int(0.280 * TARGET_SR)] ** 2)))
        b1_mid_s = int((beats[1]["start_sec"] + 0.45) * TARGET_SR)
        b1_mid_e = int((beats[1]["end_sec"] - 0.35) * TARGET_SR)
        mid_bed_rms = float(np.sqrt(np.mean(track[b1_mid_s:b1_mid_e] ** 2)))
        assert hook_win_rms > max(0.04, pre_hook_rms * 3.0)
        assert hook_win_rms > mid_bed_rms * 2.2
        assert report["hook_onset_sec"] == pytest.approx(HOOK_ONSET_SEC, abs=1e-4)
        assert HOOK_TRANSIENT_LIFT_MIN_DB <= report["hook_measured_lift_db"] <= HOOK_TRANSIENT_LIFT_MAX_DB
        assert report["zero_edm_whoosh_verified"] is True
        assert report["master_target_lufs"] == MASTER_TARGET_LUFS
        assert report["master_max_true_peak_dbtp"] == MASTER_MAX_TRUE_PEAK_DBTP

        # 4. Cut-coupled accents: >= 75% on Shorts, chapter/re-hook boundaries on Long
        if is_short:
            assert report["cut_accent_sync_pct"] >= 75.0
        else:
            assert report["cut_accent_count"] >= 2

        # 5. silence_vacuum interior stillness + climax downbeat boom exiting vacuum
        vac_beat = next(b for b in beats if b["role"] == "silence_vacuum")
        v_core_s = int((vac_beat["start_sec"] + 0.16) * TARGET_SR)
        v_core_e = int((vac_beat["end_sec"] - 0.12) * TARGET_SR)
        assert float(np.max(np.abs(track[v_core_s:v_core_e]))) < 1e-6

        post_vac_s = int((vac_beat["end_sec"] - 0.02) * TARGET_SR)
        post_vac_e = int((vac_beat["end_sec"] + 0.30) * TARGET_SR)
        assert float(np.sqrt(np.mean(track[post_vac_s:post_vac_e] ** 2))) > 0.03

    def test_canonical_style_ids_match_short_codes_in_renderer(self) -> None:
        beats = _build_sample_short_beats(4.0)
        t_code = synthesize_style_accent_track("S02", beats, 4.0, sample_rate=TARGET_SR)
        t_full = synthesize_style_accent_track("S02_POV_TIME_TRAVEL_SURVIVAL", beats, 4.0, sample_rate=TARGET_SR)
        assert np.allclose(t_code, t_full, atol=1e-6)

        l_beats = _build_sample_long_beats(6.0)
        l_code = synthesize_style_accent_track("L04", l_beats, 6.0, sample_rate=TARGET_SR)
        l_full = synthesize_style_accent_track(
            "L04_FALL_AND_RISE_DYNASTY_IMMERSION", l_beats, 6.0, sample_rate=TARGET_SR
        )
        assert np.allclose(l_code, l_full, atol=1e-6)

    def test_pcm16_wav_roundtrip_preserves_headroom_and_zero_hiss(self, tmp_path: Path) -> None:
        beats = _build_sample_short_beats(8.0)
        track = synthesize_style_accent_track("S10_EASTERN_INK_TO_35MM_LEGEND", beats, 8.0, sample_rate=TARGET_SR)
        wav_path = write_pcm16_stereo_wav(tmp_path / "s10_accent_48k.wav", track, sample_rate=TARGET_SR)
        assert wav_path.is_file() and wav_path.stat().st_size > 48_000

        reloaded, sr = read_pcm16_stereo_wav(wav_path)
        assert sr == TARGET_SR
        assert reloaded.shape == track.shape
        assert reloaded.dtype == np.float32
        assert _peak_dbfs(reloaded) <= PRE_MASTER_MAX_DBFS + 0.02
        assert measure_high_freq_noise_ratio(reloaded, sample_rate=sr) < MAX_HF_NOISE_RATIO

        # Check pause slice after PCM16 quantization still has <0.05 >8.5kHz noise ratio
        pause_slice = reloaded[int(1.76 * sr) : int(1.98 * sr)]
        assert measure_high_freq_noise_ratio(pause_slice, sample_rate=sr) < MAX_HF_NOISE_RATIO


class TestV12MasteringAndSonicChoreography:
    def test_v12_mastering_constants_lock(self) -> None:
        assert MASTER_TARGET_LUFS == -11.0
        assert MASTER_LUFS_TOLERANCE_MIN == -11.7
        assert MASTER_LUFS_TOLERANCE_MAX == -10.5
        assert MASTER_MAX_TRUE_PEAK_DBTP == -1.0
        assert MASTER_SAMPLE_RATE_HZ == 48000
        assert "vi-VN-NamMinhNeural" in BANNED_FALLBACK_VOICES
        assert HOOK_ONSET_SEC == 0.04
        assert (HOOK_TRANSIENT_LIFT_MIN_DB, HOOK_TRANSIENT_LIFT_MAX_DB) == (7.0, 10.0)
        assert (SILENCE_VACUUM_MIN_MS, SILENCE_VACUUM_MAX_MS) == (280, 650)
        assert "generic_edm_whoosh" in BANNED_EDM_HOOK_TIMBRES

        spec = get_v12_mastering_constants()
        assert spec == MASTERING_SPEC_V12
        assert spec["target_lufs"] == -11.0
        assert spec["max_true_peak_dbtp"] == -1.0

        for code in ALL_20_STYLE_CODES:
            prof = resolve_acoustic_style(code)
            assert prof.master_target_lufs == -11.0
            assert prof.master_max_true_peak_dbtp <= -1.0

    def test_v12_grammar_ids_resolve_without_misrouting_and_zero_edm_whoosh(self) -> None:
        assert len(ALL_20_V12_GRAMMAR_IDS) == 20
        assert resolve_acoustic_style("S01_CLAUSTROPHOBIC_CRIME_SCENE_AUTOPSY").code == "S04"
        assert resolve_acoustic_style("S02_SLOW_GIANT_MAP_AMBUSH_ANATOMY").code == "S03"
        assert resolve_acoustic_style("S03_SHOT_REVERSE_PSYCHOLOGICAL_DUEL").code == "S07"
        assert resolve_acoustic_style("S04_FIRST_PERSON_SENSORY_POV").code == "S02"
        assert resolve_acoustic_style("S05_WEAPON_PHYSICS_CROSS_SECTION_LAB").code == "S06"
        assert resolve_acoustic_style("S06_SPLIT_ARCHIVE_MYTH_SHATTER").code == "S05"
        assert resolve_acoustic_style("S07_ONE_TAKE_GROUND_TRACKING_SURVIVAL").code == "S08"
        assert resolve_acoustic_style("S08_CHRONO_TICKING_COUNTDOWN_THRILLER").code == "S09"
        assert resolve_acoustic_style("S09_GODS_EYE_COMBINED_ARMS_SCALE").code == "S01"
        assert resolve_acoustic_style("S10_LACQUER_RELIEF_TO_LIVING_TABLEAU").code == "S10"

        for code in ALL_20_STYLE_CODES:
            prof = resolve_acoustic_style(code)
            assert resolve_acoustic_style(prof.v12_grammar_id) == prof
            assert prof.hook_onset_sec == HOOK_ONSET_SEC
            assert HOOK_TRANSIENT_LIFT_MIN_DB <= prof.hook_transient_lift_db <= HOOK_TRANSIENT_LIFT_MAX_DB
            for banned in ("edm", "whoosh", "laser", "radar"):
                assert banned not in prof.hook_element.lower(), f"{code} hook uses banned timbre {banned}"
                assert banned not in prof.hook_diegetic_source.lower(), f"{code} hook source uses {banned}"
                assert banned not in prof.cut_accent_element.lower(), f"{code} cut_accent uses banned timbre {banned}"

    def test_v12_diegetic_hook_transient_dsp_primitives(self) -> None:
        primitives = [
            synth_iron_mallet_anvil_impact(sample_rate=TARGET_SR),
            synth_wax_seal_crack_and_stamp(sample_rate=TARGET_SR),
            synth_bowstring_snap_release(sample_rate=TARGET_SR),
            synth_water_plunge_submerge(sample_rate=TARGET_SR),
            synth_diegetic_mud_step(sample_rate=TARGET_SR),
        ]
        for sig in primitives:
            assert sig.ndim == 2 and sig.shape[1] == 2 and sig.dtype == np.float32
            assert not np.any(np.isnan(sig))
            assert _peak_dbfs(sig) <= PRE_MASTER_MAX_DBFS
            assert measure_high_freq_noise_ratio(sig, sample_rate=TARGET_SR) < 0.02

        # Water plunge carries majority energy below 1.8 kHz (submersion physics)
        plunge = synth_water_plunge_submerge(sample_rate=TARGET_SR)
        assert _band_power_ratio(plunge, 25.0, 1800.0) >= 0.85

    def test_six_shot_class_tactile_micro_foley_presets_and_dsp(self) -> None:
        assert SHOT_CLASS_CODES == (
            "MACRO_PROP",
            "OTS_DIRTY",
            "GROUND_MUD",
            "GODS_EYE",
            "REACTION_MICRO",
            "ENV_SENSORY",
        )
        assert len(SHOT_CLASS_FOLEY_PRESETS) == 6
        assert len(list_shot_class_foley_presets()) == 6

        alias_pairs = [
            ("C3_EXTREME_MACRO_TACTILE_INSERT", "MACRO_PROP"),
            ("Dirty_OTS", "OTS_DIRTY"),
            ("Submerged_Waterline_POV", "GROUND_MUD"),
            ("Plumb_Line_90_Overhead", "GODS_EYE"),
            ("Reaction_Micro_Acting", "REACTION_MICRO"),
            ("C6_ENVIRONMENTAL_SENSORY_BROLL", "ENV_SENSORY"),
        ]
        for raw_alias, expected in alias_pairs:
            assert resolve_shot_class_foley(raw_alias).shot_class == expected

        with pytest.raises(ValueError, match="Unknown V12 shot_class"):
            resolve_shot_class_foley("NON_EXISTENT_SHOT_CLASS")

        for cls_code in SHOT_CLASS_CODES:
            preset = resolve_shot_class_foley(cls_code)
            assert preset.warm_lp_hz <= 8200.0
            wav = synth_shot_class_micro_foley(cls_code, style_id="S04", sample_rate=TARGET_SR)
            assert wav.ndim == 2 and wav.shape[1] == 2 and wav.dtype == np.float32
            assert not np.any(np.isnan(wav))
            assert _peak_dbfs(wav) <= PRE_MASTER_MAX_DBFS
            assert measure_high_freq_noise_ratio(wav, sample_rate=TARGET_SR) < 0.02

        # MACRO_PROP adapts timbrally between forensic noir (S04) and weapon lab (S06)
        m_forensic = synth_shot_class_micro_foley("MACRO_PROP", style_id="S04", dur_sec=0.5, sample_rate=TARGET_SR)
        m_weapon = synth_shot_class_micro_foley("MACRO_PROP", style_id="S06", dur_sec=0.5, sample_rate=TARGET_SR)
        assert not np.allclose(m_forensic, m_weapon, atol=1e-3)

    def test_style_specific_silence_vacuum_abolishes_hardcoded_62pct(self) -> None:
        short_ratios = set()
        long_ratios = set()
        for code in ALL_20_STYLE_CODES:
            prof = resolve_acoustic_style(code)
            assert SILENCE_VACUUM_MIN_MS <= prof.silence_vacuum_duration_ms <= SILENCE_VACUUM_MAX_MS
            assert prof.silence_vacuum_ratio != pytest.approx(0.62, abs=1e-4)
            if code.startswith("S"):
                short_ratios.add(prof.silence_vacuum_ratio)
            else:
                long_ratios.add(prof.silence_vacuum_ratio)

            vac = resolve_style_silence_vacuum(code, total_duration_sec=56.0)
            assert SILENCE_VACUUM_MIN_MS <= vac["duration_ms"] <= SILENCE_VACUUM_MAX_MS
            assert vac["start_sec"] < vac["end_sec"]

            cue = synth_silence_vacuum_breath_cue(code, sample_rate=TARGET_SR)
            assert cue.shape == (int(round((prof.silence_vacuum_duration_ms / 1000.0) * TARGET_SR)), 2)
            assert cue.dtype == np.float32
            assert measure_high_freq_noise_ratio(cue, sample_rate=TARGET_SR) < 0.02
            if float(np.max(np.abs(cue))) > 1e-6:
                assert _peak_dbfs(cue) <= -28.0

        # Ensure genuine per-style diversity instead of a single uniform ratio
        assert len(short_ratios) >= 9
        assert len(long_ratios) >= 9

    @pytest.mark.parametrize("code", ("S01", "S02", "S04", "S06", "L01", "L02", "L05", "L10"))
    def test_auto_silence_vacuum_and_shot_class_foley_integration(self, code: str) -> None:
        dur = 12.0 if code.startswith("S") else 16.0
        n_b = 6 if code.startswith("S") else 8
        edges = np.linspace(0.0, dur, n_b + 1)
        beats = [
            {
                "beat_id": f"B{i:02d}",
                "start_sec": float(edges[i]),
                "end_sec": float(edges[i + 1]),
                "role": "hook" if i == 0 else "story",
                "shot_class": SHOT_CLASS_CODES[i % len(SHOT_CLASS_CODES)],
                "is_chapter_boundary": (code.startswith("L") and i in (3, 6)),
            }
            for i in range(n_b)
        ]

        track, report = render_style_accent_track_with_report(code, beats, dur, sample_rate=TARGET_SR)
        sv = report["silence_vacuum"]
        assert sv["source"] == "style_auto"
        assert SILENCE_VACUUM_MIN_MS <= sv["duration_ms"] <= SILENCE_VACUUM_MAX_MS
        assert report["shot_class_foley_count"] == n_b
        assert HOOK_TRANSIENT_LIFT_MIN_DB <= report["hook_measured_lift_db"] <= HOOK_TRANSIENT_LIFT_MAX_DB

        # Core of the auto-placed 280-650ms silence vacuum is pinned to digital stillness
        v_s = int((sv["start_sec"] + 0.04) * TARGET_SR)
        v_e = int((sv["end_sec"] - 0.03) * TARGET_SR)
        assert v_e > v_s
        assert float(np.max(np.abs(track[v_s:v_e]))) < 1e-6

        # Climax boom ignites immediately exiting the style-specific silence vacuum
        post_s = int(sv["end_sec"] * TARGET_SR)
        post_e = min(len(track), int((sv["end_sec"] + 0.25) * TARGET_SR))
        assert float(np.sqrt(np.mean(track[post_s:post_e] ** 2))) > 0.03
