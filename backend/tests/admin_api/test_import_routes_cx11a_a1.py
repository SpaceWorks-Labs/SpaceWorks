"""A1 import POSTs: uploaded file and a real sheet preview fingerprint, no authority mocks."""
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from tests.admin_api.route_helpers_cx11a_a1 import Command, cycle, model, setup, snapshot, success
from tests.admin_api.test_sheet_import_views import URL, google

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]

PARAMETERS = [(method, source, switch) for method in ("preview", "apply") for source in ("file", "google_sheet")
              for switch in (("membership", "member_accounts", "membership.import", "membership.import_sheets")
                             if source == "google_sheet" else ("membership", "member_accounts", "membership.import"))]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation,source,switch", PARAMETERS)
def test_member_import_routes_keep_real_batch_and_refuse_off_before_fetch_or_write(google, native, operation, source, switch):
    world = setup(native)
    space, actor, client, _, _ = world
    retained = model("ImportedMember").objects.create(makerspace=space, name="Retained source row",
        email="a1-retained-import@example.test", status="record_only")
    retained_values = model("ImportedMember").objects.filter(pk=retained.pk).values().get()
    commands = []
    for i in range(2):
        text = f"Name,Email\nA1 import {i},a1-import-{i}@example.test\n"
        fingerprint = None
        if source == "google_sheet":
            google["body"] = text.encode()
            def preview_inspect(response):
                assert response.data["counts"] == {"create": 1, "update": 0, "skip": 0}
                assert response.data["source"] == "google_sheet"
                assert len(response.data["sheet_sha256"]) == 64
            preview = Command("admin-member-import-preview", "post", {"makerspace_id": space.pk},
                {"source": source, "url": URL}, preview_inspect, request_format="multipart")
            before = snapshot(space)
            response = success(preview, client, actor, space)
            assert snapshot(space) == before
            fingerprint = response.data["sheet_sha256"]

        def body(text=text, fingerprint=fingerprint):
            if source == "google_sheet":
                google["body"] = text.encode()
                return {"source": source, "url": URL, "sheet_sha256": fingerprint}
            return {"file": SimpleUploadedFile("members.csv", text.encode(), content_type="text/csv")}

        def inspect(response, i=i):
            data = response.data
            if operation == "preview":
                assert data["counts"] == {"create": 1, "update": 0, "skip": 0}
                assert (data["total_rows"], data["rows"][0]["data"]["email"]) == (
                    1, f"a1-import-{i}@example.test")
                assert model("MembershipImportBatch").objects.filter(makerspace=space).count() == 0
            else:
                assert data["counts"] == {"created": 1, "updated": 0, "skipped": 0, "invited": 1, "record_only": 0}
                imported = model("ImportedMember").objects.get(batch_id=data["batch_id"])
                assert (imported.email, imported.name, imported.status, imported.membership_id) == (
                    f"a1-import-{i}@example.test", f"A1 import {i}", "invited", None)
                assert (imported.invitation.user_id, imported.invitation.invite_email,
                        imported.invitation.state) == (None, imported.email, "invited")
                from apps.audit.models import AuditLog
                assert AuditLog.objects.get(action="membership.imported", target_id=str(data["batch_id"])).meta == {
                    "batch_id": data["batch_id"], "created": 1, "updated": 0, "skipped": 0,
                    "invited": 1, "record_only": 0, "source": source}
            assert model("ImportedMember").objects.filter(pk=retained.pk).values().get() == retained_values
        commands.append(Command("admin-member-import-" + operation, "post", {"makerspace_id": space.pk},
            body, inspect, audit="membership.imported" if operation == "apply" else "", request_format="multipart"))
    calls = []
    def off_inspect(response):
        # The first off observation records the count; the fresh request must not fetch either.
        calls.append(google["calls"])
        assert len(set(calls)) == 1
    # SQL guards cover every off request; a transport spy also rejects external reads while off.
    original_fetch = google["calls"]
    cycle(world, native, switch, commands, off_inspect=off_inspect)
    assert len(calls) == 2
    # Two enabled HTTP calls only. No sheet fetch for either foreign/no-standing probe.
    assert google["calls"] - original_fetch == (2 if source == "google_sheet" else 0)
