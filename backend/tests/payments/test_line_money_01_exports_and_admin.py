from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.contrib import admin
from django.http import Http404
from django.test import RequestFactory

from apps.payments.accounting_export import date_window
from apps.payments.admin import MakerspacePaymentSettingsAdmin, PlatformStripeConnectSettingsAdmin
from apps.payments.finance_rows import _ledger_rows, _machine_types, _session_types
from apps.payments.models import MakerspacePaymentSettings, PlatformStripeConnectSettings
from apps.payments.models_ledger_entries import LedgerEntry
from tests.test_subdomain_approval import make_superadmin


def test_journal_window_accepts_the_last_day_with_a_representable_end():
    day = date(9999, 12, 30)
    assert date_window(SimpleNamespace(timezone="UTC"), day, day) == (
        datetime(9999, 12, 30, tzinfo=timezone.utc),
        datetime(9999, 12, 31, tzinfo=timezone.utc),
    )


def test_journal_ledger_scan_handles_the_last_representable_exclusive_end(monkeypatch):
    day = date(9999, 12, 30)
    space = SimpleNamespace(timezone="UTC")
    entry = SimpleNamespace(
        entry_date=day, kind="receipt", domain="general", currency="usd", amount=Decimal("10"),
        machine_type_id=None, event_id=None, event_id_snapshot=None, category="grant", account="cash",
        method="cash", pk=7,
    )
    rows = Mock()
    rows.exclude.return_value.filter.return_value = rows
    rows.filter.return_value = rows
    rows.iterator.return_value = [entry, SimpleNamespace(entry_date=date.max)]
    monkeypatch.setattr(LedgerEntry.objects, "filter", lambda **kwargs: rows)

    line, = _ledger_rows(space, date_window(space, day, day))
    assert (line.at, line.amount, line.row_id) == (datetime(9999, 12, 30, tzinfo=timezone.utc), Decimal("10"), "ledger:7")
    rows.filter.assert_any_call(entry_date__lte=date.max)


def test_finance_machine_classification_looks_up_subjects_in_the_owning_space(monkeypatch):
    from apps.machines.models import MachineServiceRequest, MachineSession

    for model, resolve in ((MachineServiceRequest, _machine_types), (MachineSession, _session_types)):
        rows = Mock()
        rows.values_list.return_value = []
        lookup = Mock(return_value=rows)
        monkeypatch.setattr(model.objects, "filter", lookup)

        assert resolve(7, [42]) == {}
        lookup.assert_called_once_with(makerspace_id=7, pk__in=[42])


@pytest.mark.django_db
@pytest.mark.parametrize("object_id", ["missing", "0"])
@pytest.mark.parametrize("model, model_admin", [
    (MakerspacePaymentSettings, MakerspacePaymentSettingsAdmin),
    (PlatformStripeConnectSettings, PlatformStripeConnectSettingsAdmin),
])
def test_payment_settings_post_for_invalid_admin_object_is_404(model, model_admin, object_id):
    request = RequestFactory().post("/control/")
    request.user = make_superadmin("line-money-control")
    with pytest.raises(Http404):
        model_admin(model, admin.site).changeform_view(request, object_id)
