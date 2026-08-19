"""LTO capacity estimation (uncompressed, byte-precise).

Rules from product decision (2026-08-20):
- When barcode / media report reveals the LTO generation, we can estimate
  total capacity even if no ``.cm`` report is present.
- Default is the LTFS formatted capacity (partitioned, ~5% overhead for the
  index partition on LTO-5+).
- If the summed file-length ``used_bytes`` already exceeds the LTFS estimate,
  fall back to the native maximum capacity (unpartitioned).
- All values are *uncompressed* native bytes, matching the SI-decimal
  convention used on cartridge marketing (GB = 10**9, TB = 10**12) as noted
  on Wikipedia/LTO specifications.  The on-tape ``.cm`` report uses
  binary units (GiB/TiB) which may appear slightly larger than the marketing
  decimal value; the estimate is intentionally conservative and stays
  consistent across generations.

The table below tracks the native (unpartitioned) uncompressed capacity per
LTO generation per Wikipedia/LTO Consortium (e.g. LTO-5 1.5TB, LTO-6 2.5TB,
LTO-7 6TB, LTO-8 12TB, LTO-9 18TB, LTO-10 30TB / 40TB variants).  For
LTO-10 we expose the larger 40TB cartridge as the \"max\" / native value
(30TB is the smaller variant) so the fallback still covers worst-case usage.
LTO-7 Type M (M8) 9TB is not modelled as a separate generation; it would
appear as LTO-7 with a larger native value and can be handled manually if
needed.

LTFS overhead: LTO-5 introduced partitioning (2 partitions).  Pre-LTO-5
generations had no LTFS partitioning (LTFS = native).  From LTO-5 onwards
we reserve ~5% for the index partition and LTFS overhead, consistent with
measured ``.cm`` reports on this site (e.g. LTO-5 ``.cm`` shows 36.79 GiB +
1.37 TiB = 1_545_833_891_757 bytes in binary units vs ~1.5e12 decimal
marketing; the 5% derate brings the decimal estimate to ~1.425e12 which is
conservative and still LTFS < native).
"""

from typing import Optional, Tuple

# Native (max, unpartitioned) uncompressed capacity in bytes.
# Values are decimal SI: 1 GB = 1_000_000_000, 1 TB = 1_000_000_000_000.
LTO_NATIVE_CAPACITY_BYTES = {
    1: 100_000_000_000,          # 100 GB
    2: 200_000_000_000,          # 200 GB
    3: 400_000_000_000,          # 400 GB
    4: 800_000_000_000,          # 800 GB
    5: 1_500_000_000_000,        # 1.5 TB
    6: 2_500_000_000_000,        # 2.5 TB
    7: 6_000_000_000_000,        # 6.0 TB
    8: 12_000_000_000_000,       # 12 TB
    9: 18_000_000_000_000,       # 18 TB
    10: 40_000_000_000_000,      # LTO-10 40TB variant (30TB is the smaller type)
    # Keep 30TB variant addressable as 10 if someone prefers conservative:
    # we treat generation 10 as 40TB max; callers can override if needed.
}

# LTFS (partitioned) formatted uncompressed capacity in bytes.
# For LTO-1..4 there is no partitioning (LTFS not supported until LTO-5)
# so LTFS == native.  For LTO-5+ apply ~5% overhead.
_LTFS_OVERHEAD_FACTOR = 0.95

LTO_LTFS_CAPACITY_BYTES = {
    gen: int(cap * _LTFS_OVERHEAD_FACTOR) if gen >= 5 else cap
    for gen, cap in LTO_NATIVE_CAPACITY_BYTES.items()
}

# Special note: some sites quote LTO-10 30TB as the base, we keep 40TB as
# native max. Ensure LTFS for 40TB is 38TB.
# Already computed via factor.

# Optional alias for callers that want the 30TB LTO-10 variant explicitly.
LTO_10_30TB_NATIVE = 30_000_000_000_000
LTO_10_30TB_LTFS = int(LTO_10_30TB_NATIVE * _LTFS_OVERHEAD_FACTOR)


def get_native_capacity_bytes(lto_generation: Optional[int]) -> Optional[int]:
    if lto_generation is None:
        return None
    try:
        gen = int(lto_generation)
    except (TypeError, ValueError):
        return None
    return LTO_NATIVE_CAPACITY_BYTES.get(gen)


