"""One real file of each kind moves with its row; an upload given up half way moves neither. Needs PostgreSQL and MinIO."""
import json

import pytest
from django.apps import apps

from apps.events.certificates.library_models import EventCertificateLibraryArtwork, EventCertificateLibraryRevision
from apps.makerspaces.models import Makerspace
from apps.tenant_migration import object_storage
from apps.tenant_migration.insertion_errors import ArchiveFormatError
from apps.tenant_migration.materialization import materialize_tenant
from apps.tenant_migration.models import TenantImportJob
from apps.tenant_migration.object_export import capture_tenant_objects
from apps.tenant_migration.object_fields import OBJECT_FIELDS
from apps.tenant_migration.tenant_dump_source_projection import project_makerspace_source
from tests.backup.test_space_restore_flow import _backup, restore_keys  # noqa: F401 - fixture
from tests.data_export.portable_helpers import make_space, make_user
from tests.encryption.conftest import enabled_encryption
from tests.tenant_migration.file_kinds import read, seed
from tests.tenant_migration.materialization_helpers import portable_import_case
from tests.tenant_migration.test_move_with_uploads_walk import _move

pytestmark = pytest.mark.django_db(transaction=True)
MODES = {"private": "quiesced", "public_image": "quiesced"}
LABELS = {"maintenance.IssuePhoto": "issue__makerspace", "shop.ShopProduct": "makerspace",
          "makerspaces.MemberCard": "makerspace", "events.EventIdCard": "makerspace",
          "events.EventCertificateLibraryArtwork": "template__makerspace"}


def _case(slug):
    user, source = make_user(f"{slug}-mover"), make_space(slug)

    def prepare(space, person, _request):
        return seed(space, person, space.events.get().registrations.get())

    return user, source, portable_import_case(source, user, prepare_source=prepare)


def _file_of(label, space):
    """The file the one moved row names; `.get()` also proves that no given-up upload moved."""
    row = apps.get_model(label)._base_manager.get(**{LABELS[label]: space})
    (column,) = [field.attname for field in row._meta.concrete_fields if field.name in OBJECT_FIELDS]
    return getattr(row, column)


def test_each_file_arrives_under_the_key_its_row_names(restore_keys):  # noqa: F811
    with enabled_encryption():
        user, source, opened = _case("file-kinds")
        with opened as case:
            keys, given_up = case.source_data
            case.decide_walk_in(user)
            target = _move(case, source, "file-kinds-moved")  # includes the cutover check of every file
            report = case.job.materialization_report
        for label, (kind, key) in keys.items():
            assert read(kind, _file_of(label, target)) == f"bytes of {key}".encode(), label
        # The export leaves the given-up upload out already, so the import never sees a row to drop.
        assert report["imported"]["events.EventCertificateLibraryArtwork"] == 1
        revision = EventCertificateLibraryRevision.objects.get(template__makerspace=target)
        assert revision.artwork.object_key == _file_of("events.EventCertificateLibraryArtwork", target)
        assert not EventCertificateLibraryArtwork.objects.filter(template__makerspace=target, object_key=given_up)


def test_an_export_without_such_a_file_is_refused_whole(restore_keys):  # noqa: F811
    with enabled_encryption():
        user, source, opened = _case("file-kinds-old")
        with opened as case:
            keys, _given_up = case.source_data
            case.decide_walk_in(user)
            capture_tenant_objects(case.root, source, MODES)
            manifest = case.root / "objects" / "manifest.jsonl"
            lines = [line for line in manifest.read_text(encoding="utf-8").splitlines()
                     if json.loads(line)["source_key"] != keys["maintenance.IssuePhoto"][1]]
            manifest.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
            case.release_non_regenerable_identities()
            # A real run is claimed before it stages a file; only a claimed run clears away what it staged.
            TenantImportJob.objects.filter(pk=case.job.pk).update(status=TenantImportJob.Status.MATERIALIZING)
            with pytest.raises(ArchiveFormatError, match="Make a new export on the old server"):
                materialize_tenant(case.root, case.job, case.carried, batch_size=2,
                                   target_identity={"name": "Old", "slug": "file-kinds-half"})
            assert not Makerspace.objects.filter(slug="file-kinds-half").exists()
            assert object_storage.list_staging_keys(case.job.pk) == set()
            assert TenantImportJob.objects.get(pk=case.job.pk).status == TenantImportJob.Status.FAILED


def test_the_server_dump_names_only_files_it_holds(restore_keys, tmp_path):  # noqa: F811
    with enabled_encryption():
        _user, source, opened = _case("file-kinds-dump")
        with opened as case:
            keys, given_up = case.source_data
            held = {record["source_key"] for record in capture_tenant_objects(tmp_path, source, MODES)}
            rows = project_makerspace_source(source.pk).rows
    named = {row[name] for values in rows.values() for row in values for name in OBJECT_FIELDS if row.get(name)}
    assert {key for _kind, key in keys.values()} <= named <= held
    assert given_up not in named


def test_a_backup_and_its_restore_go_on_beside_an_upload_given_up(restore_keys):  # noqa: F811
    from apps.accounts.models import User
    from apps.backup import space_restore_runner as runner, space_restore_services as services
    from apps.backup.lost_files import files_missing

    with enabled_encryption():
        root = User.objects.create_superuser("file-kinds-root", email="root@file-kinds.test", password="x" * 20)
        _user, source, opened = _case("file-kinds-backup")
        with opened as case:
            keys, given_up = case.source_data
            archive = _backup(source, root)
            assert files_missing(archive.manifest) == 0, archive.manifest["storage"]
            operation = services.request_restore(root, source, archive)
            assert runner.run_preview(operation.pk).stage == "preview_ready"
            operation.refresh_from_db()
            assert operation.preview["blocked"] is False
            services.confirm_restore(root, operation, source.slug)
            for kind, key in keys.values():
                object_storage.delete_object(kind, key)
            done = runner.run_apply(operation.pk)
            assert done.stage == "completed", (done.error_code, done.error_detail)
        for kind, key in keys.values():
            assert read(kind, key) == f"bytes of {key}".encode()
        assert EventCertificateLibraryArtwork.objects.get(object_key=given_up).promoted_at is None
