"""D07 inventory lane B, second shard: member-world state hooks (`PRESEED`), each leaving the ACTOR's own rows in the world through the
real writers. Called only by the lane's own probes (test_inv_lane_b_01_D07), never by the shared staff probes. Imports are lazy and
every hook returns at once for an operation outside its route set, so importing or loading this shard cannot affect another lane."""


def _name(operation):
    return operation.bare_name.split(":")[-1]


# Member-world state: `hook(operation, home_world, fixture)` leaves the ACTOR's own rows in `home_world.objects` under their
# model label, so the generic binding (`local_row`) addresses them. Called by the lane's probes only (never by the shared one).
REGISTRATION_ROUTES = frozenset({
    "member-event-ticket", "member-event-ticket-png", "member-event-registration-calendar", "member-event-registration-cancel",
    "member-event-registration-ticket", "member-ticket-change-type", "member-ticket-transfer",
    "member-event-checkin-qr", "member-event-equipment", "member-event-feedback", "member-event-certificate-download",
})
ATTENDED_ROUTES = frozenset({"member-event-feedback", "member-event-certificate-download"})
NOTICE_ROUTES = frozenset({"member-space-notice-dismiss", "member-space-notices", "public-space-notices"})


def own_registration(operation, home, fixture):
    """The member's own registration in the home event (registered through the production-shaped helper)."""
    if _name(operation) not in REGISTRATION_ROUTES:
        return
    from apps.events.models import Event, EventRegistration
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    from tests.events.checkin_helpers import register
    event = local_row(Event, home)
    with boundary_tenant_write(home.space.pk):
        row = EventRegistration.objects.filter(event=event, member=home.actor).first() or register(
            event, home.actor, status="attended" if _name(operation) in ATTENDED_ROUTES else "registered")
        if _name(operation) == "member-event-feedback":
            from apps.events.models import EventFeedbackSurvey
            EventFeedbackSurvey.objects.get_or_create(event=event, defaults={
                "title": "D07 lane B survey",
                "questions": [{"id": "q1", "label": "Rating", "type": "number", "options": [], "required": True}]})
    home.objects["events.EventRegistration"] = row


def live_notice(operation, home, fixture):
    """A live notice (public audience, so the public list and the member list both show it) posted by the real writer."""
    if _name(operation) not in NOTICE_ROUTES:
        return
    from apps.notifications import notices
    from apps.notifications.models_notices import SpaceNotice
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    with boundary_tenant_write(home.space.pk):
        row = notices.post(fixture.staff_actor, home.space.pk, {"title": "D07 lane B notice", "audience": "public"})
    home.objects[SpaceNotice._meta.label] = row


CERTIFICATE_ROUTES = frozenset({"member-event-certificate-download", "events-programme-member-certificates", "events-programme-member-certificate-holder-name",
                                "events-programme-member-certificate-png", "events-programme-member-certificate-share-image"})
FEED_ROUTES = frozenset({"member-personal-calendar-feed"})
TRANSFER_ROUTES = frozenset({"member-ticket-transfer", "member-ticket-change-type"})
SECOND_TICKETS = {}  # space id -> the free ticket type a registration changes TO (the body names it)


CERTIFICATE_PDFS = {}


class FakeCertificateClient:
    """In-memory stand-in for the certificate bucket client (`outputs._client`): serves the issued PDF bytes by key."""

    def get_object(self, Bucket, Key):  # noqa: N803  (boto3 signature)
        from io import BytesIO
        return {"Body": BytesIO(CERTIFICATE_PDFS[Key])}


def issued_pdf():
    from io import BytesIO
    from reportlab.pdfgen.canvas import Canvas
    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=(200, 100), invariant=1)
    canvas.drawString(10, 50, "D07 lane B certificate")
    canvas.save()
    return buffer.getvalue()


