"""Private, scoped HTTP boundary. A read never creates a domain row."""
from django.core.exceptions import ObjectDoesNotExist
from django.http import Http404
from django.db.models import Q
from rest_framework.exceptions import NotFound
from apps.accounts.staff_identity import is_person, is_platform
from apps.accounts import rbac
from apps.accounts.claim_sessions import claim_context
from apps.accounts.reauthentication import binding
from apps.events import event_authority
from apps.events.models import Event
from apps.events.staged_forms.http import PrivateView as BasePrivateView, body, paginated
from apps.makerspaces.guards import require_module
from apps.makerspaces.origin_scope import origin_scoped_makerspace_id
from apps.makerspaces.servability import is_servable
from apps.makerspaces.space_relation import hide_from_strangers
from apps.presence.guard import require_active_principal
from apps.payments.event_payouts.errors import require
from apps.payments.payout_session import own_payout_session
from .transactions import authorize, check_origin


class PrivateView(BasePrivateView):
    def initial(self, request, *args, **kwargs):
        """Decision 2478: no token learns here whether a record exists; a person's own phone goes on (2458)."""
        super().initial(request, *args, **kwargs)
        require(own_payout_session(request), "full_session_required", status=403)

    def handle_exception(self, exc):
        from apps.payments.event_payouts.validation import PayoutValidationError
        from apps.payments.event_payouts.errors import PayoutError
        if isinstance(exc, PayoutValidationError) and exc.code == "budget_exhausted":
            exc = PayoutError(exc.code, status=409)
        elif isinstance(exc, PayoutError) and exc.status_code == 404 and exc.detail["code"] == "not_found":
            # The source gate also returns this shape for a missing tenant or event.
            exc = NotFound()
        return super().handle_exception(exc)


def check_read(request, event, *, owner=False, retained_finance=False):
    # Payee money is session-only (decision 219d): no API client, PAT or OAuth token reads it.
    require(own_payout_session(request) and (is_person(request.user) or is_platform(request.user)), "full_session_required", status=403)
    binding(request)
    require(claim_context(request.user) is None, "full_session_required", status=403)
    require_active_principal(request.user, event.makerspace)
    require_module(event.makerspace, "events")
    if not retained_finance:
        require_module(event.makerspace, "event_reimbursements")
    check_origin(request, event, owner=owner)
    return event


def member_event(request, pk, makerspace_id, *, asset_id=None, owner_lookup=None):
    require(own_payout_session(request), "full_session_required", status=403)  # decision 2458: before any lookup
    event = Event.objects.select_related("makerspace").filter(pk=pk, makerspace_id=makerspace_id).first()
    # Match the authorization refusal's body as well as its status and error code.
    require(event is not None, "not_found", status=404)
    if not is_servable(event.makerspace):  # an archived space is gone for whoever has nothing there
        hide_from_strangers(request.user, makerspace_id)
    # Establish private-event participation and origin before revealing switch state.
    authorize(request.user, event, owner=True, request=request, audience=False)
    # Addressed subjects must belong to this caller before any switch is disclosed.
    if owner_lookup is not None:
        require(owner_lookup(event), "not_found", status=404)
    if asset_id is not None:
        from .receipt_uploads import owned_asset
        owned_asset(event=event, owner_id=request.user.pk, asset_id=asset_id)
    check_read(request, event, owner=True)
    authorize(request.user, event, owner=True, request=request)
    return event


def admin_event(request, pk, *, finance_only=False, retained_finance=False):
    rows = Event.objects.select_related("makerspace")
    finance_rows = rbac.scope_by_action(request.user, rbac.Action.VIEW_FINANCE, rows)
    review_rows = event_authority.events_for(request.user, "review_reimbursements", rows)
    event = rows.filter(Q(pk__in=finance_rows.values("pk")) | Q(pk__in=review_rows.values("pk"))).filter(pk=pk).first()
    if event is None:
        # Staff STANDING in the event's space without finance or review authority is 403 after the Events and
        # Reimbursements switches (593(1), 448); no standing and a missing or foreign id keep the uniform 404 (733).
        hidden = rows.filter(pk=pk).first()
        if hidden is not None:
            from apps.admin_api.permissions import deny_local
            deny_local(request.user, hidden.makerspace_id, before=lambda sid: (
                require_module(sid, "events"), require_module(sid, "event_reimbursements")))
        raise Http404
    from apps.makerspaces.module_registry import module_available

    finance = rbac.can(request.user, rbac.Action.VIEW_FINANCE, event.makerspace_id)
    check_read(request, event, retained_finance=retained_finance and finance and module_available("event_reimbursements"))
    require(finance or not finance_only, "finance_required", status=403)
    return event, finance
