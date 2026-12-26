"""The date list of a series asks the same number of questions for one date as for many. PostgreSQL."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.events import views_series
from apps.events.models import Event, EventRegistration
from tests.events.test_event_series_collaboration import client_for, make_manager, make_series, make_space
from tests.p2_events.helpers import account, registration


@pytest.mark.django_db
def test_more_dates_cost_no_more_queries_and_the_counts_are_right():
    space = make_space("series-queries")
    actor = make_manager(space, "series-queries-manager")
    series, _created = make_series(space, actor)
    first, second = Event.objects.filter(series=series).order_by("starts_at", "pk")[:2]
    registration(first, account("sq-guest"))
    crew = registration(second, account("sq-crew"))
    EventRegistration.objects.filter(pk=crew.pk).update(is_crew=True)
    client, url = client_for(actor), reverse("admin-event-series-occurrences", args=[series.pk])

    def ask(size):
        with CaptureQueriesContext(connection) as queries:
            response = client.get(url, {"page_size": size})
        assert response.status_code == 200 and len(response.data["results"]) == size
        return len(queries), response.data["results"]

    ask(1)  # fills the caches that outlive a request
    one, _rows = ask(1)
    many, rows = ask(6)
    assert many == one
    assert [row["crew_counts"]["going"] for row in rows[:2]] == [0, 1]
    assert [row["registration_counts"]["registered"] for row in rows[:3]] == [1, 1, 0]


def test_the_page_brings_the_counts_and_the_host_along(monkeypatch):
    """The same promise without a database: the query itself carries them."""
    asked = []

    class Stop(Exception):
        pass

    def page(self, queryset, request, view=None):
        asked.append(queryset)
        raise Stop

    monkeypatch.setattr(views_series, "manageable_series", lambda *args: views_series.EventSeries(pk=4))
    monkeypatch.setattr(views_series._Pagination, "paginate_queryset", page)
    with pytest.raises(Stop):
        views_series.EventSeriesOccurrenceListView().get(type("Request", (), {"user": None})(), 4)
    query = asked[0].query
    assert {"crew_going_count", "crew_attended_count", "registered_count"} <= set(query.annotations)
    assert "makerspace" in query.select_related
