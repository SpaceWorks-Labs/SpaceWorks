"""Read-only admission before the shared boundary prepares independent key rows.

These are the existing service checks, repeated before preparation; the locked
checks remain authoritative. The structural inventory test closes this list to
new decorated entry points until their standing and gates have been reviewed.
"""
from importlib import import_module

from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.accounts.models import User
from apps.accounts.claim_sessions import carry_claim_context
from apps.makerspaces.guards import require_module
from . import event_authority
from .models import EventRegistration
from apps.payments.constants import PAID_OR_WAIVED_PAYMENT_STATUSES


PERMISSIONS = {
    "services_lifecycle": "publish_schedule", "services_series_lifecycle": "publish_schedule",
    "services_website_assets": "edit_details", "services_website": "publish_schedule",
    "website_delays": "publish_schedule", "short_links": "publish_schedule",
    "online_delivery": "edit_details", "services_attendance_correction": "check_in",
}
LOCAL_GATES = frozenset({"attendance_confirmation", "checkin_lists", "contributions.crew_workflow"})


def fresh_actor(actor):
    from apps.accounts.native_session import is_native_session
    native = is_native_session(actor)
    actor = carry_claim_context(actor, User.objects.filter(pk=actor.pk).first()) if actor is not None else None
    if not event_authority._active(actor) or any(getattr(actor, field, None) for field in (
            "retired_at", "deletion_requested_at", "account_purged_at")):
        raise PermissionDenied()
    actor.native_device_session = native
    return actor


