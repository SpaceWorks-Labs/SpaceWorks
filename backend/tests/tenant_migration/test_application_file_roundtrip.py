"""Decision 990: an attached application file travels in a tenant dump and resolves after import; a loose one does not."""
import hashlib
from pathlib import Path

import pytest
from django.utils import timezone

from apps.evidence.storage import staging_key
from apps.makerspaces.models import Makerspace, MembershipApplicationFile as File, MembershipRequest
from apps.tenant_migration.materialization import materialize_tenant
from apps.tenant_migration.object_export import capture_tenant_objects
from tests.data_export.portable_helpers import make_space, make_user
from tests.encryption.conftest import enabled_encryption
from tests.tenant_migration.materialization_helpers import portable_import_case
from tests.tenant_migration.object_helpers import encryption_key, memory_objects  # noqa: F401 -- fixtures

pytestmark = pytest.mark.django_db(transaction=True)

BYTES = b"\x89PNG\r\n\x1a\n application file bytes"
SHA = hashlib.sha256(BYTES).hexdigest()


def _file(space, owner, key, **extra):
    return File.objects.create(
        makerspace=space, owner=owner, question_id="doc", expected_bytes=len(BYTES), actual_bytes=len(BYTES),
        declared_mime="image/png", canonical_mime="image/png", sha256=SHA, object_key=key, scan_status="skipped",
        **extra)


def test_attached_file_of_a_retained_application_travels_and_a_loose_one_does_not(memory_objects, monkeypatch, tmp_path):
    with enabled_encryption():
        source_user = make_user("appfile-source")
        target_user = make_user("appfile-target")
        source = make_space("appfile-source")
        state = {}

        def seed(space, user, _request):
            request = MembershipRequest.objects.create(
                makerspace=space, user=user, invite_email=user.email, kind="request", state="revoked")
            state["attached_key"] = f"application-files/{space.pk}/{user.pk}-{'a' * 32}"
            state["loose_key"] = f"application-files/{space.pk}/{user.pk}-{'b' * 32}"
            attached = _file(space, user, state["attached_key"], state="attached", request=request,
                             attached_at=timezone.now())
            _file(space, user, state["loose_key"], state="ready", ready_at=timezone.now(),
                  expires_at=timezone.now())
            return attached

        with portable_import_case(source, source_user, prepare_source=seed) as case:
            case.decide_link(source_user, target_user)
            # The source bucket holds the attached final object, the loose final object and a staged copy.
            for key in (state["attached_key"], state["loose_key"], staging_key(state["attached_key"])):
                memory_objects["private"][key] = BYTES
            downloaded = []

            def download(bucket, key, destination, *, versioned):
                downloaded.append(key)
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(memory_objects["private"][key])
                return {"size": len(BYTES), "sha256": SHA, "version_id": "", "content_type": "image/png"}

            monkeypatch.setattr("apps.tenant_migration.object_export.storage.download_object", download)
            records = capture_tenant_objects(tmp_path, source, {"private": "quiesced", "public_image": "quiesced"})
            # Only the attached file's final object is captured: neither the loose upload nor any staged copy.
            assert [row["source_key"] for row in records] == [state["attached_key"]]
            assert downloaded == [state["attached_key"]]
            for member in Path(tmp_path, "objects").rglob("*"):
                target = Path(case.root) / member.relative_to(tmp_path)
                if member.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(member.read_bytes())
            # Model a target deployment that has never seen these keys.
            File.objects.filter(makerspace=source).delete()
            for key in list(memory_objects["private"]):
                memory_objects["private"].pop(key)
            result = materialize_tenant(case.root, case.job, case.carried)

        target = Makerspace.objects.get(pk=result.target_makerspace_id)
        rows = list(File.objects.filter(makerspace=target))
        assert len(rows) == 1  # the loose upload never arrived
        row = rows[0]
        assert row.state == "attached" and row.sha256 == SHA and row.owner_id == target_user.pk
        assert row.request is not None and row.request.makerspace_id == target.pk and row.request.user_id == target_user.pk
        assert memory_objects["private"][row.object_key] == BYTES  # the bytes resolve at the imported key
        assert not any(key.startswith("staging/") and key.endswith(row.object_key) for key in memory_objects["private"])
        assert not File.objects.filter(object_key=state["loose_key"]).exists()
