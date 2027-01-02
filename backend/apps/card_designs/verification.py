"""The public "is this card valid?" check (SPEC §7, #71, #132).

Minimal by design: status, issuer, programme/plan/event, number and valid-until; the
holder's name and photo only with their opt-in (photo only while valid). Revoked
shows the issuer alone. Everything that should not be confirmed -- an unknown token,
a pending or rejected programme card, an erased holder, a switched-off feature, a
space that is unservable, archived or has the check turned off, or a request on
another tenant's host -- answers one uniform 404. No audit row per check: a daily
aggregate counter feeds the issuance report.
"""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F
from django.utils.translation import gettext
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.core.lock_order import lock_makerspaces
from apps.makerspaces.account_profile import public_display_name_for_snapshot
from apps.makerspaces.account_profile_minors import minor_without_consent

from .holders import registered
from .models import CardVerifyCheckDay, CardVerifyToken
from .tokens import SHAPE

KIND_OF = {"member_card": "space", "programme_card": "organisation", "event_card": "event", "staff_card": "space"}


@transaction.atomic
def _count(makerspace_id, makerspace=None):
    from apps.makerspaces.local_time import to_local
    if makerspace is None:
        from apps.makerspaces.models import Makerspace
        makerspace = Makerspace.objects.only("timezone").get(pk=makerspace_id)
    lock_makerspaces((makerspace_id,), role="write")
    day = to_local(makerspace, timezone.now()).date()  # the space's own day, not the UTC day
    updated = CardVerifyCheckDay.objects.filter(makerspace_id=makerspace_id, day=day).update(count=F("count") + 1)
    if not updated:
        row, created = CardVerifyCheckDay.objects.get_or_create(makerspace_id=makerspace_id, day=day,
                                                                defaults={"count": 1})
        if not created:
            CardVerifyCheckDay.objects.filter(pk=row.pk).update(count=F("count") + 1)


def _host_ok(request, makerspace_id):
    if request is None:
        return True
    from apps.makerspaces.public_profile_access import _request_tenant_ids
    return all(pk == makerspace_id for pk in _request_tenant_ids(request))


def _photo_url(card):
    from .storage import signed_url
    key = getattr(card, "photo_object_key", "")
    if not key:
        return None
    # A photo no staff member has accepted (pending or rejected) never reaches a public page; "none" is the
    # pre-approval-era / approval-off state and "approved" is the reviewed one (SECURITY-REVIEW-JOIN F-3).
    if getattr(card, "photo_review_state", "none") not in ("none", "approved"):
        return None
    try:
        return signed_url(key)
    except Exception:
        return None


def check(token, request=None):
    if not isinstance(token, str) or not SHAPE.fullmatch(token):
        raise NotFound()
    row = CardVerifyToken.objects.select_related("makerspace").filter(token=token).first()
    if row is None:
        raise NotFound()
    from apps.makerspaces.servability import is_servable
    kind = row.holder_kind
    spec = registered().get(kind)
    card = spec.model().objects.filter(pk=row.holder_id, makerspace_id=row.makerspace_id).first() if spec else None
    if (card is None or not is_servable(row.makerspace) or not spec.switched_on(card)
            or not spec.public_verify(card) or not _host_ok(request, row.makerspace_id)):
        raise NotFound()
    standing = spec.standing(card)
    if standing is None:
        raise NotFound()
    if row.retired_at is not None:
        standing = "revoked"
    from apps.tenant_migration.gate_errors import SourceMigrationGateError

    try:
        _count(row.makerspace_id, row.makerspace)
    except SourceMigrationGateError:
        # A frozen source can still serve the public check without advancing its report counter.
        pass
    issuer = spec.issuer(card)
    result = {"status": standing, "valid": standing == "valid", "issuer": issuer, "label": None, "number": None,
              "valid_until": None, "holder": None, "note": "", "checked_at": timezone.now(),
              "timezone": getattr(row.makerspace, "timezone", "") or "UTC"}
    if standing == "revoked":
        if row.retired_reason == CardVerifyToken.Retired.REISSUED:
            result["note"] = gettext("A newer card was issued.")
        return result
    if kind == "staff_card":
        result["staff_card"] = True
    values = spec.snapshot(card)
    result["label"] = _label(kind, card, values)
    result["number"] = values.get("number") or None
    result["valid_until"] = values.get("valid_until") or None
    name = values.get("name") if getattr(card, "verify_show_name", False) else None
    photo = _photo_url(card) if standing == "valid" and getattr(card, "verify_show_photo", False) else None
    account_id = spec.account_id(card) if name or photo else None
    if account_id is not None:
        user = get_user_model().objects.filter(pk=account_id).first()
        if user is not None and user.deletion_requested_at:
            name = photo = None  # a deleted account shows no person, also before the purge runs
        elif user is not None and minor_without_consent(user):
            # Decision 2233: the card is still confirmed, the child is not shown.
            name, photo = gettext("Name withheld") if name else None, None
        elif name:
            name = public_display_name_for_snapshot(name, user)
    if name or photo:
        result["holder"] = {"name": name, "photo_url": photo}
    return result


def _label(kind, card, values):
    if kind == "member_card":
        from apps.makerspaces.models import MemberCardSettings
        settings_row = MemberCardSettings.objects.filter(makerspace_id=card.makerspace_id).first()
        return values.get("plan") or None if settings_row is None or settings_row.verify_show_plan else None
    if kind == "staff_card":
        return gettext("Staff: %(roles)s") % {"roles": values.get("roles", "")} if values.get("roles") else gettext("Staff")
    if kind == "programme_card":
        return values.get("programme") or None
    return values.get("event") or None
