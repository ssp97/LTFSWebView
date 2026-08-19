from backend.app.services.capacity import (
    LTO_LTFS_CAPACITY_BYTES,
    LTO_NATIVE_CAPACITY_BYTES,
    estimate_tape_capacity,
    get_ltfs_capacity_bytes,
    get_native_capacity_bytes,
)


def test_lto_capacities_are_monotonic_and_ltfs_le_native():
    for gen in sorted(LTO_NATIVE_CAPACITY_BYTES):
        native = get_native_capacity_bytes(gen)
        ltfs = get_ltfs_capacity_bytes(gen)
        assert native is not None and ltfs is not None
        assert ltfs <= native
        if gen >= 5:
            assert ltfs == int(native * 0.95)
        else:
            assert ltfs == native


def test_estimate_defaults_to_ltfs_when_used_small():
    # LTO-5 ltfs 1.425TB, native 1.5TB, used 4.9GB -> ltfs
    cap, free, source = estimate_tape_capacity(5, 4_915_905_253)
    assert cap == LTO_LTFS_CAPACITY_BYTES[5]
    assert source == "lto_estimate_ltfs"
    assert free == cap - 4_915_905_253


def test_estimate_exact_ltfs_stays_ltfs():
    ltfs = LTO_LTFS_CAPACITY_BYTES[5]
    cap, free, source = estimate_tape_capacity(5, ltfs)
    assert cap == ltfs
    assert source == "lto_estimate_ltfs"
    assert free == 0


def test_estimate_over_ltfs_falls_back_to_native():
    ltfs = LTO_LTFS_CAPACITY_BYTES[5]
    native = LTO_NATIVE_CAPACITY_BYTES[5]
    cap, free, source = estimate_tape_capacity(5, ltfs + 1)
    assert cap == native
    assert source == "lto_estimate_native"
    assert free == native - (ltfs + 1)


def test_estimate_over_native_clamps_free_to_zero():
    native = LTO_NATIVE_CAPACITY_BYTES[5]
    cap, free, source = estimate_tape_capacity(5, native + 500_000_000_000)
    assert cap == native
    assert source == "lto_estimate_native"
    assert free == 0


def test_estimate_unknown_generation_returns_none():
    assert estimate_tape_capacity(None, 100) == (None, None, None)
    assert estimate_tape_capacity(99, 100) == (None, None, None)
    assert estimate_tape_capacity(0, 100) == (None, None, None)


def test_estimate_none_used_returns_ltfs_no_free():
    ltfs = LTO_LTFS_CAPACITY_BYTES[6]
    cap, free, source = estimate_tape_capacity(6, None)
    assert cap == ltfs
    assert free is None
    assert source == "lto_estimate_ltfs"


def test_lto10_uses_40tb_variant():
    # LTO-10 native is 40TB, LTFS 38TB
    assert LTO_NATIVE_CAPACITY_BYTES[10] == 40_000_000_000_000
    assert LTO_LTFS_CAPACITY_BYTES[10] == 38_000_000_000_000
