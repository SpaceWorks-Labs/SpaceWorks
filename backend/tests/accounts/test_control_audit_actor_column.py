"""The actor column of the /control/ audit list costs no query per row, and names only what the account shows."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.accounts.models import User
from apps.audit import services as audit
from tests.r2_superadmin_local.helpers import space
from tests.r2_superadmin_local.rcp_control import super_client

pytestmark = pytest.mark.django_db


def _act(lab, username):
    actor = User.objects.create_user(username=username, password="p", email=f"{username}@example.com")
    audit.record(actor, "actor.column_probe", makerspace=lab)
    return actor


def _listing(client):
    with CaptureQueriesContext(connection) as queries:
        response = client.get(reverse("admin:audit_auditlog_changelist"), {"action__exact": "actor.column_probe"})
    assert response.status_code == 200
    return response.content.decode(), len(queries)


def test_more_actors_cost_no_more_queries_and_a_renamed_account_shows_its_new_name():
    lab = space("actor-column-lab")
    _root, client = super_client()
    first = _act(lab, "column-actor-1")
    _listing(client)  # the first visit pays for session and permission caches
    _page, one = _listing(client)
    for number in range(2, 7):
        _act(lab, f"column-actor-{number}")
    page, six = _listing(client)
    assert six == one
    assert "column-actor-6" in page

    # Erasure replaces the account's name; the column has no copy of its own.
    User.objects.filter(pk=first.pk).update(username="deleted_probe")
    page, _count = _listing(client)
    assert "deleted_probe" in page and "column-actor-1<" not in page
