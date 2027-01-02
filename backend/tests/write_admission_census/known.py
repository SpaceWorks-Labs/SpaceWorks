"""Reviewed route variants and the existing QR, D13, bulk and event builders."""

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

from django.urls import reverse
from django.utils import timezone

from tests.census.adapters import d07_sweep_batch19_qr as qr_builder
from tests.census.switches_census_D13 import world
from tests.census.test_connections_census_D13_write_routes import route as d13_route
from tests.return_helpers import make_member
from tests.write_admission_census.desk_builders import DESK_BUILDERS
from tests.write_admission_census.family_builders import FAMILY_BUILDERS, PAYMENT_RAIL_CASES
from tests.write_admission_census.public_builders import PUBLIC_BUILDERS
from tests.write_admission_census.station_builders import KIOSK_CASES


QR_CASES = qr_builder.CASES | {("qr-revoke", "POST")}
D13_CASES = {
    ("inventory-import-apply", "POST"): "bulk_import",
    ("stocktakes", "POST"): "stocktake",
    ("evidence-upload-url", "POST"): "evidence_uploads",
}
BULK_CASES = {
    ("admin-bulk-requests", "POST"): ("requests", "accept"),
    ("admin-bulk-bookings", "POST"): ("bookings", "reject"),
    ("admin-bulk-refund-cases", "POST"): ("refund-cases", "decline"),
}
EVENT_CASES = {
    ("admin-event-list-create", "POST"): ("draft_partner", "draft_other_host"),
    ("admin-event-collaborators", "PUT"): ("invite", "replace"),
    ("admin-event-collaboration-remove", "POST"): ("remove",),
    ("admin-event-collaboration-respond", "POST"): ("respond_host", "respond_partner"),
    ("admin-event-series-collaborators", "PUT"): ("series_invite", "series_replace"),
    ("admin-event-series-collaboration-remove", "POST"): ("series_remove",),
    ("admin-event-series-collaboration-respond", "POST"): ("series_respond",),
    ("admin-event-series-detail", "PATCH"): ("series_update",),
    ("admin-event-detail", "DELETE"): ("delete_draft",),
    ("admin-bulk-event-registrations", "POST"): ("bulk",),
}
AUDIT_AND_EXPORT_CASES = {
    ("admin-audit-verifications", "POST"): 202,
    ("data-export-list-create", "POST"): 201,
    ("data-export-download-url", "POST"): 200,
}
ARCHIVE_CASES = {
    ("admin-makerspace-archive-requests", "POST"): 201,
    ("admin-makerspace-archive-request-withdraw", "POST"): 200,
}
CASES = (QR_CASES | D13_CASES.keys() | EVENT_CASES.keys() | BULK_CASES.keys()
         | AUDIT_AND_EXPORT_CASES.keys() | ARCHIVE_CASES.keys() | FAMILY_BUILDERS.keys() | PAYMENT_RAIL_CASES
         | DESK_BUILDERS.keys() | KIOSK_CASES.keys() | PUBLIC_BUILDERS.keys())


def build_request(key, variant, monkeypatch, settings):
    name, method = key
    builders = {**FAMILY_BUILDERS, **DESK_BUILDERS, **PUBLIC_BUILDERS}
    if key in builders:
        path, body, space, actor, status = builders[key](key, settings, monkeypatch)
        return actor, path, body, space.pk, status, None
    if key in QR_CASES:
        return _qr_request(name, method)
    if key in D13_CASES:
        return _d13_request(name, method, monkeypatch)
    if key in BULK_CASES:
        return _bulk_request(name, method)
    if key in EVENT_CASES:
        return _event_request(name, variant)
    if key in AUDIT_AND_EXPORT_CASES:
        settings.CLOUD_TASK_PROFILE = "brokerless"
        return _audit_or_export_request(key)
    if key in ARCHIVE_CASES:
        settings.CLOUD_TASK_PROFILE = "brokerless"
        return _archive_request(key)
    raise KeyError(key)


def _audit_or_export_request(key):
    from tests.data_export.test_api import available_job

    name, _ = key
    space = world("admission-audit-export", set())
    actor = make_member("admission-audit-export-manager", space)
    kwargs = {"makerspace_id": space.pk}
    if name == "data-export-download-url":
        kwargs["job_id"] = available_job(space, actor).pk
    return actor, reverse(name, kwargs=kwargs), {}, space.pk, AUDIT_AND_EXPORT_CASES[key], None


def _archive_request(key):
    from apps.makerspaces.models import MakerspaceArchiveRequest

    name, _ = key
    space = world("admission-archive", set())
    actor = make_member("admission-archive-manager", space)
    kwargs = {"makerspace_id": space.pk}
    body = {"reason": "The workshop is closing."}
    if name == "admin-makerspace-archive-request-withdraw":
        pending = MakerspaceArchiveRequest.objects.create(makerspace=space, requested_by=actor, **body)
        kwargs["pk"], body = pending.pk, {}
    return actor, reverse(name, kwargs=kwargs), body, space.pk, ARCHIVE_CASES[key], None


