"""Inject a real authority change at a service boundary, never replace admission."""
from contextlib import contextmanager

from apps.events import services_capabilities
from apps.events.checkin_tokens import build_lease
from apps.events.credentials import preparation
from apps.events.services_station import resolve_session, STATION_COOKIE_NAME
from tests.events.preparation_helpers_r18_cx11a import block_all_preparation
from tests.events.test_authority_preparation_r35_cx11a import frozen
from tests.events.test_event_checkin_station import STATION_HEADERS
from tests.modules.switch_matrix_object_helpers import client_for
from tests.modules.test_switch_matrix_objects_ev_support import no_writes


def sync_source(desk, source, native):
    space, event, actor, _, _, credentials, station_client = desk
    if source == "staff":
        lease, token = build_lease(event, kind="staff", actor_id=actor.pk)
        return lease, token, client_for(actor, space, native), {}
    _, credential, session = resolve_session(credentials["public_token"], station_client.cookies[STATION_COOKIE_NAME].value)
    lease, token = build_lease(event, kind="station", session_id=session, station_version=credential.version)
    return lease, token, station_client, STATION_HEADERS


@contextmanager
def loss_at(monkeypatch, world, command, phase, change, *, projection=()):
    observations = []

    def refused(callback):
        change()
        before = frozen(world)
        with monkeypatch.context() as blocked:
            attempts = block_all_preparation(blocked)
            def private(*args, **kwargs):
                attempts.append("private-projection")
                raise AssertionError("Refused source reached private projection")
            for module, name in projection:
                blocked.setattr(module, name, private)
            observations.append(attempts)
            try:
                with no_writes():
                    return callback()
            finally:
                assert attempts == []
                assert frozen(world) == before

    with monkeypatch.context() as timing:
        from apps.encryption.mappers import ScopedPiiModelMixin
        read = ScopedPiiModelMixin.__getattribute__
        private_fields = {"events.EventTicketTransfer": {"to_email"}, "events.EventOrderSeat": {"attendee_email"}}
        if command == "services_checkin_roster.issue_roster":
            private_fields |= {"events.EventRegistration": {"name", "email", "phone"}, "events.EventIdCard": {"printed_name"}}
        reads = []
        def private_read(instance, name):
            if name in private_fields.get(object.__getattribute__(instance, "_meta").label, ()):
                reads.append(name)
                raise AssertionError("Refused source read mapped PII before admission")
            return read(instance, name)
        timing.setattr(ScopedPiiModelMixin, "__getattribute__", private_read)
        if phase == "entry":
            from apps.events import services_preflight
            original = services_preflight.preflight
            def entry(function, values, target, permission=False):
                key = function.__module__.removeprefix("apps.events.") + "." + function.__name__
                if key == command and not observations:
                    return refused(lambda: original(function, values, target, permission))
                return original(function, values, target, permission)
            timing.setattr(services_preflight, "preflight", entry)
        elif phase in {"shared", "locked"}:
            original, visits = services_capabilities.admit_capabilities, []
            def shared(target, key, **kwargs):
                if key == command:
                    visits.append(key)
                    if len(visits) == (2 if phase == "locked" else 1):
                        return refused(lambda: original(target, key, **kwargs))
                return original(target, key, **kwargs)
            timing.setattr(services_capabilities, "admit_capabilities", shared)
        else:
            original = preparation.prepare_event_credentials
            @contextmanager
            def prepared(*args, **kwargs):
                with original(*args, **kwargs):
                    change()
                    before = frozen(world)
                    # Continue to canonical locks with every subsequent preparation blocked.
                    with monkeypatch.context() as blocked:
                        attempts = block_all_preparation(blocked)
                        observations.append(attempts)
                        def private(*args, **kwargs):
                            attempts.append("private-projection")
                            raise AssertionError("Refused source reached private projection")
                        for module, name in projection:
                            blocked.setattr(module, name, private)
                        try:
                            with no_writes():
                                yield
                        finally:
                            assert attempts == [] and frozen(world) == before
            timing.setattr(preparation, "prepare_event_credentials", prepared)
        yield observations
        assert reads == []
    assert observations == [[]]


def v2_registration(settings, event, actor, registration):
    import base64
    from apps.events.credentials.workflow import issue_locked, prepare_issue
    from apps.events.credentials.boundary import event_command
    from apps.events.models import EventRegistration
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": base64.b64encode(b"r" * 32).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = base64.b64encode(b"s" * 32).decode()
    EventRegistration.objects.filter(pk=registration.pk).update(credential_mode="v2")
    registration.refresh_from_db()
    from tests.events.admitted_setup_r41_cx11a import admitted
    with admitted(event, actor, command="credentials.workflow.command", permission="check_in"):
        material = prepare_issue(event.pk, registration.pk)
    with event_command(event.pk, actor=actor, permission="check_in", account_ids=(registration.member_id,)) as (locked, actor):
        registration.event = locked
        issue_locked(locked, registration, actor=actor, prepared=material)
