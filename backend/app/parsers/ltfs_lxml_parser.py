"""Low-overhead LTFS parser backed by libxml2."""

from pathlib import Path
from typing import Callable, List, Optional, Sequence

from lxml import etree

from .ltfs_xml_parser import (
    SUPPORTED_VERSIONS,
    BatchCallback,
    SchemaParseError,
    _file_extension,
    _join,
    _parse_int,
    _parse_time,
)
from .models import ParsedFile, ParsedTape


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(element, name: str):
    child = element.find(name)
    if child is not None:
        return child
    for child in element:
        if _local_name(child.tag) == name:
            return child
    return None


def _value(element, name: str) -> Optional[str]:
    value = (element.findtext(name) or "").strip()
    if not value:
        child = _child(element, name)
        value = (child.text or "").strip() if child is not None else ""
    return value or None


def _checksum(element) -> Optional[str]:
    attributes = _child(element, "extendedattributes")
    if attributes is None:
        return None
    for xattr in attributes:
        if _local_name(xattr.tag) != "xattr":
            continue
        if _value(xattr, "key") == "ltfs.hash.sha1sum":
            return _value(xattr, "value")
    return None


def _directory_path(element, cache) -> List[str]:
    key = id(element)
    cached = cache.get(key)
    if cached is not None:
        return cached
    parent = element.getparent()
    parent_tag = _local_name(parent.tag) if parent is not None else None
    name = _value(element, "name")
    if not name and parent_tag != "ltfsindex":
        raise SchemaParseError("missing required field: directory.name")
    if parent_tag == "ltfsindex":
        result = [name or ""]
    elif parent_tag == "contents" and parent.getparent() is not None:
        result = _directory_path(parent.getparent(), cache) + [name or ""]
    else:
        raise SchemaParseError("directory must be inside contents")
    cache[key] = result
    return result


def _normalized_time(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    fraction = normalized.find(".")
    if fraction >= 0:
        zone_start = max(normalized.find("+", fraction), normalized.find("-", fraction))
        if zone_start > fraction and zone_start - fraction - 1 > 6:
            normalized = normalized[: fraction + 7] + normalized[zone_start:]
    return normalized


def _record(element, is_directory: bool, directory_cache, parse_times: bool) -> ParsedFile:
    name = _value(element, "name")
    if not name:
        raise SchemaParseError(
            "missing required field: %s.name" % ("directory" if is_directory else "file")
        )
    parent = element.getparent()
    parent_directory = parent.getparent() if parent is not None else None
    directories = _directory_path(parent_directory, directory_cache) if parent_directory is not None else []
    directories = directories + ([name] if is_directory else [])
    parent = directories[1:-1] if is_directory else directories[1:]
    return ParsedFile(
        path=_join(parent + [name]),
        name=name,
        parent_path=_join(parent),
        extension=None if is_directory else _file_extension(name),
        size_bytes=None if is_directory else _parse_int(_value(element, "length"), "file.length", required=True),
        created_at=(
            _parse_time(_value(element, "creationtime"), "creationtime")
            if parse_times
            else _normalized_time(_value(element, "creationtime"))
        ),
        modified_at=(
            _parse_time(_value(element, "modifytime"), "modifytime")
            if parse_times
            else _normalized_time(_value(element, "modifytime"))
        ),
        accessed_at=(
            _parse_time(_value(element, "accesstime"), "accesstime")
            if parse_times
            else _normalized_time(_value(element, "accesstime"))
        ),
        checksum=None if is_directory else _checksum(element),
        is_directory=is_directory,
        file_uid=_parse_int(_value(element, "fileuid"), "fileuid"),
    )


def _discard(element) -> None:
    parent = element.getparent()
    element.clear()
    if parent is not None:
        # Keep the current element attached until libxml2 advances; removing
        # already-processed siblings prevents the ancestor tree from growing.
        while element.getprevious() is not None:
            del parent[0]


def parse_schema_lxml(
    path: Path,
    on_batch: Optional[BatchCallback] = None,
    batch_size: int = 1000,
    parse_times: bool = True,
) -> ParsedTape:
    """Parse a complete XML snapshot while retaining only active ancestors."""

    source = Path(path)
    if source.suffix.lower() != ".schema":
        raise SchemaParseError("unsupported schema extension: %s" % source.suffix)
    if batch_size < 1:
        raise ValueError("batch_size must be positive")

    collected: List[ParsedFile] = []
    pending: List[ParsedFile] = []
    directory_cache = {}

    def emit(record: ParsedFile) -> None:
        if on_batch is None:
            collected.append(record)
            return
        pending.append(record)
        if len(pending) >= batch_size:
            on_batch(tuple(pending))
            pending.clear()

    files = 0
    directories = 0
    root_directories = 0
    try:
        events = etree.iterparse(
            str(source),
            events=("end",),
            tag=("file", "directory"),
            huge_tree=True,
            recover=False,
            resolve_entities=False,
            no_network=True,
        )
        for _, element in events:
            tag = _local_name(element.tag)
            parent = element.getparent()
            parent_tag = _local_name(parent.tag) if parent is not None else None
            if tag == "file":
                if parent_tag != "contents":
                    raise SchemaParseError("file must be inside contents")
                emit(
                    _record(
                        element,
                        is_directory=False,
                        directory_cache=directory_cache,
                        parse_times=parse_times,
                    )
                )
                files += 1
                _discard(element)
            else:
                if parent_tag not in {"contents", "ltfsindex"}:
                    raise SchemaParseError("directory must be inside contents")
                if parent_tag == "ltfsindex":
                    root_directories += 1
                    if root_directories > 1:
                        raise SchemaParseError("multiple root directories")
                else:
                    emit(
                        _record(
                            element,
                            is_directory=True,
                            directory_cache=directory_cache,
                            parse_times=parse_times,
                        )
                    )
                    directories += 1
                if parent_tag != "ltfsindex":
                    directory_cache.pop(id(element), None)
                    _discard(element)

        if events.error_log:
            raise SchemaParseError("malformed XML: %s" % events.error_log[-1])
        root = events.root
        if root is None or _local_name(root.tag) != "ltfsindex":
            raise SchemaParseError("root element must be ltfsindex")
        if root.attrib.get("version") not in SUPPORTED_VERSIONS:
            raise SchemaParseError("unsupported LTFS index version: %r" % root.attrib.get("version"))
        if root_directories != 1:
            raise SchemaParseError("missing tape identity: root barcode or volumeuuid")
        root_directory = next(
            (child for child in root if _local_name(child.tag) == "directory"), None
        )
        barcode = _value(root_directory, "name") if root_directory is not None else None
        volume_uuid = _value(root, "volumeuuid")
        if not barcode and not volume_uuid:
            raise SchemaParseError("missing tape identity: root barcode or volumeuuid")
        location = _child(root, "location")
        if pending and on_batch is not None:
            on_batch(tuple(pending))
        return ParsedTape(
            barcode=barcode,
            volume_uuid=volume_uuid,
            generation=_parse_int(_value(root, "generationnumber"), "generationnumber"),
            update_time=_parse_time(_value(root, "updatetime"), "updatetime"),
            partition=_value(location, "partition") if location is not None else None,
            start_block=_parse_int(
                _value(location, "startblock") if location is not None else None,
                "location.startblock",
            ),
            mode="snapshot",
            file_count=files,
            directory_count=directories,
            files=iter(collected) if on_batch is None else None,
        )
    except etree.XMLSyntaxError as exc:
        raise SchemaParseError("malformed XML: %s" % exc) from exc
