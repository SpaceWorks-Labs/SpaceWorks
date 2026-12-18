"""D02 round 10 family G: attendance certificates (bulk issue, revoke, reissue) on an ended event the actor attended.

The D07 sampler cannot build an ``EventAttendanceCertificate`` (its subject, event and recipient must agree: "Certificate
event and recipient must match its subject"), and bulk issue needs a real eligible subject. Everything here goes through the
sole attendance writer, the issuance writer and the revoke command; only the render step (a worker) is skipped, exactly as
``tests/idcards_best/certs/helpers.py`` does by activating the row.
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters import d02b_chain as chain
from tests.census.adapters import d02d_claims as claims
from tests.census.adapters.d02_family_f import ADMIN, _event

CERT = ADMIN + "certificates/<int:certificate_id>/"
REVOKE, REISSUE = CERT + "revoke/", CERT + "reissue/"
BULK = ADMIN + "certificates/bulk/"


def _attended(world):
    """The actor's registration marked attended by the venue-scan writer, then the event moved into the past."""
    from apps.events.services_checkin import mark_attended_with_event
    registration = world.objects["registration"]
    registration.refresh_from_db()
    if registration.status != "attended":
        event = _event(world)
        event.location_kind = "indoor"  # attendance evidence needs a physical venue (see d02b_chain.attended)
        event.save(update_fields=["location_kind"])
        chain._confirm_application(registration)
        with chain.boundary(world), chain.at(event.starts_at + timedelta(hours=1)):
            mark_attended_with_event(registration, actor=world.actor, source="qr")
        registration.refresh_from_db()
    claims.ended(world)
    return registration


def _issued(world):
    from apps.events.certificates.issuance import create_for_subject_locked
    from apps.events.certificates.preparation import prepare_issuance
    from apps.events.credentials.boundary import event_command
    registration = _attended(world)
    if "d02g_cert" not in world.objects:
        event = _event(world)
        subject = {"subject_kind": "registration", "subject_id": registration.pk, "kind": "attendance"}
        prepared = prepare_issuance(event.pk, [subject])
        with chain.boundary(world), event_command(event.pk, account_ids=prepared.account_ids,
                                                  revalidate=prepared.revalidate) as (locked, _):
            row = create_for_subject_locked(locked, **subject, award_id=None, result_revision_id=None, prepared=prepared)
        row.status = "rendering"
        row.save(update_fields=("status",))
        row.status = "active"
        row.save(update_fields=("status",))
        world.objects["d02g_cert"] = row
    return world.objects["d02g_cert"]


def certificate_world(world, operation, actor):
    cert = _issued(world)
    if operation.path == REISSUE and cert.status != "revoked":
        from apps.events.certificates.commands import change_certificate
        event = _event(world)
        change_certificate(event.pk, cert.pk, actor=actor, action="revoke", operation_id=uuid4(),
                           expected_version=event.version, reason="staff_revoked")
        cert.refresh_from_db()


def bulk_world(world, operation, actor):
    _attended(world)


def _command_values(world, operation, serializer, bindings):
    return {"expected_version": _event(world).version}


def _bulk_values(world, operation, serializer, bindings):
    return {"subjects": [{"subject_kind": "registration", "subject_id": world.objects["registration"].pk,
                          "kind": "attendance"}],
            "all_attended": False, "publish_event_details": True, "confirmed_count": 1,
            "expected_version": _event(world).version}


HOOKS = {REVOKE: certificate_world, REISSUE: certificate_world, BULK: bulk_world}
VALUES = {REVOKE: _command_values, REISSUE: _command_values, BULK: _bulk_values}
