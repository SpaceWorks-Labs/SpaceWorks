"""backend-B15: job files (F5) and machine access (F7) follow the member's unit; import (F6), the desk sale
throttle (F12) and unused-versus-foreign makerspace ids (F10)."""
import pytest
from django.http import Http404
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.admin_api.bulk_import_members_apply import apply_members
from apps.admin_api.views_guest_passes import GuestPassDeskSaleView
from apps.admin_api.views_machine_service_files import _manageable_file
from apps.machines.access_grants_services import bulk_grant
from apps.machines.models import MachineAccessGrant, ServiceRequestFile
from apps.makerspaces.models import ImportedMember, MakerspaceMembership
from apps.makerspaces.models_member_units import ImportedMemberUnit, MembershipUnit, MemberUnit, StaffUnitScope
from tests.fixed_roles.helpers import staff_account
from tests.machines.eta_helpers import enable, job, world
from tests.rbac_f6_helpers import community_member
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def _lab(slug):
    lab = world(slug, machines=1, membership=True)
    enable(lab.space, "member_accounts", "membership")
    lab.space.enabled_features = sorted(set(lab.space.enabled_features)
                                        | {"membership.units", "membership.unit_scoped_staff", "membership.import"})
    lab.space.save(update_fields=["enabled_features"])
    lab.lead = staff_account(lab.space, f"{slug}-lead", "machine_manager", machine_types=(lab.kind,))
    lab.inside, lab.outside = (MemberUnit.objects.create(
        makerspace=lab.space, code=code, name=code, slug=code.lower(), path=f"/{code}/") for code in ("IN", "OUT"))
    StaffUnitScope.objects.create(makerspace=lab.space, unit=lab.inside,
                                  membership=MakerspaceMembership.staff_tracks.get(makerspace=lab.space, user=lab.lead))
    lab.near, lab.far = community_member(lab.space, f"{slug}-near"), community_member(lab.space, f"{slug}-far")
    MembershipUnit.objects.create(makerspace=lab.space, membership=lab.near, unit=lab.inside)
    MembershipUnit.objects.create(makerspace=lab.space, membership=lab.far, unit=lab.outside)
    return lab


def _file(lab, row, owner, name):
    return ServiceRequestFile.objects.create(
        makerspace=lab.space, service_request=row, machine=None if row else lab.machines[0], kind="attachment",
        object_key=f"b15/{lab.space.pk}/{name}", owner_user_id=owner.pk,
        attached_at=timezone.now() if row else None)


def test_job_files_follow_the_requester_and_the_uploader():
    lab = _lab("b15-files")
    mine = _file(lab, job(lab, "In", member=lab.near.user), lab.near.user, "mine")
    theirs = _file(lab, job(lab, "Out", member=lab.far.user), lab.far.user, "theirs")
    staged = _file(lab, None, lab.far.user, "staged")
    client = authenticated_client(lab.lead)
    assert client.get(reverse("admin-machine-service-file-url", args=[theirs.pk])).status_code == 404
    assert client.delete(reverse("admin-machine-service-file-detail", args=[staged.pk])).status_code == 404
    assert ServiceRequestFile.objects.filter(pk__in=[theirs.pk, staged.pk]).count() == 2
    assert _manageable_file(lab.lead, mine.pk, attached=True).pk == mine.pk
    with pytest.raises(Http404):
        _manageable_file(lab.lead, theirs.pk, attached=True)
    assert _manageable_file(lab.staff, theirs.pk, attached=True).pk == theirs.pk


def test_machine_access_list_and_revoke_are_limited_to_the_unit():
    lab = _lab("b15-access")
    bulk_grant(lab.staff, lab.space, [lab.near.user, lab.far.user], machine=lab.machines[0],
               machine_type=None, expires_at=None, note="")
    far = MachineAccessGrant.objects.get(member=lab.far.user)
    client = authenticated_client(lab.lead)
    listed = client.get(reverse("admin-machine-access", args=[lab.space.pk])).json()
    assert listed["count"] == 1
    revoke = reverse("admin-machine-access-revoke", args=[far.pk])
    assert client.post(revoke, {"reason": "x"}, format="json").status_code == 404
    far.refresh_from_db()
    assert far.revoked_at is None
    boss = authenticated_client(lab.staff)
    assert boss.get(reverse("admin-machine-access", args=[lab.space.pk])).json()["count"] == 2


def test_a_unit_limited_importer_names_a_unit_and_never_overwrites_another_units_row():
    lab = _lab("b15-import")
    lead = staff_account(lab.space, "b15-import-lead2", "space_manager")
    StaffUnitScope.objects.create(makerspace=lab.space, unit=lab.inside,
                                  membership=MakerspaceMembership.staff_tracks.get(makerspace=lab.space, user=lead))
    row = ImportedMember.objects.create(makerspace=lab.space, email="far@example.test", name="Original",
                                        status=ImportedMember.Status.RECORD_ONLY)
    ImportedMemberUnit.objects.create(makerspace=lab.space, imported=row, unit=lab.outside)
    mapping = {"email": "email", "name": "name"}
    rows = [{"email": "far@example.test", "name": "Changed"}]
    with pytest.raises(PermissionDenied):
        apply_members(lead, lab.space, rows, mapping)
    _batch, results = apply_members(lead, lab.space, rows, mapping, unit_id=lab.inside.pk)
    row.refresh_from_db()
    assert (results[0]["action"], row.name) == ("skip", "Original")


def test_the_desk_sale_shares_the_people_lookup_budget():
    assert GuestPassDeskSaleView.throttle_scope == "member_card_resolve" and GuestPassDeskSaleView.throttle_classes


@pytest.mark.parametrize("name,method", [
    ("inventory-import-preview", "post"), ("admin-categories", "get"), ("admin-machines", "post"),
    ("admin-makerspace-archive-requests", "get"),
])
def test_a_foreign_space_answers_like_an_unused_id(name, method):
    lab, other = _lab("b15-oracle-a"), _lab("b15-oracle-b")
    client = authenticated_client(lab.lead)
    foreign, unused = (getattr(client, method)(reverse(name, args=[pk]), {}, format="json")
                       for pk in (other.space.pk, 999999))
    assert foreign.status_code == unused.status_code == 404
    assert foreign.json() == unused.json()


def test_role_assignment_and_email_logs_refuse_another_units_member():
    lab = _lab("b15-roles")
    lead = staff_account(lab.space, "b15-roles-lead2", "space_manager")
    StaffUnitScope.objects.create(makerspace=lab.space, unit=lab.inside,
                                  membership=MakerspaceMembership.staff_tracks.get(makerspace=lab.space, user=lead))
    client = authenticated_client(lead)
    assign = reverse("admin-membership-role-assign", args=[lab.space.pk, lab.far.pk])
    assert client.patch(assign, {"role_id": lab.far.assigned_role_id}, format="json").status_code == 404
    logs = client.get(reverse("admin-email-logs", args=[lab.space.pk]))
    assert logs.status_code == 403 and logs.json()["code"] == "unit_scope_forbids"
