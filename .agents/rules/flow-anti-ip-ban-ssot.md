# Flow CDP & Video Anti-IP-Ban Invariants (Always-On SSOT)

1. **Official Engine SSOT Only**:
   - Stage A (`0c` `BELUGA`) **MUST** use `resolve_stage_a_beluga_profiles(reserve_ultra_for_video=True)` + `PersistentWorkerPool`.
   - Stage B Video **MUST** use `FlowVideoChainOrchestrator(reuse_warm_sessions=True)`.
   - Custom Chrome loops that kill/relaunch Chrome every N calls (`[PROACTIVE_RECYCLE]`, `terminate_by_port()` between healthy clips) are **strictly forbidden** in `sys/` and `sys/scratch/`.
2. **Warm Session Persistence Across Batches**:
   - Keep `reuse_warm_sessions=True` (`<= 2` video workers, `<= 3` image workers on 15 GiB host).
   - Batch multiple Shorts sharing the same aspect ratio (`9:16`) into a **single** `FlowVideoChainOrchestrator` run (`clip_id` prefixed per episode) so `_GRECAPTCHA` warm sessions remain open across episodes with zero cold restarts.
3. **Specialist Isolation, Full-Pool Account Rotation & Fresh Owned Projects**:
   - Never route bulk `0c` Stage A images onto Ultra (`paygate_tier == 2`) accounts (`profile_18`, `profile_22`).
   - **Auto-Rotate Across All 39+ Signed-In Accounts When Rate-Limited or Exhausted**: Keep a healthy warm account generating clips (`reuse_warm_sessions=True`, `~18s` clip gap) until credits `< 10` or `Error 7`/`Error 8`, then rotate immediately across **all** remaining non-Studio (`9226`/`profile_5`, `9240`/`profile_19` excluded) accounts (`VP_FLOW_DISPERSION_POOL=1`).
   - **Fresh Owned `project_id` & Live Credit Re-Probe**: Never hardcode legacy `project_id`s across profiles; initialize an owned `0c` `jHPbke` project (`ensure_project_id(force_new=True)`) on new sessions, and re-probe `last_used_at == 0.0` or `>12h` stale `credits.json` entries via live `query_credits()` (`nzlxg`, `0c`) instead of skipping renewed accounts.
   - **Dual-Model Queue & Local Frame `maseQ` Continuity**: Try both `macaron_cookie` (`18c`) and `veo_3_1_lite` (`10c` Seam Mode) on an account before rotating away, and always keep context frames saved locally on disk to re-upload fresh via `maseQ` whenever switching accounts (never pin clips to a blocked Stage A profile).
4. **`10s` Multi-Beat Oners & Rolling-Hour Breather**:
   - Pair consecutive `long_16x9` cinema beats (`dur1 + dur2 <= 9.8s`) into `macaron_cookie_i2v_10s` Multi-Beat Oners (`slice_multi_beat_oner_clip`) to cut video RPCs ~50%.
   - Obey `<= 55` video clips per rolling 60 minutes on a single host IP with a `10–15` minute 0-Chrome breather between waves.
5. **Full-Pool Rotation & High-Threshold `Error 7` Circuit Breaker**:
   - Default `VP_MAX_CONSECUTIVE_ERR7_PROFILES` to `max(18, len(eligible_profiles))` (never halt after only 3–4 accounts while untested/stale signed-in accounts remain in the pool). Only trip `FLOW_HOST_IP_CIRCUIT_OPEN` once the active pool threshold is exhausted, then close Flow Chrome ports cleanly (`ALL_CHROME_PORTS_CLEAN`) and hold 0-Chrome silence.
6. **Zero-Leak Proxy, WebRTC/QUIC Guard & Human Dwell**:
   - Whenever a system or env proxy is configured (`VP_CHROME_PROXY_SERVER`, `HTTPS_PROXY`, GNOME `gsettings`, or `~/.bashrc`), `build_optimized_chrome_launch()` + `apply_system_proxy_to_environ()` MUST enforce `--proxy-server`, `--proxy-bypass-list`, `--disable-quic`, `--webrtc-ip-handling-policy=disable_non_proxied_udp`, and `--enforce-webrtc-ip-permission-check` (`stun == []`).
   - Fail closed (`FLOW_PROXY_UNREACHABLE`) on Flow CDP ports when an active proxy is unreachable instead of leaking the local host IP; only YouTube Studio ports (`9226`/`9240`) may fall back to direct.
   - Always bypass proxies (`proxy=None`, no-proxy opener) on local `127.0.0.1` CDP HTTP/WebSocket control sockets, and preserve post-upload human dwell + jittered mouse movement before minting `CAPTCHA_VIDEO`.
