# Start here — Video Pilot

## Mandatory Pre-Task Reading Protocol (Priority Document Gate)
Before initiating any task, every agent MUST follow the 3-tier reading protocol:
1. **Tier 1 (Mandatory for ALL tasks)**: [AGENTS.md](AGENTS.md) and [PLAYBOOK.md](PLAYBOOK.md).
2. **Tier 2 (Domain Skill SSOT)**: Read one of the 10 Core `SKILL.md` modules below.
3. **Tier 3 (Channel Data & Deep Reference)**: Inspect `sys/channels/su_ke_lai/playbook/{overview,content,visual,pacing}.md` (`./vp playbook su_ke_lai`) and `.agents/skills/<skill>/references/`.

---

## Task Routing Table (10 Consolidated Core Skills — Solo `su_ke_lai` Studio)

| Task | Guide | Core Skill |
|---|---|---|
| Sử Kể Lại (`su_ke_lai`) channel specs, V16 Short & V11.5 Reborn Long 3-pillar playbooks | `./vp playbook su_ke_lai` | [vp-su-ke-lai](.agents/skills/vp-su-ke-lai/SKILL.md) |
| Layer-0 3-Vault NotebookLM, Pattern Forensics, Research Architect, Scriptwriting & 4 Linters | [Story planning](sys/docs/story-planning.md) | [vp-content-studio](.agents/skills/vp-content-studio/SKILL.md) |
| Visual Grammar (`35mm Kodak 500T` / `Zero-Box`), Two-Stage SceneMap & Sharded 30fps FX Warehouse (`--fx-mode auto_niche`, `[PRO_FX]`/`[BESPOKE_FX]`) | [Render capabilities](sys/docs/render-capabilities.md) | [vp-visual-fx](.agents/skills/vp-visual-fx/SKILL.md) |
| Stage A0 `CharacterAnchorSpec` `16:9` turnarounds, `profile_media_ids` locks, Flow native dialogue Voice-DNA & anti-anachronism | [Character & Voice-DNA](.agents/skills/vp-character-studio/references/character-anchor-and-voice-dna.md) | [vp-character-studio](.agents/skills/vp-character-studio/SKILL.md) |
| **Google Flow Short Cinema (`V15/V16`)**: East Asian physiognomy lock, single-frame `9:16` anchors (`0` diptych), foreground Flow dialogue/battle cries (`no_talking_prompt_guard=False`), `11kHz` `-12.8 dB` 5-layer BGM+SFX & Kodak 2383 LUT | [Flow Short Cinema SOP](.agents/skills/vp-flow-short-cinema/references/flow-native-audio-and-ethnicity-sop.md) | [vp-flow-short-cinema](.agents/skills/vp-flow-short-cinema/SKILL.md) |
| Automated Flow CDP image (`BELUGA`) & Dual-Model video generation (`veo_3_1_lite` / `omni_flash`) | [Flow prompts](sys/docs/flow-prompts.md) | [vp-flow-cdp](.agents/skills/vp-flow-cdp/SKILL.md) |
| Omni 1.2 Flash (`macaron_cookie`) `1.0x` gearbox, `gqrvfaRUOGY` forensic cinema blueprint, 4-layer soundstage & multi-T4 chunked NVENC | [Omni 1.2 Flash engineering](.agents/skills/vp-omni-flash-cinema/references/omni-1-2-flash-engineering.md) | [vp-omni-flash-cinema](.agents/skills/vp-omni-flash-cinema/SKILL.md) |
| Remote Colab T4 OmniVoice TTS (`-11.0 LUFS`) & native FFmpeg `h264_nvenc` render | [Colab TTS](sys/docs/colab-tts.md) | [vp-colab-bridge](.agents/skills/vp-colab-bridge/SKILL.md) |
| Dual-Format Production (`short_9x16`, `long_16x9`), New Episode Setup & Omni-Platform Publish (`./vp`) | [Workflow](sys/docs/workflow.md) | [vp-production](.agents/skills/vp-production/SKILL.md) |
| Engine development, 6-station conveyor (`./pipeline`), machine setup, maintenance/Git & troubleshooting | [Getting started](sys/docs/getting-started.md) · [Maintenance](sys/docs/maintenance.md) | [vp-engineering](.agents/skills/vp-engineering/SKILL.md) |

## Channel-to-Skill Routing (`su_ke_lai` — Sử Kể Lại Solo Workspace)

This repository is dedicated exclusively to **`su_ke_lai` (`@SuKeLaiVN`)**, pairing the shared production spine ([vp-su-ke-lai](.agents/skills/vp-su-ke-lai/SKILL.md) -> `vp-content-studio` -> `vp-character-studio` -> `vp-visual-fx` -> `vp-flow-cdp` -> `vp-colab-bridge` -> `vp-production`) with `su_ke_lai`'s 3-pillar playbook:

| Channel Scope | Archetype / Format Focus | 3-Pillar Data Playbook (`overview`, `content`, `visual`, `pacing`) |
|---|---|---|
| **`su_ke_lai` (Sử Kể Lại — `@SuKeLaiVN`)** | `archetype_2_geopolitics_history` (`V16.0 Goosebump Flow Short Cinema` + `V11.5 Reborn Anti-AI Omni Cinema Long`, `VietNarrator_su_ke_lai` `1.30x`) | [su_ke_lai playbook](sys/channels/su_ke_lai/playbook/overview.md) |

## System Layout & SSOT

- `sys/`: code, docs, schemas, configuration and `su_ke_lai` playbook (`sys/channels/su_ke_lai/playbook/`).
- `sys/format_profiles.py`: single source of truth for Dual-Format video profiles (`short_9x16` & `long_16x9`).
- `sys/runs/<job>/`: content, versions, requests and artifacts.
- `sys/assets/`: visual and studio voice references (`VietNarrator_su_ke_lai`).
- `video/<job>/`: collected deliverables (MP4 / SRT / ASS).
- `.agents/skills/`: **10 consolidated Core Skills** (`vp-character-studio`, `vp-colab-bridge`, `vp-content-studio`, `vp-engineering`, `vp-flow-cdp`, `vp-flow-short-cinema`, `vp-omni-flash-cinema`, `vp-production`, `vp-su-ke-lai`, `vp-visual-fx`).
- `PLAYBOOK.md`: operational lessons and root-cause fixes (mandatory reading).

[Active documentation index](sys/docs/INDEX.md).
