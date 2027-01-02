"""D01 real HTTP boundary proof and the fail-closed complete-route coverage join.

Resend has a complete request boundary contract using real server-owned challenges.
Mail is scheduled, not sent; provider behavior belongs to D06. No guard is replaced.
"""
from copy import deepcopy
from datetime import timedelta
import re
from pathlib import Path

import pytest
from django.apps import apps
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils.dateparse import parse_datetime
from rest_framework.test import APIClient

from apps.accounts import mfa_challenges
from apps.accounts.models_mfa import MFAChallenge
from apps.accounts.views_login_codes import LoginCodeResendSerializer
from apps.audit.models import AuditLog
from tests.census.adapters.d01_factory import prepare
from tests.census.open_ratchet_D07 import assert_ratchet
from tests.census.adapters.d01_enrollment import input_factory
from tests.census.adapters.d01_classification import assert_no_input, classify
from tests.census.adapters.d01_nondrf import contract_for
from tests.census.adapters.serializer_factory_D06 import World
from tests.census.http_proof_census_D01 import prove
from tests.census.http_rows_people_census_D01 import ROWS
from tests.census.inventory_census_D01 import error_codes, operations
from tests.census.test_http_signed_census_D01 import SIGNED
from tests.return_helpers import make_user

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.area_api_contract]
RESEND = tuple(operation for operation in operations()
               if operation.method == "POST"
               and operation.view_key == "apps.accounts.views_login_codes.LoginCodeResendView")
PARTIAL_HTTP_KEYS = frozenset(operation.key for operation in RESEND)
EXEMPTIONS = {}


def durable_snapshot():
    rows = {model._meta.label: list(model._base_manager.order_by("pk").values())
            for model in apps.get_models()
            if model._meta.app_label in {"accounts", "sessions", "token_blacklist"}
            and model._meta.managed and not model._meta.proxy and not model._meta.swapped}
    return rows, tuple(AuditLog.objects.order_by("pk").values_list("pk", flat=True))


