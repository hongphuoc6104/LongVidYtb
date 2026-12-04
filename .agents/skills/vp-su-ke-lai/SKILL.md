---
name: vp-su-ke-lai
description: "Dedicated channel skill for Sử Kể Lại (`su_ke_lai`, `@SuKeLaiVN`): V16.0 Goosebump Flow Short Cinema, V11.5 Reborn Anti-AI Omni Cinema Long (`16:9`), `VietNarrator_su_ke_lai` voice lock, and 3-pillar data playbooks."
---

# Sử Kể Lại (`su_ke_lai` — `@SuKeLaiVN`) Channel Skill

Single-channel studio specification for **Sử Kể Lại** (`su_ke_lai`, YouTube `@SuKeLaiVN`, Chrome `profile_5`, port `9226`, Niche Archetype `archetype_2_geopolitics_history`).

## 1. Quick Commands & Playbook Inspection
```bash
./vp status                               # Check su_ke_lai lifecycle, Flow credit pool & Colab T4 pool
./vp playbook su_ke_lai                   # Read overview + paths to all 3 pillars
./vp playbook su_ke_lai --pillar all      # Print overview + content + visual + pacing
./vp playbook --validate-all              # Validate su_ke_lai playbook links & completeness
./vp workflows                            # List turnkey run_workflow production scripts
```

## 2. 3-Pillar Channel Playbooks (SSOT Data)
- **[overview.md](../../../sys/channels/su_ke_lai/playbook/overview.md)** — Active flagship standards (**Short V16.0 Goosebump Flow Cinema** + **Long V11.5 Reborn Anti-AI Omni Cinema**), V4 Viral Breakout protocol, V6–V8 Zero-Box documentary laws, and `VietNarrator_su_ke_lai` voice lock.
- **[content.md](../../../sys/channels/su_ke_lai/playbook/content.md)** — Primary chronicle grounding (`Đại Việt Sử Ký Toàn Thư`, `Hoàng Lê Nhất Thống Chí`, `Đại Nam Thực Lục`, `Cương Mục`), V16 19-beat Short Spine, V11.5 6-Act Character Bible spine, and 2-choice debate ending loop.
- **[visual.md](../../../sys/channels/su_ke_lai/playbook/visual.md)** — Option 1 `35mm Kodak Vision3 500T` historical live-action cinema, Stage A0 `CharacterAnchorSpec` `reference_media_ids` locks, Kodak 2383 color harmony, and Anti-AI / `motion-police` 6-frame rules.
- **[pacing.md](../../../sys/channels/su_ke_lai/playbook/pacing.md)** — `VietNarrator_su_ke_lai` (`omni_speed=1.12` + `atempo=1.14..1.16`), V16 solemn oath & 4-act original royalty-free soundstage, and 6-GPU Colab T4 chunk rendering.

## 3. Core Skill Chain for `su_ke_lai`
1. **Channel Spec (`vp-su-ke-lai`)** -> [overview.md](../../../sys/channels/su_ke_lai/playbook/overview.md)
2. **Research & Script (`vp-content-studio`)** -> [vp-content-studio](../vp-content-studio/SKILL.md)
3. **Character Bible & Voice-DNA (`vp-character-studio`)** -> [vp-character-studio](../vp-character-studio/SKILL.md)
4. **Visual Grammar & Kodak 2383 (`vp-visual-fx`)** -> [vp-visual-fx](../vp-visual-fx/SKILL.md)
5. **Short V15/V16 Flow Cinema (`vp-flow-short-cinema`)** / **Long Omni 1.2 Flash (`vp-omni-flash-cinema`)**
6. **Flow CDP (`vp-flow-cdp`)** -> **Colab T4 Render (`vp-colab-bridge`)** -> **Publish (`vp-production`)**
