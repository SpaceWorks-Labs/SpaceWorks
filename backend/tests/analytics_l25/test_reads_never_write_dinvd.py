"""A dashboard GET never creates the singleton connection row: no connection answers the documented 409 (decision 1088)."""
import pytest
from django.urls import reverse

from apps.analytics.models import AnalyticsConnection

from .helpers import client_for, manager, space

pytestmark = pytest.mark.django_db

ROUTES = (
    ("admin-makerspace-analytics-embed", [1], {}, "analytics_not_configured"),
    ("admin-makerspace-grafana-embed", ["dash-uid"], {}, "grafana_not_enabled"),
    ("admin-makerspace-grafana-render", ["dash-uid"], {"width": 800, "height": 600}, "grafana_not_enabled"),
)


@pytest.mark.parametrize("name,args,query,code", ROUTES)
def test_no_connection_answers_typed_404_and_creates_nothing(name, args, query, code):
    makerspace = space()
    before = AnalyticsConnection.objects.count()
    response = client_for(manager(makerspace)).get(reverse(name, args=[makerspace.pk, *args]), query)
    assert response.status_code == 409
    assert response.data["code"] == code
    assert AnalyticsConnection.objects.count() == before
    assert not AnalyticsConnection.objects.filter(makerspace=makerspace).exists()
