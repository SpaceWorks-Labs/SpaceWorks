"""Core finance authority never depends on event grants or the payments rail."""
from rest_framework.exceptions import NotFound
from apps.accounts.staff_identity import actor_ids_for, is_person, is_platform
from apps.accounts import rbac
from apps.accounts.account_kind_guards import require_member_account
from apps.accounts.reauthentication import binding, require_recent_reauth
from apps.makerspaces.servability import is_servable
from apps.makerspaces.origin_scope import origin_scoped_makerspace_id
from apps.accounts.claim_sessions import claim_context
from apps.makerspaces.models import MakerspaceMembership
from apps.payments.payout_session import full_session
from .errors import require
from django.utils import timezone


def is_own(actor, *member_ids):
    """One of these people is the actor, or an account merged into the actor's."""
    people = {member_id for member_id in member_ids if member_id is not None}
    return bool(people) and not people.isdisjoint(actor_ids_for(actor))


def refuse_own(actor, *member_ids):
    """Nobody acts as staff at any step of their own reimbursement, superadmins included (decision 2245).

    Both ``command`` boundaries (here in ``transactions`` and in ``event_reimbursements.transactions``)
    call this for every step that is not the member's own, so a new step is covered without asking.
    """
    require(not is_own(actor, *member_ids), "self_decision", status=403)


def require_payout_session(request):
    actor = request.user
    require(is_person(actor) or is_platform(actor), "full_session_required", status=403)
    require(claim_context(actor) is None, "full_session_required", status=403)
    # A person credential is a token model, whereas binding expects session claims.
    require(getattr(request, "api_client", None) is None and getattr(request, "person_credential", None) is None,
            "full_session_required", status=403)
    binding(request)  # Validate the current session, including any device grant.
    require(full_session(request), "full_session_required", status=403)
    token = getattr(request, "auth", None)
    if token is not None and token.get("exp") is not None:
        require(type(token["exp"]) is int and token["exp"] > timezone.now().timestamp(), "session_expired", status=403)
    require(actor.is_active and actor.access_status == "active" and not actor.must_change_password,
            "account_inactive", status=403)
    return actor


def _visible(condition):
    """A hidden row answers exactly like a missing one, down to the body (494, 733)."""
    if not condition:
        raise NotFound()


def authorize(request, space, *, owner_id=None, payout=False, mutation=False, owner=False):
    actor = require_payout_session(request)
    _visible(is_servable(space))
    origin_id = origin_scoped_makerspace_id(request)
    _visible(origin_id is None or origin_id == space.pk)
    if owner:
        require_member_account(actor)
        _visible(owner_id is not None and actor.pk == owner_id)
        require(not MakerspaceMembership.objects.filter(user=actor, makerspace=space).exclude(status="active").exists(),
                "account_restricted", status=403)
    else:
        # 494: an actor with no standing in this space gets the same 404 as a missing one (no existence oracle).
        from apps.accounts.tenant_refusal import has_staff_standing
        _visible(has_staff_standing(actor, space.pk))
        require(rbac.can(actor, rbac.Action.VIEW_FINANCE, space.pk), "finance_required", status=403)
        if payout:
            require(rbac.can(actor, rbac.Action.RECORD_REIMBURSEMENT_PAYOUT, space.pk),
                    "payout_recording_forbidden", status=403)
    if mutation and not owner:
        require_recent_reauth(request)
    return actor
