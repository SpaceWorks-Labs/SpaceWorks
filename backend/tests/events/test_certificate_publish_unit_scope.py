"""Decision 2237: a bulk issue never switches event-wide verification on for unit-limited staff."""
from unittest.mock import create_autospec
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.events import event_authority, services_capabilities, unit_scope
from apps.events.certificates import batches
from apps.events.certificates.serializers import BulkIssueSerializer
from apps.makerspaces import member_unit_scope

MEMBER = 1
EVENT = SimpleNamespace(pk=7, makerspace_id=3, makerspace=None, version=1)
SUBJECTS = [{"subject_kind": "registration", "subject_id": MEMBER, "kind": "attendance"}]


def _enqueue(monkeypatch, *, limited, already_on=False, requested=None):
    policy = SimpleNamespace(enabled=already_on, version=0, save=Mock())
    policies = Mock()
    policies.filter.return_value.exists.return_value = already_on
    policies.get_or_create.return_value = (policy, False)
    prepared = SimpleNamespace(account_ids=(), revalidate=None,
                               recipient=lambda kind, pk: SimpleNamespace(member_id=pk))
    monkeypatch.setattr(member_unit_scope, "_is_narrowed", lambda *args: limited)
    monkeypatch.setattr(unit_scope, "allowed_ids", lambda *args: {MEMBER} if limited else None)
    monkeypatch.setattr(event_authority, "get_event", lambda *args, **_more: EVENT)
    monkeypatch.setattr(services_capabilities, "admit_capabilities", create_autospec(services_capabilities.admit_capabilities, return_value=None))
    monkeypatch.setattr(batches, "prepare_issuance", lambda *args, **kwargs: prepared)
    monkeypatch.setattr(batches, "event_command", lambda *args, **kwargs: nullcontext((EVENT, object())))
    for name in ("require_subject", "require_version", "record", "transaction", "CertificateIssueBatchItem"):
        monkeypatch.setattr(batches, name, Mock())
    monkeypatch.setattr(batches, "advance", lambda event: 2)
    monkeypatch.setattr(batches, "EventCertificatePublicationPolicy", SimpleNamespace(objects=policies))
    rows = Mock()
    rows.filter.return_value.first.return_value = None
    monkeypatch.setattr(batches, "CertificateIssueBatch", SimpleNamespace(objects=rows))
    batches.enqueue(EVENT.pk, actor=object(), operation_id="one", expected_version=1,
                    subjects=SUBJECTS, publish_event_details=requested)
    return rows.create.call_args.kwargs["public_verification_enabled"], policy


@pytest.mark.parametrize("requested", [None, True])
def test_space_wide_staff_publish_and_switch_verification_on(monkeypatch, requested):
    published, policy = _enqueue(monkeypatch, limited=False, requested=requested)
    assert published is True and policy.enabled is True and policy.save.called


def test_the_default_issues_without_publishing_for_limited_staff(monkeypatch):
    published, policy = _enqueue(monkeypatch, limited=True)
    assert published is False and policy.enabled is False and not policy.save.called


def test_an_explicit_request_to_switch_it_on_is_refused_for_limited_staff(monkeypatch):
    with pytest.raises(PermissionDenied) as refused:
        _enqueue(monkeypatch, limited=True, requested=True)
    assert refused.value.detail["code"] == "unit_scope_forbids"


def test_limited_staff_publish_where_verification_is_already_on(monkeypatch):
    published, _policy = _enqueue(monkeypatch, limited=True, already_on=True, requested=True)
    assert published is True


def test_an_omitted_choice_stays_omitted():
    serializer = BulkIssueSerializer()
    assert serializer.fields["publish_event_details"].required is False
    data = serializer.to_internal_value({"operation_id": "8f14e45f-ceea-467f-a1f9-6b8c2d3e4a5b",
                                         "expected_version": 1, "all_attended": True, "confirmed_count": 1})
    assert "publish_event_details" not in data
