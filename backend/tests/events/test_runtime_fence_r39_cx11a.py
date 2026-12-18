"""Decision 583/584: fail before private I/O, even for cached descriptors."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from types import SimpleNamespace

import pytest

from apps.encryption import account_crypto, account_services, crypto, preparation, services, tenant_preparation
from apps.encryption.events_admission import (
    EventsAdmissionRequired, current_grant, grant_scope, issue_grant, require_grant,
    strict_active, strict_entry, strict_scope,
)
from apps.events.credentials import crypto as credentials, preparation as credential_preparation
from apps.events.models_event import Event
from apps.events.models_registration import EventRegistration
from apps.events.models_orders import EventOrderSeat
from apps.events.models_transfers import EventTicketTransfer

pytestmark = pytest.mark.area_events
KEY = b"a" * 32


def grant(event=11, tenant=7, account=23):
    issue_grant(event_ids=(event,), tenant_ids=(tenant,), account_ids=(account,),
                subject=("registration", 19, account), capabilities=("events", "events.orders"))


def refused(operation):
    with pytest.raises(EventsAdmissionRequired) as caught:
        operation()
    assert (caught.value.status_code, caught.value.code) == (500, "events_admission_required")


@pytest.mark.parametrize("operation", [
    lambda: crypto.decrypt("", KEY, makerspace_id=7, table="probe", pk=1, field="name"),
    lambda: crypto.decrypt_with_key_loader("", makerspace_id=7, table="probe", pk=1,
        field="name", load_dek=lambda version: pytest.fail("key loader called")),
    lambda: preparation.prepare_tenants((7,)).__enter__(),
    lambda: preparation.prepared_keys(7),
    lambda: services.get_dek(7, 1),
    lambda: services.get_or_create_active_dek(7),
    lambda: services.unwrap_dek(SimpleNamespace(makerspace_id=7)),
    lambda: tenant_preparation.prepare_tenant_key(7),
    lambda: tenant_preparation.prepared_tenant_key(7),
    lambda: tenant_preparation.prepared_tenant_read_key(7, 1),
    lambda: account_crypto.decrypt("", KEY, user_id=23, table="probe", pk=1, field="value"),
    lambda: account_services.prepare_account_key(23),
    lambda: account_services.get_account_key(23),
    lambda: account_services.prepared_key(23, 1),
    lambda: credentials.prepare(11, 19, 1),
    lambda: credentials.unwrap(SimpleNamespace(), 11),
    lambda: credential_preparation.prepare_event_credentials((11,)).__enter__(),
    lambda: credential_preparation.prepared_issue(11, 19),
], ids=lambda operation: str(operation.__code__.co_firstlineno))
@pytest.mark.parametrize("mode", ["missing", "event"])
def test_every_engine_rejects_before_queries_or_broker_work(operation, mode, settings):
    # No DB fixture: any accidental query is an error as well. Optional PII off
    # must not turn a preparation entry into an admission bypass.
    settings.PII_ENCRYPTION_ENABLED = False
    with strict_scope(event_id=11):
        if mode != "missing":
            grant(event=12)
        refused(operation)


@pytest.mark.parametrize("operation", [
    lambda: services.get_dek(8, 1),
    lambda: services.get_or_create_active_dek(8),
    lambda: services.unwrap_dek(SimpleNamespace(makerspace_id=8)),
    lambda: preparation.prepare_tenants((7, 8)).__enter__(),
    lambda: tenant_preparation.prepare_tenant_key(8),
    lambda: crypto.decrypt("", KEY, makerspace_id=8, table="probe", pk=1, field="name"),
    lambda: account_services.prepare_account_key(24),
    lambda: account_services.get_account_key(24),
    lambda: account_crypto.decrypt("", KEY, user_id=24, table="probe", pk=1, field="name"),
    lambda: credentials.prepare(12, 19, 1),
    lambda: credential_preparation.prepare_event_credentials((11, 12)).__enter__(),
])
def test_each_addressed_engine_rejects_another_tenant_account_or_event(operation):
    with strict_scope():
        grant()
        refused(operation)


@pytest.mark.parametrize("model,field", [(EventRegistration, "name"),
    (EventRegistration, "custom_answers"), (EventOrderSeat, "attendee_email")])
@pytest.mark.parametrize("cached", [False, True])
def test_descriptor_missing_and_same_tenant_wrong_event_refuse(model, field, cached, settings):
    settings.PII_ENCRYPTION_ENABLED = False
    event = Event(pk=12, makerspace_id=7)
    value = {} if field == "custom_answers" else "private"
    row = model(pk=19, event=event, **{field: value})
    if model is EventOrderSeat:
        row.makerspace_id = 7
    if cached:
        row.__dict__["_pii_plain_values"] = {field: "cached private"}
    with strict_scope():
        refused(lambda: getattr(row, field))
        grant()
        refused(lambda: getattr(row, field))
    assert getattr(row, field) == value


def test_indirect_transfer_descriptor_checks_owning_event(settings):
    settings.PII_ENCRYPTION_ENABLED = False
    registration = EventRegistration(pk=19, event=Event(pk=12, makerspace_id=7))
    transfer = EventTicketTransfer(pk=27, makerspace_id=7, registration=registration, to_email="private")
    with strict_scope():
        grant()
        refused(lambda: transfer.to_email)
    assert transfer.to_email == "private"


def test_exception_restores_grant_and_nested_subject():
    assert strict_active() is False
    with strict_scope():
        grant()
        outer = current_grant()
        with pytest.raises(ValueError, match="abort"):
            with grant_scope():
                grant(event=12)
                raise ValueError("abort")
        assert current_grant() is outer
    assert strict_active() is False
    with strict_scope():
        refused(lambda: require_grant(tenant_id=7))


def test_copied_context_cannot_replay_a_grant_after_its_call_exits():
    with pytest.raises(ValueError, match="abort"):
        with strict_scope():
            grant()
            saved = copy_context()
            raise ValueError("abort")
    saved.run(refused, lambda: require_grant(tenant_id=7))


def test_registered_entry_cannot_borrow_parent_admission():
    @strict_entry
    def new_command(event_id):
        require_grant(event_id=event_id)
    with strict_scope():
        grant()
        refused(lambda: new_command(11))
        require_grant(event_id=11)


def test_context_copy_to_thread_cannot_copy_custody():
    with strict_scope():
        grant()
        context = copy_context()
        with ThreadPoolExecutor(max_workers=1) as executor:
            executor.submit(context.run, refused, lambda: require_grant(tenant_id=7)).result()
        require_grant(tenant_id=7)


def test_child_async_task_cannot_inherit_custody():
    async def parent():
        with strict_scope():
            grant()
            async def child():
                refused(lambda: require_grant(tenant_id=7))
            await asyncio.create_task(child())
            require_grant(tenant_id=7)
    asyncio.run(parent())


def test_non_events_crypto_results_errors_and_queries_are_unchanged():
    params = dict(makerspace_id=7, table="probe", pk=19, field="name")
    envelope = crypto.encrypt(b"private", KEY, key_version=1, **params)
    assert crypto.decrypt(envelope, KEY, **params) == b"private"
    calls = []
    assert crypto.decrypt_with_key_loader(envelope, **params,
        load_dek=lambda version: calls.append(version) or KEY) == b"private"
    assert calls == [1]
    with pytest.raises(crypto.PiiMalformedEnvelope) as caught:
        crypto.decrypt("malformed", KEY, **params)
    assert str(caught.value) == "Protected data is unavailable."
    with strict_scope():
        refused(lambda: crypto.decrypt(envelope, KEY, **params))
        grant()
        assert crypto.decrypt(envelope, KEY, **params) == b"private"
    assert crypto.decrypt(envelope, KEY, **params) == b"private"
    params = dict(user_id=23, table="probe", pk=19, field="value")
    envelope = account_crypto.encrypt(b"same account field", KEY, key_version=1, **params)
    assert account_crypto.decrypt(envelope, KEY, **params) == b"same account field"
    with strict_scope():
        refused(lambda: account_crypto.decrypt(envelope, KEY, **params))
    assert account_crypto.decrypt(envelope, KEY, **params) == b"same account field"


def test_non_events_optional_preparation_and_original_failures_are_unchanged(settings):
    settings.PII_ENCRYPTION_ENABLED = False
    with preparation.prepare_tenants((7,)) as value:
        assert value is None
    assert tenant_preparation.prepared_tenant_read_key(7, 1) is None
    # The old disabled-row failure precedes even reading its tenant attribute.
    disabled = SimpleNamespace(status="disabled")
    with pytest.raises(crypto.PiiKeyUnavailable) as caught:
        services.unwrap_dek(disabled)
    assert str(caught.value) == "Protected data is unavailable."
    with strict_scope():
        refused(lambda: preparation.prepare_tenants((7,)).__enter__())
    with preparation.prepare_tenants((7,)) as value:
        assert value is None


def test_late_worker_scope_protects_cached_tracer_and_resets_after_failure(monkeypatch):
    from apps.events.runtime_registry import ENTRIES, leave_worker_scope, register_late_worker
    def cached_run():
        require_grant(tenant_id=7)
    cached_run.__module__ = "apps.events.future_worker"
    task = SimpleNamespace(name="events.r39.late", run=cached_run)
    with monkeypatch.context() as scoped:
        scoped.setitem(ENTRIES, "task:" + task.name, None)
        register_late_worker(sender=task)
        try:
            refused(cached_run)
        finally:
            leave_worker_scope(sender=task)
    assert strict_active() is False
    with strict_scope():
        refused(lambda: require_grant(tenant_id=7))


def test_lazy_http_private_work_cannot_escape_scope():
    from django.http import StreamingHttpResponse
    from django.template.response import SimpleTemplateResponse
    from apps.events.runtime_responses import http_entry
    @http_entry
    def stream_view(request):
        def content():
            require_grant(tenant_id=7)
            yield b"private"
        return StreamingHttpResponse(content())
    response = stream_view(None)
    assert strict_active() is False
    refused(lambda: next(iter(response.streaming_content)))
    assert strict_active() is False

    class PrivateTemplate(SimpleTemplateResponse):
        def render(self):
            require_grant(tenant_id=7)
    @http_entry
    def template_view(request):
        return PrivateTemplate("unused-template")
    response = template_view(None)
    assert strict_active() is False
    refused(response.render)
    assert strict_active() is False


def test_generator_scope_is_reset_before_each_yield():
    @strict_entry
    def rows():
        assert strict_active() is True
        yield 1
        assert strict_active() is True
        yield 2
    iterator = rows()
    assert next(iterator) == 1
    assert strict_active() is False
    assert next(iterator) == 2
    assert strict_active() is False
    iterator.close()
    assert strict_active() is False
