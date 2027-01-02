"""A file that an archive brings is stored with a type only when the upload of its own kind allows it."""
import hashlib
from types import SimpleNamespace

import pytest

from apps.evidence.models import EvidencePhoto
from apps.tenant_migration.object_import import prepare_import_objects, promote_import_objects
from apps.tenant_migration.unique_values import DEPLOYMENT_GLOBAL_UNIQUE_RULES
from tests.tenant_migration.object_helpers import memory_objects  # noqa: F401
from tests.tenant_migration.test_object_content_types import _import_job, _write_bundle

pytestmark = pytest.mark.django_db(transaction=True)
RUN_BY_A_BROWSER = ("text/html", "TEXT/HTML; charset=utf-8", "image/svg+xml", "application/xhtml+xml",
                    "text/javascript")


@pytest.mark.parametrize("named", RUN_BY_A_BROWSER)
def test_an_archive_naming_a_type_a_browser_runs_is_stored_as_unknown(named, tmp_path, memory_objects):  # noqa: F811
    records = [({"bucket_kind": kind, "source_key": key, "content_type": named}, b"<script>alert(1)</script>")
               for kind, key in (("private", "evidence/1/issue/photo.png"), ("public_image", "space/logo.png"))]
    _write_bundle(tmp_path, records)
    job = _import_job("browser-type")

    prepare_import_objects(SimpleNamespace(root=tmp_path), job)
    assert promote_import_objects(job) == 2

    for record, data in records:
        kind, key = record["bucket_kind"], record["source_key"]
        assert memory_objects["content_types"][kind][key] == "application/octet-stream"
        assert memory_objects[kind][key] == data


def test_each_kind_keeps_only_what_its_own_upload_allows(monkeypatch):
    from apps.tenant_migration import stored_types

    def kind_of(label, **row):
        rule = next(rule for (name, _), rule in stored_types.PRIVATE_KINDS.items() if name == label)
        monkeypatch.setattr(stored_types, "_rows_naming", lambda key: [(SimpleNamespace(**row), rule)])
        return lambda named: stored_types.stored_type("private", "a-key", named)

    photo = kind_of("evidence.EvidencePhoto", evidence_type="issue")
    assert (photo("image/jpeg"), photo("application/pdf"), photo("text/xml")) == ("image/jpeg", "", "")
    assert kind_of("evidence.EvidencePhoto", evidence_type="receipt")("application/pdf") == "application/pdf"
    document = kind_of("machines.MachineDocument")
    assert (document("text/xml"), document("text/html")) == ("text/xml", "")


def test_every_private_file_column_has_its_upload_rule():
    from apps.tenant_migration import stored_types

    listed = {label for label, _ in stored_types.PRIVATE_KINDS}
    assert {label for label, rule in DEPLOYMENT_GLOBAL_UNIQUE_RULES if rule == "field:object_key"} <= listed
    for label, field in stored_types.PRIVATE_KINDS:
        EvidencePhoto._meta.apps.get_model(label)._meta.get_field(field)


def test_the_report_counts_the_files_stored_as_unknown(tmp_path, memory_objects):  # noqa: F811
    records = [({"bucket_kind": "public_image", "source_key": f"space/{name}", "content_type": named}, b"bytes")
               for name, named in (("a.png", "text/html"), ("b.png", "image/png"), ("c", "application/octet-stream"))]
    _write_bundle(tmp_path, records)
    job = _import_job("counted")
    job.materialization_report = {"format_version": 1}
    job.save(update_fields=["materialization_report"])

    prepare_import_objects(SimpleNamespace(root=tmp_path), job)
    assert promote_import_objects(job) == 3

    job.refresh_from_db()
    assert job.materialization_report["files_stored_as_unknown"] == 1
    assert memory_objects["content_types"]["public_image"]["space/b.png"] == "image/png"


def test_a_space_restore_takes_no_browser_type_from_its_archive(tmp_path, memory_objects, monkeypatch):  # noqa: F811
    from apps.backup import space_restore_objects

    path = tmp_path / "file"
    path.write_bytes(b"<script>alert(1)</script>")
    item = {"bucket_kind": "public_image", "key": "space/logo.png", "content_type": "text/html",
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    archive = SimpleNamespace(objects=lambda: [item], object_path=lambda _item: path)
    monkeypatch.setattr(space_restore_objects, "left_out_files", lambda _archive: set())
    monkeypatch.setattr(space_restore_objects, "stored_matches",
                        lambda kind, key, _sha: key in memory_objects[kind])

    assert space_restore_objects.restore_objects(archive, "operation")["objects_restored"] == 1

    assert memory_objects["content_types"]["public_image"]["space/logo.png"] == "application/octet-stream"
