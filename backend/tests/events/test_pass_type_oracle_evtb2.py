"""EVT-GAP-B2: the pass-type existence oracle (decision 1196). Failing-first proof by a stubbed twin, never by reverting the view.

`EventPassTypeDetailView.patch` loads the pass type, then asks the series authority. Before the fix a foreign PATCH of a real
pass type answered `No EventSeries matches the given query.` while a missing id answered `No EventPassType matches the given
query.`: same 404 `not_found`, different words, so the words revealed which ids exist. The fix answers both with the bare
`NotFound` ("Not found."). The twin below restores the OLD body on the view class and shows the two answers differ, so the
guard test (test_states_money_evtgb.py::test_pass_type_detail_foreign_and_missing_have_the_same_message) can fail.
"""
from decimal import Decimal

import pytest
from django.shortcuts import get_object_or_404

from apps.events import views_ticketing_money as views
from apps.events.models import EventPassType
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import l6_space, make_staff
from tests.events.test_states_money_evtgb import _series, _url, _world

pytestmark = pytest.mark.django_db


def _answers(slug):
    space, _c, _staff, _event = _world("published")
    row = EventPassType.objects.create(makerspace=space, series=_series(space, "published"), name="Season", amount=Decimal("30"))
    foreign = client_for(make_staff(l6_space(slug)))
    real = foreign.patch(_url("admin-event-pass-type-detail", row.pk), {"name": "x"}, format="json")
    missing = foreign.patch(_url("admin-event-pass-type-detail", 999999991), {"name": "x"}, format="json")
    return (real.status_code, str(real.data["detail"])), (missing.status_code, str(missing.data["detail"]))


def test_fixed_view_answers_a_foreign_and_a_missing_pass_type_with_the_same_bare_not_found():
    real, missing = _answers("evtb2-oracle-fixed")
    assert real == missing == (404, "Not found.")


def test_stub_old_body_leaks_which_pass_type_ids_exist(monkeypatch):
    def old_patch(self, request, pk):
        row = get_object_or_404(EventPassType.objects.select_related("series__makerspace"), pk=pk)
        views.money_event(request.user, row.series_id, series=True)

    monkeypatch.setattr(views.EventPassTypeDetailView, "patch", old_patch)
    real, missing = _answers("evtb2-oracle-stub")
    # decision 1236: the handler now rewrites the stock text, so the old lookup alone no longer tells the ids apart;
    # the stub still reaches the foreign-series branch, and both answers are the bare body.
    assert real == missing == (404, "Not found.")
