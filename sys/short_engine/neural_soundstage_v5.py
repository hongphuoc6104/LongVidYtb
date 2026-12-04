"""V5.0 4-Layer Neural Cinema Soundstage (Colab T4 MusicGen + AudioLDM2 + Veo Diegetic Ambience)."""
from __future__ import annotations

import copy
import json
import logging
import math
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
from colab_bridge.client import Client
from colab_bridge.pool_manager import ColabPoolManager
from fx_warehouse.audio_suspense_v2 import (
    _compute_voice_sidechain_gain,
    _ensure_stereo,
    _read_wav_stereo,
    place_stereo_sfx,
)
from scipy.signal import butter, sosfilt

from short_engine import SYS_DIR, TARGET_SR, select_idle_colab_accounts

logger = logging.getLogger("produce_serialized_short.neural_soundstage_v5")

BGM_V5_DIR = SYS_DIR / "assets" / "audio" / "bgm_v5_cinema"
SFX_V5_DIR = SYS_DIR / "assets" / "sfx_v5_cinema"
CC0_SFX_DIR = SYS_DIR.parent / "heavy_local" / "audio" / "cc0_epic_war" / "sfx"
ORIGINAL_ROYALTY_FREE_SOURCE = "v5_original_royalty_free"
MANIFEST_V5_PATH = BGM_V5_DIR / "v5_audio_manifest.json"

V5_BGM_SPECS: dict[str, dict[str, Any]] = {
    "v5_act1_dark_cello_tension.wav": {
        "duration_sec": 16.0,
        "prompt": (
            "dark cinematic historical film score, deep solo cello ostinato, low resonant distant war taiko pulses, "
            "brooding suspenseful orchestral strings, Hans Zimmer documentary style, no vocals, stereo wide"
        ),
    },
    "v5_act23_tactical_war_percussion.wav": {
        "duration_sec": 16.0,
        "prompt": (
            "East Asian historical war strategy documentary soundtrack, deep buffalo hide war drums rhythmic pulse, "
            "plucked dan tranh and pipa tension motif, low bowed strings, urgent tactical momentum, no vocals"
        ),
    },
    "v5_act45_heroic_brass_taiko_climax.wav": {
        "duration_sec": 16.0,
        "prompt": (
            "epic heroic Asian historical battle film climax orchestra, thunderous taiko ensemble, "
            "powerful low brass horns, soaring heroic strings, triumphant temple bell resonance, no vocals, cinema mix"
        ),
    },
}

V5_SFX_SPECS: dict[str, dict[str, Any]] = {
    "v5_hook_cinematic_sub_impact.wav": {
        "duration_sec": 2.4,
        "prompt": "massive cinematic movie trailer deep sub bass boom impact with dark hall reverb tail, clean, no speech",
    },
    "v5_silk_banner_whoosh_low.wav": {
        "duration_sec": 1.2,
        "prompt": "deep organic heavy silk war banner and wind low whoosh passing microphone cleanly, cinematic transition",
    },
    "v5_sword_steel_unsheathe.wav": {
        "duration_sec": 1.4,
        "prompt": "sharp metallic medieval sword unsheathe and steel blade clash with natural resonance, realistic foley",
    },
    "v5_crossbow_arrow_volley.wav": {
        "duration_sec": 1.6,
        "prompt": "heavy mechanical crossbow release snap followed by fast arrow volley whistling through air, realistic foley",
    },
    "v5_war_drum_thunder_hit.wav": {
        "duration_sec": 2.2,
        "prompt": "single massive ancient wooden war drum hit echoing across mountain valley, deep natural skin resonance",
    },
    "v5_bronze_temple_gong.wav": {
        "duration_sec": 2.8,
        "prompt": "deep warm antique low bronze war drum and muted temple resonance, soft low-mid sustain, zero harsh high-frequency ringing",
    },
    "v5_fire_siege_roar.wav": {
        "duration_sec": 2.6,
        "prompt": "intense roaring siege wildfire flames crackling and burning wooden fortress ramparts, realistic foley",
    },
    "v5_earth_boulder_thud.wav": {
        "duration_sec": 1.5,
        "prompt": "heavy sandbags and earth mound crashing thud impact on wooden palisade, realistic siege foley",
    },
    "v5_tense_heartbeat_breath.wav": {
        "duration_sec": 1.8,
        "prompt": "deep tense human heartbeat lub-dub combined with subtle quiet held breath before battle, realistic",
    },
    "v5_marching_armor_footsteps.wav": {
        "duration_sec": 2.2,
        "prompt": "disciplined ancient soldiers in bronze lamellar armor marching steadily on mud and stone, realistic foley",
    },
}


REMOTE_NEURAL_AUDIO_SYNTH_SCRIPT = r'''# Remote Colab Tesla T4 Neural Cinema Soundstage Generator (MusicGen + AudioLDM2)
import argparse, gc, json, math, subprocess, sys, zipfile
from pathlib import Path
import numpy as np, soundfile as sf, torch
from scipy.signal import butter, resample_poly, sosfiltfilt

assert torch.cuda.is_available(), "COLAB_GPU_REQUIRED: CUDA unavailable"
gpu_name = torch.cuda.get_device_name(0)
assert "T4" in gpu_name, f"COLAB_GPU_REQUIRED: expected Tesla T4, got {gpu_name}"

parser = argparse.ArgumentParser()
parser.add_argument("--stage", choices=["deps", "bgm", "sfx1", "sfx2", "pack", "all"], default="all")
args = parser.parse_args()

work = Path("/content/vp_v5_neural_audio")
manifest = json.loads((work / "manifest.json").read_text(encoding="utf-8"))
bgm_dir = work / "out_bgm"
sfx_dir = work / "out_sfx"
bgm_dir.mkdir(parents=True, exist_ok=True)
sfx_dir.mkdir(parents=True, exist_ok=True)


def _ensure_deps() -> None:
    try:
        import accelerate, diffusers, transformers  # noqa: F401
        print("DEPS_ALREADY_OK", flush=True)
    except Exception:
        print("Installing transformers + diffusers + accelerate...", flush=True)
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-q", "--upgrade", "transformers", "diffusers", "accelerate", "scipy", "soundfile"],
            check=True,
        )
        print("DEPS_INSTALLED_OK", flush=True)


def _to_48k_stereo(arr: np.ndarray, src_sr: int, target_sec: float, *, fade_edge_sec: float = 0.08) -> np.ndarray:
    a = np.asarray(arr, dtype=np.float32)
    if a.ndim == 1:
        a = np.column_stack([a, a])
    elif a.ndim == 2 and a.shape[0] <= 2 and a.shape[1] > 16:
        a = a.T
    elif a.ndim == 2 and a.shape[1] == 1:
        a = np.column_stack([a[:, 0], a[:, 0]])
    elif a.ndim == 3:
        a = a[0]
        if a.shape[0] <= 2 and a.shape[1] > 16:
            a = a.T
    if a.shape[1] == 1:
        a = np.column_stack([a[:, 0], a[:, 0]])
    a = a[:, :2]

    if src_sr != 48000:
        g = np.gcd(48000, src_sr)
        a = np.column_stack([
            resample_poly(a[:, 0], 48000 // g, src_sr // g),
            resample_poly(a[:, 1], 48000 // g, src_sr // g),
        ]).astype(np.float32)

    target_n = int(round(target_sec * 48000))
    if len(a) > target_n:
        a = a[:target_n]
    elif len(a) < target_n:
        a = np.vstack([a, np.zeros((target_n - len(a), 2), dtype=np.float32)])

    sos = butter(2, 24.0 / 24000.0, btype="highpass", output="sos")
    a[:, 0] = sosfiltfilt(sos, a[:, 0]).astype(np.float32)
    a[:, 1] = sosfiltfilt(sos, a[:, 1]).astype(np.float32)

    fn = min(len(a) // 6, int(round(fade_edge_sec * 48000)))
    if fn > 4:
        a[:fn] *= np.linspace(0.0, 1.0, fn, dtype=np.float32)[:, None]
        a[-fn:] *= np.linspace(1.0, 0.0, fn, dtype=np.float32)[:, None]

    pk = float(np.max(np.abs(a))) if len(a) else 0.0
    if pk > 1e-6:
        a = a * (0.89 / max(pk, 0.89))
    return np.nan_to_num(a, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32)


def _run_bgm() -> None:
    bgm_items = manifest.get("bgm", {})
    if not bgm_items:
        print("STAGE_BGM_SKIPPED_EMPTY", flush=True)
        return
    from transformers import AutoProcessor, MusicgenForConditionalGeneration
    print("Loading facebook/musicgen-stereo-small on T4...", flush=True)
    proc = AutoProcessor.from_pretrained("facebook/musicgen-stereo-small")
    mg = MusicgenForConditionalGeneration.from_pretrained(
        "facebook/musicgen-stereo-small",
        torch_dtype=torch.float16,
    ).to("cuda")
    mg_sr = int(mg.config.audio_encoder.sampling_rate)
    for idx, (fname, spec) in enumerate(bgm_items.items()):
        out_p = bgm_dir / fname
        if out_p.is_file() and out_p.stat().st_size > 32000:
            print(f"BGM_CACHED {fname}", flush=True)
            continue
        dur = float(spec["duration_sec"])
        max_tokens = max(256, min(900, int(round(dur * 51.0))))
        torch.manual_seed(1075 + idx * 31)
        inputs = proc(text=[spec["prompt"]], padding=True, return_tensors="pt").to("cuda")
        with torch.inference_mode():
            audio_values = mg.generate(**inputs, do_sample=True, guidance_scale=3.2, max_new_tokens=max_tokens)
        arr = audio_values[0].detach().float().cpu().numpy()
        out_48k = _to_48k_stereo(arr, mg_sr, dur, fade_edge_sec=0.12)
        sf.write(str(out_p), out_48k, 48000, subtype="PCM_16")
        print(f"BGM_OK {fname} shape={out_48k.shape} rms={float(np.sqrt(np.mean(out_48k**2))):.4f}", flush=True)
    del mg, proc
    gc.collect()
    torch.cuda.empty_cache()
    print("STAGE_BGM_OK", flush=True)


def _run_sfx_slice(slice_start: int, slice_end: int, label: str) -> None:
    items = sorted((manifest.get("sfx") or {}).items())[slice_start:slice_end]
    if not items:
        print(f"STAGE_{label}_SKIPPED_EMPTY", flush=True)
        return
    pipe = None
    try:
        from diffusers import AudioLDM2Pipeline
        from transformers import GPT2LMHeadModel
        print(f"Loading cvssp/audioldm2 (with GPT2LMHeadModel) on T4 for {label}...", flush=True)
        lm = GPT2LMHeadModel.from_pretrained("cvssp/audioldm2", subfolder="language_model", torch_dtype=torch.float16)
        pipe = AudioLDM2Pipeline.from_pretrained("cvssp/audioldm2", language_model=lm, torch_dtype=torch.float16).to("cuda")
        if not hasattr(pipe.language_model, "_update_model_kwargs_for_generation"):
            raise RuntimeError("GPT2LMHeadModel missing _update_model_kwargs_for_generation")
    except Exception as err2:
        print(f"AudioLDM2 unavailable ({err2}); falling back to cvssp/audioldm-s-full-v2 AudioLDMPipeline...", flush=True)
        if pipe is not None:
            del pipe
            gc.collect()
            torch.cuda.empty_cache()
        from diffusers import AudioLDMPipeline
        pipe = AudioLDMPipeline.from_pretrained("cvssp/audioldm-s-full-v2", torch_dtype=torch.float16).to("cuda")
    neg_prompt = "low quality, distorted, speech, talking, voices, singing, white noise hiss, beep, sine wave"
    for idx, (fname, spec) in enumerate(items):
        out_p = sfx_dir / fname
        if out_p.is_file() and out_p.stat().st_size > 32000:
            print(f"SFX_CACHED {fname}", flush=True)
            continue
        dur = float(spec["duration_sec"])
        gen_len = max(2.0, min(4.0, math.ceil(dur * 2.0) / 2.0))
        gen = torch.Generator(device="cuda").manual_seed(2075 + (slice_start + idx) * 19)
        with torch.inference_mode():
            res = pipe(
                spec["prompt"],
                negative_prompt=neg_prompt,
                num_inference_steps=35,
                audio_length_in_s=gen_len,
                guidance_scale=3.8,
                generator=gen,
            )
        wav_mono = res.audios[0]
        delay_samps = int(0.0018 * 16000)
        wav_r = np.roll(wav_mono, delay_samps) * 0.96
        stereo_16k = np.column_stack([wav_mono, wav_r])
        out_48k = _to_48k_stereo(stereo_16k, 16000, dur, fade_edge_sec=0.03)
        sf.write(str(out_p), out_48k, 48000, subtype="PCM_16")
        print(f"SFX_OK {fname} shape={out_48k.shape} rms={float(np.sqrt(np.mean(out_48k**2))):.4f}", flush=True)
    del pipe
    gc.collect()
    torch.cuda.empty_cache()
    print(f"STAGE_{label}_OK", flush=True)


def _pack() -> None:
    with zipfile.ZipFile(work / "v5_audio_results.zip", "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(bgm_dir.glob("*.wav")):
            zf.write(p, f"bgm/{p.name}")
        for p in sorted(sfx_dir.glob("*.wav")):
            zf.write(p, f"sfx/{p.name}")
    print("V5_NEURAL_AUDIO_PACK_SUCCESS", flush=True)


if args.stage in ("deps", "all"):
    _ensure_deps()
if args.stage in ("bgm", "all"):
    _run_bgm()
if args.stage in ("sfx1", "all"):
    _run_sfx_slice(0, 5, "SFX1")
if args.stage in ("sfx2", "all"):
    _run_sfx_slice(5, 100, "SFX2")
if args.stage in ("pack", "all"):
    _pack()
'''