def preflight(function, values, target, permission=False):
    module = function.__module__.removeprefix("apps.events.")
    name = function.__name__
    target = type(target).objects.select_related("makerspace").get(pk=target.pk)
    actor = values.get("actor")
    if actor is not None:
        actor = fresh_actor(actor)
    if module == "badge_prints":
        from .badge_prints import receipt_admission
        receipt_admission(target, actor=actor, method=values.get("method"),
                          source_revalidate=values.get("source_revalidate"))
    if module == "services_checkin":
        from .services_checkin import attendance_admission
        attendance_admission(target, actor=actor, source=values.get("source", "online"),
            lease=values.get("lease"), session_id=values.get("session_id"), station_version=values.get("station_version"),
            source_revalidate=values.get("source_revalidate"))
    if module == "services_checkin_roster":
        from .services_checkin_roster import roster_admission
        roster_admission(target, actor=actor, kind=values["kind"], session_id=values.get("session_id"),
            station_version=values.get("station_version"), source_revalidate=values.get("source_revalidate"))
    registration = values.get("registration")
    if registration is not None:
        registration = get_object_or_404(EventRegistration, pk=registration.pk, event=target)
        registration.event = target
    # Owner metadata always precedes the owning switches.
    if module == "attendance_confirmation" and name == "reply":
        if actor is None or registration.member_id != actor.pk:
            raise NotFound()
    if module == "services_registration_state" and name == "cancel_registration":
        if values.get("member_cancel"):
            if actor is None or registration.member_id != actor.pk:
                raise NotFound()
        elif actor is not None:
            event_authority.require(actor, target, "manage_registrations")
    if module == "services_registration_own" and (actor is None or registration.member_id != actor.pk):
        raise NotFound()
    if module == "contributions.crew_workflow" and name == "end" and values.get("own"):
        from .contributions.models_crew import EventCrewMember
        get_object_or_404(EventCrewMember, pk=values["crew_id"], event=target, member=actor)
    if module == "transfers":
        if name in {"offer_transfer_once", "cancel_transfer"} and (actor is None or registration.member_id != actor.pk):
            raise NotFound()
        if name == "_accept":
            from .models import EventTicketTransfer
            from django.utils import timezone
            transfer = get_object_or_404(EventTicketTransfer, pk=values["transfer_id"], registration=registration,
                token_digest=values["transfer_token_digest"], status="pending", expires_at__gt=timezone.now())
            if actor is None or registration.member_id != transfer.from_member_id:
                raise NotFound()
            # The bearer proves link standing without decrypting its address.
            # R8-3/520: recipient prerequisites precede dependent feature gates.
            from apps.makerspaces.platform import module_enabled
            from apps.presence.guard import MemberPresenceRequired
            if target.registration_audience == "members" and not all(
                    module_enabled(target.makerspace, key) for key in ("membership", "member_accounts")):
                raise MemberPresenceRequired()
    if module == "orders_type_change" and (actor is None or registration.member_id != actor.pk):
        raise NotFound()
    if module == "orders_claims":
        from .models import EventOrderSeat
        from .orders_claims import require_claim_standing
        if actor is None:
            raise NotFound()
        seat = get_object_or_404(EventOrderSeat, pk=values["seat_id"], event=target)
        require_claim_standing(seat, actor, claim_token_digest=values.get("claim_token_digest"),
                               buyer_owned=values.get("buyer_owned", False))
    if module == "orders_cancel" and name in {"_cancel_event", "_cancel_series"}:
        from .models import EventOrder
        get_object_or_404(EventOrder, pk=values["order_id"], makerspace=target.makerspace, buyer=actor)
    if permission is not False:
        event_authority.require(actor, target, permission)
    elif module in PERMISSIONS:
        if name == "_save_content":
            from .website_preparation import require_content_authority
            event_authority.require(actor, target, "view")
            if not (event_authority.can(actor, target, "edit_details")
                    or event_authority.can(actor, target, "publish_schedule")):
                raise PermissionDenied()
            require_content_authority(target, actor, values["data"])
        else:
            event_authority.require(actor, target, PERMISSIONS[module])
    if module in {"services_event_details", "services_series_update"}:
        changes = values.get("changes", {})
        affected = set(changes) | set(values.get("inherit_fields", ()))
        from .services_series_templates import RECURRENCE_FIELDS
        dates = {"starts_at", "ends_at"} if module == "services_event_details" else RECURRENCE_FIELDS
        if affected & dates:
            event_authority.require(actor, target, "publish_schedule")
        if affected - dates or not affected:
            event_authority.require(actor, target, "edit_details")
        if "payment_amount" in affected:
            event_authority.require(actor, target, None)
    if module == "services_checkin" and actor is not None:
        event_authority.require(actor, target, "check_in")
    if module == "contributions.crew_workflow" and name == "signup":
        from .hackathons.admission_transactions import require_member
        require_member(actor)
    require_module(target.makerspace, "events")
    if module in LOCAL_GATES:
        import_module("apps.events." + module).require_feature(target)
    if module == "contributions.crew_workflow":
        from .contributions.crew_workflow import check_kind
        check_kind(target, values.get("kind") or values.get("changes", {}).get("kind"))
        if name == "end" and not values.get("own"):
            event_authority.require(actor, target, "manage_volunteers")
        if name == "signup":
            from .models_participation import EventParticipationSettings
            from .hackathons.admission_errors import fail
            from django.utils.translation import gettext
            if not EventParticipationSettings.for_event(target).crew_signup_open:
                fail("not_found", gettext("Not found."), status=404)
    if module in {"services_website", "services_website_assets", "website_delays"}:
        from .feature_gates import require_feature
        require_feature(target, "events.website")
    if module == "services_lifecycle" and name == "publish" and values.get("publish_website"):
        from .feature_gates import require_feature
        require_feature(target, "events.website")
    if module == "services_checkin":
        from .services_checkin import FEATURE_SOURCES
        if values.get("source") in FEATURE_SOURCES:
            from .feature_gates import require_feature
            require_feature(target, "events.offline_checkin")
    if module == "short_links":
        from .feature_gates import require_feature
        require_feature(target, "events.short_links")
    if module in {"transfers", "orders_type_change"} and name != "cancel_transfer":  # taking an offer back is always open
        from .transfers import require_transfers
        require_transfers(registration, **({"flag": "type_changes_allowed"} if module == "orders_type_change" else {}))
        if module == "transfers" and name == "_accept":
            from .registration_access import require_registration_access
            require_registration_access(target, actor)
    if module == "orders_checkout":
        from .orders_checkout import require_orderable
        require_orderable(target, values["member"], values["request"])
        from .feature_gates import require_feature
        require_feature(target, "events.orders")
        if values["request"].get("addons"):
            require_feature(target, "events.addons")
    if module == "orders_claims":
        from .feature_gates import require_feature
        require_feature(target, "events.orders")
        from .registration_access import require_registration_access
        require_registration_access(target, actor)
        from .inline_forms import require_preparation_gates
        require_preparation_gates(target, values.get("values", {}).get("inline_forms") or {})
    if module == "passes" and name == "place_pass_order":
        from .passes import _require_feature
        _require_feature(target)
        from .passes import covered_occurrences
        from .registration_access import require_registration_access
        for occurrence in covered_occurrences(target):
            require_registration_access(occurrence, values["member"])
    if module == "services_registration":
        from .registration_access import require_registration_access, require_staff_registration_access
        how = {"collaborative": values.get("collaborative", False), "via": values.get("via_makerspace")}
        if values.get("staff_registration"):
            event_authority.require(actor, target, "manage_registrations")
            require_staff_registration_access(target, values.get("member"), actor, **how)
        else:
            require_registration_access(target, values.get("member"), **how)
        from .inline_forms import require_preparation_gates
        require_preparation_gates(target, values.get("inline_forms") or {})
    if module == "online_delivery":
        from apps.makerspaces.folded_capabilities import require_capability
        from .online_delivery import FEATURE, stored_join_url, validate_join_url
        mode, url = values.get("delivery_mode"), values.get("join_url_value")
        if (mode is not None and mode != target.delivery_mode
                or url is not None and validate_join_url(url) != stored_join_url(target)):
            require_capability(target.makerspace, FEATURE)


def _matches_order_amount(order, payment):
    """Compare entered price and collected gross to the immutable ledger figures."""
    from decimal import Decimal, InvalidOperation
    from apps.payments.tax.engine import q
    entered = q(order.total, order.currency)
    snapshot = payment.tax_snapshot
    if not snapshot:
        return payment.amount == entered
    try:
        return (snapshot["currency"] == order.currency
                and Decimal(snapshot["entered_amount"]) == entered
                and Decimal(snapshot["figures"]["gross"]) == payment.amount)
    except (KeyError, TypeError, InvalidOperation):
        return False


def require_paid_settlement(target, order_id, actor, *, locked=False):
    """Internal admission for an existing, verified ledger payment; never a purchase."""
    from .models import EventOrder, EventSeries
    from .orders_settlement import order_payment
    rows = EventOrder.objects.select_for_update() if locked else EventOrder.objects
    scope = {"series_id": target.pk} if isinstance(target, EventSeries) else {"event_id": target.pk}
    order = get_object_or_404(rows, pk=order_id, makerspace_id=target.makerspace_id, **scope)
    payment = order_payment(order, locked=locked)
    if (actor is None or order.buyer_id != actor.pk or order.total <= 0 or payment is None
            or payment.status not in PAID_OR_WAIVED_PAYMENT_STATUSES or not _matches_order_amount(order, payment)
            or payment.currency != order.currency or payment.member_id != order.buyer_id):
        raise NotFound()
    return order
