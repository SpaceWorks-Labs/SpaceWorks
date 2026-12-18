"""R25-1: retained bearer previews admit switches before cold recipient reads."""
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.encryption.mappers import ScopedPiiModelMixin
from tests.events.preparation_helpers_r18_cx11a import cold_event_world, block_all_preparation  # noqa: F401
from tests.events.test_recipient_private_admission_r37_cx11a import addressed
from tests.events.test_preparation_refusals_r16_cx11a import retained
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("operation", ["transfer", "seat"])
@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("switch", ["events", "owning_capability"])
def test_preview_refuses_without_private_reads_and_restores_exact_preview(
        cold_event_world, monkeypatch, operation, native, switch):
    world, row, token, clients, url = addressed(cold_event_world, operation)
    key = switch if switch == "events" else "events.transfers" if operation == "transfer" else "events.orders"
    field = "enabled_features" if "." in key else "enabled_modules"
    original = list(getattr(world.space, field))
    first = clients[native].get(url)
    assert response_pair(first) == (200, None), first.data
    assert first.data["email_matches"] is True
    assert first.data["event_id"] == world.event.pk
    setattr(world.space, field, [value for value in original if value != key])
    world.space.save(update_fields=[field])
    before = retained(world.space)
    with monkeypatch.context() as blocked:
        attempts = block_all_preparation(blocked)
        original_read = ScopedPiiModelMixin.__getattribute__
        def no_private(instance, name):
            if name in {"attendee_email", "to_email"}:
                attempts.append(name)
                raise AssertionError("Disabled preview read recipient PII")
            return original_read(instance, name)
        blocked.setattr(ScopedPiiModelMixin, "__getattribute__", no_private)
        cache.clear()
        with no_writes(http=True):
            denied = clients[native].get(url)
        assert response_pair(denied) == (404, "feature_disabled" if "." in key else "module_disabled"), denied.data
        assert attempts == []
    assert retained(world.space) == before
    setattr(world.space, field, original)
    world.space.save(update_fields=[field])
    cache.clear()
    restored = clients[native].get(url)
    assert response_pair(restored) == (200, None)
    assert restored.data == first.data
    assert type(row).objects.filter(pk=row.pk).values("status", "token_digest" if operation == "transfer" else
        "claim_token_digest").get()["status"] == ("pending" if operation == "transfer" else "unclaimed")


@pytest.mark.parametrize("operation", ["transfer", "seat"])
@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("key", [None, "events", "owning_capability"])
@pytest.mark.parametrize("bearer", ["unknown", "spent"])
def test_invalid_preview_bearer_conceals_every_switch(cold_event_world, monkeypatch, operation, native, key, bearer):
    world, row, token, clients, _ = addressed(cold_event_world, operation)
    if bearer == "spent":
        type(row).objects.filter(pk=row.pk).update(status="cancelled" if operation == "transfer" else "void")
    if key:
        key = key if key == "events" else "events.transfers" if operation == "transfer" else "events.orders"
        field = "enabled_features" if "." in key else "enabled_modules"
        setattr(world.space, field, [value for value in getattr(world.space, field) if value != key])
        world.space.save(update_fields=[field])
    route = "member-ticket-transfer-accept" if operation == "transfer" else "member-ticket-claim"
    before = retained(world.space)
    calls = block_all_preparation(monkeypatch)
    with no_writes(http=True):
        denied = clients[native].get(reverse(route, kwargs={"token": token if bearer == "spent" else uuid4().hex}))
    assert response_pair(denied) == (404, "claim_invalid"), denied.data
    assert calls == [] and retained(world.space) == before
