"""Native access checks and the short User -> DeviceGrant heartbeat transaction."""

from django.utils.translation import gettext
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied

from apps.accounts.models import User
from apps.accounts.models_devices import DeviceGrant, DeviceRefreshFamily
from apps.accounts.native_app_identity import registration_is_eligible
from apps.accounts.session_issuance import lock_session_user, validate_session_generation
from apps.accounts.staff_identity import is_person


def staff_grant_matches_targets(grant, targets):
    return grant.authority == DeviceGrant.Authority.STAFF and set(targets) == {grant.staff_makerspace_id}


def validated_device_grant(user, token, *, lock=False, restricted_ok=False, record_revocations=True, paused_targets=()):
    """``restricted_ok``: decision 260 admits a restricted or suspended account's MEMBER grant
    on its own-charge and sign-out routes only (`restricted_admission.py`); a staff or event
    grant of such an account stays refused."""
    try:
        grants = DeviceGrant.objects.select_related("registration")
        if lock:
            grants = grants.select_for_update(of=("self",))
        grant = grants.filter(pk=token["device_grant_id"], user=user).first()
        staff = bool(grant and grant.authority == DeviceGrant.Authority.STAFF)
        state_ok = user.access_status == User.AccessStatus.ACTIVE or (
            restricted_ok and grant is not None and grant.authority == DeviceGrant.Authority.MEMBER
            and user.access_status in (User.AccessStatus.RESTRICTED, User.AccessStatus.SUSPENDED))
        valid = bool(
            grant and grant.status == DeviceGrant.Status.ACTIVE
            and grant.revoked_at is None
            and registration_is_eligible(grant.registration)
            and is_person(user)
            and user.is_active and state_ok
            and grant.credential_generation == user.credential_generation
            and (not staff or grant.staff_makerspace_id is not None)
            and DeviceRefreshFamily.objects.filter(
                pk=token["device_family_id"], grant=grant, user=user, revoked_at__isnull=True,
            ).exists()
        )
    except (ValidationError, ValueError, TypeError) as exc:
        raise AuthenticationFailed(gettext("Invalid device authorization.")) from exc
    if valid and staff:
        # A staff grant lives only as long as the staff role it stepped up to. Outside the
        # heartbeat lock, a lost role is revoked (its own transaction) before refusing.
        from apps.accounts.services_staff_grants import ACTIVE, UNSERVABLE, revoke_if_role_lost, staff_role_state
        check_role = revoke_if_role_lost if record_revocations and not lock else staff_role_state
        state = check_role(user, grant.staff_makerspace_id)
        valid = state == ACTIVE or (state == UNSERVABLE and grant.staff_makerspace_id in paused_targets)
    if valid and grant.authority == DeviceGrant.Authority.EVENT:
        # #173: an event grant lives only as long as the event role it stepped up to.
        from apps.accounts.services_event_grants import ACTIVE as EVENT_ACTIVE, event_role_state, revoke_if_event_role_lost
        check_role = revoke_if_event_role_lost if record_revocations and not lock else event_role_state
        valid = check_role(user, grant.event_id) == EVENT_ACTIVE
    if not valid:
        from apps.accounts.account_status_refusal import account_refusal
        raise account_refusal(user, gettext("Device authorization is no longer active."))
    return grant


def validate_device_scope(request, user, token, grant, *, paused_targets=()):
    from apps.accounts.delegated_routes import DELEGABLE, MEMBERSHIP_ONLY, route_class
    from apps.makerspaces.origin_scope import validate_native_makerspace_scope
    from config.locale_resolution import activate_authenticated_locale

    staff = grant.authority == "staff"
    if grant.authority in ("staff", "event") and token.get("mfa_source") != "verified":
        raise AuthenticationFailed(gettext("Native staff and event sessions require MFA."))
    request.device_grant = grant
    request.native_app_registration = grant.registration
    staff_route = route_class(getattr(request.resolver_match, "url_name", None)) in {DELEGABLE, MEMBERSHIP_ONLY}
    if staff and staff_route and request.headers.get("X-Makerspace-Id") is None:
        raise PermissionDenied(gettext("Native staff APIs require X-Makerspace-Id."))
    selected = validate_native_makerspace_scope(request, user, grant, paused_targets=paused_targets)
    membership = getattr(request, "selected_makerspace_membership", None)
    activate_authenticated_locale(request, user, getattr(membership, "makerspace", None))
    if staff and selected is not None:
        kwargs = getattr(request.resolver_match, "kwargs", {}) or {}
        for key in ("makerspace_id", "makerspace_pk"):
            if key in kwargs and str(kwargs[key]) != str(selected):
                raise PermissionDenied(gettext("Makerspace target does not match the selected makerspace."))


def record_native_request(request, user, token, *, restricted_ok):
    from apps.accounts.channel_activity import app_version_from, note_phone_request
    from apps.accounts.device_activity import record_device_activity

    grant = heartbeat_device_grant(user, token, restricted_ok=restricted_ok)
    request.device_grant = grant
    membership = getattr(request, "selected_makerspace_membership", None)
    record_device_activity(grant, membership, app_version_from(request))
    note_phone_request(request, grant, membership)
    return grant


@transaction.atomic
def heartbeat_device_grant(user, token, *, restricted_ok=False):
    # The grant UPDATE trigger locks User too. Own User first, just as logout-all,
    # recovery and deletion do, then recheck authority after any lock wait.
    user = lock_session_user(user)
    validate_session_generation(user, token)
    grant = validated_device_grant(user, token, lock=True, restricted_ok=restricted_ok)
    DeviceGrant.objects.filter(pk=grant.pk).update(last_used_at=timezone.now())
    return grant
