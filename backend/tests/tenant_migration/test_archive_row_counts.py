"""An archive whose files hold other rows than its exporter counted is refused (B08-r3 F4). No database."""
import json
from types import SimpleNamespace

import pytest

from apps.tenant_migration import materialization
from apps.tenant_migration.archive_row_counts import require_every_counted_row
from apps.tenant_migration.archive_stream import PORTABLE_DATASETS, PortableArchive
from apps.tenant_migration.insertion_errors import ArchiveFormatError

BOXES = PORTABLE_DATASETS["boxes.Box"].path


def _archive(tmp_path, counts, rows=2):
    file = tmp_path / BOXES
    file.parent.mkdir(parents=True, exist_ok=True)
    # A line break inside a cell is not another row.
    file.write_text("id,name\n" + "".join(f'{number},"Box\n{number}"\n' for number in range(rows)), encoding="utf-8")
    if counts is not None:
        (tmp_path / "migration-manifest.json").write_text(json.dumps({"row_counts": counts}), encoding="utf-8")
    return PortableArchive(tmp_path)


def test_a_complete_archive_passes(tmp_path):
    require_every_counted_row(_archive(tmp_path, {BOXES: 2}))


@pytest.mark.parametrize("counts,words", [
    ({BOXES: 3}, "counted 3, found 2"), ({}, "counted 0, found 2"),
    ({BOXES: 2, PORTABLE_DATASETS["inventory.InventoryProduct"].path: 1}, "counted 1, found 0"),
    ({BOXES: 2, "future/things.csv": 1}, "cannot import these files"), (None, "does not say"),
])
def test_a_difference_is_refused_and_named(tmp_path, counts, words):
    archive = _archive(tmp_path, counts or {})
    if counts is None:
        (tmp_path / "migration-manifest.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ArchiveFormatError, match=words):
        require_every_counted_row(archive)


def test_the_import_checks_the_counts_before_it_writes_anything(tmp_path, monkeypatch, settings):
    settings.PII_ENCRYPTION_ENABLED = True
    _archive(tmp_path, {BOXES: 3})
    monkeypatch.setattr(materialization, "prepare_import_objects", lambda *_args: pytest.fail("the import went on"))
    failed = []
    monkeypatch.setattr(materialization, "handle_materialization_failure", lambda **facts: failed.append(facts))
    with pytest.raises(ArchiveFormatError):
        materialization.materialize_tenant(tmp_path, SimpleNamespace(pk="job"), ())
    assert failed[0]["target"] is None
