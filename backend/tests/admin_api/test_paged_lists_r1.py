"""paged-lists-r1: the paged staff lists filter, search and count server-side, inside the actor's scope."""
import pytest
from django.db.models import QuerySet
from django.test import override_settings
from django.urls import reverse
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from apps.admin_api.machine_service_list_filters import narrow_jobs, wants_counts
from apps.hardware_requests.workflow_errors import RequestValidationError
from apps.machines.models import MachineServiceRequest
from apps.makerspaces import member_card_services as cards
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import MembershipUnit, MemberUnit, StaffUnitScope
from apps.machines.service_workflow import submit
from apps.payments.models import Payment
from tests.encryption.conftest import enabled_encryption
from tests.fixed_roles.helpers import staff_account
from tests.machines.eta_helpers import enable, job, owner, world
from tests.rbac_f6_helpers import community_member
from tests.return_helpers import authenticated_client


def _request(**params):
    return Request(APIRequestFactory().get("/rows", params))


def _sql(**params):
    return str(narrow_jobs(_request(**params), MachineServiceRequest.objects.all()).query)


def test_status_takes_one_or_several_statuses():
    one, several = _sql(status="completed"), _sql(status="pending,completed")
    assert "completed" in one and "pending" not in one
    assert "pending" in several and "completed" in several


def test_search_reaches_title_requester_and_job_number():
    sql = _sql(q="#12")
    assert "UPPER" in sql and "title" in sql and "requester_name" in sql and "username" in sql
    assert '"machines_machineservicerequest"."id" = 12' in sql
    assert '"id" = ' not in _sql(q="#abc")


def test_an_unknown_status_part_is_refused():
    for value in ("bogus", "pending,", "complete"):
        with pytest.raises(RequestValidationError) as error:
            narrow_jobs(_request(status=value), MachineServiceRequest.objects.all())
        assert error.value.code == "invalid_status_filter"
    narrow_jobs(_request(status="pending,completed"), MachineServiceRequest.objects.all())


NAME_LIKE = 'UPPER("machines_machineservicerequest"."requester_name"::text) LIKE'


def test_encrypted_requester_name_never_reaches_sql_search(monkeypatch):
    """paged-lists-r2 F1: with encryption on the column holds an envelope, so the name is not an SQL term."""
    assert NAME_LIKE in _sql(q="gcm")
    monkeypatch.setattr("apps.encryption.search.indexed_candidates", lambda **kwargs: [])
    with override_settings(PII_ENCRYPTION_ENABLED=True, PII_ENCRYPTION_DUAL_READ=False):
        sql = _sql(q="gcm")
    assert NAME_LIKE not in sql and '"title"::text) LIKE' in sql


def test_search_is_bounded():
    with pytest.raises(ValidationError) as error:
        narrow_jobs(_request(q="x" * 201), MachineServiceRequest.objects.all())
    assert "q" in error.value.detail


def test_counts_are_opt_in():
    assert (wants_counts(_request()), wants_counts(_request(counts="true")), wants_counts(_request(counts="0"))) == (
        False, True, False)


def _list(client, space, **params):
    response = client.get(reverse("admin-machine-service-request-list-create", args=[space.pk]), params)
    assert response.status_code == 200, response.data
    return response.data


def _charge(lab, row, status):
    Payment.objects.create(makerspace=lab.space, subject_type=Payment.SubjectType.MACHINE_SERVICE_REQUEST,
                           subject_id=row.pk, amount="10.00", currency="usd", created_by=lab.staff, status=status)


@pytest.mark.django_db
def test_search_status_and_counts_cover_every_page():
    lab = world("paged-r1-jobs", machines=1)
    needle = job(lab, "Needle in the stack")
    fillers = [job(lab, f"Filler {n}") for n in range(29)]
    ready = fillers[:5]
    QuerySet.update(MachineServiceRequest.objects.filter(pk__in=[row.pk for row in ready]), status="completed")  # past the workflow guard
    _charge(lab, ready[0], Payment.Status.PENDING)
    _charge(lab, ready[1], Payment.Status.PENDING)
    _charge(lab, ready[2], Payment.Status.PAID_OFFLINE)
    _charge(lab, ready[3], Payment.Status.CANCELED)  # paged-lists-r2 F2: not owed, so not unpaid
    client = authenticated_client(lab.staff)

    first = _list(client, lab.space)
    assert first["count"] == 30 and needle.pk not in [row["id"] for row in first["results"]]
    assert [row["id"] for row in _list(client, lab.space, q="needle")["results"]] == [needle.pk]
    assert [row["id"] for row in _list(client, lab.space, q=f"#{needle.pk}")["results"]] == [needle.pk]
    assert _list(client, lab.space, status="completed")["count"] == 5
    assert _list(client, lab.space, status="pending,completed")["count"] == 30
    assert "counts" not in first

    counted = _list(client, lab.space, status="completed", counts="true")
    assert counted["count"] == 5
    assert counted["counts"]["statuses"]["pending"] == 25 and counted["counts"]["statuses"]["completed"] == 5
    assert (counted["counts"]["total"], counted["counts"]["unpaid"]) == (30, 2)
    assert _list(client, lab.space, q="filler", counts="true")["counts"]["total"] == 29
    assert _list(client, lab.space, requester=needle.requester_id, counts="true")["counts"]["total"] == 1


