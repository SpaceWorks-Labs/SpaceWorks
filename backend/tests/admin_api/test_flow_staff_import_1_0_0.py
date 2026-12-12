"""FLOW-STAFF 1.0.0 (decisions 1122/1123, round 3): member import, import review and the register bulk action."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.makerspaces import member_units
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_staff
from tests.admin_api.route_helpers_cx11a_a1 import model, setup
from tests.modules.switch_matrix_object_helpers import client_for

pytestmark = pytest.mark.django_db
PASSWORD = "Flow staff import 19!"


def _url(name, **kwargs):
    return reverse(name, kwargs=kwargs)


def _csv(*emails):
    text = "Name,Email\n" + "".join(f"FSI {e.split('@')[0]},{e}\n" for e in emails)
    return {"file": SimpleUploadedFile("members.csv", text.encode(), content_type="text/csv")}


def _staff_clients(space, tag, *slugs):
    return [client_for(make_staff(space, username=f"fsi-{tag}-{slug}", password=PASSWORD, role_slug=slug,
                                  access_status="active"), space, False) for slug in slugs]


def test_member_import_by_row_state_role_families_and_tenancy():
    space, actor, client, foreign, _members = setup(False)
    preview, apply = (_url(n, makerspace_id=space.pk) for n in ("admin-member-import-preview", "admin-member-import-apply"))
    imported = model("ImportedMember")
    before = imported.objects.count()
    assert client.post(preview, _csv("fsi-new@example.test"), format="multipart").status_code == 200
    assert imported.objects.count() == before  # a preview writes nothing
    first = client.post(apply, _csv("fsi-new@example.test"), format="multipart")
    assert first.status_code == 200, first.data  # a new row
    assert imported.objects.count() == before + 1
    again = client.post(apply, _csv("fsi-new@example.test"), format="multipart")
    assert again.status_code == 200  # the same person again: no second row
    assert imported.objects.count() == before + 1
    assert client.post(preview, _csv("fsi-new@example.test"), format="multipart").status_code == 200  # a known row
    for api in _staff_clients(space, "i", "machine_manager", "inventory_manager"):
        for url in (preview, apply):
            assert api.post(url, _csv("fsi-nope@example.test"), format="multipart").status_code == 403
    for url in (preview, apply):
        assert foreign.post(url, _csv("fsi-nope@example.test"), format="multipart").status_code == 404
    assert not imported.objects.filter(email="fsi-nope@example.test").exists()


def test_import_review_decisions_by_review_state_role_families_and_tenancy():
    space, actor, client, foreign, _members = setup(False)
    unit = member_units.create_unit(actor, space, name="Imports")
    body = {**_csv("fsi-a@example.test", "fsi-b@example.test"), "unit_id": str(unit.pk), "verify": "true"}
    assert client.post(_url("admin-member-import-apply", makerspace_id=space.pk), body,
                       format="multipart").status_code == 200
    rows = list(model("ImportedMemberUnit").objects.filter(makerspace=space, review_status="pending")
                .order_by("imported_id").values_list("imported_id", flat=True))
    assert len(rows) == 2
    approve = lambda pk: _url("admin-member-import-review-approve", makerspace_id=space.pk, imported_id=pk)  # noqa: E731
    reject = lambda pk: _url("admin-member-import-review-reject", makerspace_id=space.pk, imported_id=pk)  # noqa: E731
    for api in _staff_clients(space, "r", "machine_manager", "inventory_manager"):
        assert api.post(approve(rows[0]), format="json").status_code == 403
        assert api.post(reject(rows[1]), format="json").status_code == 403
    assert foreign.post(approve(rows[0]), format="json").status_code == 404
    assert foreign.post(reject(rows[1]), format="json").status_code == 404
    pending = model("ImportedMemberUnit").objects
    assert pending.filter(makerspace=space, review_status="pending").count() == 2
    assert client.post(approve(rows[0]), format="json").status_code == 200  # pending
    assert client.post(reject(rows[1]), format="json").status_code == 200  # pending
    for pk in rows:  # decided rows leave the pending queue: neither decision can be repeated or flipped
        assert client.post(approve(pk), format="json").status_code == 404
        assert client.post(reject(pk), format="json").status_code == 404


def test_register_bulk_by_membership_state_role_families_and_tenancy():
    space, actor, client, foreign, (live, gone) = setup(False)
    MakerspaceMembership.objects.filter(pk=gone.pk).update(status="revoked")
    url = _url("admin-member-register-bulk", makerspace_id=space.pk)
    result = client.post(url, {"action": "issue_cards", "membership_ids": [live.pk, gone.pk, 2147483647]},
                         format="json")
    assert result.status_code == 200, result.data
    by_id = {row["id"]: row for row in result.data}
    assert [by_id[pk]["ok"] for pk in (live.pk, gone.pk, 2147483647)] == [True, False, False]  # active / revoked / unknown
    assert model("MemberCard").objects.filter(membership=live).count() == 1
    assert not model("MemberCard").objects.filter(membership=gone).exists()
    assert client.post(url, {"action": "issue_cards", "membership_ids": [live.pk]}, format="json").data[0]["ok"] is False
    assert client.post(url, {"action": "nonsense", "membership_ids": [live.pk]}, format="json").status_code == 400
    body = {"action": "issue_cards", "membership_ids": [live.pk]}
    for api in _staff_clients(space, "b", "machine_manager", "inventory_manager"):
        assert api.post(url, body, format="json").status_code == 403
    assert foreign.post(url, body, format="json").status_code == 404
