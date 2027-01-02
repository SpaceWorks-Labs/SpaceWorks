"""paged-lists-r3: the encrypted requester-name search on the staff job list never hides matches silently,
counts its candidate cap inside the reader's scope, and runs once per request."""
import pytest
from django.db.models import QuerySet
from django.test import override_settings
from django.urls import reverse
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from apps.admin_api.machine_service_list_filters import narrow_jobs, search_incomplete
from apps.machines.models import MachineServiceRequest
from apps.machines.service_workflow import submit
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import MembershipUnit, MemberUnit, StaffUnitScope
from tests.encryption.conftest import enabled_encryption
from tests.fixed_roles.helpers import staff_account
from tests.machines.eta_helpers import enable, job, owner, world
from tests.rbac_f6_helpers import community_member
from tests.return_helpers import authenticated_client

ENCRYPTED = {"PII_ENCRYPTION_ENABLED": True, "PII_ENCRYPTION_DUAL_READ": False}


def _request(**params):
    return Request(APIRequestFactory().get("/rows", params))


def _recording(monkeypatch, result):
    """Replace the blind-index lookup with a fake that records its kwargs, then returns or raises ``result``."""
    calls = []

    def fake(**kwargs):
        calls.append(kwargs)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr("apps.encryption.search.indexed_candidates", fake)
    return calls


def test_a_capped_name_search_is_flagged_and_counted_inside_the_scope(monkeypatch):
    """F1: the cap is reported, the lookup is limited to the scoped rows, and a short term is no cap hit."""
    calls = _recording(monkeypatch, ValidationError({"search": "Refine search."}))
    with override_settings(**ENCRYPTED):
        capped = _request(q="zebedee")
        narrow_jobs(capped, MachineServiceRequest.objects.all(), makerspace_id=1)
        assert search_incomplete(capped) is True
        assert calls[0]["base_ids"] is not None
        short = _request(q="ab")
        narrow_jobs(short, MachineServiceRequest.objects.all(), makerspace_id=1)
    assert len(calls) == 1 and search_incomplete(short) is False
    assert search_incomplete(_request()) is False


def test_the_name_match_runs_once_per_request(monkeypatch):
    """F2: the list and both counts of one request share one blind-index lookup."""
    calls = _recording(monkeypatch, [])
    with override_settings(**ENCRYPTED):
        request = _request(q="zebedee", status="pending")
        for by_status in (True, False, True):
            narrow_jobs(request, MachineServiceRequest.objects.all(), by_status=by_status, makerspace_id=1)
    assert len(calls) == 1


def _list(client, space, **params):
    response = client.get(reverse("admin-machine-service-request-list-create", args=[space.pk]), params)
    assert response.status_code == 200, response.data
    return response.data


def _typed(lab, member, title):
    return submit(lab.queue, member, member=member, actor=member, requester_name="Zebedee Quill",
                  contact_email=member.email, contact_phone="", title=title)


@pytest.mark.django_db
def test_the_name_cap_counts_only_jobs_the_lead_can_read(monkeypatch):
    """F1: jobs outside a unit-limited lead's scope no longer push the lead's search over the cap."""
    monkeypatch.setattr("apps.encryption.search.CANDIDATE_LIMIT", 1)
    with enabled_encryption():
        lab = world("paged-r3-scope", machines=1, membership=True)
        enable(lab.space, "member_accounts", "membership")
        lab.space.enabled_features = sorted(
            set(lab.space.enabled_features) | {"membership.units", "membership.unit_scoped_staff"})
        lab.space.save(update_fields=["enabled_features"])
        lead = staff_account(lab.space, "paged-r3-lead", "machine_manager", machine_types=(lab.kind,))
        inside = MemberUnit.objects.create(makerspace=lab.space, code="IN", name="Inside", slug="inside", path="/IN/")
        outside = MemberUnit.objects.create(makerspace=lab.space, code="OUT", name="Outside", slug="outside",
                                            path="/OUT/")
        StaffUnitScope.objects.create(makerspace=lab.space, unit=inside, membership=MakerspaceMembership.staff_tracks.get(
            makerspace=lab.space, user=lead))
        near, far = community_member(lab.space, "paged-r3-near"), community_member(lab.space, "paged-r3-far")
        MembershipUnit.objects.create(makerspace=lab.space, membership=near, unit=inside)
        MembershipUnit.objects.create(makerspace=lab.space, membership=far, unit=outside)
        mine = _typed(lab, near.user, "Scoped in")
        _typed(lab, far.user, "Scoped out")

        led = _list(authenticated_client(lead), lab.space, q="zebedee")
        assert [row["id"] for row in led["results"]] == [mine.pk]
        assert led["search_incomplete"] is False
        assert _list(authenticated_client(lab.staff), lab.space, q="zebedee")["search_incomplete"] is True


@pytest.mark.django_db
def test_counts_with_a_name_search_look_it_up_once_and_see_other_statuses(monkeypatch):
    """F2: one lookup per request, computed over status-free rows so the tab counts still find the match."""
    from apps.encryption import search

    calls, real = [], search.indexed_candidates
    monkeypatch.setattr(search, "indexed_candidates", lambda **kwargs: calls.append(kwargs) or real(**kwargs))
    with enabled_encryption():
        lab = world("paged-r3-once", machines=1)
        wanted = _typed(lab, owner("paged-r3-typed"), "Laser job")
        QuerySet.update(MachineServiceRequest.objects.filter(pk=wanted.pk), status="completed")  # past the workflow guard
        job(lab, "Other job")
        data = _list(authenticated_client(lab.staff), lab.space, q="zebedee", status="pending", counts="true")

    assert len(calls) == 1
    assert data["count"] == 0
    assert (data["counts"]["statuses"]["completed"], data["counts"]["total"]) == (1, 1)
    assert data["search_incomplete"] is False
