---
trigger: always_on
description: Enforce placing or gitignoring large files (>256 KB or >1,000 lines), generated media, batch specs, analytics snapshots, runtime state/ledgers, and one-off scripts before finishing.
---

# Auto-Gitignore & Large/Generated File Guard

1. **Default Placement (Preferred)**: Whenever creating any of the following, place them inside already-gitignored directories (`sys/runs/`, `video/`, `sys/scratch/`, or `heavy_local/`):
   - Large files (`>256 KB` or `>1,000` lines), including `>1 MB` JS/JSON dumps (symlink from `sys/` to `heavy_local/` when a local path is required).
   - Generated media (`.mp4`, `.wav`, `.png`, `.webp`, `.srt`).
   - Channel batch specs (`v12_specs/`, `v13_specs/`), analytics snapshots (`analytics_*`, `raw_api_responses/`, `.csv` exports), runtime state/ledgers (`*_ledger.json`, `*_state*.json`, `.lock`, `.sqlite*`), or one-off scripts.
2. **Immediate `.gitignore` Update**: If an artifact MUST live outside those folders (e.g. `sys/channels/<id>/v12_specs/`, `sys/assets/audio/bgm_v5_cinema/**`), add the matching pattern to `.gitignore` in the **same step** before finishing. Never ignore reusable Python engine modules, `sys/dashboard/` UI modules, or `sys/tests/test_*.py` unit tests.
3. **Mandatory Verification**: Before concluding your turn, verify every new generated/large path with `git check-ignore -v <path>`, confirm `git status -s` stays clean of generated clutter, and respect `.githooks/pre-commit` (`VP_MAX_COMMIT_LINES=2000`, `VP_MAX_FILE_KB=1024`, never bypass with `VP_ALLOW_LARGE_COMMIT=1` or `git add -f`).