@pytest.mark.django_db
def test_filters_and_counts_stay_inside_a_unit_limited_lead_scope():
    lab = world("paged-r1-scope", machines=1, membership=True)
    enable(lab.space, "member_accounts", "membership")
    lab.space.enabled_features = sorted(set(lab.space.enabled_features) | {"membership.units", "membership.unit_scoped_staff"})
    lab.space.save(update_fields=["enabled_features"])
    lead = staff_account(lab.space, "paged-r1-lead", "machine_manager", machine_types=(lab.kind,))
    inside = MemberUnit.objects.create(makerspace=lab.space, code="IN", name="Inside", slug="inside", path="/IN/")
    outside = MemberUnit.objects.create(makerspace=lab.space, code="OUT", name="Outside", slug="outside", path="/OUT/")
    StaffUnitScope.objects.create(makerspace=lab.space, unit=inside,
                                  membership=MakerspaceMembership.staff_tracks.get(makerspace=lab.space, user=lead))
    near, far = community_member(lab.space, "paged-r1-near"), community_member(lab.space, "paged-r1-far")
    MembershipUnit.objects.create(makerspace=lab.space, membership=near, unit=inside)
    MembershipUnit.objects.create(makerspace=lab.space, membership=far, unit=outside)
    mine, theirs = job(lab, "Scoped in", member=near.user), job(lab, "Scoped out", member=far.user)
    _charge(lab, theirs, Payment.Status.PENDING)
    client = authenticated_client(lead)

    assert _list(client, lab.space, q="scoped out")["count"] == 0
    assert _list(client, lab.space, requester=far.user.pk)["count"] == 0
    assert _list(client, lab.space, q=f"#{theirs.pk}")["count"] == 0
    counted = _list(client, lab.space, counts="true")["counts"]
    assert (counted["total"], counted["unpaid"], counted["statuses"]["pending"]) == (1, 0, 1)
    assert [row["id"] for row in _list(client, lab.space, q="scoped")["results"]] == [mine.pk]


@pytest.mark.django_db
def test_encrypted_requester_name_is_found_by_its_typed_name_only():
    """paged-lists-r2 F1: the typed requester name is searched decrypted, never as its envelope text."""
    with enabled_encryption():
        lab = world("paged-r2-enc", machines=1)
        typed = owner("plain-account")
        wanted = submit(lab.queue, typed, member=typed, actor=typed, requester_name="Zebedee Quill",
                        contact_email=typed.email, contact_phone="", title="Laser job")
        other = job(lab, "Other job")
        stored = MachineServiceRequest.objects.filter(pk=wanted.pk).values_list("requester_name", flat=True).get()
        assert stored.startswith("pii:gcm:v1:")  # the column really holds the envelope
        client = authenticated_client(lab.staff)

        assert [row["id"] for row in _list(client, lab.space, q="zebedee")["results"]] == [wanted.pk]
        assert [row["id"] for row in _list(client, lab.space, q="quill")["results"]] == [wanted.pk]
        assert _list(client, lab.space, q="gcm")["count"] == 0
        assert _list(client, lab.space, q="pii")["count"] == 0
        assert _list(client, lab.space, q="other")["results"][0]["id"] == other.pk


def _members(client, space, **params):
    response = client.get(reverse("admin-membership-list-create", args=[space.pk]), params)
    return response


@pytest.mark.django_db
def test_member_list_filters_by_live_card_across_pages():
    lab = world("paged-r1-cards", machines=0, membership=True)
    enable(lab.space, "member_accounts", "membership")
    members = [community_member(lab.space, f"m{n:02d}") for n in range(26)]
    carded = members[-1]  # sorts last by username: page 2 of the unfiltered list
    cards.issue_card(lab.staff, carded)
    revoked = cards.issue_card(lab.staff, members[0])
    cards.revoke_card(lab.staff, revoked, reason="lost")
    client = authenticated_client(lab.staff)

    everyone = _members(client, lab.space).data["count"]
    without = _members(client, lab.space, has_active_card="false")
    assert without.status_code == 200 and without.data["count"] == everyone - 1
    pages = [without.data["results"], _members(client, lab.space, has_active_card="false", page=2).data["results"]]
    assert carded.pk not in [row["id"] for page in pages for row in page]
    assert members[0].pk in [row["id"] for page in pages for row in page]  # a revoked card is no card
    holding = _members(client, lab.space, has_active_card="true").data
    assert [row["id"] for row in holding["results"]] == [carded.pk]
    assert _members(client, lab.space, has_active_card="maybe").status_code == 400


@pytest.mark.django_db
def test_card_filter_needs_the_membership_module():
    lab = world("paged-r1-nocards", machines=0)
    client = authenticated_client(lab.staff)
    assert _members(client, lab.space).status_code == 200
    assert _members(client, lab.space, has_active_card="false").status_code in (403, 404)
