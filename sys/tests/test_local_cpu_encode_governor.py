"""Regression tests for `LocalCpuEncodeSlot` & 2-thread nice-15 host anti-lag governor."""
from __future__ import annotations

import inspect
from pathlib import Path

from flow_cdp.resource_locks import (
    DEFAULT_LOCAL_CPU_THREADS,
    DEFAULT_MAX_LOCAL_CPU_ENCODE_SLOTS,
    LocalCpuEncodeSlot,
    apply_low_priority_cpu_clamp,
)
from fx_warehouse import tactical_battle_map_v9, v12_long_anti_slideshow_rigs


def test_local_cpu_encode_slot_caps_concurrency_at_one(tmp_path: Path) -> None:
    """Ensure default `LocalCpuEncodeSlot` enforces `max_slots=1` across independent handles."""
    assert DEFAULT_MAX_LOCAL_CPU_ENCODE_SLOTS == 1
    assert DEFAULT_LOCAL_CPU_THREADS == 2

    slot_a = LocalCpuEncodeSlot(owner_tag="worker_a", locks_dir=tmp_path)
    slot_b = LocalCpuEncodeSlot(owner_tag="worker_b", locks_dir=tmp_path)
    assert slot_a.try_acquire() is True
    try:
        assert slot_b.try_acquire() is False
        assert slot_b.acquire(timeout=0.12, poll_interval=0.04) is False
    finally:
        slot_a.release()

    assert slot_b.try_acquire() is True
    slot_b.release()


def test_map_v9_and_v12_rigs_enforce_local_cpu_governor() -> None:
    """Verify both local auxiliary MP4 encoders acquire `LocalCpuEncodeSlot` and pass `-threads`."""
    apply_low_priority_cpu_clamp(2)
    map_src = inspect.getsource(tactical_battle_map_v9)
    rig_src = inspect.getsource(v12_long_anti_slideshow_rigs)

    assert "LocalCpuEncodeSlot" in map_src
    assert '"-threads"' in map_src
    assert "_nice_child_15" in map_src

    assert "LocalCpuEncodeSlot" in rig_src
    assert '"-threads"' in rig_src
    assert "_nice_child_15" in rig_src
