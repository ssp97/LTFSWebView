"""Streaming parser for UTF-8 LTFS Index XML files."""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .models import ParsedFile, ParsedTape

try:
    from lxml import etree as _LXML_ET
except ImportError:  # pragma: no cover - minimal environments use ElementTree
    _LXML_ET = None


SUPPORTED_VERSIONS = {"2.4.0"}
BatchCallback = Callable[[Sequence[ParsedFile]], None]


class SchemaParseError(ValueError):
    """Raised when an LTFS index cannot be safely imported."""


@dataclass
class _DirectoryContext:
    element: ET.Element
    is_root: bool
    name: Optional[str] = None


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _scalar_text(element: ET.Element, field: str, required: bool = False) -> Optional[str]:
    value = element.text or ""
    value = value.strip()
    if required and not value:
        raise SchemaParseError("missing required field: %s" % field)
    return value or None


def _child(element: ET.Element, name: str):
    for child in element:
        if _local_name(child.tag) == name:
            return child
    return None


def _name_text(element: ET.Element, field: str) -> str:
    value = (element.text or "").strip()
    if not value:
        raise SchemaParseError("missing required field: %s" % field)
    return value


def _parse_int(value: Optional[str], field: str, required: bool = False) -> Optional[int]:
    if value is None or not value.strip():
        if required:
            raise SchemaParseError("missing required numeric field: %s" % field)
        return None
    try:
        parsed = int(value.strip(), 10)
    except ValueError as exc:
        raise SchemaParseError("invalid integer for %s: %r" % (field, value)) from exc
    if parsed < 0:
        raise SchemaParseError("negative integer for %s" % field)
    return parsed


def _parse_time(value: Optional[str], field: str) -> Optional[datetime]:
    if value is None or not value.strip():
        return None
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    # datetime supports microseconds while LTFS may write nanosecond precision.
    fraction = normalized.find(".")
    if fraction >= 0:
        zone_start = max(normalized.find("+", fraction), normalized.find("-", fraction))
        if zone_start > fraction and zone_start - fraction - 1 > 6:
            normalized = normalized[: fraction + 7] + normalized[zone_start:]
    try:
        return datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise SchemaParseError("invalid timestamp for %s: %r" % (field, value)) from exc


def _join(parts: List[str]) -> str:
    return "/".join(parts)


def _file_extension(name: str) -> Optional[str]:
    dot = name.rfind(".")
    if dot <= 0 or dot == len(name) - 1:
        return None
    return name[dot:].lower()


def _find_checksum(element: ET.Element) -> Optional[str]:
    attributes = _child(element, "extendedattributes")
    if attributes is None:
        return None
    for xattr in attributes:
        if _local_name(xattr.tag) != "xattr":
            continue
        key_element = _child(xattr, "key")
        key = _scalar_text(key_element, "extendedattributes.xattr.key") if key_element is not None else None
        if key == "ltfs.hash.sha1sum":
            value_element = _child(xattr, "value")
            return _scalar_text(value_element, "extendedattributes.xattr.value") if value_element is not None else None
    return None


def _parsed_entry(element: ET.Element, contexts: List[_DirectoryContext], is_directory: bool) -> ParsedFile:
    if not contexts or any(context.name is None and not context.is_root for context in contexts):
        raise SchemaParseError("directory context is incomplete")
    names = [context.name for context in contexts]
    relative_directories = names[1:-1] if is_directory else names[1:]
    name_element = _child(element, "name")
    name = _name_text(name_element, "directory.name" if is_directory else "file.name") if name_element is not None else ""
    if not name:
        raise SchemaParseError("missing required field: %s" % ("directory.name" if is_directory else "file.name"))
    parent_path = _join(relative_directories if is_directory else relative_directories)
    path = _join(relative_directories + [name])
    return ParsedFile(
        path=path,
        name=name,
        parent_path=parent_path,
        extension=None if is_directory else _file_extension(name),
        size_bytes=None if is_directory else _parse_int(_scalar_text(_child(element, "length"), "file.length") if _child(element, "length") is not None else None, "file.length", required=True),
        created_at=_parse_time(_scalar_text(_child(element, "creationtime"), "creationtime") if _child(element, "creationtime") is not None else None, "creationtime"),
        modified_at=_parse_time(_scalar_text(_child(element, "modifytime"), "modifytime") if _child(element, "modifytime") is not None else None, "modifytime"),
        accessed_at=_parse_time(_scalar_text(_child(element, "accesstime"), "accesstime") if _child(element, "accesstime") is not None else None, "accesstime"),
        checksum=None if is_directory else _find_checksum(element),
        is_directory=is_directory,
        file_uid=_parse_int(_scalar_text(_child(element, "fileuid"), "fileuid") if _child(element, "fileuid") is not None else None, "fileuid"),
    )


