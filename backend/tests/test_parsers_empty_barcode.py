from pathlib import Path

from backend.app.parsers.ltfs_xml_parser import parse_schema


def test_schema_can_use_volume_uuid_when_root_barcode_is_empty(tmp_path: Path) -> None:
    source = tmp_path / "empty-barcode.schema"
    source.write_text(
        "<ltfsindex version=\"2.4.0\"><volumeuuid>uuid-only</volumeuuid>"
        "<directory><name /><contents><file><name>one.txt</name>"
        "<length>1</length></file></contents></directory></ltfsindex>",
        encoding="utf-8",
    )
    parsed = parse_schema(source)
    assert parsed.barcode is None
    assert parsed.volume_uuid == "uuid-only"
    assert parsed.file_count == 1
