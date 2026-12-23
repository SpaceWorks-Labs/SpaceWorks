"""Line-web-02-r4 F6: the finance detail sends the receipts, the evidence and the pool version its screen reads."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.payments.event_payouts import coordination, downloads
from apps.payments.event_payouts.serializers_responses import FinancePayoutDetail, MemberPayoutDetail


def test_only_the_finance_detail_lists_the_three_fields():
    fields = {"attachments", "eligibility_evidence", "expected_pool_version"}
    assert fields <= set(FinancePayoutDetail().fields)
    assert not fields & set(MemberPayoutDetail().fields)


def test_pool_version_is_none_when_detached_or_unprovided(monkeypatch):
    attached, detached = SimpleNamespace(domain_coordination_state="attached"), SimpleNamespace(domain_coordination_state="detached")
    monkeypatch.setattr(coordination, "_provider", None)
    assert coordination.pool_version(attached) is None
    monkeypatch.setattr(coordination, "_provider", SimpleNamespace(pool_version=lambda *, obligation: 7))
    assert coordination.pool_version(attached) == 7
    assert coordination.pool_version(detached) is None


def _row(**changes):
    values = dict(purpose="reimbursement_receipt", state="attached", expired_at=None, expires_at=None,
                  scan_status="clean", actual_bytes=10, expected_bytes=10, sha256="a" * 64)
    return SimpleNamespace(**{**values, **changes})


@pytest.mark.parametrize("changes, expected", [
    ({}, None), ({"state": "ready", "scan_status": "skipped"}, None),
    ({"state": "uploaded"}, ("asset_not_ready", 409)), ({"scan_status": "pending"}, ("asset_not_ready", 409)),
    ({"state": "expired"}, ("asset_expired", 410)), ({"expires_at": timezone.now() - timedelta(days=1)}, ("asset_expired", 410)),
    ({"purpose": "other"}, ("not_found", 404)),
])
def test_download_rule_is_the_one_the_stream_enforces(changes, expected):
    assert downloads.refusal(_row(**changes), held=False, now=timezone.now()) == expected


def test_a_held_row_past_expiry_stays_downloadable():
    assert downloads.refusal(_row(expires_at=timezone.now() - timedelta(days=1)), held=True, now=timezone.now()) is None


@pytest.mark.django_db(transaction=True)
def test_finance_detail_returns_receipt_evidence_and_pool_version(finance_bundle, monkeypatch):
    from tests.modules.switch_matrix_object_helpers import client_for
    b = finance_bundle
    monkeypatch.setattr(coordination, "_provider", SimpleNamespace(pool_version=lambda *, obligation: 4))
    path = reverse("finance-event-payout-detail", kwargs={"makerspace_id": b.space.pk, "obligation_id": b.obligation.pk})
    response = client_for(b.actor, b.space, False).get(path, HTTP_ORIGIN="http://localhost:5000")
    assert response.status_code == 200, response.content
    body = response.json()
    b.obligation.refresh_from_db()
    assert body["attachments"] == [{"id": b.asset.pk, "generation": 1, "mime": "application/pdf", "bytes": 10,
        "sha256": "a" * 64, "state": "attached", "allowed_actions": ["download"]}]
    assert body["eligibility_evidence"] == b.obligation.eligibility_evidence and body["eligibility_evidence"]
    assert body["expected_pool_version"] == 4
