"""Real resolver/HTTP regressions, with exact errors and durable side effects.

Login needs no invented users or forced authentication. The scalar CRUD family
registers its full corpus; other missing HTTP cases retain the strict gap join.
"""
import json
from pathlib import Path

import pytest
from django.apps import apps
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from tests.census.corpus_census_D09 import DEEP_JSON, MALFORMED_JSON, ROOT_CORPUS
from tests.census.generated_inventory_census_D09 import CLIENTS, PROVEN, client_join
from tests.census.input_inventory_census_D09 import operations
from tests.census.adapters.d09_depth import decoder_accepts
from tests.census.adapters.d09_crud import family_operations
from tests.census.fixtures_census_D02 import no_network  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.area_api_contract]
LOGIN_WRITES = tuple(op for op in operations()
                     if op.view_key == "apps.accounts.views_login.LoginView" and op.method == "POST")
# This is deliberately only a partial HTTP corpus. Do not put it in a complete
# operation-case registry until field, acceptance and rendering cases are added.
PARTIAL_HTTP_KEYS = frozenset(op.key for op in LOGIN_WRITES)
COMPLETE_HTTP_KEYS = frozenset(operation.key for operation in family_operations())
EXEMPTIONS = {}
OPEN_HTTP_GAPS = json.loads(Path(__file__).with_name("open_http_gaps_census_D09.json").read_text(encoding="utf-8"))
GAP_KINDS = (*CLIENTS, "source_discovery")


def http_gap_identities(gaps):
    identities = []
    for mount, facts in gaps.items():
        if "owner" in facts:
            identities.append((mount, "source_discovery"))
        else:
            assert facts and facts.keys() <= set(CLIENTS), (mount, facts)
            identities.extend((mount, transport) for transport in facts)
    return sorted(identities)


def test_http_gap_identities_keep_source_and_each_unproven_transport():
    _, gaps = client_join(
        {"both", "browser-only", "native-only", "proven"},
        {"no-plan": {"owner": "View", "missing_fact": "No source plan"}},
        {
            "both": {"browser": "missing", "native": "missing"},
            "browser-only": {"browser": PROVEN, "native": "missing"},
            "native-only": {"browser": "missing", "native": PROVEN},
            "proven": {"browser": PROVEN, "native": PROVEN},
        },
    )
    assert http_gap_identities(gaps) == [
        ("both", "browser"), ("both", "native"), ("browser-only", "native"),
        ("native-only", "browser"), ("no-plan", "source_discovery"),
    ]


def error_codes(value):
    if isinstance(value, dict):
        return {key: error_codes(item) for key, item in value.items()}
    if isinstance(value, list):
        return [error_codes(item) for item in value]
    return value.code


# The sign-in routes refuse a larger body before reading or counting it (apps/accounts/sign_in_target.py).
SIGN_IN_LIMIT = 16 * 1024


def assert_too_large(response, previous):
    assert response.status_code == 413
    assert json.loads(response.content)["code"] == "payload_too_large"
    assert dict(response.cookies) == {}
    assert_effects(previous, [])


def send(operation, body):
    cache.clear()  # Independent throttle budgets, using the real throttle classes.
    return APIClient().generic(operation.method, operation.path, body,
                               content_type="application/json")


def before():
    return account_rows(), set(AuditLog.objects.values_list("pk", flat=True))


def account_rows():
    return {model._meta.label: list(model._base_manager.order_by("pk").values())
            for model in apps.get_models()
            if model._meta.app_label in {"accounts", "token_blacklist", "sessions"}
            and model._meta.managed and not model._meta.proxy and not model._meta.swapped}


def assert_effects(previous, expected_actions):
    rows, audit_ids = previous
    assert account_rows() == rows
    emitted = AuditLog.objects.exclude(pk__in=audit_ids).order_by("pk")
    assert list(emitted.values_list("action", flat=True)) == expected_actions
    assert emitted.count() == len(expected_actions)
    assert list(emitted.values_list("actor_id", "makerspace_id")) == [(None, None)] * len(expected_actions)


@pytest.mark.parametrize("operation", LOGIN_WRITES, ids=lambda op: op.key)
@pytest.mark.parametrize("payload", ROOT_CORPUS, ids=lambda case: case[0])
def test_login_rejects_nonobjects_without_creating_people_or_sessions(operation, payload):
    label, value = payload
    previous = before()
    raw = json.dumps(value, ensure_ascii=False).encode("utf-8")
    response = send(operation, raw)
    if len(raw) > SIGN_IN_LIMIT:
        assert_too_large(response, previous)
        return
    assert response.status_code == 400
    assert error_codes(response.data) == {"non_field_errors": ["null" if label == "null" else "invalid"]}
    assert_effects(previous, ["auth.login_failed"])
    assert "access" not in response.data
    assert dict(response.cookies) == {}


@pytest.mark.parametrize("operation", LOGIN_WRITES, ids=lambda op: op.key)
@pytest.mark.parametrize("payload", MALFORMED_JSON, ids=lambda case: case[0])
def test_login_refuses_malformed_json_before_recording_an_auth_attempt(operation, payload):
    previous = before()
    response = send(operation, payload[1])
    assert (response.status_code, response.data["code"]) == (400, "parse_error")
    assert_effects(previous, [])


