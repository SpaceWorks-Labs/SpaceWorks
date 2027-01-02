"""Exercise the PostgreSQL backstop through the HTTP and worker entry points."""

from uuid import uuid4

import pytest
from celery import Celery, _state
from celery.contrib.testing.worker import start_worker
from django.db import connection, connections
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.mfa_policy import MFA_METHOD_CLAIM
from apps.encryption.key_events import MakerspaceKeyEventsView
from apps.makerspaces.models import Makerspace
from tests.accounts.account_factories import make_staff
from tests.accounts.mfa_helpers import enrolled
from tests.accounts.reauth_helpers import force_recent_authenticate

from .conftest import PROBE


def _read_without_tenant_filter(box_ids):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT id, current_user::text, row_security_active('boxes_box') "
            "FROM boxes_box WHERE id IN (%s, %s) ORDER BY id",
            box_ids,
        )
        return [list(row) for row in cursor.fetchall()]


@pytest.mark.django_db
def test_tenant_request_reads_only_its_rows_with_the_narrow_role(probe, boxes, monkeypatch):
    local, foreign = boxes
    box_ids = [local.pk, foreign.pk]
    # Both rows must exist before the request or the isolation assertion is vacuous.
    assert [row[0] for row in _read_without_tenant_filter(box_ids)] == sorted(box_ids)
    assert "probe-role" not in probe.failed and "boxes_box" not in probe.failed
    manager = make_staff(local.makerspace, username="ranked-rls-manager")
    mfa, _ = enrolled(manager)
    client = APIClient()
    force_recent_authenticate(client, manager, {
        "mfa_source": "verified", "mfa_version": str(mfa.version), MFA_METHOD_CLAIM: "totp",
    })
    observed = []
    original = MakerspaceKeyEventsView.get_queryset

    def inspect_after_authorization(view):
        queryset = original(view)
        observed.append(_read_without_tenant_filter(box_ids))
        return queryset

    monkeypatch.setattr(MakerspaceKeyEventsView, "get_queryset", inspect_after_authorization)

    def key_events(makerspace_id):
        return client.get(reverse("admin-makerspace-key-events", kwargs={"makerspace_id": makerspace_id}))

    allowed = key_events(local.makerspace_id)
    assert allowed.status_code == 200, allowed.data
    assert allowed.data["results"] == []
    denied = key_events(foreign.makerspace_id)
    assert (denied.status_code, denied.data["code"]) == (404, "not_found")
    unknown_id = Makerspace.objects.order_by("-pk").values_list("pk", flat=True).first() + 1
    missing = key_events(unknown_id)
    assert (missing.status_code, missing.data) == (404, denied.data)
    assert observed == [[[local.pk, PROBE, True]]]


@pytest.mark.django_db(transaction=True)
def test_worker_reads_only_the_addressed_tenants_rows_with_the_narrow_role(probe, boxes, monkeypatch):
    local, foreign = boxes
    box_ids = [local.pk, foreign.pk]
    assert [row[0] for row in _read_without_tenant_filter(box_ids)] == sorted(box_ids)
    assert "probe-role" not in probe.failed and "boxes_box" not in probe.failed
    # start_worker replaces Celery's default and thread-local app for the rest of the process.
    monkeypatch.setattr(_state, "default_app", _state.default_app)
    monkeypatch.setattr(_state, "_task_join_will_block", _state._task_join_will_block)
    monkeypatch.setattr(_state._tls, "current_app", getattr(_state._tls, "current_app", None), raising=False)
    with Celery("ranked-rls", broker="memory://", backend="cache+memory://",
                set_as_current=False, fixups=[]) as app:
        app.conf.update(task_default_queue=f"ranked-rls-{uuid4()}", task_always_eager=False)
        monkeypatch.setattr(app.log, "setup", lambda **kwargs: None)

        @app.task(shared=False, lazy=False)
        def read_boxes(makerspace_id, box_ids):
            try:
                return _read_without_tenant_filter(box_ids)
            finally:
                connections.close_all()

        with start_worker(app, perform_ping_check=False):
            first = read_boxes.delay(local.makerspace_id, box_ids)
            assert first.get(timeout=10) == [[local.pk, PROBE, True]]
            second = read_boxes.delay(makerspace_id=foreign.makerspace_id, box_ids=box_ids)
            assert second.get(timeout=10) == [[foreign.pk, PROBE, True]]
