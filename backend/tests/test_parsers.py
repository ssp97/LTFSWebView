from pathlib import Path

import pytest

from backend.app.parsers.cm_parser import MediaReportParseError, infer_lto_generation, parse_cm
from backend.app.parsers.ltfs_xml_parser import SchemaParseError, parse_schema


ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "samples" / "fixtures"


def test_schema_streams_batches_and_preserves_unicode() -> None:
    batches = []
    parsed = parse_schema(FIXTURES / "xm0001l5.schema", batches.append, batch_size=1)

    records = [record for batch in batches for record in batch]
    files = [record for record in records if not record.is_directory]
    directories = [record for record in records if record.is_directory]

    assert parsed.barcode == "XM0001L5"
    assert parsed.volume_uuid == "fixture-volume-0001"
    assert parsed.generation == 4
    assert parsed.partition == "b"
    assert parsed.start_block == 755631
    assert parsed.file_count == 2
    assert parsed.directory_count == 1
    assert files[0].checksum == "ABCDEF0123456789ABCDEF0123456789ABCDEF01"
    assert files[1].path == "资料 2026/报告.final.ZIP"
    assert files[1].size_bytes == 4294967297
    assert files[1].extension == ".zip"
    assert directories[0].path == "资料 2026"


def test_schema_empty_index_is_valid(tmp_path: Path) -> None:
    source = tmp_path / "empty.schema"
    source.write_text(
        "<ltfsindex version=\"2.4.0\"><volumeuuid>v</volumeuuid>"
        "<directory><name>EMPTY</name><contents /></directory></ltfsindex>",
        encoding="utf-8",
    )

    batches = []
    parsed = parse_schema(source, batches.append)

    assert parsed.barcode == "EMPTY"
    assert parsed.file_count == 0
    assert parsed.directory_count == 0
    assert batches == []


def test_schema_rejects_malformed_xml(tmp_path: Path) -> None:
    source = tmp_path / "broken.schema"
    source.write_text("<ltfsindex version=\"2.4.0\"><directory>", encoding="utf-8")

    with pytest.raises(SchemaParseError, match="malformed XML"):
        parse_schema(source, lambda _batch: None)


def test_schema_rejects_unsupported_version(tmp_path: Path) -> None:
    source = tmp_path / "unsupported.schema"
    source.write_text(
        "<ltfsindex version=\"9.9.9\"><directory><name>T</name></directory></ltfsindex>",
        encoding="utf-8",
    )

    with pytest.raises(SchemaParseError, match="unsupported LTFS index version"):
        parse_schema(source, lambda _batch: None)


def test_schema_rejects_file_without_name(tmp_path: Path) -> None:
    source = tmp_path / "missing-name.schema"
    source.write_text(
        "<ltfsindex version=\"2.4.0\"><volumeuuid>v</volumeuuid>"
        "<directory><name>T</name><contents><file><length>1</length></file>"
        "</contents></directory></ltfsindex>",
        encoding="utf-8",
    )
    with pytest.raises(SchemaParseError, match="file.name"):
        parse_schema(source, lambda _batch: None)


def test_cm_parses_binary_units_and_partitions() -> None:
    report = parse_cm(FIXTURES / "xm0001l5.cm")

    assert report.barcode == "XM0001L5"
    assert report.lto_generation == 5
    assert report.load_count == 768
    assert report.total_write_bytes == int(1.58 * 1024**4)
    assert report.partitions[1].used_bytes == int(278.67 * 1024**3)
    assert report.capacity_bytes == report.partitions[0].capacity_bytes + report.partitions[1].capacity_bytes
    assert report.free_bytes == report.capacity_bytes - report.used_bytes


def test_lto_generation_can_be_inferred_from_barcode_or_source_name() -> None:
    assert infer_lto_generation("BK0000L5") == 5
    assert infer_lto_generation("LTFSIndex_Load_BK0000L5_20260820.schema") == 5
    assert infer_lto_generation("BK0017") is None


def test_cm_rejects_invalid_recognized_quantity(tmp_path: Path) -> None:
    source = tmp_path / "bad.cm"
    source.write_text(
        "| Barcode: BAD |\n| Total write: not-a-size |\n", encoding="utf-8"
    )

    with pytest.raises(MediaReportParseError, match="invalid capacity"):
        parse_cm(source)