@pytest.mark.parametrize("operation", LOGIN_WRITES, ids=lambda op: op.key)
@pytest.mark.xfail(strict=True, raises=RecursionError, condition=not decoder_accepts(DEEP_JSON),
                   reason="CENSUS-D09-1: default JSONParser does not type interpreter depth exhaustion")
def test_login_deep_json_requires_credentials_without_creating_users_or_tokens(operation):
    previous = before()
    assert len(DEEP_JSON) > SIGN_IN_LIMIT
    assert_too_large(send(operation, DEEP_JSON), previous)
    # The deepest document a sign-in can still carry reaches the parser.
    deep = b'{"child":' * 1500 + b'0' + b'}' * 1500
    assert len(deep) <= SIGN_IN_LIMIT
    previous = before()
    response = send(operation, deep)
    if not decoder_accepts(deep):
        assert (response.status_code, response.data["code"]) == (400, "parse_error")
        assert_effects(previous, [])
        return
    # LoginSerializer requires username/password. A valid object reaches the
    # serializer; LoginView.post records one auth.login_failed on its rejection.
    assert response.status_code == 400
    assert error_codes(response.data) == {"username": ["required"], "password": ["required"]}
    assert_effects(previous, ["auth.login_failed"])
    assert dict(response.cookies) == {}


@pytest.mark.django_db(transaction=True)
def test_every_resolver_write_has_the_complete_http_hostile_corpus(record_property):
    from tests.census.test_factory_census_D09 import PARTIAL_FACTORY_KEYS
    from tests.census.adapters.d09_factory import missing_adapter_attempts, seeded_world
    from tests.census.fixtures_census_D02 import seed_context
    from tests.census.adapters.d09_inputs import classified_inventory
    from tests.census.adapters.d09_non_drf import non_drf_operations
    from tests.census.completion_inventory_census_D09 import family_counts
    from tests.census.generated_execution_census_D09 import execute

    candidates = tuple({op.key: op for op in (*operations(), *non_drf_operations())}.values())
    live = {op.key for op in candidates}
    _fields, bodyless, protocols, _gaps = classified_inventory()
    # 581: no body fields is an ASSERTED N/A, not an empty-body HTTP proof.
    # Non-DRF contracts execute through a real CSRF-enforcing Django client.
    classified = {op.key for group in (bodyless, protocols) for op in group}
    assert classified <= live
    assert LOGIN_WRITES, "The login HTTP regression silently lost its resolver target"
    assert COMPLETE_HTTP_KEYS <= live
    assert PARTIAL_HTTP_KEYS <= live
    assert PARTIAL_FACTORY_KEYS <= live
    assert set(EXEMPTIONS) <= live
    assert all(isinstance(reason, str) and reason.strip() and "\n" not in reason
               for reason in EXEMPTIONS.values())
    missing = sorted(live - COMPLETE_HTTP_KEYS - set(EXEMPTIONS) - classified)
    # Attempt every uncovered mount; construction alone cannot discharge the
    # complete hostile field/persistence/rendering obligation (decision 572).
    # Decision 621: the generated control-plane admin family credits only its own derived mounts;
    # every other /control/ mount stays a named gap in `missing` (additive, no other verdict changes).
    from tests.census.control_admin_family_census import credited_keys
    missing = [key for key in missing if key not in credited_keys()]
    with seed_context(transactional=True):
        selected = tuple(op for op in candidates if op.key in missing)
        proven, http_gaps = execute(selected, record_property)
        unresolved, built = missing_adapter_attempts(
            [op for op in selected if op.key in http_gaps], seeded_world())
    assert set(http_gaps) | proven == set(missing)
    assert set(unresolved) | set(built) == set(http_gaps)
    counts = family_counts([op for op in selected if op.key in http_gaps], unresolved, built)
    # Each pin is a [mount, kind] pair. A source-discovery gap has no transport plan.
    identities = http_gap_identities(http_gaps)
    if [list(identity) for identity in identities] != OPEN_HTTP_GAPS:
        print("D09_OPEN_HTTP_GAPS_JSON", json.dumps(identities), flush=True)
    assert isinstance(OPEN_HTTP_GAPS, list) and all(
        isinstance(pin, list) and len(pin) == 2 and isinstance(pin[0], str)
        and pin[0].strip() and pin[1] in GAP_KINDS for pin in OPEN_HTTP_GAPS
    ), "D09 HTTP pins must be [mount, kind] pairs"
    pinned = [tuple(pin) for pin in OPEN_HTTP_GAPS]
    assert pinned == sorted(set(pinned)), "D09 HTTP pins must be sorted and unique"
    assert identities == pinned, {
        "new_D09_http_gaps": sorted(set(identities) - set(pinned)),
        "closed_D09_http_gaps_remove_from_pin": sorted(set(pinned) - set(identities)),
    }
    assert counts is not None
