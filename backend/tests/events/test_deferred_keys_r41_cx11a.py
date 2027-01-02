"""591(d): candidate material precedes locks; key rows share command rollback."""
import pytest

from apps.audit.models import AuditLog
from apps.encryption import services
from apps.encryption.models import MakerspaceEncryptionKey
from apps.events import event_authority
from apps.events.services_write_boundary import write_boundary
from apps.transaction_guards import in_domain_transaction
from tests.events.preparation_helpers_r18_cx11a import cold_event_world  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("cold_event_world", [False], indirect=True, ids=["no-key"])
def test_missing_key_is_published_under_locks_and_rolled_back_with_the_command(cold_event_world, monkeypatch):
    space, event, actor, registration, *_ = cold_event_world
    original, calls = services.configured_broker, []

    def broker():
        wrapped = original()
        create = wrapped.create_dek

        def candidate(*args):
            assert in_domain_transaction() is False
            calls.append(args)
            return create(*args)
        wrapped.create_dek = candidate
        return wrapped

    monkeypatch.setattr(services, "configured_broker", broker)
    baseline = list(AuditLog.objects.order_by("pk").values())
    original_email = registration.email

    def admitted():
        return write_boundary(event, lock_only_tenants=(),
            pii_tenants=(event.makerspace_id,), write_tenants=(event.makerspace_id,),
            actor=actor,
            revalidate=lambda fresh: event_authority.require(actor, fresh, "manage_registrations"))

    with pytest.raises(ValueError, match="rollback"):
        with admitted():
            assert MakerspaceEncryptionKey.objects.filter(makerspace=space, status="active").count() == 1
            registration.email = "rollback@example.test"
            registration.save(update_fields=["email"])
            raise ValueError("rollback")
    assert MakerspaceEncryptionKey.objects.filter(makerspace=space).count() == 0
    assert list(AuditLog.objects.order_by("pk").values()) == baseline
    registration.refresh_from_db()
    assert registration.email == original_email

    with admitted():
        registration.email = "retained@example.test"
        registration.save(update_fields=["email"])
    assert calls == [(space.pk, 1), (space.pk, 1)]
    assert MakerspaceEncryptionKey.objects.filter(makerspace=space, status="active").count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="encryption.dek_created").count() == 1
    registration.refresh_from_db()
    assert registration.email == "retained@example.test"
