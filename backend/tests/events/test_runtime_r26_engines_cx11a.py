"""Fix pass 40 (CX11a R26 findings 1, 2, 6): events-owned engines, subject binding, typed error.

No database fixture: an accidental query is itself an error, so every refusal
below is proven to happen before any query, key, broker or credential work.
"""
import sys
from inspect import isfunction
from types import SimpleNamespace

import pytest
from django.utils.module_loading import import_string
from rest_framework.exceptions import APIException

from apps.encryption.events_admission import (
    EventsAdmissionRequired, issue_grant, require_grant, strict_active, strict_scope,
)
from apps.events.answer_derivations import preparation as dob_preparation
from apps.events.certificates.install_manifest import PROVIDERS
from apps.events.credentials import crypto as credential_crypto
from apps.events.credentials import preparation as credential_preparation
from apps.events.credentials import scopes as credential_scopes
from apps.events.credentials import workflow as credential_workflow
from apps.events.models_event import Event
from apps.events.models_registration import EventRegistration
from apps.events.runtime_registry import ENTRIES, PUBLISHERS

pytestmark = pytest.mark.area_events


def grant(*, event=11, tenant=7, members=None):
    issue_grant(event_ids=(event,), tenant_ids=(tenant,), account_ids=(23, 24),
                subject=("registration", 19, 23), capabilities=("@authority:complete_source", "events"),
                members=members)


def refused(operation):
    with pytest.raises(EventsAdmissionRequired) as caught:
        operation()
    assert (caught.value.status_code, caught.value.code) == (500, "events_admission_required")


@pytest.fixture
def no_key_work(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("credential key material was touched")
    monkeypatch.setattr(credential_crypto, "AESGCM", forbidden)
    monkeypatch.setattr(credential_crypto, "_key", forbidden)


ENGINE_ENTRIES = {
    "credential_prepare_provider": lambda: import_string(PROVIDERS["credential_prepare"])(11, 19),
    "prepare_issue": lambda: credential_workflow.prepare_issue(11, 19),
    "prepare_event_credentials": lambda: credential_preparation.prepare_event_credentials((11,)).__enter__(),
    "prepared_issue": lambda: credential_preparation.prepared_issue(11, 19),
    "credential_crypto_prepare": lambda: credential_crypto.prepare(11, 19, 1),
    "credential_unwrap": lambda: credential_crypto.unwrap(SimpleNamespace(), 11),
    "registration_names": lambda: credential_scopes.registrations(11, [19], prepare_names=True),
    "dob_preparation": lambda: dob_preparation.prepare_derivations(
        actor_id=23, subject=SimpleNamespace(event_id=11), derivations={"age": {}}, visible_question_ids=("age",),
        form_sha256="0" * 64, canonical_answer_sha256="0" * 64),
}


@pytest.mark.parametrize("name", sorted(ENGINE_ENTRIES))
@pytest.mark.parametrize("mode", ["outside-any-scope", "strict-no-grant", "other-event-grant"])
def test_events_owned_engine_entries_refuse_without_their_own_admission(name, mode, no_key_work, settings):
    # R26-1: an exported provider or a direct call from outside an already-strict
    # callback reaches no credential, DOB or name preparation.
    settings.PII_ENCRYPTION_ENABLED = False
    operation = ENGINE_ENTRIES[name]
    if mode == "outside-any-scope":
        assert strict_active() is False
        refused(operation)
    else:
        with strict_scope():
            if mode == "other-event-grant":
                grant(event=12)
            refused(operation)
    assert strict_active() is False


def test_every_exported_events_provider_is_a_strict_entry():
    for key, dotted in PROVIDERS.items():
        if dotted.startswith("apps.events."):
            target = import_string(dotted)
            if not isfunction(target):  # A Celery task provider: its run is the entry.
                assert ENTRIES["task:" + target.name] is target.run, key
                target = target.run
            else:
                assert ENTRIES[dotted] is target, key
            assert getattr(target, "_events_strict_entry", False), key


def test_no_loaded_module_keeps_an_unscoped_alias_of_a_registered_entry():
    # R26-1: a reference held by ANOTHER app (or an events module) is rebound too.
    # Publishers write into their caller's admission and are deliberately not rebound.
    originals = {getattr(entry, "__wrapped__", None) for key, entry in ENTRIES.items()
                 if key not in PUBLISHERS} - {None}
    originals = {item for item in originals if not getattr(item, "_events_strict_entry", False)}
    assert originals
    leaks = []
    for module_name, module in tuple(sys.modules.items()):
        namespace = getattr(module, "__dict__", None)
        if not isinstance(namespace, dict) or module_name.startswith("tests."):
            continue
        for name, value in tuple(namespace.items()):
            if isfunction(value) and value in originals:
                leaks.append(module_name + "." + name)
    assert leaks == []


def registration(member_id, *, event_id=11, cached=False):
    row = EventRegistration(pk=19 + member_id, event=Event(pk=event_id, makerspace_id=7), member_id=member_id,
                            name="private name")
    if cached:
        row.__dict__["_pii_plain_values"] = {"name": "cached private"}
    return row


@pytest.mark.parametrize("cached", [False, True], ids=["cold", "warm"])
def test_owner_subject_grant_refuses_a_peer_subject_in_the_same_event(cached, settings):
    # R26-2: the grant matches EVENT and SUBJECT, not only the tenant.
    settings.PII_ENCRYPTION_ENABLED = False
    own, peer = registration(23, cached=cached), registration(24, cached=cached)
    with strict_scope():
        grant(members=(23,))
        assert own.name in ("private name", "cached private")
        refused(lambda: peer.name)
        grant()  # Event-wide (staff/system) authority still opens both.
        assert peer.name in ("private name", "cached private")
    assert strict_active() is False


@pytest.mark.parametrize("cached", [False, True], ids=["cold", "warm"])
def test_owner_subject_grant_still_refuses_another_event_in_the_same_tenant(cached, settings):
    settings.PII_ENCRYPTION_ENABLED = False
    other = registration(23, event_id=12, cached=cached)
    with strict_scope():
        grant(members=(23,))
        refused(lambda: other.name)


def test_internal_admission_error_is_not_a_maskable_user_error():
    # R26-6: never an APIException, so `except APIException` refusal mapping cannot
    # turn a programming error into a skip or a 404; events routes map it themselves.
    assert not issubclass(EventsAdmissionRequired, APIException)
    error = EventsAdmissionRequired()
    assert (error.status_code, error.code, str(error.default_detail)) == (
        500, "events_admission_required", "Events private access requires matching live admission.")


def test_non_events_callers_keep_the_shared_passthrough():
    # Decision 584: outside the events strict scope the shared check is a no-op.
    assert strict_active() is False
    assert require_grant(tenant_id=7, event_id=11, account_id=23) is None


def test_a_notice_guard_runs_in_its_callers_scope_and_starts_none(monkeypatch):
    """`organizer_notice` wraps a send; as an entry it opened a scope without an admission and the notice was lost."""
    from contextlib import nullcontext

    from apps.encryption.events_admission import is_strict_entry, strict_active
    from apps.events import notice_admission
    monkeypatch.setattr(notice_admission.transaction, "atomic", nullcontext)
    assert not is_strict_entry(notice_admission.organizer_notice)
    with notice_admission.organizer_notice(1, 2):
        assert not strict_active()
    with strict_scope(), notice_admission.organizer_notice(1, 2):
        assert strict_active()
