"""Who a refusal is going to, and whether they have a tie to it (decisions 2447 and 2466).

A refusal raised while signing in leaves the request anonymous, so the caller is read from the verified
credential instead: the reason (second factor needed, unverified e-mail) is about the caller, who keeps it.

Ties counted: a membership, staff, organization or grant row of the space; for the object addressed, being the
person it is for; for a station address, that station's signed session cookie. A tie only through some other row
(a person named nowhere on the object or its payment or membership) is not counted and reads "not found".
"""
from django.apps import apps
from django.contrib.auth import get_user_model
from django.core import signing
from rest_framework.exceptions import APIException
from rest_framework_simplejwt.settings import api_settings

from apps.makerspaces.origin_scope_routes import MODEL_LOOKUPS
from apps.tenant_migration.locked_authentication import has_row_standing

#: The columns that name the person a row is for (never who made, approved or handled it).
HOLDER_FIELDS = frozenset({"member", "requester", "user", "holder", "buyer", "donor", "viewer", "owner_member"})
HOLDER_PARENTS = ("payment", "membership")
#: The resolvers whose addresses select one object and name no space.
OBJECT_RESOLVERS = frozenset({"object", "origin"})
#: Object addresses the origin tables do not name, keyed by their captured name and field alike.
TOKEN_ROWS = {"member-machine-service-owner": ("machines.MachineServiceRequest", "public_token")}
SPACE_CAPTURES = frozenset({"makerspace_id", "makerspace_pk", "makerspace_slug", "public_code"})


def reads_one_object(declaration, match, method):
    return (method in {"GET", "HEAD"} and declaration is not None and declaration.resolver in OBJECT_RESOLVERS
            and not SPACE_CAPTURES & set(match.captured_kwargs or {}))


def signed_in(view_request):
    """The account sign-in produced, without running it again: after a refusal, `.user` would repeat it and raise."""
    return getattr(view_request, "_user", None)


def caller(view_request):
    user = signed_in(view_request)
    if user is not None and user.is_authenticated:
        return user
    for authenticator in view_request.authenticators:
        try:
            if hasattr(authenticator, "get_validated_token"):
                header = authenticator.get_header(view_request)
                raw = header and authenticator.get_raw_token(header)
                if raw:
                    claim = authenticator.get_validated_token(raw)[api_settings.USER_ID_CLAIM]
                    return get_user_model()._base_manager.filter(pk=claim).first()  # one account, by its verified id
            elif hasattr(authenticator, "resolve_credential"):
                resolved = authenticator.resolve_credential(view_request)
                if resolved:
                    return resolved[0]
        except APIException:
            continue
    return None


def has_tie(view_request, match, declaration, targets):
    if _holds_station_session(view_request, match):
        return True
    actor = caller(view_request)
    return actor is not None and (
        _holds_document_link(view_request, match, actor) or stands_for(actor, match, declaration, targets))


def stands_for(actor, match, declaration, targets):
    """A row in every space the address names, or the address selects something that is the actor's own."""
    return all(has_row_standing(actor, t) for t in targets) or _is_for(actor, match, declaration)


def holds_right(actor, makerspace_id, action):
    """The rbac derivation (own staff role, or through an organization), whatever the space's state."""
    from apps.accounts import rbac
    from apps.accounts.rbac_memberships import _membership_for
    from apps.accounts.rbac_organizations import _organization_authority_memberships

    granted = rbac.actions_for_membership(_membership_for(actor, makerspace_id))
    for row in _organization_authority_memberships(
        actor, makerspace_ids=[makerspace_id], any_space_state=True,
    ).select_related("organization"):
        granted |= rbac.actions_for_organization_membership(row)
    return action in granted


def reads_paused_object(actor, match, declaration, targets):
    """A paused object is shown as paused to who manages the space and to who it is for; else it looks missing."""
    from apps.accounts import rbac

    return _is_for(actor, match, declaration) or all(
        holds_right(actor, t, rbac.Action.MANAGE_MAKERSPACE) for t in targets)


def insider_of_paused_object(view_request, match, declaration, targets):
    """The signed-in manager or holder whose page refused them only because the space is paused."""
    user = signed_in(view_request)
    limited = ("person_credential", "claim_session", "validated_native_grant", "credential_makerspace_id")
    return (user is not None and user.is_authenticated
            and all(getattr(view_request, name, None) is None for name in limited)
            and reads_paused_object(user, match, declaration, targets))


def _addressed_row(match, declaration):
    captured = match.captured_kwargs or {}
    if declaration.resolver == "object":
        key, label, field, _owner = declaration.selector
    elif match.url_name in MODEL_LOOKUPS:
        label, field = MODEL_LOOKUPS[match.url_name][0], "pk"
        key = next((k for k in ("pk", "product_pk") if k in captured), None)
    elif match.url_name in TOKEN_ROWS:
        label, field = TOKEN_ROWS[match.url_name]
        key = field
    else:
        return None
    if key not in captured:
        return None
    return apps.get_model(label)._base_manager.filter(**{field: captured[key]}).first()


def _is_for(actor, match, declaration):
    row = _addressed_row(match, declaration)
    if row is None:
        return False
    rows = [row, *(getattr(row, name, None) for name in HOLDER_PARENTS)]
    return any(
        field.name in HOLDER_FIELDS and getattr(item, field.attname) == actor.pk
        for item in rows if hasattr(item, "_meta") for field in item._meta.concrete_fields
    )


def _holds_document_link(view_request, match, actor):
    """A payment document link we signed for this person keeps "expired"; anything else looks missing."""
    if match.url_name != "payment-document-download":
        return False
    from apps.payments.document_delivery import SALT

    try:
        grant = signing.loads(view_request.GET.get("token", ""), salt=SALT)  # no max_age: expiry is the answer
    except signing.BadSignature:
        return False
    return (grant.get("user"), grant.get("document")) == (actor.pk, (match.captured_kwargs or {}).get("document_id"))


def _holds_station_session(view_request, match):
    token = (match.captured_kwargs or {}).get("public_token")
    if token is None:
        return False
    from apps.events.checkin_tokens import STATION_COOKIE_NAME, STATION_COOKIE_SALT
    from apps.makerspaces.kiosk_station_services import COOKIE_NAME, COOKIE_SALT

    for name, salt in ((COOKIE_NAME, COOKIE_SALT), (STATION_COOKIE_NAME, STATION_COOKIE_SALT)):
        try:
            payload = signing.loads(view_request.COOKIES.get(name, ""), salt=salt)
        except signing.BadSignature:
            continue
        if str(token) in map(str, payload.values()):
            return True
    return False
