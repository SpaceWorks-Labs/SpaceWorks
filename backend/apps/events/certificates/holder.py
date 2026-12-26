"""What a certificate holder sees and controls (C7-C9): their list, outputs and name disclosure."""
from django.db import transaction
from django.db.models import Exists, OuterRef, Q

from apps.audit.services import record
from apps.core.closing_receipt import closing_receipt
from apps.core.lock_order import lock_makerspaces
from apps.events.models_certificates import EventAttendanceCertificate
from .merge import frozen_merge, kind_title
from .rendering import verification_url


def verifiable(row):
    """Public verification is on for this certificate and its event, and it rendered."""
    from .models import EventCertificatePublicationPolicy
    if not row.public_verification_enabled or row.status not in ("active", "revoked"):
        return False
    published = getattr(row, "event_verification_enabled", None)
    if published is None:
        published = EventCertificatePublicationPolicy.objects.filter(event_id=row.event_id, enabled=True).exists()
    return published


def project(row):
    open_ = verifiable(row)
    return {"id": row.pk, "event_id": row.event_id, "event_title": row.event_title,
            "event_date": row.event_starts_at, "issuer_name": row.issuer_name, "kind": row.kind,
            "kind_title": kind_title(row.kind), "award": frozen_merge(row).get("award", ""),
            "status": row.status, "issued_at": row.issued_at, "revision": row.revision,
            "serial": str(row.serial), "verifiable": open_, "verify_url": verification_url(row) if open_ else None,
            "holder_name_public": row.holder_name_public}


def owned(actor, space):
    """The member's own certificates issued through this space."""
    from apps.makerspaces.member_activity_service import active_membership
    from apps.makerspaces.models import MakerspaceMembership
    from apps.makerspaces.servability import servable_q
    from apps.presence.guard import require_active_account
    from .models import EventCertificatePublicationPolicy
    from apps.events.member_history import reach_hosts
    from .owner_queries import certificate_origin

    require_active_account(actor, space)
    reach_hosts(space.pk, member=actor)
    policy = EventCertificatePublicationPolicy.objects.filter(event_id=OuterRef("event_id"), enabled=True)
    rows = EventAttendanceCertificate.objects.select_related("event", "registration").filter(
        certificate_origin(space.pk), servable_q("event__makerspace"),
        recipient_member=actor, event__makerspace__enabled_modules__contains=["events"],
    )
    if active_membership(actor, space.pk) is None:
        if MakerspaceMembership.objects.filter(user=actor, makerspace=space).exists():
            return rows.none()
        rows = rows.filter(Q(registration__isnull=True) | Q(event__makerspace=space,
            registration__registration_audience__in=("accounts", "invite", "participating_organizations")))
    return rows.annotate(event_verification_enabled=Exists(policy)).order_by("-issued_at", "-pk")


def set_holder_name(row, *, actor, show):
    """Only the holder decides; audited. Changing it never touches the issued PDF."""
    with transaction.atomic():
        lock_makerspaces((row.event.makerspace_id,), role="write")
        locked = EventAttendanceCertificate.objects.select_for_update().get(pk=row.pk, recipient_member=actor)
        if locked.holder_name_public != show:
            EventAttendanceCertificate.objects.filter(pk=locked.pk).update(holder_name_public=show)
            record(actor, "event.certificate_holder_name_changed", makerspace=locked.event.makerspace,
                   target=locked, meta={"show": show})
        locked.holder_name_public = show
    return locked


# A download changes nothing in the space, so both work while it is being backed up or moved; the platform's log
# keeps the row then.
def record_png(row, *, actor):
    with closing_receipt(row.event.makerspace_id) as receipt:
        record(actor, "event.certificate_png_downloaded", makerspace=receipt.space, target=row,
               meta={"revision": row.revision})


def record_share_image(row, *, actor):
    with closing_receipt(row.event.makerspace_id) as receipt:
        record(actor, "event.certificate_share_image_downloaded", makerspace=receipt.space, target=row,
               meta={"revision": row.revision})
