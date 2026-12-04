# Sử Kể Lại Studio (Video Pilot — Solo `su_ke_lai` Edition)

Dedicated AI cinema production workspace for **Sử Kể Lại** (`su_ke_lai`, `@SuKeLaiVN`):
- **`short_9x16` (V15/V16 Flow Short Cinema & Mode B)**: 100% moving Flow video (`veo_3_1_lite` Seam Mode + `macaron_cookie` Omni 1.2 Flash Frame-Link, East Asian physiognomy lock, foreground dialogue/battle cries, Kodak 2383 LUT, and 5-layer soundstage).
- **`long_16x9` (V11.5 Reborn Anti-AI Omni Cinema & 20–25m 9-Part Modular Epic)**: Character Bible `reference_media_ids` lock, 35mm Kodak Vision3 500T visual grammar, Zero-Box optical spotlights, WGS84 relief cartography, and multi-T4 chunked NVENC (`parts/part_01..0N.mp4`).

All audio synthesis (`VietNarrator_su_ke_lai`, `-11.0 LUFS / -1.0 dBTP`) and final video rendering (`-c:v h264_nvenc`) run on remote Tesla T4 GPUs via Google Colab. Visual generation runs via local headless Chrome GPU on Google Flow CDP.

## Mandatory Pre-Task Reading Protocol (Priority Document Gate)

Every agent session MUST read the required documents before taking any action:
1. **Tier 1 (Mandatory for ALL tasks)**: [AGENTS.md](AGENTS.md) (SSOT Architecture & Governance) and [PLAYBOOK.md](PLAYBOOK.md) (Operational Post-Mortems & Anti-Regression Rules).
2. **Tier 2 (Domain Skill SSOT)**: Read [.agents/skills/vp-su-ke-lai/SKILL.md](.agents/skills/vp-su-ke-lai/SKILL.md) and the exact domain `SKILL.md` (e.g. [.agents/skills/vp-production/SKILL.md](.agents/skills/vp-production/SKILL.md)) before writing code or running production.
3. **Tier 3 (Deep Reference)**: Inspect `sys/channels/su_ke_lai/playbook/{overview,content,visual,pacing}.md` and targeted references in `.agents/skills/<skill>/references/`.

## Getting Started

1. Read [INDEX](INDEX.md) to select the task route.
2. New machine setup: [getting-started](sys/docs/getting-started.md). New chat session: [session-start](sys/docs/session-start.md).
3. Production workflows: `./vp workflows`, `./vp playbook su_ke_lai`, `sys/tools/produce_serialized_short.py`, `sys/tools/produce_reborn_long_pilot.py`.
4. Quality and Invariants: [AGENTS.md](AGENTS.md) and [PLAYBOOK.md](PLAYBOOK.md).

## Architecture & Infrastructure

- **Local Machine**: Lightweight dashboard, session management, and GPU Headless Chrome Flow CDP (`--ozone-platform=x11 --force-gpu-mem-available-mb=1843`).
- **Remote Colab Tesla T4**: Multi-T4 pool for OmniVoice TTS synthesis and native FFmpeg NVENC video encoding with `/dev/shm` parallel chunk processing.
- **Channel Visual Identity**: Option 1 `35mm Kodak Vision3 500T` historical live-action cinema (`su_ke_lai/playbook/visual.md`).