def own_certificate(operation, home, fixture):
    """The member's own ACTIVE attendance certificate for the home event (ORM row shaped like the census fixtures; the PNG and share
    routes still read the stored PDF, which needs object storage: see the report)."""
    if _name(operation) not in CERTIFICATE_ROUTES:
        return
    from apps.events.models import Event, EventAttendanceCertificate
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    event = local_row(Event, home)
    registration = home.objects.get("events.EventRegistration")
    if registration is None:
        from apps.events.models import EventRegistration
        from tests.events.checkin_helpers import register
        with boundary_tenant_write(home.space.pk):
            registration = EventRegistration.objects.filter(event=event, member=home.actor).first() or register(
                event, home.actor, status="attended")
    import hashlib
    pdf, key = issued_pdf(), f"events/{home.space.pk}/d07b-certificate.pdf"
    CERTIFICATE_PDFS[key] = pdf
    with boundary_tenant_write(home.space.pk):
        row = EventAttendanceCertificate.objects.filter(recipient_member=home.actor, event=event).first() or \
            EventAttendanceCertificate.objects.create(
                registration=registration, event=event, recipient_member=home.actor, revision=1,
                recipient_name=home.actor.display_name, event_title=event.title, event_starts_at=event.starts_at,
                event_ends_at=event.ends_at, issuer_name=home.space.name,
                object_key=key, status="active", size_bytes=len(pdf), sha256=hashlib.sha256(pdf).hexdigest())
    home.objects["events.EventAttendanceCertificate"] = row


def own_calendar_feed(operation, home, fixture):
    """The member's live shift feed through the production issuer (the digest is writer-owned: only the real writer makes it)."""
    if _name(operation) not in FEED_ROUTES:
        return
    from apps.events import calendar_feed_tokens as tokens
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    with boundary_tenant_write(home.space.pk):
        row, _raw = tokens.issue_or_rotate(home.space, home.actor, "shifts")
    home.objects["events.PersonalCalendarFeed"] = row


def transfers_on(operation, home, fixture):
    """Transfers and type changes are per-event selling rules; switch them on through the model's own settings row."""
    if _name(operation) not in TRANSFER_ROUTES:
        return
    from apps.events.models import Event, EventSalesSettings
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    event = local_row(Event, home)
    # `ticketing.available_ticket_types` lists nothing while the ticket-types feature is off, so the type to change TO would be refused.
    features = sorted({*home.space.enabled_features, "events.ticket_types"})
    Makerspace.objects.filter(pk=home.space.pk).update(enabled_features=features)
    home.space.enabled_features = features
    with boundary_tenant_write(home.space.pk):
        EventSalesSettings.objects.update_or_create(event=event, defaults={
            "makerspace": home.space, "transfers_allowed": True, "type_changes_allowed": True, "transfer_cutoff_hours": 0})
        from decimal import Decimal
        from apps.events.models import EventTicketType
        if _name(operation) == "member-ticket-change-type":  # a second, free, on-sale type to change to
            second, _made = EventTicketType.objects.get_or_create(event=event, name="D07 lane B second ticket", defaults={
                "makerspace": home.space, "amount": Decimal("0"), "pricing_mode": "fixed"})
            SECOND_TICKETS[home.space.pk] = second.pk


NOTICE_IMAGE_ROUTES = frozenset({"member-space-notice-image", "public-space-notice-image"})


NOTICE_IMAGES = {}  # object key -> bytes: the in-memory picture store the member fixture serves from


def notice_image(operation, home, fixture):
    """A live public notice WITH a picture. The upload pipeline (`set_image`) holds a source-gate lock for the rest of the test
    transaction, which the census dispatch refuses, so the asset is the page builder's own model (`local_row`) with its bytes in the
    in-memory store, attached to the notice by the same column `set_image` writes."""
    if _name(operation) not in NOTICE_IMAGE_ROUTES:
        return
    from io import BytesIO
    from PIL import Image
    from apps.makerspaces.models_public_pages import MakerspacePublicPageAsset
    from apps.notifications import notices
    from apps.notifications.models_notices import SpaceNotice
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    data = BytesIO()
    Image.new("RGB", (24, 24), "white").save(data, format="WEBP")
    with boundary_tenant_write(home.space.pk):
        notice = notices.post(fixture.staff_actor, home.space.pk, {"title": "D07 lane B picture", "audience": "public"})
    base = local_row(MakerspacePublicPageAsset, home)
    # `public_page_assets.owns` proves the picture belongs to the space by its key prefix (pages/makerspaces/<space>/<page>/): the census
    # row's key is arbitrary and a saved asset is immutable (trigger), so a second asset of the same page is saved under the owner prefix.
    from apps.makerspaces import public_page_assets
    key = public_page_assets.prefix("makerspace", home.space.pk, base.page_id) + "d07-lane-b-notice.webp"
    with boundary_tenant_write(home.space.pk):
        asset = MakerspacePublicPageAsset.objects.filter(object_key=key).first() or MakerspacePublicPageAsset.objects.create(
            page=base.page, object_key=key, size_bytes=len(data.getvalue()), alt_text="D07 alt")
    NOTICE_IMAGES[asset.object_key] = data.getvalue()
    with boundary_tenant_write(home.space.pk):
        SpaceNotice.objects.filter(pk=notice.pk).update(image_asset=asset, image_alt="D07 alt")
    notice.refresh_from_db()
    home.objects[SpaceNotice._meta.label] = notice


