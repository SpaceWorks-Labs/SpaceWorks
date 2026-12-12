"""MONEY-FINISH (decision 1233; contract 733/1204): staff routes answer by STANDING, never by existence.

Per cell, against REAL objects (`mfn_cells`): signed out 401; staff WITH standing but without the action 403
`permission_denied`; a plain member (no staff standing) and the other space's staff get a 404 byte-identical to a missing id;
the home manager's own answer is not a 404 (rule 1215), so the equality proves concealment. Refusals write nothing."""
from types import SimpleNamespace

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.inventory import public_image_storage as images
from apps.payments.models import Donation, DonationPledge, Payment, Sponsor
from tests.l18_local.helpers import client
from tests.payments.mfn_cells import CELLS, NOBODY, ROUTE, same as _same, world

pytestmark = pytest.mark.django_db


def _call(user, method, url, body):
    api = client(user) if user is not None else APIClient()
    return getattr(api, method)(url, body, format="json") if body is not None else getattr(api, method)(url)


def _state(space):
    return (AuditLog.objects.filter(makerspace=space).count(), Payment.objects.filter(makerspace=space).count(),
            Donation.objects.filter(makerspace=space).count(), Sponsor.objects.filter(makerspace=space).count(),
            list(DonationPledge.objects.filter(makerspace=space).values_list("pk", "status")))


@pytest.fixture(autouse=True)
def _storage(monkeypatch):
    monkeypatch.setattr(images, "presigned_upload", lambda *a, **k: {"url": "https://upload.example.test", "fields": {}})



@pytest.mark.parametrize("name", sorted(CELLS))
def test_money_cell_answers_by_standing_with_a_real_home_object(name):
    cell = CELLS[name]
    a, b = world("mfn-a"), world("mfn-b")
    home, foreign = cell.make(a), cell.make(b)
    body = cell.body(a) if callable(cell.body) else cell.body
    url = lambda pk: reverse(ROUTE[name], kwargs={"makerspace_id": a.space.pk, "pk": pk})  # noqa: E731
    before = (_state(a.space), _state(b.space))
    missing = _call(a.manager, cell.method, url(NOBODY), body)
    assert missing.status_code == 404

    assert _call(None, cell.method, url(home), body).status_code == 401
    desk = _call(a.desk, cell.method, url(home), body)
    assert (desk.status_code, desk.json()["code"]) == (403, "permission_denied")
    for outsider in (a.donor, b.manager, b.desk, b.donor):
        gone = _call(outsider, cell.method, url(NOBODY), body)
        assert gone.status_code == 404
        _same(_call(outsider, cell.method, url(home), body), gone)
    assert (home, foreign) and _call(a.manager, cell.method, url(foreign), body).status_code == 404
    _same(_call(a.manager, cell.method, url(foreign), body), missing)
    assert (_state(a.space), _state(b.space)) == before, "a refused call wrote something"

    assert _call(a.manager, cell.method, url(home), body).status_code == cell.ok  # the home control, last


def test_a_plain_member_is_refused_staff_listings_exactly_like_a_missing_space():
    a = world("mfn-list-a")
    ghost = SimpleNamespace(pk=NOBODY)
    for tail in ("/donations", "/donations/settings", "/donations/campaigns", "/sponsors", "/sponsors/tiers",
                 "/sponsors/perks"):
        real = _call(a.donor, "get", f"/api/v1/admin/makerspace/{a.space.pk}{tail}", None)
        none = _call(a.donor, "get", f"/api/v1/admin/makerspace/{ghost.pk}{tail}", None)
        assert real.status_code == 404, tail
        _same(real, none)
        assert _call(a.desk, "get", f"/api/v1/admin/makerspace/{a.space.pk}{tail}", None).status_code == 403, tail
        assert _call(a.manager, "get", f"/api/v1/admin/makerspace/{a.space.pk}{tail}", None).status_code == 200, tail
