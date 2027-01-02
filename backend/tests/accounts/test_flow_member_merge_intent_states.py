"""FLOW-MEMBER (decision 1133): every account-merge step, driven with the intent in every state.

Exact contract (account_merge_proofs / account_merge): prove, resend and confirm on a consumed, cancelled or expired
intent answer 410 `proof_expired` and move nothing; cancel is idempotent (200, state unchanged); confirm of a started
intent is 410 `proof_expired`, of a proved one with a wrong preview hash 409 `preview_stale`; resend of a proved intent is
410 (only a started intent re-sends); a foreign account gets 404 and anonymous gets 401 (JWT-only auth).
"""
import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.models_account_merge import AccountMergeIntent
from tests.accounts.merge_helpers import (  # noqa: F401 -- fixtures
    client_for, codes_to, confirm, converted, keys_and_clean_cache, outbox, person, proved_by_codes, start, url,
)

pytestmark = pytest.mark.django_db

STEPS = ("prove", "resend", "cancel", "confirm")
BODY = {"prove": {"survivor_code": "000000", "source_code": "000000"}, "resend": None, "cancel": None,
        "confirm": {"preview_sha256": "0" * 64}}


def _intent_in(state, outbox, tag):
    survivor, source = person(f"fm-{tag}-s"), converted(f"fm-{tag}-src")
    client = client_for(survivor)
    if state == "started":
        intent = start(client, source.username).data["intent_id"]
    elif state == "proved":
        intent = proved_by_codes(client, outbox, survivor, source.email, source.username)
    elif state == "consumed":
        intent = proved_by_codes(client, outbox, survivor, source.email, source.username)
        assert confirm(client, intent)[1].status_code == 200
    else:
        intent = start(client, source.username).data["intent_id"]
        if state == "cancelled":
            assert client.post(url(intent, "cancel")).data["state"] == "cancelled"
        else:
            AccountMergeIntent.objects.filter(pk=intent).update(
                state="expired", expires_at=timezone.now() - timezone.timedelta(seconds=1))
    return survivor, source, client, intent


def _code(response):
    return str(response.data.get("code"))


@pytest.mark.parametrize("state", ["consumed", "cancelled", "expired"])
@pytest.mark.parametrize("step", ["prove", "resend", "confirm"])
def test_terminal_intent_answers_410_proof_expired_and_moves_nothing(outbox, state, step):
    _survivor, source, client, intent = _intent_in(state, outbox, f"{state}-{step}")
    merged_before = User.objects.get(pk=source.pk).merged_into_id
    response = client.post(url(intent, step), BODY[step], format="json")
    assert response.status_code == 410 and _code(response) == "proof_expired", (state, step, response.data)
    assert User.objects.get(pk=source.pk).merged_into_id == merged_before


@pytest.mark.parametrize("state", ["consumed", "cancelled", "expired"])
def test_cancel_of_a_terminal_intent_is_idempotent(outbox, state):
    _survivor, _source, client, intent = _intent_in(state, outbox, f"{state}-cancel")
    response = client.post(url(intent, "cancel"))
    assert response.status_code == 200 and response.data["state"] == state


def test_started_intent_cannot_be_confirmed_but_can_resend_and_cancel(outbox):
    _survivor, source, client, intent = _intent_in("started", outbox, "started-a")
    refused = client.post(url(intent, "confirm"), BODY["confirm"], format="json")
    assert refused.status_code == 410 and _code(refused) == "proof_expired"
    assert User.objects.get(pk=source.pk).merged_into_id is None
    assert client.post(url(intent, "resend")).status_code == 200
    assert client.post(url(intent, "cancel")).data["state"] == "cancelled"


def test_proved_intent_contract(outbox):
    _survivor, source, client, intent = _intent_in("proved", outbox, "proved-a")
    stale = client.post(url(intent, "confirm"), BODY["confirm"], format="json")
    assert stale.status_code == 409 and _code(stale) == "preview_stale"
    resend = client.post(url(intent, "resend"))
    assert resend.status_code == 410 and _code(resend) == "proof_expired"  # only a started intent re-sends
    assert User.objects.get(pk=source.pk).merged_into_id is None
    assert client.post(url(intent, "cancel")).data["state"] == "cancelled"


@pytest.mark.parametrize("state", ["started", "proved"])
@pytest.mark.parametrize("step", STEPS)
def test_foreign_account_gets_404_and_anonymous_gets_401(outbox, state, step):
    from rest_framework.test import APIClient
    _survivor, source, _client, intent = _intent_in(state, outbox, f"{state}-{step}-ten")
    stranger = client_for(person(f"fm-{state}-{step}-stranger"))
    assert stranger.post(url(intent, step), BODY[step], format="json").status_code == 404
    assert APIClient().post(url(intent, step), BODY[step], format="json").status_code == 401
    assert User.objects.get(pk=source.pk).merged_into_id is None
