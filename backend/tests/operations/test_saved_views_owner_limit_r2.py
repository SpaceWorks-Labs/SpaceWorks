"""line-operations-02-r2 F2: saved views are bounded by default, and the report-view list is paginated in SQL."""
import pytest
from django.conf import settings
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.makerspaces.module_install import install_module
from apps.operations.models import SavedView
from tests.operations.test_saved_report_views import payload as report_payload, setup as report_setup, url as report_url
from tests.operations.test_saved_views import inventory_reader, payload as list_payload, url as list_url
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db


def _fill(space, owner, entity, count, state):
    SavedView.objects.bulk_create(
        SavedView(makerspace=space, owner=owner, entity=entity, name=f"View {index}", state=state)
        for index in range(count))


def test_default_limit_is_two_hundred():
    assert settings.SAVED_VIEWS_PER_OWNER_LIMIT == 200


def test_the_201st_saved_list_view_is_refused_by_default():
    space = make_space("owner-limit-list")
    owner = inventory_reader(space, "owner-limit-list-reader")
    _fill(space, owner, "inventory", 200, {})
    response = authenticated_client(owner).post(list_url(space), list_payload(), format="json")
    assert (response.status_code, response.data["code"]) == (400, "limit_reached")
    assert SavedView.objects.filter(makerspace=space, owner=owner).count() == 200


def test_the_201st_saved_report_view_is_refused_by_default():
    space, owner, client = report_setup("owner-limit-report")
    _fill(space, owner, "report", 200, report_payload()["state"])
    response = client.post(report_url(space), report_payload(), format="json")
    assert (response.status_code, response.data["code"]) == (400, "limit_reached")


def test_limit_is_per_space():
    space, owner, client = report_setup("owner-limit-per-space")
    other = make_space("owner-limit-other-space")
    install_module(other, "membership")
    _fill(other, owner, "report", 200, report_payload()["state"])
    assert client.post(report_url(space), report_payload(), format="json").status_code == 201


def test_report_view_list_query_count_does_not_grow_with_rows():
    space, owner, client = report_setup("owner-limit-queries")
    state = report_payload()["state"]
    _fill(space, owner, "report", 2, state)
    client.get(report_url(space))  # warm per-process caches (module registry, permissions)
    with CaptureQueriesContext(connection) as few:
        small = client.get(report_url(space))
    _fill(space, owner, "report", 28, state)
    with CaptureQueriesContext(connection) as many:
        large = client.get(report_url(space))
    assert (small.status_code, small.data["count"], len(small.data["results"])) == (200, 2, 2)
    assert (large.status_code, large.data["count"], len(large.data["results"])) == (200, 30, 24)
    assert len(many.captured_queries) == len(few.captured_queries)
