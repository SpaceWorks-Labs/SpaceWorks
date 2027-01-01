from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
from django.contrib import admin, messages
from django.http import Http404

from apps.hosting_requests.admin import HostingRequestAdmin
from apps.hosting_requests.models import HostingRequest
from apps.managed_hosting import billing_notices
from apps.managed_hosting.hosting_type import HOSTED
from apps.operations.cloud_jobs import bounded


def test_control_bulk_decision_skips_a_vanished_request(monkeypatch):
    panel = HostingRequestAdmin(HostingRequest, admin.site)
    message_user = Mock()
    monkeypatch.setattr(panel, "message_user", message_user)
    request = object()
    vanished = SimpleNamespace(space_name="Vanished space", space_label="Vanished space")
    waiting = SimpleNamespace(space_name="Waiting space", space_label="Waiting space")
    decide = Mock(side_effect=[Http404("Internal lookup details"), None])

    panel._decide(request, [vanished, waiting], decide, "Accepted")

    assert decide.call_args_list == [call(vanished), call(waiting)]
    assert message_user.call_args_list == [
        call(request, "Vanished space: Not found.", messages.ERROR),
        call(request, "Accepted 1 hosting request(s).", messages.SUCCESS),
    ]


@pytest.mark.parametrize("invalid_zone", ["No/Such_Zone", "../UTC"])
def test_invoice_sweep_continues_after_invalid_zone_and_uses_hosted_scope(monkeypatch, caplog, invalid_zone):
    monkeypatch.setattr(billing_notices, "plans_enabled", lambda: True)
    monkeypatch.setattr(billing_notices, "hosting_active", lambda: True)
    now = datetime(2026, 1, 2, 2, tzinfo=UTC)
    created = datetime(2025, 12, 1, 2, tzinfo=UTC)
    invalid = SimpleNamespace(pk=11, makerspace_id=1, makerspace=SimpleNamespace(timezone=invalid_zone))
    valid = SimpleNamespace(pk=12, makerspace_id=2, makerspace=SimpleNamespace(timezone="America/New_York"),
                            due_on=date(2026, 1, 2), created_at=created)

    def page(rows, label, **_more):
        sql, params = rows.query.sql_with_params()
        assert label == "hosting_invoice_notices"
        assert '"managed_hosting_spacehostingtype"."hosting_type" = %s' in sql
        assert set(params) == {HOSTED, "open"}
        return [invalid, valid]

    notify = Mock(return_value=object())
    monkeypatch.setattr(bounded, "page", page)
    monkeypatch.setattr(billing_notices, "notify", notify)

    assert billing_notices.sweep(now) == 1
    notify.assert_called_once_with(valid, "due_soon", slot="due:1")
    assert [(record.message, record.makerspace_id) for record in caplog.records] == [
        ("hosting_invoice_timezone_invalid", invalid.makerspace_id),
    ]


def test_invoice_recipients_keep_current_contacts_and_skip_retired_or_merged_shells(monkeypatch):
    contact = {"is_active": True, "access_status": "active", "is_tenant_dump_stub": False,
               "retired_at": None, "merged_into_id": None}
    live = SimpleNamespace(pk=11, **contact)
    retired = SimpleNamespace(pk=12, **{**contact, "retired_at": datetime(2026, 1, 1, tzinfo=UTC)})
    merged = SimpleNamespace(pk=13, **{**contact, "merged_into_id": live.pk})
    no_finance = SimpleNamespace(pk=14, **contact)
    invoice = SimpleNamespace(makerspace_id=8, billing_contact_ids=[11, 12, 13, 14])
    operators = Mock()
    operators.values_list.return_value = [90]
    staff_rows = Mock()
    staff_rows.filter.return_value.values_list.return_value = [80]
    monkeypatch.setattr(billing_notices.User.objects, "filter", Mock(side_effect=[
        operators, [live, retired, merged, no_finance],
    ]))
    monkeypatch.setattr(billing_notices.rbac, "scope_notification_policy", Mock(return_value=staff_rows))
    monkeypatch.setattr(billing_notices.rbac, "can", lambda actor, action, space_id: (
        actor.pk != no_finance.pk and action == billing_notices.rbac.Action.VIEW_FINANCE and space_id == 8
    ))

    assert billing_notices.recipients(invoice) == ({11, 80}, {90})
