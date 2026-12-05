"""FLOW-STAFF 1.0.0 (decisions 1122/1123, round 3): staff notes, manual extension and pausing a member's term."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_staff
from tests.admin_api.route_helpers_cx11a_a1 import model, setup
from tests.modules.switch_matrix_object_helpers import client_for

pytestmark = pytest.mark.django_db
PASSWORD = "Flow staff terms 19!"


def _url(name, **kwargs):
    return reverse(name, kwargs=kwargs)


def _staff_clients(space, *slugs):
    return [client_for(make_staff(space, username=f"fst-{slug}", password=PASSWORD, role_slug=slug,
                                  access_status="active"), space, False) for slug in slugs]


def _open_term(client, space, membership):
    plan = client.post(_url("admin-membership-plans", makerspace_id=space.pk),
                       {"name": "FST plan", "slug": "fst-plan", "interval": "monthly", "amount": "0.000",
                        "currency": "inr"}, format="json").data["id"]
    term = client.post(_url("admin-membership-terms", pk=membership.pk), {"plan_id": plan}, format="json")
    assert term.status_code == 201, term.data
    return term.data["id"]


def _routes(space, membership):
    return {
        "record": _url("admin-membership-record", pk=membership.pk),
        "extend": _url("admin-membership-extend", pk=membership.pk),
        "pause": _url("admin-membership-pause", makerspace_id=space.pk, pk=membership.pk),
    }


def test_extend_pause_and_record_by_membership_state():
    space, actor, client, foreign, (live, gone) = setup(False)
    live_urls, gone_urls = _routes(space, live), _routes(space, gone)
    resume = {"resume_on": (timezone.localdate() + timedelta(days=10)).isoformat()}
    assert client.post(live_urls["extend"], {"days": 5, "reason": "Goodwill"}, format="json").status_code == 400  # no term
    assert client.post(live_urls["pause"], resume, format="json").status_code == 400  # no term to hold
    _open_term(client, space, live)
    assert client.post(live_urls["extend"], {"days": 5, "reason": "Goodwill"}, format="json").status_code == 200
    assert client.post(live_urls["extend"], {"days": 5}, format="json").status_code == 400  # a reason is required
    assert client.post(live_urls["pause"], resume, format="json").status_code == 201  # active, open term
    assert client.post(live_urls["pause"], resume, format="json").status_code == 400  # already paused
    assert client.delete(live_urls["pause"]).status_code == 200  # resume
    assert client.delete(live_urls["pause"]).status_code == 404  # nothing paused any more
    assert client.put(live_urls["record"], {"staff_notes": "Prefers mornings"}, format="json").status_code == 200
    MakerspaceMembership.objects.filter(pk=gone.pk).update(status="revoked")
    assert client.post(gone_urls["extend"], {"days": 5, "reason": "Goodwill"}, format="json").status_code == 400
    assert client.post(gone_urls["pause"], resume, format="json").status_code == 400  # revoked: nothing to pause
    assert client.put(gone_urls["record"], {"staff_notes": "Left in March"}, format="json").status_code == 200


def test_extend_pause_and_record_role_families_and_tenancy():
    space, actor, client, foreign, (live, _other) = setup(False)
    _open_term(client, space, live)
    urls = _routes(space, live)
    resume = {"resume_on": (timezone.localdate() + timedelta(days=10)).isoformat()}
    calls = [("put", urls["record"], {"staff_notes": "Nope"}),
             ("post", urls["extend"], {"days": 5, "reason": "Nope"}),
             ("post", urls["pause"], resume),
             ("delete", urls["pause"], None)]
    for api in _staff_clients(space, "machine_manager", "inventory_manager"):
        for method, path, body in calls:
            assert getattr(api, method)(path, body, format="json").status_code == 403, (method, path)
    for method, path, body in calls:
        assert getattr(foreign, method)(path, body, format="json").status_code == 404, (method, path)
    assert not model("MembershipFreeze").objects.filter(membership=live).exists()
    assert not model("MembershipRecord").objects.filter(membership=live, staff_notes="Nope").exists()