def get_ltfs_capacity_bytes(lto_generation: Optional[int]) -> Optional[int]:
    if lto_generation is None:
        return None
    try:
        gen = int(lto_generation)
    except (TypeError, ValueError):
        return None
    return LTO_LTFS_CAPACITY_BYTES.get(gen)


def estimate_tape_capacity(
    lto_generation: Optional[int],
    used_bytes: Optional[int],
) -> Tuple[Optional[int], Optional[int], Optional[str]]:
    """Estimate tape capacity from LTO generation and used bytes.

    Returns (capacity_bytes, free_bytes, capacity_source).

    - If ``lto_generation`` is unknown or not in the table, returns (None, None, None).
    - Default capacity is the LTFS partitioned estimate.
    - If ``used_bytes`` exceeds the LTFS estimate, capacity falls back to the
      native max (unpartitioned) value.
    - ``free_bytes`` is ``capacity - used`` clamped to >=0 when used is known,
      otherwise None.
    - ``capacity_source`` is one of:
        * ``lto_estimate_ltfs``  – LTFS partitioned estimate in effect
        * ``lto_estimate_native`` – native max estimate (used exceeded LTFS)
      This lets the API/frontend distinguish the fallback visibly while keeping
      a single family ``lto_estimate_*`` prefix for translations.

    All capacities are uncompressed bytes.
    """
    ltfs = get_ltfs_capacity_bytes(lto_generation)
    native = get_native_capacity_bytes(lto_generation)
    if ltfs is None or native is None:
        return None, None, None

    # Normalize used_bytes
    if used_bytes is not None:
        try:
            used = int(used_bytes)
        except (TypeError, ValueError):
            used = None
        else:
            if used < 0:
                used = 0
    else:
        used = None

    if used is None:
        # No usage yet – report LTFS as the default capacity
        return ltfs, None, "lto_estimate_ltfs"

    if used <= ltfs:
        capacity = ltfs
        source = "lto_estimate_ltfs"
    else:
        capacity = native
        source = "lto_estimate_native"

    # If used still exceeds native max, keep capacity at native max but
    # report free as 0 (tape is effectively full / over-committed on estimate).
    free = capacity - used if used is not None else None
    if free is not None and free < 0:
        free = 0

    return capacity, free, source


def backfill_tape_estimates(engine) -> int:
    """Backfill estimated capacities for existing tapes.

    For tapes that have an LTO generation but no authoritative media report,
    fill in ``capacity_bytes``/``free_bytes``/``capacity_source`` using the
    estimate above.  Existing ``media_report`` capacities are never overwritten.

    Returns the number of tapes updated.  Best-effort; failures are ignored.
    """
    try:
        from sqlalchemy import select

        from ..db.models import MediaReport, Tape
        from ..db.session import session_factory
    except Exception:
        return 0

    try:
        session_factory_fn = session_factory(engine)
        session = session_factory_fn()
    except Exception:
        return 0

    updated = 0
    try:
        with session.begin():
            tapes = session.scalars(select(Tape)).all()
            # Collect tape_ids that have a media report to avoid overwriting
            # authoritative capacities.
            report_tape_ids = {
                row[0] for row in session.execute(select(MediaReport.tape_id).distinct()).all()
            }
            for tape in tapes:
                if tape.lto_generation is None:
                    continue
                if tape.id in report_tape_ids:
                    # Has a media report -> authoritative, skip (even if
                    # capacity_source is media_report, we keep it).
                    continue
                # Only backfill if currently not estimated or missing capacity
                if tape.capacity_source == "media_report":
                    continue
                cap, free, source = estimate_tape_capacity(tape.lto_generation, tape.used_bytes)
                if cap is None or source is None:
                    continue
                # If already correctly estimated, skip
                if tape.capacity_bytes == cap and tape.capacity_source == source:
                    # still need to ensure free is correct (clamped)
                    expected_free = free
                    if tape.free_bytes != expected_free:
                        tape.free_bytes = expected_free
                        updated += 1
                    continue
                # Overwrite legacy file_length_sum / None / stale estimate
                tape.capacity_bytes = cap
                tape.free_bytes = free
                tape.capacity_source = source
                updated += 1
    except Exception:
        # Never crash startup due to backfill
        try:
            session.rollback()
        except Exception:
            pass
        return updated
    finally:
        try:
            session.close()
        except Exception:
            pass
    return updated
