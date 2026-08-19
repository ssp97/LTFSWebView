"""Parser for the human-readable LTFSCopyGUI ``.cm`` media report."""

import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Dict, Optional

from .models import MediaReport, PartitionUsage


class MediaReportParseError(ValueError):
    """Raised when a media report contains invalid recognized data."""


_FIELD_RE = re.compile(r"^\|\s*([^:|]+):\s*(.*?)\s*\|\s*$")
_QUANTITY_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(B|KiB|MiB|GiB|TiB|KB|MB|GB|TB)\s*$", re.IGNORECASE)
_PARTITION_RE = re.compile(
    r"^Partition\s+(\d+)\s+size$", re.IGNORECASE
)
_PARTITION_VALUE_RE = re.compile(
    r"^\s*(.+?)\s*/\s*(.+?)(?:\s*\[\s*(\d+)\s+wraps?\s*\])?\s*$",
    re.IGNORECASE,
)
_LTO_SUFFIX_RE = re.compile(r"L(\d+)(?=$|[_-])", re.IGNORECASE)

_MULTIPLIERS = {
    "b": 1,
    "kib": 1024,
    "mib": 1024**2,
    "gib": 1024**3,
    "tib": 1024**4,
    "kb": 1000,
    "mb": 1000**2,
    "gb": 1000**3,
    "tb": 1000**4,
}


def _quantity(value: str, field: str) -> int:
    match = _QUANTITY_RE.match(value)
    if not match:
        raise MediaReportParseError("invalid capacity value for %s: %r" % (field, value))
    try:
        result = Decimal(match.group(1)) * _MULTIPLIERS[match.group(2).lower()]
    except (InvalidOperation, KeyError) as exc:
        raise MediaReportParseError("invalid capacity value for %s: %r" % (field, value)) from exc
    return int(result)


def _integer(value: str, field: str) -> int:
    try:
        result = int(value.strip(), 10)
    except ValueError as exc:
        raise MediaReportParseError("invalid integer for %s: %r" % (field, value)) from exc
    if result < 0:
        raise MediaReportParseError("negative integer for %s" % field)
    return result


def infer_lto_generation(*values: Optional[str]) -> Optional[int]:
    """Infer the LTO generation from an L-number barcode or source name."""

    for value in values:
        if not value:
            continue
        match = _LTO_SUFFIX_RE.search(value.strip())
        if match:
            return int(match.group(1))
    return None


def parse_cm(path: Path) -> MediaReport:
    source = Path(path)
    if source.suffix.lower() != ".cm":
        raise MediaReportParseError("unsupported media report extension: %s" % source.suffix)

    fields: Dict[str, str] = {}
    try:
        with source.open("r", encoding="utf-8", errors="strict") as stream:
            for line in stream:
                match = _FIELD_RE.match(line.rstrip("\r\n"))
                if match:
                    fields[match.group(1).strip().lower()] = match.group(2).strip()
    except UnicodeError as exc:
        raise MediaReportParseError("media report is not valid UTF-8") from exc
    except OSError as exc:
        raise MediaReportParseError("cannot read media report: %s" % exc) from exc

    recognized = {
        "barcode",
        "format",
        "serial number",
        "load count",
        "total write",
        "total read",
        "total partitions",
        "estimated capacity loss",
    }
    partition_values = {}
    for key, value in fields.items():
        match = _PARTITION_RE.match(key)
        if match:
            partition_values[int(match.group(1))] = value
    if not (recognized.intersection(fields) or partition_values):
        raise MediaReportParseError("no recognized media report fields")

    partitions = []
    for number in sorted(partition_values):
        value_match = _PARTITION_VALUE_RE.match(partition_values[number])
        if not value_match:
            raise MediaReportParseError("invalid partition %d size" % number)
        used = _quantity(value_match.group(1), "partition %d used" % number)
        capacity = _quantity(value_match.group(2), "partition %d capacity" % number)
        if used > capacity:
            raise MediaReportParseError("partition %d used exceeds capacity" % number)
        wraps = _integer(value_match.group(3), "partition %d wraps" % number) if value_match.group(3) else None
        partitions.append(PartitionUsage(number, used, capacity, wraps))

    capacity_bytes = sum(item.capacity_bytes for item in partitions) or None
    used_bytes = sum(item.used_bytes for item in partitions) if partitions else None
    free_bytes = capacity_bytes - used_bytes if capacity_bytes is not None and used_bytes is not None else None
    format_value = fields.get("format") or None
    lto_match = re.search(r"\bLTO-(\d+)\b", format_value or "", re.IGNORECASE)

    def optional_quantity(key: str) -> Optional[int]:
        return _quantity(fields[key], key) if key in fields and fields[key] else None

    def optional_integer(key: str) -> Optional[int]:
        return _integer(fields[key], key) if key in fields and fields[key] else None

    return MediaReport(
        source_file=source,
        barcode=fields.get("barcode") or None,
        format=format_value,
        serial_number=fields.get("serial number") or None,
        lto_generation=int(lto_match.group(1)) if lto_match else None,
        capacity_bytes=capacity_bytes,
        used_bytes=used_bytes,
        free_bytes=free_bytes,
        capacity_loss_bytes=optional_quantity("estimated capacity loss"),
        load_count=optional_integer("load count"),
        total_read_bytes=optional_quantity("total read"),
        total_write_bytes=optional_quantity("total write"),
        partitions=tuple(partitions),
    )
