"""line-operations-03-r2: paged staff lists, one requester scope for every job path, irreversible 0170."""
from importlib import import_module

import pytest
from django.db.migrations.exceptions import IrreversibleError
from django.urls import reverse
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from apps.accounts.mfa_grace import STRICT_ROUTES
from apps.admin_api.list_options import paginated_response
from apps.admin_api.request_parsing import require_object
from apps.machines.models import MachineUsageEntry
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import MembershipUnit, MemberUnit, StaffUnitScope
from tests.fixed_roles.helpers import staff_account
from tests.machines.eta_helpers import enable, job, world
from tests.rbac_f6_helpers import community_member
from tests.return_helpers import authenticated_client


def test_0170_refuses_to_reverse_before_any_column_shrinks():
    migration = import_module("apps.makerspaces.migrations.0170_encrypt_legacy_integration_secrets")
    last = migration.Migration.operations[-1]
    assert last.reverse_code is migration.refuse_reverse   # reversed first, so the AlterFields never run
    with pytest.raises(IrreversibleError):
        migration.refuse_reverse(None, None)


def test_reset_password_is_a_strict_route():
    assert "admin-user-reset-password" in STRICT_ROUTES


@pytest.mark.parametrize("body", [[], ["a"], "text", 3])
def test_non_object_bodies_are_a_typed_400(body):
    with pytest.raises(ValidationError) as error:
        require_object(body, "non_field_errors")
    assert error.value.get_codes() == {"non_field_errors": ["invalid"]}


def test_paginated_response_is_the_standard_envelope():
    request = Request(APIRequestFactory().get("/rows", {"page": 2}))
    seen = []

    def serialize(page):
        seen.append(len(page))
        return [{"n": n} for n in page]

    body = paginated_response(request, None, list(range(30)), serialize).data
    assert (body["count"], len(body["results"]), seen) == (30, 6, [6])
    assert body["next"] is None and body["previous"]


@pytest.mark.django_db
def test_usage_list_pages_six_hundred_rows():
    lab = world("ops03r2-usage", machines=1)
    machine = lab.machines[0]
    MachineUsageEntry.objects.bulk_create([
        MachineUsageEntry(machine=machine, logged_by=lab.staff, hours=1) for _ in range(600)])
    response = authenticated_client(lab.staff).get(reverse("admin-machine-usage", args=[machine.pk]))
    assert response.status_code == 200, response.data
    assert response.data["count"] == 600 and len(response.data["results"]) == 24 and response.data["next"]


def _ids(value):
    if isinstance(value, dict):
        return ({value["id"]} if "id" in value else set()).union(*(_ids(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_ids(v) for v in value))
    return set()


@pytest.mark.django_db
def test_a_unit_limited_lead_sees_one_job_set_everywhere():
    lab = world("ops03r2-scope", machines=1, membership=True)
    enable(lab.space, "member_accounts", "membership")
    lab.space.enabled_features = sorted(set(lab.space.enabled_features) | {"membership.units", "membership.unit_scoped_staff"})
    lab.space.save(update_fields=["enabled_features"])
    lead = staff_account(lab.space, "ops03r2-lead", "machine_manager", machine_types=(lab.kind,))
    inside = MemberUnit.objects.create(makerspace=lab.space, code="IN", name="Inside", slug="inside", path="/IN/")
    outside = MemberUnit.objects.create(makerspace=lab.space, code="OUT", name="Outside", slug="outside", path="/OUT/")
    StaffUnitScope.objects.create(makerspace=lab.space, unit=inside,
                                  membership=MakerspaceMembership.staff_tracks.get(makerspace=lab.space, user=lead))
    near, far = community_member(lab.space, "ops03r2-near"), community_member(lab.space, "ops03r2-far")
    MembershipUnit.objects.create(makerspace=lab.space, membership=near, unit=inside)
    MembershipUnit.objects.create(makerspace=lab.space, membership=far, unit=outside)
    mine, theirs = job(lab, "In scope", member=near.user), job(lab, "Out of scope", member=far.user)
    client = authenticated_client(lead)

    listed = client.get(reverse("admin-machine-service-request-list-create", args=[lab.space.pk]))
    assert [row["id"] for row in listed.data["results"]] == [mine.pk]
    board = client.get(reverse("admin-machine-job-board", args=[lab.space.pk]), {"machine_type_id": lab.kind.pk})
    assert board.status_code == 200 and theirs.pk not in _ids(board.json())
    assert client.get(reverse("admin-machine-service-request-detail", args=[mine.pk])).status_code == 200
    assert client.get(reverse("admin-machine-service-request-detail", args=[theirs.pk])).status_code == 404
    cancel = client.post(reverse("admin-machine-service-request-cancel", args=[theirs.pk]), {}, format="json")
    assert cancel.status_code == 404
    theirs.refresh_from_db()
    assert theirs.status != "cancelled"
