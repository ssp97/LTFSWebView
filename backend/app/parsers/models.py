"""Database-independent parser output models."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterator, Optional, Union


@dataclass(frozen=True)
class ParsedFile:
    path: str
    name: str
    parent_path: str
    extension: Optional[str]
    size_bytes: Optional[int]
    created_at: Optional[Union[datetime, str]]
    modified_at: Optional[Union[datetime, str]]
    accessed_at: Optional[Union[datetime, str]]
    checksum: Optional[str]
    is_directory: bool
    file_uid: Optional[int]


@dataclass
class ParsedTape:
    barcode: Optional[str]
    volume_uuid: Optional[str]
    generation: Optional[int]
    update_time: Optional[datetime]
    partition: Optional[str]
    start_block: Optional[int]
    mode: str
    file_count: int
    directory_count: int
    files: Optional[Iterator[ParsedFile]] = None


@dataclass(frozen=True)
class PartitionUsage:
    number: int
    used_bytes: int
    capacity_bytes: int
    wraps: Optional[int]


@dataclass(frozen=True)
class MediaReport:
    source_file: Path
    barcode: Optional[str]
    format: Optional[str]
    serial_number: Optional[str]
    lto_generation: Optional[int]
    capacity_bytes: Optional[int]
    used_bytes: Optional[int]
    free_bytes: Optional[int]
    capacity_loss_bytes: Optional[int]
    load_count: Optional[int]
    total_read_bytes: Optional[int]
    total_write_bytes: Optional[int]
    partitions: tuple