def parse_schema(
    path: Path,
    on_batch: Optional[BatchCallback] = None,
    batch_size: int = 1000,
    parse_times: bool = True,
) -> ParsedTape:
    """Parse an LTFS index while emitting records in bounded batches.

    Supplying ``on_batch`` is the production path: records are never retained
    after the callback returns. Without a callback this function collects the
    records only as a small convenience for callers handling test-sized files.
    """

    if _LXML_ET is not None:
        from .ltfs_lxml_parser import parse_schema_lxml

        return parse_schema_lxml(
            path,
            on_batch=on_batch,
            batch_size=batch_size,
            parse_times=parse_times,
        )

    source = Path(path)
    if source.suffix.lower() != ".schema":
        raise SchemaParseError("unsupported schema extension: %s" % source.suffix)
    if batch_size < 1:
        raise ValueError("batch_size must be positive")

    collected: List[ParsedFile] = []
    pending: List[ParsedFile] = []

    def emit(record: ParsedFile) -> None:
        if on_batch is None:
            collected.append(record)
            return
        pending.append(record)
        if len(pending) >= batch_size:
            on_batch(tuple(pending))
            pending.clear()

    element_stack: List[ET.Element] = []
    contexts: List[_DirectoryContext] = []
    context_by_element: Dict[int, _DirectoryContext] = {}
    metadata: Dict[str, str] = {}
    location: Dict[str, str] = {}
    root_element: Optional[ET.Element] = None
    root_directory_seen = False
    root_barcode: Optional[str] = None
    file_count = 0
    directory_count = 0

    try:
        # ElementTree reads the XML declaration and decodes the UTF-8 stream;
        # Python 3.9 does not expose an ``encoding`` argument on iterparse.
        events = ET.iterparse(str(source), events=("start", "end"))
        for event, element in events:
            tag = _local_name(element.tag)
            if event == "start":
                element_stack.append(element)
                if len(element_stack) == 1:
                    if tag != "ltfsindex":
                        raise SchemaParseError("root element must be ltfsindex")
                    version = element.attrib.get("version")
                    if version not in SUPPORTED_VERSIONS:
                        raise SchemaParseError("unsupported LTFS index version: %r" % version)
                    root_element = element
                elif tag == "directory":
                    parent_tag = _local_name(element_stack[-2].tag)
                    is_root = root_element is not None and element_stack[-2] is root_element
                    if is_root:
                        if root_directory_seen:
                            raise SchemaParseError("multiple root directories")
                        root_directory_seen = True
                    elif parent_tag != "contents":
                        raise SchemaParseError("directory must be inside contents")
                    context = _DirectoryContext(element=element, is_root=is_root)
                    contexts.append(context)
                    context_by_element[id(element)] = context
                continue

            parent = element_stack[-2] if len(element_stack) > 1 else None
            parent_tag = _local_name(parent.tag) if parent is not None else None

            if tag == "name" and parent is not None and parent_tag == "directory":
                context = context_by_element.get(id(parent))
                if context is not None:
                    value = (element.text or "").strip()
                    if not value and not context.is_root:
                        raise SchemaParseError("missing required field: directory.name")
                    context.name = value

            if root_element is not None and parent is root_element:
                if tag in {"creator", "volumeuuid", "generationnumber", "updatetime"}:
                    value = _scalar_text(element, tag)
                    if value is not None:
                        metadata[tag] = value
            elif parent_tag == "location" and tag in {"partition", "startblock"}:
                value = _scalar_text(element, "location.%s" % tag)
                if value is not None:
                    location[tag] = value

            if tag == "file":
                if parent_tag != "contents":
                    raise SchemaParseError("file must be inside contents")
                emit(_parsed_entry(element, contexts, is_directory=False))
                file_count += 1
                element.clear()
                if parent is not None:
                    parent.remove(element)
            elif tag == "directory":
                context = context_by_element.pop(id(element), None)
                if context is None or not contexts or contexts[-1] is not context:
                    raise SchemaParseError("invalid directory nesting")
                if context.name is None and not context.is_root:
                    raise SchemaParseError("missing required field: directory.name")
                if context.is_root:
                    root_barcode = context.name or None
                else:
                    emit(_parsed_entry(element, contexts, is_directory=True))
                    directory_count += 1
                contexts.pop()
                element.clear()
                if parent is not None:
                    parent.remove(element)
            elif tag == "ltfsindex":
                if contexts:
                    raise SchemaParseError("unclosed directory context")
                if not root_directory_seen or (not root_barcode and not metadata.get("volumeuuid")):
                    raise SchemaParseError("missing tape identity: root barcode or volumeuuid")
                if not metadata.get("volumeuuid") and not root_barcode:
                    raise SchemaParseError("missing tape identity")
                element.clear()

            if element_stack:
                element_stack.pop()
    except ET.ParseError as exc:
        raise SchemaParseError("malformed XML: %s" % exc) from exc

    if pending and on_batch is not None:
        on_batch(tuple(pending))

    if not root_barcode and not metadata.get("volumeuuid"):
        raise SchemaParseError("missing tape identity: root barcode or volumeuuid")

    return ParsedTape(
        barcode=root_barcode,
        volume_uuid=metadata.get("volumeuuid"),
        generation=_parse_int(metadata.get("generationnumber"), "generationnumber"),
        update_time=_parse_time(metadata.get("updatetime"), "updatetime"),
        partition=location.get("partition"),
        start_block=_parse_int(location.get("startblock"), "location.startblock"),
        mode="snapshot",
        file_count=file_count,
        directory_count=directory_count,
        files=iter(collected) if on_batch is None else None,
    )