@pytest.fixture(scope="module")
def http_actor(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock(), transaction.atomic():
        yield make_user("census-d01-http-person")
        transaction.set_rollback(True)


def complete_resend_contract(operation, actor, capture):
    fields = LoginCodeResendSerializer().fields
    assert {key for key, field in fields.items() if not field.read_only} == {"challenge"}
    assert (fields["challenge"].min_length, fields["challenge"].max_length) == (20, 200)
    for size in (20, 200):
        created = mfa_challenges.start(actor, context={"surface": "member", "origin": ""}, purpose="risk")
        challenge = MFAChallenge.objects.get(token_digest=mfa_challenges.digest(created["challenge"]))
        raw = "q" * size
        # Fixture preparation: retain a real first-factor proof with an opaque
        # token at this API's accepted length boundary. Stored hashes stay fixed.
        challenge.token_digest = mfa_challenges.digest(raw)
        challenge.save(update_fields=["token_digest"])
        # Only the server-owned first-factor proof is hand seeded. The shared
        # factory resolves the mount and validates the complete request body.
        world = World(clients={"browser": APIClient()})
        adapter = prepare(operation, world, values={"challenge": raw})
        before_rows, before_audits = durable_snapshot()
        previous_context = deepcopy(challenge.context)
        cache.clear()
        with capture(execute=False) as callbacks:
            response = adapter.send()
        assert response.status_code == 200
        assert response.json() == {"sent": True, "expires_in": settings.LOGIN_CODE_TTL_SECONDS, "resends_left": 1}
        assert response["Cache-Control"] == "no-store"
        assert dict(response.cookies) == {}
        challenge.refresh_from_db()
        assert re.fullmatch("[0-9a-f]{64}", challenge.context["code_digest"])
        expected_context = {**previous_context, "code_digest": challenge.context["code_digest"],
                            "sent_at": challenge.context["sent_at"], "resends": 1}
        assert challenge.context == expected_context
        assert challenge.expires_at == parse_datetime(challenge.context["sent_at"]) + timedelta(
            seconds=settings.LOGIN_CODE_TTL_SECONDS)
        expected_rows = deepcopy(before_rows)
        for row in expected_rows[MFAChallenge._meta.label]:
            if row["id"] == challenge.pk:
                row.update(context=expected_context, expires_at=challenge.expires_at)
        assert durable_snapshot()[0] == expected_rows
        emitted = AuditLog.objects.exclude(pk__in=before_audits)
        assert list(emitted.values_list("action", "actor_id", "makerspace_id", "meta")) == [
            ("auth.login_code_sent", actor.pk, None, {"resend": True})]
        assert emitted.count() == 1
        assert [callback.__module__ for callback in callbacks
                if callback.__module__ == "apps.accounts.login_code_flow"] == ["apps.accounts.login_code_flow"]
        for invalid_size, code in ((0, "blank"), (1, "min_length"), (19, "min_length"), (201, "max_length")):
            cache.clear()
            before = durable_snapshot()
            with capture(execute=False) as refused_callbacks:
                rejected = APIClient().post(operation.path, {"challenge": "q" * invalid_size}, format="json")
            assert rejected.status_code == 400
            assert error_codes(rejected.data) == {"challenge": [code]}
            assert durable_snapshot() == before
            assert refused_callbacks == []


def route_name(operation):
    return operation.key.partition("[")[2].partition(";")[0], operation.method


# Every row and signed case is really run by its own module; test_http_register_census_D01 checks that without a database.
COMPLETE_HTTP_CASES = {
    **{operation.key: complete_resend_contract for operation in RESEND},
    **{operation.key: prove for operation in operations() if route_name(operation) in ROWS},
    **{operation.key: SIGNED[route_name(operation)] for operation in operations() if route_name(operation) in SIGNED},
}


@pytest.mark.parametrize("operation", RESEND, ids=lambda operation: operation.key)
def test_complete_resend_min_max_and_adjacent_rejections(operation, http_actor, django_capture_on_commit_callbacks):
    complete_resend_contract(operation, http_actor, django_capture_on_commit_callbacks)


@pytest.mark.parametrize("operation", RESEND, ids=lambda operation: operation.key)
@pytest.mark.parametrize("size, code", [(0, "blank"), (1, "min_length"), (19, "min_length"),
                                       (201, "max_length")])
def test_resend_outside_challenge_length_is_field_keyed_400_with_zero_writes(operation, size, code):
    cache.clear()
    before = durable_snapshot()
    response = APIClient().post(operation.path, {"challenge": "x" * size}, format="json")
    assert response.status_code == 400
    assert error_codes(response.data) == {"challenge": [code]}
    assert durable_snapshot() == before
    assert dict(response.cookies) == {}


@pytest.mark.parametrize("operation", RESEND, ids=lambda operation: operation.key)
@pytest.mark.parametrize("size", [20, 200])
def test_resend_at_both_length_boundaries_reaches_real_challenge_lookup(operation, size):
    # No matching challenge exists. The precise domain error distinguishes input
    # acceptance from a length refusal; this is not a successful resend fixture.
    cache.clear()
    before = durable_snapshot()
    response = APIClient().post(operation.path, {"challenge": "x" * size}, format="json")
    assert response.status_code == 400
    assert str(response.data["code"]) == "login_code_invalid"
    assert set(response.data) == {"detail", "code"}
    assert durable_snapshot() == before
    assert dict(response.cookies) == {}


def test_every_resolved_write_has_a_complete_http_boundary_contract(record_property, input_factory):
    resolved = {operation.key: operation for operation in operations()}
    live = set(resolved)
    assert RESEND, "The partial HTTP fixture lost its live resolver target"
    assert set(COMPLETE_HTTP_CASES) <= live
    assert PARTIAL_HTTP_KEYS <= live
    assert set(EXEMPTIONS) <= live
    assert set(COMPLETE_HTTP_CASES).isdisjoint(EXEMPTIONS)
    assert all(isinstance(reason, str) and reason.strip() and "\n" not in reason
               for reason in EXEMPTIONS.values())
    assert all(callable(case) for case in COMPLETE_HTTP_CASES.values())
    record_property("D01_complete_HTTP_cases", len(COMPLETE_HTTP_CASES))
    record_property("D01_partial_HTTP_cases", len(PARTIAL_HTTP_KEYS))
    applicable, bodyless, protocols = set(), set(), set()
    for key, operation in resolved.items():
        contract = classify(operation)
        if contract.kind == "no_input":
            assert_no_input(contract)
            bodyless.add(key)
        elif contract.kind == "non_drf":
            assert contract_for(operation)
            protocols.add(key)
        else:
            applicable.add(key)
    assert applicable | bodyless | protocols == live
    record_property("D01_no_input_boundary_NA", len(bodyless))
    record_property("D01_non_DRF_public_behaviour_cases", len(protocols))
    missing = sorted(applicable - set(COMPLETE_HTTP_CASES) - set(EXEMPTIONS))
    # Exercise the shared factory for EVERY uncovered mount on BOTH transports.
    # Keep successful input construction separate from exact persistence/audit
    # proofs. Never enroll a route merely because its serializer accepted a body.
    gaps, prepared = {}, []
    for key in missing:
        for transport in ("browser", "native"):
            attempt = input_factory(resolved[key], transport)
            if attempt.gap:
                gaps[key + " [" + transport + "]"] = attempt.gap
            else:
                prepared.append(key + " [" + transport + "]")
    record_property("D01_factory_prepared_transport_cases", len(prepared))
    record_property("D01_factory_missing_transport_cases", len(gaps))
    # The HTTP boundary inventory is UNFINISHED (decision 1254(b)): the mounts still lacking a complete case are a pinned ratchet.
    assert_ratchet("http_boundary_missing", missing, Path(__file__).with_name("open_gaps_census_D01.json"))