def is_rich_acoustic_wav(wav_path: Path) -> bool:
    """Verify WAV is 48kHz stereo PCM16 with broadband acoustic richness (not a bare sine tone)."""
    if not wav_path.is_file() or wav_path.stat().st_size < 32_000:
        return False
    try:
        arr = _read_wav_stereo(wav_path, target_sr=TARGET_SR)
        if len(arr) < int(0.4 * TARGET_SR):
            return False
        rms = float(np.sqrt(np.mean(arr**2)))
        if rms < 0.004:
            return False
        mono = 0.5 * (arr[:, 0] + arr[:, 1])
        win = min(len(mono), TARGET_SR)
        spec = np.abs(np.fft.rfft(mono[:win] * np.hanning(win))) + 1e-9
        # Spectral flatness (geometric mean / arithmetic mean) across 40Hz..8kHz
        freqs = np.fft.rfftfreq(win, 1.0 / TARGET_SR)
        band = spec[(freqs >= 40.0) & (freqs <= 8000.0)]
        flatness = float(np.exp(np.mean(np.log(band))) / np.mean(band))
        return flatness >= 0.004
    except Exception:
        return False


def ensure_v5_neural_cinema_audio_pack(colab_account: str | None = None) -> dict[str, Any]:
    """Ensure all 3 MusicGen BGM stems and 10 AudioLDM2 SFX stems exist in 48kHz stereo."""
    BGM_V5_DIR.mkdir(parents=True, exist_ok=True)
    SFX_V5_DIR.mkdir(parents=True, exist_ok=True)

    missing_bgm = {k: v for k, v in V5_BGM_SPECS.items() if not is_rich_acoustic_wav(BGM_V5_DIR / k)}
    missing_sfx = {k: v for k, v in V5_SFX_SPECS.items() if not is_rich_acoustic_wav(SFX_V5_DIR / k)}

    if not missing_bgm and not missing_sfx and MANIFEST_V5_PATH.is_file():
        return {"status": "cached", "bgm_count": len(V5_BGM_SPECS), "sfx_count": len(V5_SFX_SPECS)}

    session_name = "vp-v5-audio"
    candidates = [colab_account] if colab_account else select_idle_colab_accounts(session_name, max_accounts=4, min_seconds=450.0)
    if not candidates:
        raise RuntimeError("No idle Colab T4 accounts available to synthesize V5 Neural Cinema Audio Pack")

    cfg_base = json.loads((SYS_DIR / "config.json").read_text(encoding="utf-8"))
    pm = ColabPoolManager(
        accounts_config=[{"id": acc, "role": "tts", "session": session_name} for acc in candidates],
        session_name=session_name,
    )

    unconfirmed_streak = 0
    last_exc: Exception | None = None
    with tempfile.TemporaryDirectory(prefix="vp_v5_audio_") as td:
        tdir = Path(td)
        bundle_zip = tdir / "bundle.zip"
        manifest = {"bgm": missing_bgm, "sfx": missing_sfx}
        with zipfile.ZipFile(bundle_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            zf.writestr("synth_v5_audio.py", REMOTE_NEURAL_AUDIO_SYNTH_SCRIPT)

        for acc in candidates:
            if unconfirmed_streak >= 2:
                raise RuntimeError("ABORT_FAILOVER: 2 consecutive COLAB_EXEC_UNCONFIRMED failures in V5 audio synth")
            client: Client | None = None
            started = False
            try:
                cfg = copy.deepcopy(cfg_base)
                cfg.setdefault("colab_tts", {}).update({"account": acc, "session": session_name, "_session_explicit": True})
                client = Client(SYS_DIR, cfg)
                client.account, client.session = acc, session_name
                client.ensure_authenticated()
                client.start()
                started = True
                rw = "/content/vp_v5_neural_audio"
                client.exec(
                    f"import shutil, pathlib; shutil.rmtree({rw!r}, ignore_errors=True); pathlib.Path({rw!r}).mkdir(parents=True, exist_ok=True)",
                    timeout=240,
                )
                unconfirmed_streak = 0
                client.call("upload", "-s", session_name, str(bundle_zip.resolve()), f"{rw}/bundle.zip", timeout=300)
                client.exec(
                    f"import zipfile\nwith zipfile.ZipFile('{rw}/bundle.zip', 'r') as zf: zf.extractall('{rw}')\n",
                    timeout=240,
                )
                last_out = ""
                for stage_name, stage_timeout in (("deps", 300), ("bgm", 360), ("sfx1", 360), ("sfx2", 360), ("pack", 180)):
                    logger.info("[V5 Audio Synth] %s running stage=%s...", acc, stage_name)
                    last_out = client.exec(
                        f"import subprocess, sys\n"
                        f"p = subprocess.Popen([sys.executable, '{rw}/synth_v5_audio.py', '--stage', '{stage_name}'], cwd='{rw}', stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)\n"
                        f"lines = []\n"
                        f"for line in p.stdout:\n"
                        f"    print(line, end='', flush=True)\n"
                        f"    lines.append(line)\n"
                        f"rc = p.wait()\n"
                        f"if rc != 0: raise RuntimeError(''.join(lines[-40:]))\n",
                        timeout=stage_timeout,
                    )
                if "V5_NEURAL_AUDIO_PACK_SUCCESS" not in last_out:
                    raise RuntimeError(f"Missing V5 audio success marker: {last_out[-500:]}")
                res_zip = tdir / "v5_audio_results.zip"
                client.call("download", "-s", session_name, f"{rw}/v5_audio_results.zip", str(res_zip.resolve()), timeout=300)
                with zipfile.ZipFile(res_zip, "r") as zf:
                    for member in zf.namelist():
                        if member.startswith("bgm/") and member.endswith(".wav"):
                            (BGM_V5_DIR / Path(member).name).write_bytes(zf.read(member))
                        elif member.startswith("sfx/") and member.endswith(".wav"):
                            (SFX_V5_DIR / Path(member).name).write_bytes(zf.read(member))

                manifest_out = {
                    "version": "5.0.0",
                    "generator": "Colab T4 (facebook/musicgen-stereo-small + cvssp/audioldm2)",
                    "sample_rate": TARGET_SR,
                    "bgm_files": sorted(V5_BGM_SPECS.keys()),
                    "sfx_files": sorted(V5_SFX_SPECS.keys()),
                    "account": acc,
                }
                MANIFEST_V5_PATH.write_text(json.dumps(manifest_out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                return {"status": "synthesized", "account": acc, "bgm_count": len(V5_BGM_SPECS), "sfx_count": len(V5_SFX_SPECS)}
            except Exception as exc:
                last_exc = exc
                if "COLAB_EXEC_UNCONFIRMED" in str(exc):
                    unconfirmed_streak += 1
                else:
                    unconfirmed_streak = 0
                logger.warning("[V5 Audio Synth] %s failed: %s", acc, exc)
            finally:
                if client is not None and started:
                    try:
                        client.stop()
                    except Exception:
                        pass
                    pm.stop_pool([acc], unassign_server=True)

    raise RuntimeError(f"Failed to synthesize V5 Neural Audio Pack across Colab pool: {last_exc}")


def _extract_clip_audio_48k(clip_mp4: Path, target_dur_sec: float, work_wav: Path) -> np.ndarray | None:
    """Extract 48kHz stereo diegetic foley from a Flow Veo clip and time-align safely."""
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type,duration", "-of", "json", str(clip_mp4)],
        capture_output=True, text=True,
    )
    if probe.returncode != 0 or '"audio"' not in probe.stdout:
        return None
    raw_probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(clip_mp4)],
        capture_output=True, text=True,
    )
    src_dur = float(raw_probe.stdout.strip() or 0.0)
    if src_dur < 0.5 or target_dur_sec <= 0.2:
        return None

    ratio = src_dur / max(0.2, target_dur_sec)
    atempo_val = float(np.clip(ratio, 0.65, 1.45))

    # Anti-Babble Ambient Sculptor: remove sub-rumble <65Hz and attenuate phantom speech-formant modulation (1.1kHz)
    af = f"atempo={atempo_val:.4f},highpass=f=65,equalizer=f=1100:t=q:w=1.2:g=-7.5,lowpass=f=12000"
    res = subprocess.run(
        ["ffmpeg", "-hide_banner", "-y", "-i", str(clip_mp4), "-vn", "-af", af, "-ar", str(TARGET_SR), "-ac", "2", "-c:a", "pcm_s16le", str(work_wav)],
        capture_output=True, text=True,
    )
    if res.returncode != 0 or not work_wav.is_file():
        return None
    arr = _read_wav_stereo(work_wav, target_sr=TARGET_SR)
    # Apply extra babble-formant notch if high syllable-rate envelope modulation (3-8 Hz) is detected
    mono = 0.5 * (arr[:, 0] + arr[:, 1])
    hop = max(1, TARGET_SR // 50)  # 20ms -> 50 Hz envelope
    nf = len(mono) // hop
    if nf >= 20:
        env = np.sqrt(np.mean(mono[: nf * hop].reshape(nf, hop) ** 2, axis=1) + 1e-12)
        cv = float(np.std(env) / max(1e-6, np.mean(env)))
        if cv > 0.72:
            # Suppress mid-band speech babble further while preserving bass & high water/wind/fire shimmer
            sos_notch = butter(3, [420.0 / (0.5 * TARGET_SR), 2400.0 / (0.5 * TARGET_SR)], btype="bandstop", output="sos")
            arr[:, 0] = sosfilt(sos_notch, arr[:, 0]).astype(np.float32)
            arr[:, 1] = sosfilt(sos_notch, arr[:, 1]).astype(np.float32)

    n_target = int(round(target_dur_sec * TARGET_SR))
    arr = _ensure_stereo(arr, n_target)
    fn = min(len(arr) // 6, int(round(0.10 * TARGET_SR)))
    if fn > 4:
        arr[:fn] *= np.linspace(0.0, 1.0, fn, dtype=np.float32)[:, None]
        arr[-fn:] *= np.linspace(1.0, 0.0, fn, dtype=np.float32)[:, None]
    return arr


def harvest_veo_diegetic_ambience(
    clips_dir: Path,
    measured_beats: list[dict[str, Any]],
    n_samples: int,
    *,
    voice_active_rms: float,
    work_dir: Path,
    sr: int = TARGET_SR,
    rel_voice_db: float = -21.5,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Harvest and sculpt authentic diegetic scene foley from raw Veo/Flow clips."""
    amb_buf = np.zeros((n_samples, 2), dtype=np.float32)
    tmp_dir = work_dir / "veo_ambience"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    extracted_beats: list[str] = []
    if not clips_dir.is_dir():
        return amb_buf, {"extracted_beats": [], "rel_voice_db": rel_voice_db}

    target_rms = voice_active_rms * (10.0 ** (rel_voice_db / 20.0))
    for mb in measured_beats:
        idx = int(mb.get("index", 0))
        bid = str(mb.get("beat_id") or f"B{idx:02d}")
        if str(mb.get("role") or "").lower() == "silence_vacuum":
            continue
        clip_p = clips_dir / f"clip_{idx:02d}.mp4"
        if not clip_p.is_file():
            continue
        t0 = float(mb["start_sec"])
        dur = float(mb["duration_sec"])
        arr = _extract_clip_audio_48k(clip_p, dur, tmp_dir / f"amb_{idx:02d}.wav")
        if arr is None or not len(arr):
            continue
        cur_rms = float(np.sqrt(np.mean(arr**2)))
        if cur_rms < 1e-5:
            continue
        gain = min(4.0, target_rms / cur_rms)
        scaled = arr * gain
        s0 = max(0, int(round(t0 * sr)))
        ln = min(len(scaled), n_samples - s0)
        if ln > 0:
            amb_buf[s0 : s0 + ln] += scaled[:ln]
            extracted_beats.append(bid)

    return amb_buf, {"extracted_beats": extracted_beats, "count": len(extracted_beats), "rel_voice_db": rel_voice_db}


def _loop_bgm_v5(stem_path: Path, n_samples: int, xfade_sec: float = 0.65) -> np.ndarray:
    raw = _read_wav_stereo(stem_path, target_sr=TARGET_SR)
    trim_n = min(len(raw) // 8, int(round(0.20 * TARGET_SR)))
    core = raw[trim_n : len(raw) - trim_n].copy() if len(raw) > trim_n * 3 else raw.copy()
    xf = min(len(core) // 4, int(round(xfade_sec * TARGET_SR)))
    stride = max(1, len(core) - xf)
    out = np.zeros((n_samples + len(core), 2), dtype=np.float32)
    fi = np.sin(np.linspace(0.0, math.pi * 0.5, xf, dtype=np.float32))[:, None]
    fo = np.cos(np.linspace(0.0, math.pi * 0.5, xf, dtype=np.float32))[:, None]
    pos = 0
    first = True
    while pos < n_samples:
        tile = core.copy()
        if not first and xf > 1:
            tile[:xf] *= fi
        if xf > 1:
            tile[-xf:] *= fo
        out[pos : pos + len(tile)] += tile
        pos += stride
        first = False
    return out[:n_samples].astype(np.float32)


def _apply_spectral_sidechain_duck(
    bgm_buf: np.ndarray,
    voice_buf: np.ndarray,
    *,
    speech_mid_duck_db: float = -7.2,
    sub_duck_db: float = -2.2,
    sr: int = TARGET_SR,
) -> np.ndarray:
    """Duck the 300-3600Hz speech-competing mid-band deeper than the <=300Hz epic sub-bass."""
    n = len(bgm_buf)
    if n < 64:
        return bgm_buf
    nyq = 0.5 * sr
    sos_low = butter(3, 300.0 / nyq, btype="lowpass", output="sos")
    sos_mid = butter(3, [300.0 / nyq, 3600.0 / nyq], btype="bandpass", output="sos")
    sos_hi = butter(3, 3600.0 / nyq, btype="highpass", output="sos")

    low = np.column_stack([sosfilt(sos_low, bgm_buf[:, 0]), sosfilt(sos_low, bgm_buf[:, 1])]).astype(np.float32)
    mid = np.column_stack([sosfilt(sos_mid, bgm_buf[:, 0]), sosfilt(sos_mid, bgm_buf[:, 1])]).astype(np.float32)
    hi = np.column_stack([sosfilt(sos_hi, bgm_buf[:, 0]), sosfilt(sos_hi, bgm_buf[:, 1])]).astype(np.float32)

    gain_mid = _compute_voice_sidechain_gain(voice_buf, n, sr, duck_db=speech_mid_duck_db)[:, None]
    gain_sub = _compute_voice_sidechain_gain(voice_buf, n, sr, duck_db=sub_duck_db)[:, None]
    gain_hi = _compute_voice_sidechain_gain(voice_buf, n, sr, duck_db=(speech_mid_duck_db * 0.55))[:, None]

    return (low * gain_sub + mid * gain_mid + hi * gain_hi).astype(np.float32)


def _band_crest_stats(spec_mono: np.ndarray, mask: np.ndarray) -> tuple[float, float]:
    band_mag = np.abs(spec_mono[mask])
    if not band_mag.size:
        return 0.0, 0.0
    mean_v = max(1e-9, float(np.mean(band_mag)))
    return float(np.max(band_mag)), float(np.max(band_mag) / mean_v)


def apply_anti_gong_spectral_guard(
    sfx_buf: np.ndarray,
    *,
    sr: int = TARGET_SR,
    max_crest: float = 78.0,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Detect and notch harsh metallic gong/ringing spikes across 520Hz-8kHz without dulling clean transients."""
    arr = np.asarray(sfx_buf, dtype=np.float32)
    n = len(arr)
    if n < 256:
        return arr, {"guarded": False, "crest_before": 0.0, "crest_after": 0.0, "band_rms_db_delta": 0.0}
    mono = 0.5 * (arr[:, 0] + arr[:, 1]) if arr.ndim == 2 else arr
    freqs = np.fft.rfftfreq(n, d=1.0 / float(sr))
    mid_mask = (freqs >= 520.0) & (freqs < 2200.0)
    hi_mask = (freqs >= 2200.0) & (freqs <= 8000.0)
    if not np.any(mid_mask) and not np.any(hi_mask):
        return arr, {"guarded": False, "crest_before": 0.0, "crest_after": 0.0, "band_rms_db_delta": 0.0}

    spec_mono = np.fft.rfft(mono)
    pk_mid, crest_mid_b = _band_crest_stats(spec_mono, mid_mask)
    pk_hi, crest_hi_b = _band_crest_stats(spec_mono, hi_mask)
    max_mid_crest = max(22.0, 0.68 * float(max_crest))
    max_hi_crest = float(max_crest)
    guard_mid = pk_mid >= 1e-6 and crest_mid_b > max_mid_crest
    guard_hi = pk_hi >= 1e-6 and crest_hi_b > max_hi_crest

    if not guard_mid and not guard_hi:
        rep_crest = round(max(crest_mid_b, crest_hi_b), 2)
        return arr, {
            "guarded": False,
            "crest_before": rep_crest,
            "crest_after": rep_crest,
            "band_rms_db_delta": 0.0,
        }

    # Narrowly clamp resonant ringing spikes in each offending band while leaving clean drum lows & broadband tails intact
    gain = np.ones(spec_mono.shape[0], dtype=np.float32)
    active_mask = np.zeros(spec_mono.shape[0], dtype=bool)
    if guard_mid:
        mag_m = np.abs(spec_mono[mid_mask])
        cap_m = max(1e-9, float(np.mean(mag_m))) * min(18.0, 0.45 * max_mid_crest)
        gain[mid_mask] = np.maximum(0.06, np.minimum(1.0, cap_m / np.maximum(1e-12, mag_m)).astype(np.float32))
        active_mask |= mid_mask
    if guard_hi:
        mag_h = np.abs(spec_mono[hi_mask])
        cap_h = max(1e-9, float(np.mean(mag_h))) * min(24.0, 0.50 * max_hi_crest)
        gain[hi_mask] = np.maximum(0.08, np.minimum(1.0, cap_h / np.maximum(1e-12, mag_h)).astype(np.float32))
        active_mask |= hi_mask

    if arr.ndim == 2:
        attenuated = np.column_stack(
            [np.fft.irfft(np.fft.rfft(arr[:, ch]) * gain, n=n).astype(np.float32) for ch in range(arr.shape[1])]
        ).astype(np.float32)
        mono_after = 0.5 * (attenuated[:, 0] + attenuated[:, 1])
    else:
        attenuated = np.fft.irfft(np.fft.rfft(arr) * gain, n=n).astype(np.float32)
        mono_after = attenuated

    spec_after = np.fft.rfft(mono_after)
    _, crest_mid_a = _band_crest_stats(spec_after, mid_mask)
    _, crest_hi_a = _band_crest_stats(spec_after, hi_mask)
    band_before = np.abs(spec_mono[active_mask])
    band_after = np.abs(spec_after[active_mask])
    rms_b = max(1e-9, float(np.sqrt(np.mean(band_before**2))))
    rms_a = max(1e-9, float(np.sqrt(np.mean(band_after**2))))
    db_delta = 20.0 * math.log10(rms_a / rms_b)
    crest_b_rep = crest_hi_b if (guard_hi and not guard_mid) else max(crest_mid_b, crest_hi_b)
    crest_a_rep = crest_hi_a if (guard_hi and not guard_mid) else max(crest_mid_a, crest_hi_a)
    return attenuated, {
        "guarded": True,
        "crest_before": round(crest_b_rep, 2),
        "crest_after": round(crest_a_rep, 2),
        "mid_crest_before": round(crest_mid_b, 2),
        "mid_crest_after": round(crest_mid_a, 2),
        "hi_crest_before": round(crest_hi_b, 2),
        "hi_crest_after": round(crest_hi_a, 2),
        "band_rms_db_delta": round(db_delta, 2),
    }


def build_v5_cinema_soundstage_mix(
    voice_buf: np.ndarray,
    measured_beats: list[dict[str, Any]],
    short_spec: dict[str, Any],
    *,
    clips_dir: Path,
    work_dir: Path,
    words: list[dict[str, Any]] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict[str, Any]]:
    """Build 4-layer V5 cinema mix: Voice + Veo Ambience + 3-Act MusicGen BGM + AudioLDM2 SFX."""
    ensure_v5_neural_cinema_audio_pack()
    n_samples = len(voice_buf)

    # Measure active speech RMS
    mono = np.sqrt(0.5 * (voice_buf[:, 0] ** 2 + voice_buf[:, 1] ** 2))
    hop = max(1, TARGET_SR // 100)
    nf = len(mono) // hop
    if nf > 0:
        frm = np.sqrt(np.mean(mono[: nf * hop].reshape(nf, hop) ** 2, axis=1))
        act = frm[frm > 0.015]
        voice_active_rms = float(np.sqrt(np.mean(act**2))) if len(act) else float(np.sqrt(np.mean(mono**2))) + 1e-8
    else:
        voice_active_rms = float(np.sqrt(np.mean(mono**2))) + 1e-8
    voice_active_db = 20.0 * math.log10(max(1e-8, voice_active_rms))

    # Layer 2: Veo Diegetic Ambience
    amb_buf, amb_diag = harvest_veo_diegetic_ambience(
        clips_dir,
        measured_beats,
        n_samples,
        voice_active_rms=voice_active_rms,
        work_dir=work_dir,
        sr=TARGET_SR,
        rel_voice_db=-21.5,
    )

    # Layer 3: 3-Act MusicGen Cinema BGM with smooth equal-power transitions & silence_vacuum dropout
    bgm1 = _loop_bgm_v5(BGM_V5_DIR / "v5_act1_dark_cello_tension.wav", n_samples)
    bgm2 = _loop_bgm_v5(BGM_V5_DIR / "v5_act23_tactical_war_percussion.wav", n_samples)
    bgm3 = _loop_bgm_v5(BGM_V5_DIR / "v5_act45_heroic_brass_taiko_climax.wav", n_samples)

    for arr in (bgm1, bgm2, bgm3):
        cur_r = float(np.sqrt(np.mean(arr**2))) + 1e-8
        arr *= voice_active_rms / cur_r

    w1 = np.zeros(n_samples, dtype=np.float32)
    w2 = np.zeros(n_samples, dtype=np.float32)
    w3 = np.zeros(n_samples, dtype=np.float32)
    vac_env = np.ones(n_samples, dtype=np.float32)

    bgm_plan = dict(short_spec.get("bgm_plan") or {})
    vac_spec = bgm_plan.get("silence_vacuum") or {}
    vac_bid = str(vac_spec.get("beat_id") or "")
    climax_ids = {str(x) for x in (bgm_plan.get("climax_beats") or [])}
    proud_ids = {str(x) for x in (bgm_plan.get("proud_beats") or [])}

    p_vac_start = p_vac_end = 0.0
    for mb in measured_beats:
        bid = str(mb["beat_id"])
        act = int(mb.get("act") or 1)
        s0 = max(0, int(round(float(mb["start_sec"]) * TARGET_SR)))
        s1 = min(n_samples, int(round(float(mb["end_sec"]) * TARGET_SR)))
        if bid == vac_bid or str(mb.get("role") or "").lower() == "silence_vacuum":
            v_pauses = [p for p in (mb.get("parts") or []) if p.get("type") == "pause"]
            if v_pauses:
                p_vac_start = float(v_pauses[0]["global_start_sec"])
                p_vac_end = float(v_pauses[0]["global_end_sec"])
            fade_n = min(s1 - s0, int(round(0.14 * TARGET_SR)))
            if fade_n > 2:
                vac_env[s0 : s0 + fade_n] = np.cos(np.linspace(0.0, math.pi * 0.5, fade_n, dtype=np.float32)) ** 2
            vac_env[s0 + fade_n : s1] = 0.0
            w2[s0:s1] = 1.0
        elif bid in climax_ids or bid in proud_ids or act >= 4:
            w3[s0:s1] = 1.0
        elif act == 1:
            w1[s0:s1] = 1.0
        else:
            w2[s0:s1] = 1.0

    # Smooth act weights over 0.45s Hann window so transitions between stems never click
    k_len = max(3, int(round(0.45 * TARGET_SR)) | 1)
    kern = np.hanning(k_len).astype(np.float32)
    kern /= kern.sum()
    w1s = np.convolve(w1, kern, mode="same")
    w2s = np.convolve(w2, kern, mode="same")
    w3s = np.convolve(w3, kern, mode="same")
    w_sum = np.maximum(1e-6, w1s + w2s + w3s)
    bgm_raw = (
        bgm1 * np.sqrt(w1s / w_sum)[:, None]
        + bgm2 * np.sqrt(w2s / w_sum)[:, None]
        + bgm3 * np.sqrt(w3s / w_sum)[:, None]
    )

    pause_level_db = float(bgm_plan.get("pause_level_db", -13.5))
    bgm_scaled = bgm_raw * (10.0 ** (pause_level_db / 20.0))
    bgm_ducked = _apply_spectral_sidechain_duck(
        bgm_scaled,
        voice_buf,
        speech_mid_duck_db=float(bgm_plan.get("speech_mid_duck_db", -7.2)),
        sub_duck_db=float(bgm_plan.get("sub_duck_db", -2.2)),
        sr=TARGET_SR,
    )

    fi = min(n_samples // 10, int(0.20 * TARGET_SR))
    fo = min(n_samples // 10, int(0.30 * TARGET_SR))
    if fi > 1:
        vac_env[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    if fo > 1:
        vac_env[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
    bgm_final = bgm_ducked * vac_env[:, None]

    # Layer 4: Authentic SFX Cues aligned to beats / action keywords
    sfx_buf = np.zeros((n_samples, 2), dtype=np.float32)
    by_id = {str(b["beat_id"]): b for b in measured_beats}
    est_by_id = {str(b["beat_id"]): b for b in short_spec.get("beats") or []}
    words_by_beat: dict[str, list[dict[str, Any]]] = {}
    for w in words or []:
        words_by_beat.setdefault(str(w.get("beat_id") or ""), []).append(w)

    placed_events: list[dict[str, Any]] = []
    for cue in short_spec.get("sfx_cues") or []:
        bid = str(cue.get("beat_id") or "")
        if bid not in by_id:
            continue
        mb = by_id[bid]
        eb = est_by_id.get(bid, {})
        stem_name = str(cue.get("stem") or "")
        stem_path = SFX_V5_DIR / stem_name
        if not stem_path.is_file():
            # Fallback to legacy SFX dir if a cue explicitly names a legacy stem
            alt = SYS_DIR / "assets" / "sfx" / stem_name
            if alt.is_file():
                stem_path = alt
            else:
                raise FileNotFoundError(f"Missing V5 SFX stem: {stem_name}")

        stem = _ensure_stereo(_read_wav_stereo(stem_path, target_sr=TARGET_SR))
        stem, _ = apply_anti_gong_spectral_guard(stem, sr=TARGET_SR)
        est_dur = max(0.1, float(eb.get("duration_sec") or eb.get("duration") or mb.get("duration_sec") or 4.0))

        placed_at = None
        anchor_kw = str(cue.get("anchor_keyword") or "").strip().lower()
        if anchor_kw and bid in words_by_beat:
            for w_item in words_by_beat[bid]:
                if anchor_kw in str(w_item.get("word") or "").lower():
                    placed_at = float(w_item["start"])
                    break
        if placed_at is None:
            if bid == vac_bid and "heartbeat" in stem_name and p_vac_end > p_vac_start:
                placed_at = max(0.0, 0.5 * (p_vac_start + p_vac_end) - 0.32)
            else:
                placed_at = float(mb["start_sec"]) + float(cue.get("offset_sec", 0.08)) * (float(mb["duration_sec"]) / est_dur)

        nom_g = float(cue.get("gain", 0.85))
        if bid == vac_bid and "heartbeat" in stem_name:
            t_db = -9.5
        elif "whoosh" in stem_name:
            t_db = float(np.clip(-15.5 + 3.0 * (nom_g - 0.8), -18.0, -13.0))
        else:
            t_db = float(np.clip(-13.8 + 3.5 * (nom_g - 0.88), -16.5, -11.5))

        stem_rms = float(np.sqrt(np.mean(stem[np.abs(stem) > 0.005] ** 2))) if np.any(np.abs(stem) > 0.005) else 0.05
        stem_cal = stem * float((voice_active_rms * (10.0 ** (t_db / 20.0))) / max(1e-6, stem_rms))
        max_pk = voice_active_rms * 1.20
        cur_pk = float(np.max(np.abs(stem_cal))) if len(stem_cal) else 0.0
        if cur_pk > max_pk:
            stem_cal *= max_pk / cur_pk

        place_stereo_sfx(sfx_buf, stem_cal, start_sec=placed_at, pan=float(cue.get("pan", 0.0)), gain=1.0, sr=TARGET_SR)
        placed_events.append({"beat_id": bid, "stem": stem_name, "placed_at_sec": round(placed_at, 4), "rel_voice_db": round(t_db, 2)})

    return bgm_final, amb_buf, sfx_buf, {
        "mode": "v5_neural_cinema",
        "voice_active_rms_db": round(voice_active_db, 2),
        "veo_ambience": amb_diag,
        "placed_events": placed_events,
    }


V6_FOLEY_PEAK_DB_BY_LEVEL: dict[str, float] = {
    "hero_foreground": -2.2,
    "battle_roar": -2.8,
    "high": -9.5,
    "medium": -14.5,
    "low": -20.0,
}


def _apply_crowd_chorus_doubler(sig: np.ndarray, *, sr: int = TARGET_SR) -> np.ndarray:
    """Widen and thicken solo battle cries into a roaring historical army chorus via Haas stereo delays."""
    arr = _ensure_stereo(sig)
    n = len(arr)
    if n < int(0.05 * sr):
        return arr
    d1 = max(1, int(round(0.014 * sr)))
    d2 = max(1, int(round(0.023 * sr)))
    nyq = 0.5 * sr
    sos = butter(3, [140.0 / nyq, min(0.95, 4800.0 / nyq)], btype="bandpass", output="sos")
    body_l = sosfilt(sos, arr[:, 0]).astype(np.float32)
    body_r = sosfilt(sos, arr[:, 1]).astype(np.float32)
    wet_l = np.roll(body_r, d1) * 0.44 + np.roll(body_l, d2) * 0.28
    wet_r = np.roll(body_l, d1 + 96) * 0.44 + np.roll(body_r, d2 + 128) * 0.28
    wet_l[:d2] = 0.0
    wet_r[: d2 + 128] = 0.0
    out = np.column_stack([arr[:, 0] + wet_l, arr[:, 1] + wet_r]).astype(np.float32)
    pk = float(np.max(np.abs(out))) if len(out) else 0.0
    if pk > 0.92:
        out *= 0.92 / pk
    return out


def _load_4act_bgm_stems(
    n_samples: int,
    *,
    bgm_plan: dict[str, Any],
    is_v15_mode: bool,
    measured_beats: list[dict[str, Any]] | None = None,
    short_spec: dict[str, Any] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, str]:
    """Build 100% original royalty-free 4-act BGM stems (MusicGen V5 + procedural war-drum/brass score).

    Zero third-party FreePD/CC0 copyrighted tracks (retires Rafael Krux Content ID stems permanently).
    """
    src_pref = str(bgm_plan.get("orchestra_source") or ("v5_original_royalty_free" if is_v15_mode else "v5_synth")).strip().lower()
    if src_pref in ("cc0_epic_war", "freepd", ""):
        src_pref = "v5_original_royalty_free"

    b1_base = _loop_bgm_v5(BGM_V5_DIR / "v5_act1_dark_cello_tension.wav", n_samples)
    b2_base = _loop_bgm_v5(BGM_V5_DIR / "v5_act23_tactical_war_percussion.wav", n_samples)
    b3_base = _loop_bgm_v5(BGM_V5_DIR / "v5_act45_heroic_brass_taiko_climax.wav", n_samples)

    if src_pref == "v5_original_royalty_free" or is_v15_mode:
        from short_engine.audio_epic import synthesize_heroic_epic_score

        proc_score = np.zeros((n_samples, 2), dtype=np.float32)
        if measured_beats and short_spec is not None:
            proc_score = synthesize_heroic_epic_score(measured_beats, short_spec, n_samples, sr=TARGET_SR)
            proc_rms = float(np.sqrt(np.mean(proc_score**2))) + 1e-8
            proc_score = (proc_score / proc_rms).astype(np.float32)

        def _norm(arr: np.ndarray) -> np.ndarray:
            r = float(np.sqrt(np.mean(arr**2))) + 1e-8
            return (arr / r).astype(np.float32)

        n1, n2, n3 = _norm(b1_base), _norm(b2_base), _norm(b3_base)
        has_proc = float(np.max(np.abs(proc_score))) > 1e-5
        if has_proc:
            # Blend in-house MusicGen V5 neural stems with beat-locked procedural war drums/low brass
            s1 = 0.72 * n1 + 0.30 * proc_score
            s2 = 0.68 * n2 + 0.36 * proc_score
            s3 = 0.64 * n3 + 0.42 * proc_score
            s4_lp = _lp_warm_stereo(0.70 * n3 + 0.32 * proc_score, sr=TARGET_SR, cutoff_hz=6800.0)
            s4 = s4_lp
        else:
            s1, s2, s3 = n1, n2, n3
            s4 = _lp_warm_stereo(0.85 * n3 + 0.25 * n1, sr=TARGET_SR, cutoff_hz=6800.0)

        out1, _ = apply_anti_gong_spectral_guard(s1.astype(np.float32), sr=TARGET_SR, max_crest=38.0)
        out2, _ = apply_anti_gong_spectral_guard(s2.astype(np.float32), sr=TARGET_SR, max_crest=38.0)
        out3, _ = apply_anti_gong_spectral_guard(s3.astype(np.float32), sr=TARGET_SR, max_crest=38.0)
        out4, _ = apply_anti_gong_spectral_guard(s4.astype(np.float32), sr=TARGET_SR, max_crest=38.0)
        return out1, out2, out3, out4, "v5_original_royalty_free"

    return b1_base, b2_base, b3_base, b3_base.copy(), "v5_synth"


def _chain_atempo_filter(ratio: float) -> str:
    """Build chained FFmpeg atempo filter expressions with every stage strictly inside [0.5, 2.0]."""
    rem = float(np.clip(ratio, 0.25, 4.0))
    parts: list[str] = []
    while rem > 2.0:
        parts.append("atempo=2.0000")
        rem /= 2.0
    while rem < 0.5:
        parts.append("atempo=0.5000")
        rem /= 0.5
    parts.append(f"atempo={rem:.5f}")
    return ",".join(parts)


def extract_v6_frame_locked_veo_foley(
    clips_dir: Path,
    measured_beats: list[dict[str, Any]],
    short_spec: dict[str, Any],
    n_samples: int,
    *,
    voice_active_rms: float,
    work_dir: Path,
    sr: int = TARGET_SR,
    edge_fade_sec: float = 0.08,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Extract frame-locked native Google Flow Veo foley matching natural real-time seam windows."""
    amb_buf = np.zeros((n_samples, 2), dtype=np.float32)
    tmp_dir = work_dir / "v6_veo_foley"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    if not clips_dir.is_dir() or not measured_beats:
        return amb_buf, {"mode": "v6_frame_locked_veo_foley", "extracted_beats": [], "count": 0}

    fps_val = int(short_spec.get("fps") or 30)
    poster_frames = int(short_spec.get("poster_frames", 4))
    natural_realtime = bool(short_spec.get("natural_realtime_seam", True))
    total_frames = int(round((n_samples / float(sr)) * fps_val))

    cum_frames = poster_frames
    base_list: list[int] = []
    for idx_b, mb in enumerate(measured_beats):
        cum_end = total_frames if idx_b == len(measured_beats) - 1 else int(round(float(mb["end_sec"]) * fps_val))
        bf = max(12, cum_end - cum_frames)
        cum_frames = cum_end
        base_list.append(bf)
    base_list[-1] += (total_frames - poster_frames) - sum(base_list)

    is_v15_foley = (
        str((short_spec.get("bgm_plan") or {}).get("mode") or "").strip().lower() == "v15_flow_cinema_soundstage"
        or bool(short_spec.get("anti_gong_guard"))
    )
    spec_by_id = {str(b.get("beat_id")): b for b in short_spec.get("beats") or []}
    extracted_beats: list[dict[str, Any]] = []
    cur_start_frames = 0
    for idx_b, (mb, bf) in enumerate(zip(measured_beats, base_list, strict=True)):
        vis_start_frames = 0 if idx_b == 0 else cur_start_frames
        vis_end_frames = poster_frames + bf if idx_b == 0 else cur_start_frames + bf
        cur_start_frames = vis_end_frames

        bid = str(mb.get("beat_id") or f"B{idx_b:02d}")
        sb = spec_by_id.get(bid, {})
        if str(mb.get("role") or "").lower() == "silence_vacuum":
            continue
        clip_p = clips_dir / f"clip_{idx_b:02d}.mp4"
        if not clip_p.is_file():
            continue

        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type", "-of", "json", str(clip_p)],
            capture_output=True, text=True,
        )
        if probe.returncode != 0 or '"audio"' not in probe.stdout:
            continue
        dur_p = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(clip_p)],
            capture_output=True, text=True,
        )
        src_dur = float(dur_p.stdout.strip() or 0.0)
        vis_start_sec = vis_start_frames / float(fps_val)
        vis_end_sec = vis_end_frames / float(fps_val)
        vis_dur = max(0.25, vis_end_sec - vis_start_sec)
        if src_dur < 0.4:
            continue

        max_speed = float(sb.get("max_clip_speed") or 1.12)
        t_mode = str(sb.get("transition_mode") or "seam")
        usable_raw_dur = min(src_dur, vis_dur * max_speed) if (natural_realtime and t_mode != "frame_link") else src_dur
        usable_raw_dur = max(0.25, usable_raw_dur)
        ratio = usable_raw_dur / vis_dur
        atempo_expr = _chain_atempo_filter(ratio)
        f_audio_mode = str(sb.get("flow_audio_mode") or "").strip().lower()
        if f_audio_mode in ("flow_dialogue", "flow_conversation"):
            eq_filter = "highpass=f=85,equalizer=f=2200:t=q:w=1.0:g=2.6,acompressor=threshold=-18dB:ratio=2.5:attack=6:release=110,lowpass=f=13500"
            default_f_level = "hero_foreground"
            max_foley_gain = 4.5
        elif f_audio_mode == "flow_battle_cry":
            eq_filter = "highpass=f=65,equalizer=f=180:t=q:w=1.0:g=2.4,equalizer=f=2100:t=q:w=1.1:g=2.2,lowpass=f=12000"
            default_f_level = "battle_roar"
            max_foley_gain = 4.2
        elif is_v15_foley:
            eq_filter = "highpass=f=70,equalizer=f=3600:t=q:w=1.1:g=-4.5,lowpass=f=7800"
            default_f_level = "medium"
            max_foley_gain = 1.65
        else:
            eq_filter = "highpass=f=55,lowpass=f=13500"
            default_f_level = "medium"
            max_foley_gain = 1.8

        out_wav = tmp_dir / f"foley_{idx_b:02d}.wav"
        af = f"atrim=0:{usable_raw_dur:.6f},asetpts=PTS-STARTPTS,{atempo_expr},{eq_filter}"
        res = subprocess.run(
            ["ffmpeg", "-hide_banner", "-y", "-i", str(clip_p), "-vn", "-af", af, "-ar", str(sr), "-ac", "2", "-c:a", "pcm_s16le", str(out_wav)],
            capture_output=True, text=True,
        )
        if res.returncode != 0 or not out_wav.is_file():
            continue

        arr = _read_wav_stereo(out_wav, target_sr=sr)
        target_n = max(1, int(round(vis_dur * sr)))
        arr = _ensure_stereo(arr, target_n)
        if f_audio_mode == "flow_battle_cry":
            arr = _apply_crowd_chorus_doubler(arr, sr=sr)
        elif is_v15_foley and f_audio_mode not in ("flow_dialogue", "flow_conversation"):
            # Automatically tame any hallucinated metallic gong/chime resonance inside background Flow clips
            arr, _ = apply_anti_gong_spectral_guard(arr, sr=sr, max_crest=38.0)

        # Smooth downward noise gate below -47 dBFS (0.0045) without boosting quiet ambient hiss.
        mono = 0.5 * (arr[:, 0] + arr[:, 1])
        hop = max(1, sr // 50)
        nf = max(1, len(mono) // hop)
        if len(mono) >= hop:
            frm = np.sqrt(np.mean(mono[: nf * hop].reshape(nf, hop) ** 2, axis=1) + 1e-12)
            t_frm = (np.arange(nf, dtype=np.float32) + 0.5) * hop
            env_s = np.interp(np.arange(len(arr), dtype=np.float32), t_frm, frm).astype(np.float32)
            gate = np.where(env_s < 0.0045, 0.25 + 0.75 * (env_s / 0.0045), 1.0).astype(np.float32)
            arr *= gate[:, None]

        p98 = float(np.percentile(np.abs(arr), 98.0)) if len(arr) else 0.0
        if p98 < 5e-4:
            continue
        f_level = str(sb.get("foley_level") or default_f_level).strip().lower()
        target_db = V6_FOLEY_PEAK_DB_BY_LEVEL.get(f_level, V6_FOLEY_PEAK_DB_BY_LEVEL["medium"])
        target_peak = voice_active_rms * (10.0 ** (target_db / 20.0))
        gain = min(max_foley_gain, target_peak / p98)
        scaled = (arr * gain).astype(np.float32)

        fn = min(len(scaled) // 6, int(round(max(0.005, float(edge_fade_sec)) * sr)))
        if fn > 4:
            fi = np.sin(np.linspace(0.0, math.pi * 0.5, fn, dtype=np.float32))[:, None]
            fo = np.cos(np.linspace(0.0, math.pi * 0.5, fn, dtype=np.float32))[:, None]
            scaled[:fn] *= fi
            scaled[-fn:] *= fo

        s0 = max(0, int(round(vis_start_sec * sr)))
        ln = min(len(scaled), n_samples - s0)
        if ln > 0:
            amb_buf[s0 : s0 + ln] += scaled[:ln]
            extracted_beats.append({
                "beat_id": bid,
                "foley_level": f_level,
                "vis_start_sec": round(vis_start_sec, 4),
                "vis_dur_sec": round(vis_dur, 4),
                "usable_raw_dur_sec": round(usable_raw_dur, 4),
                "gain": round(gain, 4),
            })

    return amb_buf, {
        "mode": "v6_frame_locked_veo_foley",
        "extracted_beats": extracted_beats,
        "count": len(extracted_beats),
    }


def _apply_foley_speech_formant_bloom(
    foley_buf: np.ndarray,
    voice_buf: np.ndarray,
    *,
    formant_duck_db: float = -5.5,
    sr: int = TARGET_SR,
) -> np.ndarray:
    """Duck only 550-3200Hz speech-competing foley frequencies during active voice; let impact & pauses bloom."""
    n = len(foley_buf)
    if n < 64:
        return foley_buf
    nyq = 0.5 * sr
    sos_low = butter(3, 550.0 / nyq, btype="lowpass", output="sos")
    sos_mid = butter(3, [550.0 / nyq, 3200.0 / nyq], btype="bandpass", output="sos")
    sos_hi = butter(3, 3200.0 / nyq, btype="highpass", output="sos")

    low = np.column_stack([sosfilt(sos_low, foley_buf[:, 0]), sosfilt(sos_low, foley_buf[:, 1])]).astype(np.float32)
    mid = np.column_stack([sosfilt(sos_mid, foley_buf[:, 0]), sosfilt(sos_mid, foley_buf[:, 1])]).astype(np.float32)
    hi = np.column_stack([sosfilt(sos_hi, foley_buf[:, 0]), sosfilt(sos_hi, foley_buf[:, 1])]).astype(np.float32)

    gain_mid = _compute_voice_sidechain_gain(voice_buf, n, sr, duck_db=formant_duck_db)[:, None]
    return (low + mid * gain_mid + hi).astype(np.float32)


def _build_v6_bgm_and_foley(
    voice_buf: np.ndarray,
    measured_beats: list[dict[str, Any]],
    short_spec: dict[str, Any],
    *,
    clips_dir: Path,
    work_dir: Path,
    edge_fade_sec: float = 0.08,
) -> tuple[np.ndarray, np.ndarray, float, float, dict[str, Any]]:
    """Shared clean Veo foley + <=8.5kHz 3-act BGM bed for V6 and V7 soundstages."""
    ensure_v5_neural_cinema_audio_pack()
    n_samples = len(voice_buf)

    mono = np.sqrt(0.5 * (voice_buf[:, 0] ** 2 + voice_buf[:, 1] ** 2))
    hop = max(1, TARGET_SR // 100)
    nf = len(mono) // hop
    if nf > 0:
        frm = np.sqrt(np.mean(mono[: nf * hop].reshape(nf, hop) ** 2, axis=1))
        act = frm[frm > 0.015]
        voice_active_rms = float(np.sqrt(np.mean(act**2))) if len(act) else float(np.sqrt(np.mean(mono**2))) + 1e-8
    else:
        voice_active_rms = float(np.sqrt(np.mean(mono**2))) + 1e-8
    voice_active_db = 20.0 * math.log10(max(1e-8, voice_active_rms))

    foley_raw, foley_diag = extract_v6_frame_locked_veo_foley(
        clips_dir,
        measured_beats,
        short_spec,
        n_samples,
        voice_active_rms=voice_active_rms,
        work_dir=work_dir,
        sr=TARGET_SR,
        edge_fade_sec=edge_fade_sec,
    )
    amb_buf = _apply_foley_speech_formant_bloom(foley_raw, voice_buf, formant_duck_db=-5.5, sr=TARGET_SR)

    bgm_plan = dict(short_spec.get("bgm_plan") or {})
    bgm_mode_name = str(bgm_plan.get("mode") or "").strip().lower()
    is_v15_mode = bgm_mode_name == "v15_flow_cinema_soundstage"
    vac_spec = bgm_plan.get("silence_vacuum") or {}
    vac_bid = str(vac_spec.get("beat_id") or "")
    climax_ids = {str(x) for x in (bgm_plan.get("climax_beats") or [])}
    proud_ids = {str(x) for x in (bgm_plan.get("proud_beats") or [])}
    spec_by_id = {str(b.get("beat_id")): b for b in short_spec.get("beats") or []}

    bgm1, bgm2, bgm3, bgm4, orch_src = _load_4act_bgm_stems(
        n_samples,
        bgm_plan=bgm_plan,
        is_v15_mode=is_v15_mode,
        measured_beats=measured_beats,
        short_spec=short_spec,
    )
    for arr in (bgm1, bgm2, bgm3, bgm4):
        cur_r = float(np.sqrt(np.mean(arr**2))) + 1e-8
        arr *= voice_active_rms / cur_r

    w1 = np.zeros(n_samples, dtype=np.float32)
    w2 = np.zeros(n_samples, dtype=np.float32)
    w3 = np.zeros(n_samples, dtype=np.float32)
    w4 = np.zeros(n_samples, dtype=np.float32)
    dyn_env = np.ones(n_samples, dtype=np.float32)
    vac_env = np.ones(n_samples, dtype=np.float32)
    fg_speech_env = np.zeros(n_samples, dtype=np.float32)
    climax_boost_db = float(bgm_plan.get("climax_boost_db", 4.2 if is_v15_mode else 0.0))

    for mb in measured_beats:
        bid = str(mb["beat_id"])
        act = int(mb.get("act") or 1)
        s0 = max(0, int(round(float(mb["start_sec"]) * TARGET_SR)))
        s1 = min(n_samples, int(round(float(mb["end_sec"]) * TARGET_SR)))
        sb_beat = spec_by_id.get(bid, {})
        f_level = str(sb_beat.get("foley_level") or "").strip().lower()
        f_mode = str(sb_beat.get("flow_audio_mode") or "").strip().lower()
        if f_mode in ("flow_dialogue", "flow_conversation", "flow_battle_cry"):
            fg_speech_env[s0:s1] = 1.0
        if bid == vac_bid or str(mb.get("role") or "").lower() == "silence_vacuum":
            fade_n = min(s1 - s0, int(round(0.14 * TARGET_SR)))
            if fade_n > 2:
                vac_env[s0 : s0 + fade_n] = np.cos(np.linspace(0.0, math.pi * 0.5, fade_n, dtype=np.float32)) ** 2
            vac_env[s0 + fade_n : s1] = 0.0
            if s1 > s0 + fade_n:
                amb_buf[s0 + fade_n : s1] = 0.0
            w2[s0:s1] = 1.0
        else:
            if f_level == "high" and not is_v15_mode:
                vac_env[s0:s1] *= 10.0 ** (-4.0 / 20.0)
            if bid in proud_ids or act >= 5:
                w4[s0:s1] = 1.0
                if climax_boost_db > 0:
                    dyn_env[s0:s1] *= 10.0 ** ((climax_boost_db * 0.50) / 20.0)
            elif bid in climax_ids or act == 4:
                w3[s0:s1] = 1.0
                if climax_boost_db > 0:
                    dyn_env[s0:s1] *= 10.0 ** (climax_boost_db / 20.0)
            elif act == 1:
                w1[s0:s1] = 1.0
            else:
                w2[s0:s1] = 1.0

    k_len = max(3, int(round(0.45 * TARGET_SR)) | 1)
    kern = np.hanning(k_len).astype(np.float32)
    kern /= kern.sum()
    w1s = np.convolve(w1, kern, mode="same")
    w2s = np.convolve(w2, kern, mode="same")
    w3s = np.convolve(w3, kern, mode="same")
    w4s = np.convolve(w4, kern, mode="same")
    w_sum = np.maximum(1e-6, w1s + w2s + w3s + w4s)
    bgm_raw = (
        bgm1 * np.sqrt(w1s / w_sum)[:, None]
        + bgm2 * np.sqrt(w2s / w_sum)[:, None]
        + bgm3 * np.sqrt(w3s / w_sum)[:, None]
        + bgm4 * np.sqrt(w4s / w_sum)[:, None]
    ) * np.convolve(dyn_env, kern, mode="same")[:, None]

    vocal_sidechain_ref = (
        (voice_buf + (0.70 * amb_buf * fg_speech_env[:, None])).astype(np.float32)
        if is_v15_mode
        else voice_buf
    )

    # Smooth pause swell during >=0.35s true vocal silence gaps (excluding in-scene Flow dialogue/battle cries)
    pause_swell_db = float(bgm_plan.get("pause_swell_boost_db", 3.2 if is_v15_mode else 0.0))
    if is_v15_mode and pause_swell_db > 0.0 and n_samples > TARGET_SR // 2:
        v_abs = np.max(np.abs(vocal_sidechain_ref), axis=1) < 0.012
        sk = max(3, int(round(0.28 * TARGET_SR)) | 1)
        sk_win = np.hanning(sk).astype(np.float32)
        sk_win /= sk_win.sum()
        swell_w = np.convolve(v_abs.astype(np.float32), sk_win, mode="same")
        swell_lin = 10.0 ** ((pause_swell_db * np.clip(swell_w, 0.0, 1.0)) / 20.0)
        bgm_raw *= swell_lin[:, None]

    # Lowpass underscore cleanly while preserving warm strings/brass up to 11.5kHz in V15 cinema mode.
    bgm_lp_hz = 11500.0 if is_v15_mode else 8500.0
    sos_lp = butter(3, bgm_lp_hz / (0.5 * TARGET_SR), btype="lowpass", output="sos")
    bgm_raw = np.column_stack([sosfilt(sos_lp, bgm_raw[:, 0]), sosfilt(sos_lp, bgm_raw[:, 1])]).astype(np.float32)
    if orch_src == "v5_synth":
        bgm_raw, _ = apply_anti_gong_spectral_guard(bgm_raw, sr=TARGET_SR, max_crest=38.0)

    default_pause_db = -12.8 if is_v15_mode else -19.0
    pause_level_db = float(bgm_plan.get("pause_level_db", default_pause_db))
    bgm_scaled = bgm_raw * (10.0 ** (pause_level_db / 20.0))
    bgm_ducked = _apply_spectral_sidechain_duck(
        bgm_scaled,
        vocal_sidechain_ref,
        speech_mid_duck_db=float(bgm_plan.get("speech_mid_duck_db", -6.5 if is_v15_mode else -11.5)),
        sub_duck_db=float(bgm_plan.get("sub_duck_db", -1.6 if is_v15_mode else -4.5)),
        sr=TARGET_SR,
    )
    fi, fo = min(n_samples // 10, int(0.20 * TARGET_SR)), min(n_samples // 10, int(0.45 * TARGET_SR))
    if fi > 1:
        vac_env[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    if fo > 1:
        vac_env[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
    bgm_final = (bgm_ducked * vac_env[:, None]).astype(np.float32)
    return bgm_final, amb_buf, voice_active_rms, voice_active_db, {
        "pause_level_db": pause_level_db,
        "orchestra_source": orch_src,
        "climax_boost_db": climax_boost_db,
        "foley_diag": foley_diag,
    }


def build_v6_veo_native_soundstage_mix(
    voice_buf: np.ndarray,
    measured_beats: list[dict[str, Any]],
    short_spec: dict[str, Any],
    *,
    clips_dir: Path,
    work_dir: Path,
    words: list[dict[str, Any]] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict[str, Any]]:
    """Build V6 prestige mix: crisp Voice + frame-locked native Flow foley + subtle <=8.5kHz score."""
    del words
    n_samples = len(voice_buf)
    bgm_final, amb_buf, _, voice_active_db, meta = _build_v6_bgm_and_foley(
        voice_buf,
        measured_beats,
        short_spec,
        clips_dir=clips_dir,
        work_dir=work_dir,
        edge_fade_sec=0.08,
    )
    sfx_buf = np.zeros((n_samples, 2), dtype=np.float32)
    return bgm_final, amb_buf, sfx_buf, {
        "mode": "v6_veo_native_soundstage",
        "voice_active_rms_db": round(voice_active_db, 2),
        "bgm_pause_level_db": meta["pause_level_db"],
        "veo_foley": meta["foley_diag"],
        "placed_events": [],
    }


def _lp_warm_stereo(sig: np.ndarray, *, sr: int = TARGET_SR, cutoff_hz: float = 7800.0) -> np.ndarray:
    """Lowpass procedural transients strictly <= 8.5kHz to guarantee zero AudioLDM2-style hiss."""
    arr = _ensure_stereo(sig)
    if len(arr) < 16:
        return arr
    sos = butter(4, min(0.95, float(cutoff_hz) / (0.5 * sr)), btype="lowpass", output="sos")
    out = np.column_stack([sosfilt(sos, arr[:, 0]), sosfilt(sos, arr[:, 1])]).astype(np.float32)
    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0)


def _synth_v7_hook_impact_drop(*, sr: int = TARGET_SR) -> np.ndarray:
    """Synthesize clean t=0.04s cinema sub-drop + warm steel/drum hook transient (<=7.8kHz)."""
    dur = 0.42
    n = int(round(dur * sr))
    tt = np.arange(n, dtype=np.float64) / sr
    rng = np.random.default_rng(7001)
    # Deep sub-drop sweep 115Hz -> 36Hz
    f_sub = 36.0 + 79.0 * np.exp(-tt / 0.055)
    sub = np.sin(2.0 * np.pi * np.cumsum(f_sub) / sr) * np.exp(-tt / 0.16)
    # War drum chest punch
    drum = np.sin(2.0 * np.pi * np.cumsum(68.0 * (1.0 + 1.4 * np.exp(-tt / 0.018))) / sr) * np.exp(-tt / 0.095)
    # Warm steel/parchment click transient (band-limited <= 6.5kHz)
    bp = butter(3, [420.0 / (0.5 * sr), 5200.0 / (0.5 * sr)], btype="bandpass", output="sos")
    click = sosfilt(bp, rng.normal(0.0, 1.0, n)) * np.exp(-tt / 0.022)
    mono = (0.68 * sub + 0.48 * drum + 0.32 * click) * np.minimum(1.0, tt / 0.0025)
    st = np.column_stack([mono, np.roll(mono, int(0.0012 * sr)) * 0.96]).astype(np.float32)
    st = _lp_warm_stereo(st, sr=sr, cutoff_hz=7600.0)
    pk = float(np.max(np.abs(st))) if len(st) else 1.0
    return (st / max(1e-6, pk)).astype(np.float32)


def _synth_v7_cut_whoosh_hit(*, variant: int = 0, dur_sec: float = 0.135, sr: int = TARGET_SR) -> np.ndarray:
    """Synthesize crisp 110-160ms low-warm band-limited whoosh / low-thud / parchment-snap accent."""
    n = max(64, int(round(float(np.clip(dur_sec, 0.11, 0.16)) * sr)))
    tt = np.arange(n, dtype=np.float64) / sr
    t_pk = 0.026
    env = np.where(tt < t_pk, (tt / t_pk) ** 1.6, np.exp(-(tt - t_pk) / 0.036))
    rng = np.random.default_rng(7100 + int(variant))
    mode = int(variant) % 3

    if mode == 0:
        # Warm directional air whip whoosh
        bp = butter(3, [220.0 / (0.5 * sr), 3400.0 / (0.5 * sr)], btype="bandpass", output="sos")
        air = sosfilt(bp, rng.normal(0.0, 1.0, n))
        air = air / max(1e-6, float(np.max(np.abs(air))))
        thud = np.sin(2.0 * np.pi * np.cumsum(72.0 * (1.0 + 0.9 * np.exp(-tt / 0.015))) / sr)
        mono = (0.72 * air + 0.45 * thud) * env
    elif mode == 1:
        # Low tactical war-drum / wood thud
        f_sweep = 46.0 + 62.0 * np.exp(-tt / 0.022)
        body = np.sin(2.0 * np.pi * np.cumsum(f_sweep) / sr)
        bp = butter(2, [180.0 / (0.5 * sr), 1800.0 / (0.5 * sr)], btype="bandpass", output="sos")
        snap = sosfilt(bp, rng.normal(0.0, 0.7, n)) * np.exp(-tt / 0.018)
        mono = (0.82 * body + 0.35 * snap) * env
    else:
        # Crisp parchment/cloth whip snap
        bp = butter(3, [320.0 / (0.5 * sr), 4600.0 / (0.5 * sr)], btype="bandpass", output="sos")
        snap = sosfilt(bp, rng.normal(0.0, 1.0, n))
        snap = snap / max(1e-6, float(np.max(np.abs(snap))))
        chest = np.sin(2.0 * np.pi * 88.0 * tt) * np.exp(-tt / 0.030)
        mono = (0.68 * snap + 0.42 * chest) * env

    fade_n = min(n // 5, int(round(0.006 * sr)))
    if fade_n > 2:
        mono[:fade_n] *= np.linspace(0.0, 1.0, fade_n)
        mono[-fade_n:] *= np.linspace(1.0, 0.0, fade_n)
    st = np.column_stack([mono, np.roll(mono, int(0.0009 * sr)) * 0.95]).astype(np.float32)
    st = _lp_warm_stereo(st, sr=sr, cutoff_hz=7600.0)
    pk = float(np.max(np.abs(st))) if len(st) else 1.0
    return (st / max(1e-6, pk)).astype(np.float32)


def _synth_v7_hud_tick(*, sr: int = TARGET_SR) -> np.ndarray:
    """Synthesize subtle warm mechanical/parchment HUD entrance tick (<=5.5kHz)."""
    dur = 0.055
    n = int(round(dur * sr))
    tt = np.arange(n, dtype=np.float64) / sr
    tick = (
        0.55 * np.sin(2.0 * np.pi * 680.0 * tt) * np.exp(-tt / 0.008)
        + 0.35 * np.sin(2.0 * np.pi * 1360.0 * tt) * np.exp(-tt / 0.005)
        + 0.28 * np.sin(2.0 * np.pi * 210.0 * tt) * np.exp(-tt / 0.014)
    ) * np.minimum(1.0, tt / 0.001)
    st = np.column_stack([tick, tick * 0.94]).astype(np.float32)
    st = _lp_warm_stereo(st, sr=sr, cutoff_hz=5500.0)
    pk = float(np.max(np.abs(st))) if len(st) else 1.0
    return (st / max(1e-6, pk)).astype(np.float32)


def _synth_v7_climax_boom(*, sr: int = TARGET_SR) -> np.ndarray:
    """Synthesize deep warm sub-bass + war-drum chest boom following silence_vacuum (zero metallic gong tones)."""
    dur = 1.15
    n = int(round(dur * sr))
    tt = np.arange(n, dtype=np.float64) / sr
    rng = np.random.default_rng(7011)
    sub = np.sin(2.0 * np.pi * np.cumsum(34.0 + 62.0 * np.exp(-tt / 0.08)) / sr) * np.exp(-tt / 0.42)
    drum = np.sin(2.0 * np.pi * np.cumsum(54.0 + 48.0 * np.exp(-tt / 0.025)) / sr) * np.exp(-tt / 0.24)
    bp = butter(2, [140.0 / (0.5 * sr), 950.0 / (0.5 * sr)], btype="bandpass", output="sos")
    skin = sosfilt(bp, rng.normal(0.0, 0.65, n)) * np.exp(-tt / 0.032)
    mono = (0.72 * sub + 0.52 * drum + 0.28 * skin) * np.minimum(1.0, tt / 0.004)
    st = np.column_stack([mono, np.roll(mono, int(0.0022 * sr)) * 0.96]).astype(np.float32)
    st = _lp_warm_stereo(st, sr=sr, cutoff_hz=2600.0)
    pk = float(np.max(np.abs(st))) if len(st) else 1.0
    return (st / max(1e-6, pk)).astype(np.float32)


def build_v7_model_twin_soundstage_mix(
    voice_buf: np.ndarray,
    measured_beats: list[dict[str, Any]],
    short_spec: dict[str, Any],
    *,
    clips_dir: Path,
    work_dir: Path,
    words: list[dict[str, Any]] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict[str, Any]]:
    """Build V7 Model-Twin soundstage: clean V6 Veo foley + <=8.5kHz BGM + frame-locked cinema transients."""
    del words
    n_samples = len(voice_buf)
    bgm_final, amb_buf, voice_active_rms, voice_active_db, meta = _build_v6_bgm_and_foley(
        voice_buf,
        measured_beats,
        short_spec,
        clips_dir=clips_dir,
        work_dir=work_dir,
        edge_fade_sec=0.025,
    )

    sfx_buf = np.zeros((n_samples, 2), dtype=np.float32)
    placed_events: list[dict[str, Any]] = []

    # 1. t = 0.04s Hook Sub-Drop + Steel/Drum Transient (-10..-12 dBFS peak over local bed)
    hook_hit = _synth_v7_hook_impact_drop(sr=TARGET_SR)
    hook_peak = float(np.clip(max(0.285, voice_active_rms * 2.05), 0.275, 0.315))
    place_stereo_sfx(sfx_buf, hook_hit * hook_peak, start_sec=0.04, pan=0.0, gain=1.0, sr=TARGET_SR)
    placed_events.append({
        "kind": "v7_hook_sub_drop",
        "placed_at_sec": 0.04,
        "peak_dbfs": round(20.0 * math.log10(hook_peak), 2),
    })

    # Compute exact visual cut & chunk boundary timestamps matching plan_chunked_render_timeline
    fps_val = int(short_spec.get("fps") or 30)
    poster_frames = int(short_spec.get("poster_frames", 4))
    total_frames = int(round((n_samples / float(TARGET_SR)) * fps_val))
    n_beats = len(measured_beats)
    bgm_plan = dict(short_spec.get("bgm_plan") or {})
    vac_bid = str((bgm_plan.get("silence_vacuum") or {}).get("beat_id") or "")
    climax_ids = {str(x) for x in (bgm_plan.get("climax_beats") or [])}

    if n_beats >= 2:
        cum_frames = poster_frames
        base_list: list[int] = []
        for idx_b, mb in enumerate(measured_beats):
            cum_end = total_frames if idx_b == n_beats - 1 else int(round(float(mb["end_sec"]) * fps_val))
            bf = max(12, cum_end - cum_frames)
            cum_frames = cum_end
            base_list.append(bf)
        base_list[-1] += (total_frames - poster_frames) - sum(base_list)

        num_chunks = 4 if n_beats >= 12 else min(4, max(1, n_beats // 3))
        q, r = divmod(n_beats, num_chunks)
        chunk_sizes = [q + (1 if c < r else 0) for c in range(num_chunks)]
        chunk_ends: set[int] = set()
        cur = 0
        for c_len in chunk_sizes:
            cur += c_len
            chunk_ends.add(cur - 1)

        disable_cut_whooshes = bool(short_spec.get("disable_synth_cut_whooshes") or bgm_plan.get("organic_sfx_only"))
        local_bed = bgm_final + amb_buf
        cum_cut_f = poster_frames
        for k in range(n_beats - 1):
            cum_cut_f += base_list[k]
            cut_sec = cum_cut_f / float(fps_val)
            next_mb = measured_beats[k + 1]
            curr_mb = measured_beats[k]
            curr_bid = str(curr_mb.get("beat_id") or "")
            next_bid = str(next_mb.get("beat_id") or "")
            curr_is_vac = (curr_bid == vac_bid) or (str(curr_mb.get("role") or "").lower() == "silence_vacuum")
            next_is_vac = (next_bid == vac_bid) or (str(next_mb.get("role") or "").lower() == "silence_vacuum")
            is_chunk_boundary = k in chunk_ends

            # Keep silence_vacuum entry quiet so pre-climax vacuum remains deep; fire boom exiting vacuum
            if next_is_vac and not is_chunk_boundary:
                continue

            is_climax_drop = curr_is_vac or (next_bid in climax_ids and k > 0 and str(curr_mb.get("beat_id") or "") not in climax_ids)
            if disable_cut_whooshes and not is_climax_drop:
                continue
            if is_climax_drop:
                accent = _synth_v7_climax_boom(sr=TARGET_SR)
                place_at = max(0.0, cut_sec - 0.015)
                target_db_lift = 6.2
                kind = "v7_climax_boom"
            else:
                accent = _synth_v7_cut_whoosh_hit(variant=k, dur_sec=(0.145 if is_chunk_boundary else 0.128), sr=TARGET_SR)
                place_at = max(0.0, cut_sec - 0.020)
                target_db_lift = 5.6 if is_chunk_boundary else 4.9
                kind = "v7_chunk_whip_hit" if is_chunk_boundary else "v7_cut_whoosh_hit"

            # Measure pre-cut local bed RMS to calibrate a consistent +4.0..+6.5 dB cut lift
            pre_a = max(0, int(round((cut_sec - 0.30) * TARGET_SR)))
            pre_b = max(pre_a + 128, int(round((cut_sec - 0.08) * TARGET_SR)))
            pre_slice = local_bed[pre_a:min(n_samples, pre_b)]
            pre_rms = float(np.sqrt(np.mean(pre_slice**2))) if len(pre_slice) else 0.0
            floor_rms = voice_active_rms * (10.0 ** (-19.0 / 20.0))
            eff_pre_rms = max(pre_rms, floor_rms)
            target_win_rms = eff_pre_rms * (10.0 ** (target_db_lift / 20.0))
            accent_rms = float(np.sqrt(np.mean(accent[: int(0.11 * TARGET_SR)] ** 2))) + 1e-8
            scale = float(target_win_rms / accent_rms)
            # Guard ceiling so transient stays crisp and well below clipping
            max_pk = max(0.28, voice_active_rms * 1.35)
            cur_pk = float(np.max(np.abs(accent * scale))) if len(accent) else 0.0
            if cur_pk > max_pk:
                scale *= max_pk / cur_pk

            pan = -0.18 if (k % 2 == 0) else 0.18
            place_stereo_sfx(sfx_buf, accent * scale, start_sec=place_at, pan=pan, gain=1.0, sr=TARGET_SR)
            placed_events.append({
                "kind": kind,
                "beat_transition": f"{curr_bid}->{next_bid}",
                "cut_sec": round(cut_sec, 4),
                "placed_at_sec": round(place_at, 4),
                "is_chunk_boundary": is_chunk_boundary,
                "target_lift_db": round(target_db_lift, 2),
            })

    # 3. Subtle HUD Tick Cues (-20 dBFS peak) synced to HUD card entrances unless suppressed by organic_sfx_only
    beat_by_id = {str(b["beat_id"]): b for b in measured_beats}
    total_dur = n_samples / float(TARGET_SR)
    hud_tick = _synth_v7_hud_tick(sr=TARGET_SR)
    hud_tick_peak = 10.0 ** (-20.0 / 20.0)
    if not bool(short_spec.get("disable_synth_cut_whooshes") or bgm_plan.get("organic_sfx_only")):
        for st in short_spec.get("hud_stamps") or []:
            kind = str(st.get("kind") or "heroic_banner")
            if kind not in ("v7_hook_headline", "v7_stat_versus", "chronicle_stamp", "heroic_banner"):
                continue
            bid = str(st.get("beat_id") or "")
            if bid not in beat_by_id:
                continue
            mb = beat_by_id[bid]
            b_start = float(mb["start_sec"])
            end_bid = str(st.get("end_beat_id") or "").strip()
            if kind == "v7_hook_headline":
                hud_start = max(0.08, b_start + 0.06)
            else:
                hud_start = max(0.15 if end_bid else 0.22, b_start + (0.05 if end_bid else 0.15))
            if hud_start >= total_dur - 0.1:
                continue
            is_vac_beat = (bid == vac_bid) or (str(mb.get("role") or "").lower() == "silence_vacuum")
            if is_vac_beat:
                continue
            place_stereo_sfx(sfx_buf, hud_tick * hud_tick_peak, start_sec=hud_start, pan=0.10, gain=1.0, sr=TARGET_SR)
            placed_events.append({
                "kind": "v7_hud_tick",
                "hud_kind": kind,
                "beat_id": bid,
                "placed_at_sec": round(hud_start, 4),
                "peak_dbfs": -20.0,
            })

    # Preserve strict silence_vacuum stillness during vacuum pause window
    for mb in measured_beats:
        bid = str(mb["beat_id"])
        if bid == vac_bid or str(mb.get("role") or "").lower() == "silence_vacuum":
            s0 = max(0, int(round((float(mb["start_sec"]) + 0.14) * TARGET_SR)))
            s1 = min(n_samples, int(round((float(mb["end_sec"]) - 0.12) * TARGET_SR)))
            if s1 > s0:
                sfx_buf[s0:s1] = 0.0

    if not bool(short_spec.get("disable_synth_cut_whooshes") or bgm_plan.get("organic_sfx_only")):
        sfx_buf = _lp_warm_stereo(sfx_buf, sr=TARGET_SR, cutoff_hz=8200.0)
    return bgm_final, amb_buf, sfx_buf, {
        "mode": "v7_model_twin_soundstage",
        "voice_active_rms_db": round(voice_active_db, 2),
        "bgm_pause_level_db": meta["pause_level_db"],
        "orchestra_source": meta.get("orchestra_source", "v5_synth"),
        "climax_boost_db": meta.get("climax_boost_db", 0.0),
        "veo_foley": meta["foley_diag"],
        "placed_events": placed_events,
    }


def _resolve_v15_sfx_path(stem_name: str) -> Path | None:
    for folder in (CC0_SFX_DIR, SYS_DIR / "assets" / "sfx", SFX_V5_DIR):
        cand = folder / stem_name
        if cand.is_file():
            return cand
    return None


def build_v15_flow_cinema_soundstage_mix(
    voice_buf: np.ndarray,
    measured_beats: list[dict[str, Any]],
    short_spec: dict[str, Any],
    *,
    clips_dir: Path,
    work_dir: Path,
    words: list[dict[str, Any]] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict[str, Any]]:
    """Build V15/V16 5-Layer Flow Cinema Soundstage: Narrator + Foreground Flow Speech/Cries + 4-Act CC0 Orchestra + Organic SFX."""
    bgm_final, amb_buf, sfx_buf, diag = build_v7_model_twin_soundstage_mix(
        voice_buf,
        measured_beats,
        short_spec,
        clips_dir=clips_dir,
        work_dir=work_dir,
        words=words,
    )

    n_samples = len(voice_buf)
    mono = np.sqrt(0.5 * (voice_buf[:, 0] ** 2 + voice_buf[:, 1] ** 2))
    hop = max(1, TARGET_SR // 100)
    nf = len(mono) // hop
    if nf > 0:
        frm = np.sqrt(np.mean(mono[: nf * hop].reshape(nf, hop) ** 2, axis=1))
        act = frm[frm > 0.015]
        voice_active_rms = float(np.sqrt(np.mean(act**2))) if len(act) else float(np.sqrt(np.mean(mono**2))) + 1e-8
    else:
        voice_active_rms = float(np.sqrt(np.mean(mono**2))) + 1e-8

    by_id = {str(b["beat_id"]): b for b in measured_beats}
    explicit_placed: list[dict[str, Any]] = []
    for cue in short_spec.get("sfx_cues") or []:
        bid = str(cue.get("beat_id") or "")
        if bid not in by_id:
            continue
        stem_name = str(cue.get("stem") or "").strip()
        if not stem_name:
            continue
        stem_path = _resolve_v15_sfx_path(stem_name)
        if stem_path is None:
            logger.warning("Skipping missing V15 SFX stem: %s", stem_name)
            continue
        stem = _ensure_stereo(_read_wav_stereo(stem_path, target_sr=TARGET_SR))
        stem, _ = apply_anti_gong_spectral_guard(stem, sr=TARGET_SR, max_crest=40.0)
        stem = _lp_warm_stereo(stem, sr=TARGET_SR, cutoff_hz=float(cue.get("lowpass_hz", 4800.0)))

        mb = by_id[bid]
        placed_at = max(0.0, float(mb["start_sec"]) + float(cue.get("offset_sec", 0.04)))
        max_dur_sec = float(cue.get("max_dur_sec") or (float(mb["duration_sec"]) + 0.45))
        max_samps = max(256, min(len(stem), int(round(max_dur_sec * TARGET_SR))))
        if max_samps < len(stem):
            stem = stem[:max_samps].copy()
            fade_out = min(len(stem) // 5, int(round(0.18 * TARGET_SR)))
            if fade_out > 4:
                stem[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)[:, None]

        t_db = float(cue.get("rel_voice_db", -11.5))
        act_mask = np.abs(stem) > 0.005
        stem_rms = float(np.sqrt(np.mean(stem[act_mask] ** 2))) if np.any(act_mask) else 0.05
        stem_cal = stem * float((voice_active_rms * (10.0 ** (t_db / 20.0))) / max(1e-6, stem_rms))
        max_pk = max(0.28, voice_active_rms * 1.25)
        cur_pk = float(np.max(np.abs(stem_cal))) if len(stem_cal) else 0.0
        if cur_pk > max_pk:
            stem_cal *= max_pk / cur_pk
        place_stereo_sfx(sfx_buf, stem_cal, start_sec=placed_at, pan=float(cue.get("pan", 0.0)), gain=1.0, sr=TARGET_SR)
        explicit_placed.append({
            "kind": "v15_explicit_sfx",
            "beat_id": bid,
            "stem": stem_name,
            "placed_at_sec": round(placed_at, 4),
            "rel_voice_db": round(t_db, 2),
        })

    if n_samples > 0:
        sfx_buf = _lp_warm_stereo(sfx_buf, sr=TARGET_SR, cutoff_hz=7200.0)
    diag["mode"] = "v15_flow_cinema_soundstage"
    diag["explicit_sfx_count"] = len(explicit_placed)
    diag["placed_events"] = list(diag.get("placed_events") or []) + explicit_placed
    return bgm_final, amb_buf, sfx_buf, diag
