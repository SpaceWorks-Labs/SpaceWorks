"""unit-scope-3 F9 (decisions 2204, 2242): an event's budget is the space's money, not one unit's."""
from types import SimpleNamespace as NS

import pytest
from django.http import Http404

from apps.payments import views_finance
from tests.admin_api.unit_scope_3_support import ACTOR, SPACE


def test_setting_an_event_budget_asks_for_the_whole_space(monkeypatch):
    request = NS(user=ACTOR, query_params={}, data={})
    asked = []
    monkeypatch.setattr(views_finance, "space_finance", lambda *args, **kwargs: asked.append(args) or (
        SPACE, NS(may_record=lambda domain: True)))

    def no_event(space, event_id):
        raise Http404
    monkeypatch.setattr(views_finance, "_event", no_event)
    with pytest.raises(Http404):  # the event is read only after the whole-space gate
        views_finance.EventBudgetView().put(request, 7, 1)
    assert asked == [(request, 7)]
