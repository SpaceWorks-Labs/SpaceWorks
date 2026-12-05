"""Live read admission, raw ciphertext event binding and non-events parity."""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.encryption.cache import dek_cache
from apps.encryption.crypto import decrypt_with_key_loader, is_envelope
from apps.encryption.events_admission import (
    EventsAdmissionRequired, current_grant, issue_grant, require_grant, strict_scope,
)
from apps.encryption.services import get_dek
from apps.events import event_authority
from apps.events.models_registration import EventRegistration
from apps.events.services_write_boundary import read_boundary
from tests.events.preparation_helpers_r18_cx11a import cold_event_world  # noqa: F401

pytestmark = [pytest.mark.area_events, pytest.mark.django_db(transaction=True)]


def test_read_boundary_grant_binds_subject_and_expires_on_exception(cold_event_world):
    space, event, actor, registration, recipient, staff, members = cold_event_world
    def source(fresh):
        event_authority.require(actor, fresh, "manage_registrations")
    with strict_scope():
        with pytest.raises(ValueError, match="abort private projection"):
            with read_boundary(event, actor=actor, command="views_ticketing_claims.TicketClaimView.get",
                               revalidate=source):
                admitted = current_grant()
                assert admitted.events == frozenset({event.pk})
                assert space.pk in admitted.tenants
                assert admitted.subject == ("views_ticketing_claims.TicketClaimView.get", "events.event", event.pk)
                assert admitted.capabilities == (
                    "@authority:complete_source", "events", "events.orders")
                assert registration.email == registration.member.email
                raise ValueError("abort private projection")
        with pytest.raises(EventsAdmissionRequired) as caught:
            require_grant(event_id=event.pk)
        assert (caught.value.status_code, caught.value.code) == (500, "events_admission_required")
    assert registration.email == registration.member.email


def test_non_events_same_encrypted_fields_same_queries_after_refused_scope(cold_event_world):
    space, event, actor, registration, recipient, staff, members = cold_event_world
    def fresh():
        return EventRegistration.objects.select_related("event").get(pk=registration.pk)
    first = fresh()
    dek_cache.clear()
    with CaptureQueriesContext(connection) as before:
        expected = (first.name, first.email, first.phone, first.custom_answers)
    with strict_scope():
        with pytest.raises(EventsAdmissionRequired) as caught:
            first.email  # A cached plaintext read must still fail.
        assert (caught.value.status_code, caught.value.code) == (500, "events_admission_required")
    second = fresh()
    dek_cache.clear()
    with CaptureQueriesContext(connection) as after:
        actual = (second.name, second.email, second.phone, second.custom_answers)
    assert actual == expected
    assert [row["sql"] for row in after.captured_queries] == [row["sql"] for row in before.captured_queries]


def test_raw_decrypt_with_same_tenant_wrong_event_fails_before_key_loader(cold_event_world):
    space, event, actor, registration, recipient, staff, members = cold_event_world
    # The no-key world also probes raw empty/legacy data: admission precedes
    # envelope handling; neither path may reach a key loader with a wrong event.
    raw = EventRegistration.objects.filter(pk=registration.pk).values_list("email", flat=True).get()
    calls = []
    with strict_scope():
        issue_grant(event_ids=(event.pk + 1000000,), tenant_ids=(space.pk,), account_ids=(actor.pk,),
            subject=("other event",), capabilities=("events",))
        with pytest.raises(EventsAdmissionRequired) as caught:
            decrypt_with_key_loader(raw, makerspace_id=space.pk, table=registration._meta.db_table,
                pk=registration.pk, field="email", load_dek=lambda version: calls.append(version))
        assert (caught.value.status_code, caught.value.code) == (500, "events_admission_required")
    assert calls == []
    if is_envelope(raw):
        assert decrypt_with_key_loader(raw, makerspace_id=space.pk, table=registration._meta.db_table,
            pk=registration.pk, field="email", load_dek=lambda version: get_dek(space.pk, version)).decode() == registration.member.email