def _qr_request(name, method):
    space = world("admission-qr", {"qr_management", "qr_print_batches", "scanner", "staff_admin"})
    actor = make_member("admission-qr-manager", space)
    local = SimpleNamespace(space=space, actor=actor)
    builder_name = qr_builder.SCAN if name == "qr-revoke" else name
    kwargs, body, _query, witness = qr_builder.control((builder_name, method), local)
    expected = 200 if name in {qr_builder.REBIND, qr_builder.RESOLVE, "qr-revoke"} else 201
    if name == "qr-revoke":
        kwargs, body = {"pk": witness[0].pk}, {}
    return actor, reverse(name, kwargs=kwargs), body, space.pk, expected, None


def _d13_request(name, method, monkeypatch):
    from apps.evidence import services_upload

    space = world("admission-d13", {"bulk_import", "stocktake"}, features={"stocktake.discipline"})
    actor = make_member("admission-d13-manager", space)
    monkeypatch.setattr(services_upload, "presigned_upload", Mock(return_value={"url": "https://uploads.example.test", "fields": {}}))
    path, body, expected = d13_route(space, D13_CASES[name, method])
    return actor, path, body, space.pk, expected, None


def _bulk_request(name, method):
    from tests.completeness.test_bulk_lookup_contract import _row, _space, _url
    from tests.events.ticketing_helpers import account

    kind, decision = BULK_CASES[name, method]
    space = _space("admission-bulk")
    actor = make_member("admission-bulk-manager", space)
    row = _row(kind, space, account(), actor)
    return actor, _url(kind, decision, space), {"ids": [row.pk], "reason": "Reviewed"}, space.pk, 200, row.pk


def _event_request(name, variant):
    from apps.events import collaborator_services, services_series_collaboration
    from apps.events.models import Event, EventRegistration
    from tests.events.checkin_helpers import register
    from tests.events.test_event_series_collaboration import make_series
    from tests.events.ticketing_helpers import open_event

    partner = world("admission-partner", {"events"})
    host = world("admission-host", {"events"})
    actor_space = partner if variant == "draft_other_host" else host
    actor = make_member("admission-host-manager", actor_space)
    if variant.startswith("draft_"):
        starts = timezone.now() + timedelta(days=2)
        body = {"title": "Locked draft", "starts_at": starts.isoformat(),
                "ends_at": (starts + timedelta(hours=1)).isoformat()}
        if variant == "draft_other_host":
            from apps.accounts.rbac import Action
            from apps.organizations.models import Organization, OrganizationMakerspace, OrganizationMembership

            # The URL uses delegated organization authority. A direct staff role
            # there would pin the session to the URL's space before host selection.
            organization = Organization.objects.create(name="Admission organizers", slug="admission-organizers")
            OrganizationMakerspace.objects.create(organization=organization, makerspace=host,
                                                   relationship=OrganizationMakerspace.Relationship.MANAGER)
            OrganizationMembership.objects.create(organization=organization, user=actor,
                                                  granted_actions=[Action.MANAGE_EVENTS])
            body["host_makerspace_id"] = partner.pk
        else:
            body["collaborator_slugs"] = [partner.slug]
        return actor, reverse(name, args=[host.pk]), body, partner.pk, 201, None

    if variant == "series_update":
        series, _ = make_series(host, actor)
        return actor, reverse(name, args=[series.pk]), {"title": "Locked edit"}, host.pk, 200, None
    if variant == "delete_draft":
        starts = timezone.now() + timedelta(days=2)
        draft = Event.objects.create(makerspace=host, title="Draft to remove", starts_at=starts,
                                     ends_at=starts + timedelta(hours=1), created_by=actor)
        return actor, reverse(name, args=[draft.pk]), {}, host.pk, 204, None

    if variant == "bulk":
        from tests.fixed_roles.helpers import assign_builtin_roles

        assign_builtin_roles(actor, partner, "space_manager")
        rows = [register(open_event(space, registration_requires_approval=True),
                         status=EventRegistration.Status.PENDING_APPROVAL) for space in (host, partner)]
        return actor, reverse(name, args=["reject"]), {"ids": [row.pk for row in rows]}, partner.pk, 200, rows[1].pk

    series = variant.startswith("series_")
    action = variant.removeprefix("series_")
    target = make_series(host, actor)[0] if series else open_event(host)
    body, expected, pk = {"slugs": [partner.slug]}, 200, target.pk
    if action != "invite":
        service = services_series_collaboration if series else collaborator_services
        service.invite_collaborators(target, actor=actor, slugs=[partner.slug])
        invitation = target.collaborators.get() if series else target.collaborators.get(makerspace=partner)
        if action == "replace":
            body = {"slugs": []}
        elif action == "remove":
            pk, body, expected = invitation.pk, {}, 204
        else:
            actor = make_member("admission-partner-manager", partner)
            pk, body = invitation.pk, {"accept": True}
    freeze_tenant = host if action == "respond_host" else partner
    return actor, reverse(name, args=[pk]), body, freeze_tenant.pk, expected, None