STAFF_SEEDED_ROUTES = frozenset({"events-programme-member-crew-signup", "events-programme-member-crew-withdraw",
                                 "events-programme-member-my-prizes"})


def staff_seeded_programme(operation, home, fixture):
    """The programme family seeds (crew settings, judged prizes ...) are staff writes: D02 builds them with the world ACTOR, which a
    plain member is not (PermissionDenied). Build them with the STAFF actor over the same rows, then mark the family seeded for the
    member actor so `d07_workflow_rows.prepare_family` finds the state instead of re-running the staff writers as the member."""
    if _name(operation) not in STAFF_SEEDED_ROUTES:
        return
    from types import SimpleNamespace
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters import d02_workflow_worlds as d02
    from tests.census.adapters.d07_workflow_rows import programme_rows
    from tests.census.adapters.serializer_factory_D06 import World
    cls = operation.cls
    owner = cls.__module__ + "." + cls.__qualname__
    shim = SimpleNamespace(view_key=owner, callback=operation.callback, method=operation.method, path=operation.path,
                           name=operation.name, key=operation.key, cls=cls, bare_name=operation.bare_name)
    staff_world = World(space=home.space, actor=fixture.staff_actor, objects=dict(home.objects))
    with boundary_tenant_write(home.space.pk):
        scratch = World(space=home.space, actor=fixture.staff_actor, objects=dict(programme_rows(staff_world)))
        d02.for_operation(shim, scratch)
    home.objects.update({name: row for name, row in scratch.objects.items() if hasattr(row, "_meta")})
    d02._SEEDED.add((home.space.pk, home.actor.pk, home.objects["event"].pk, owner))
    if _name(operation) in {"events-programme-member-crew-signup", "events-programme-member-crew-withdraw"}:
        from apps.events.models_participation import EventParticipationSettings  # the crew link must be open for a signup
        with boundary_tenant_write(home.space.pk):
            EventParticipationSettings.objects.update_or_create(
                event=home.objects["event"], defaults={"makerspace_id": home.space.pk, "crew_signup_open": True})


APPROVAL_ROUTES = frozenset({"events-programme-member-certificate-approvals", "events-programme-member-certificate-approve",
                             "events-programme-member-certificate-approval-preview"})


def certificate_signatory(operation, home, fixture):
    """The member is slot-1 signatory of a home event whose design prints that slot and requires approval (policy row, design
    revision and signatory, the way the certificate tests build them; the approval itself is the route under test)."""
    if _name(operation) not in APPROVAL_ROUTES:
        return
    from django.apps import apps
    from apps.events.models import Event
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    event = local_row(Event, home)
    policy = apps.get_model("events", "EventCertificatePublicationPolicy")
    revision = apps.get_model("events", "EventCertificateTemplateRevision")
    signatory = apps.get_model("events", "EventCertificateSignatory")
    with boundary_tenant_write(home.space.pk):
        policy.objects.update_or_create(event=event, defaults={"enabled": True, "signatory_approval_required": True})
        from copy import deepcopy
        from tests.events.programme.certificates.test_layers import document
        parameters = deepcopy(document())  # a valid design document, plus a signature layer for slot 1
        parameters["layers"].append({
            "id": "0b9c1a3e-1b2c-4d5e-8f90-123456789abc", "order": len(parameters["layers"]), "type": "signature",
            "signature_slot": 1, "x_mm": 200, "y_mm": 150, "width_mm": 70, "height_mm": 40, "rotation": 0,
            "font_size_pt": 11, "font_weight": 600, "align": "center"})
        design = revision.objects.filter(event=event).first() or revision.objects.create(event=event, parameters=parameters)
        # The census world already holds a slot-1 signatory of ANOTHER person; the real writer reassigns the slot to this member
        # (`.first()` returned that other row, so every home control answered 404 for "member=request.user").
        from apps.events.certificates.signatory_commands import save_signatory
        holder = save_signatory(event, actor=fixture.staff_actor, slot=1, name="D07 signatory", member_id=home.actor.pk)
    home.objects["events.EventCertificateTemplateRevision"] = design
    home.objects["events.EventCertificateSignatory"] = holder


PRESEED = [own_registration, live_notice, own_certificate, own_calendar_feed, transfers_on, notice_image,
           staff_seeded_programme, certificate_signatory]
