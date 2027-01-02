"""An application takes a monthly registration like any other sign-up, refused before anything is written."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.accounts import account_kind_guards
from apps.events import registration_access, services_registration
from apps.events import services_registration_admission as admission
from apps.events.registration_quota import recount_on_reapply
from apps.managed_hosting import extra_quota_counters, extra_quotas


class _PastTheQuota(Exception):
    pass


def _apply(monkeypatch, settings, *, existing, quota):
    settings.PII_ENCRYPTION_ENABLED = False
    event = SimpleNamespace(pk=7, makerspace=object(), makerspace_id=3)
    member = SimpleNamespace(pk=5)
    subject = SimpleNamespace(event_id=7, owner_member_id=5, kind=SimpleNamespace(value="application"), subject_id=None)
    for target, name, value in (
            (admission, "assert_lock_context", Mock()), (admission, "_snapshot", Mock(return_value={})),
            (admission, "get_object_or_404", Mock(return_value=SimpleNamespace(registration_id=None, pk=1))),
            (admission, "_waiver", Mock(side_effect=_PastTheQuota)),
            (account_kind_guards, "require_member_account", Mock()),
            (registration_access, "require_registration_access", Mock()),
            (services_registration, "_existing_registration", Mock(return_value=existing)),
            (extra_quotas, "check_extra_quota", quota)):
        monkeypatch.setattr(target, name, value)
    monkeypatch.setattr(admission, "_require_reusable", Mock())
    admission.create_pending_locked(
        event=event, member=member, selection=SimpleNamespace(values={}), contacts={"email": "a@example.test"},
        prepared=None, subject=subject, locks=SimpleNamespace(event_id=7, account_ids={5}))


def test_an_application_past_the_limit_is_refused_before_the_waiver_or_any_row(monkeypatch, settings):
    quota = Mock(side_effect=extra_quotas.ExtraQuotaReached("event_registrations_monthly", 1))
    with pytest.raises(extra_quotas.ExtraQuotaReached) as refused:
        _apply(monkeypatch, settings, existing=None, quota=quota)
    assert refused.value.status_code == 409
    admission._waiver.assert_not_called()
    assert quota.call_args.kwargs == {"adding": 1}


@pytest.mark.parametrize("this_month,adding", [(True, 0), (False, 1)])
def test_a_reused_row_is_counted_once_a_month(monkeypatch, settings, this_month, adding):
    created = timezone.now() if this_month else extra_quota_counters.month_start() - timedelta(days=1)
    existing = SimpleNamespace(member_id=5, status="cancelled", created_at=created)
    quota = Mock()
    with pytest.raises(_PastTheQuota):
        _apply(monkeypatch, settings, existing=existing, quota=quota)
    assert quota.call_args.kwargs == {"adding": adding}


@pytest.mark.parametrize("this_month,reason,adding,moved", [
    (False, "participant_reapply", 1, ["created_at"]), (True, "participant_reapply", 0, []),
    (False, "staff_cohort_reopen", None, [])])
def test_reapplying_after_a_withdrawal_counts_in_the_new_month(monkeypatch, this_month, reason, adding, moved):
    created = timezone.now() if this_month else extra_quota_counters.month_start() - timedelta(days=1)
    row = SimpleNamespace(created_at=created)
    quota = Mock()
    monkeypatch.setattr(extra_quotas, "check_extra_quota", quota)
    assert recount_on_reapply(SimpleNamespace(makerspace=object()), row, "cancelled", reason) == moved
    assert (row.created_at != created) is bool(moved)
    assert (quota.call_args.kwargs["adding"] if quota.called else None) == adding
