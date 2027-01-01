"""Decision 1461: payout reads and commands require a full session."""
import json

import pytest
from django.urls import resolve, reverse
from rest_framework.renderers import JSONRenderer
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts import rbac
from apps.apiclients.models import ApiClient
from apps.apiclients.models_tokens import PersonalAccessToken
from apps.payments.event_payouts import coordination, payout_workflow
from apps.payments.event_payouts.reason_codes import reason_codes
from tests.accounts.mfa_helpers import enrolled
from tests.accounts.reauth_helpers import session_token
from tests.api_r2.test_person_credentials import _bearer
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import client_for
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes
from tests.payments.event_payouts.conftest import finance_bundle, request_for  # noqa: F401
from tests.payments.event_payouts.test_ledger import ready_payee, record_data

pytestmark = pytest.mark.django_db(transaction=True)

REFUSAL = {"code": "full_session_required", "detail": "Full session required.", "fields": {}}


def _finance_url(bundle, action):
    kwargs = {"makerspace_id": bundle.space.pk}
    if action != "list":
        kwargs["obligation_id"] = bundle.obligation.pk
    return reverse(f"finance-event-payout-{action}", kwargs=kwargs)


def _record_body(bundle, payee):
    return json.loads(JSONRenderer().render(record_data(bundle.obligation, payee, 1000)))


@pytest.mark.parametrize("credential", ["native", "pat", "api-client"])
def test_finance_payout_routes_refuse_non_session_credentials(finance_bundle, credential):
    bundle = finance_bundle
    body = _record_body(bundle, ready_payee(bundle))
    if credential == "native":
        client = client_for(bundle.actor, bundle.space, True)
    elif credential == "pat":
        mfa, _ = enrolled(bundle.actor)
        _, raw = PersonalAccessToken.issue(
            user=bundle.actor, name="Finance integration", scopes=["staff:read", "staff:write"],
            makerspace=bundle.space, days=1,
            mfa_claims={"mfa_source": "verified", "mfa_version": str(mfa.version), "mfa_method": "totp"},
        )
        client = _bearer(raw)
    else:
        # Signed-client admission has no payout route. Exercise the view's refusal with the
        # principal marker set by HMAC middleware, even alongside an otherwise valid session.
        factory = APIRequestFactory()
        api_client = ApiClient(makerspace=bundle.space)
        token = session_token(bundle.actor)

    def call(action):
        path = _finance_url(bundle, action)
        write = action == "record"
        if credential != "api-client":
            if write:
                return client.post(path, body, format="json", HTTP_IDEMPOTENCY_KEY=body["operation_id"])
            return client.get(path)
        request = (factory.post(path, body, format="json", HTTP_IDEMPOTENCY_KEY=body["operation_id"])
                   if write else factory.get(path))
        request.resolver_match = match = resolve(path)
        request.api_client = api_client
        force_authenticate(request, user=bundle.actor, token=token)
        response = match.func(request, **match.kwargs)
        response.render()
        return response

    with no_domain_writes():
        responses = [call(action) for action in ("list", "detail", "record")]
    for response in responses:
        assert (response.status_code, response.data) == (403, REFUSAL)
    assert responses[0].content == responses[1].content == responses[2].content
    assert not bundle.obligation.entries.exists()


def test_finance_browser_retains_exact_payout_list_and_detail(finance_bundle):
    bundle = finance_bundle
    payee = ready_payee(bundle)
    command = record_data(bundle.obligation, payee, 1000)
    result = payout_workflow.record(request=request_for(bundle.actor, command),
                                    obligation_id=bundle.obligation.pk, data=command)
    row = bundle.obligation
    row.refresh_from_db()
    revision = row.current_revision
    entry = row.entries.get(pk=result["entry_id"])
    assert rbac.can(bundle.actor, rbac.Action.VIEW_FINANCE, bundle.space.pk)
    client = client_for(bundle.actor, bundle.space, False)

    summary = {"id": str(row.pk), "version": row.version, "event_id": bundle.event.pk,
               "event_title": bundle.event.title, "currency": "INR", "approved_minor": 150000,
               "effective_paid_minor": 1000, "remaining_minor": 149000, "state": "open",
               "eligibility_status": "eligible", "eligibility_revision": row.eligibility_revision,
               "current_revision_sequence": 1, "coordination_state": "attached",
               "allowed_actions": ["read", "hold", "release_hold", "payee_reveal", "acknowledge_eligibility",
                                   "payee_verify", "payee_request_correction", "close_remainder",
                                   "masked_export", "record", "amend"]}
    detail = {
        **summary,
        "payee": {"id": str(payee.pk), "version": payee.version, "state": "current", "country": "IN",
                  "method": "cash", "template_key": "cash", "template_version": 1,
                  "masked_details": "Routing details hidden", "verified": True, "purge_due_at": None,
                  "correction": None},  # nothing is asked of a verified payee
        "holds": [],
        "eligibility_history": list(row.eligibility_history.values(
            "id", "evidence_revision", "evidence", "status", "reason_code", "acknowledged_by_id", "acknowledged_at",
        )),
        "revisions": [{"id": revision.pk, "sequence": 1, "kind": "decision", "approved_minor": 150000,
                       "reason_code": revision.reason_code, "cancellation_note": "", "decision_summary": bundle.snapshot,
                       "created_at": revision.created_at}],
        "entries": [{"id": entry.pk, "amount_minor": 1000, "currency": "INR", "method": "cash",
                     "reference": "CASH-RECEIPT-1", "paid_at": entry.paid_at, "recorded_at": entry.recorded_at,
                     "recorded_by_id": bundle.actor.pk, "amends_id": None, "is_void": False,
                     "payee_revision_id": payee.pk}],
        "reason_codes": reason_codes(),  # line-web-02-r2 F13: the codes the screens offer
        # line-web-02-r4 F6: what the finance screen reads for receipts, acknowledgement and cancelling.
        # The claim's own receipt is bound to the payout; nothing else is listed.
        "attachments": [{"id": bundle.asset.pk, "generation": 1, "mime": "application/pdf", "bytes": 10,
                         "sha256": "a" * 64, "state": "attached", "allowed_actions": ["download"]}],
        "eligibility_evidence": row.eligibility_evidence,
        "expected_pool_version": coordination.pool_version(row),
    }
    listed = client.get(_finance_url(bundle, "list"))
    assert (listed.status_code, listed.json()) == (200, {"count": 1, "next": None, "previous": None, "results": [summary]})
    shown = client.get(_finance_url(bundle, "detail"))
    assert (shown.status_code, shown.json()) == (200, json.loads(JSONRenderer().render(detail)))


def test_native_owner_cannot_read_their_own_payout(finance_bundle):
    bundle = finance_bundle
    url = reverse("member-event-payout-detail", kwargs={"obligation_id": bundle.obligation.pk})
    client = member_client(bundle.owner, True)
    with no_domain_writes():
        response = client.get(url)
    assert (response.status_code, response.json()) == (403, REFUSAL)
