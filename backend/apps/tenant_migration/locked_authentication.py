"""Authentication for a refused write, sharing its ordinary credential budget."""

from contextlib import contextmanager

from django.db import transaction
from rest_framework.exceptions import APIException, NotFound, PermissionDenied
from rest_framework.request import Empty

from apps.accounts.authentication import SpaceWorksJWTAuthentication
from apps.accounts.authentication_device import staff_grant_matches_targets
from apps.accounts.claim_routes import Refused, policy_for
from apps.apiclients.person_auth import (
    OAuthPersonAuthentication,
    PersonalAccessTokenAuthentication,
    admit_person,
)
from apps.makerspaces.models import MakerspaceMembership
from apps.tenant_rls.boundary import request_binding


PERSON_AUTHENTICATORS = (PersonalAccessTokenAuthentication, OAuthPersonAuthentication)


def has_tenant_wide_authority(actor, targets):
    """Read the existing role grants for a notice, even when RBAC hides a paused space."""
    from apps.accounts import rbac
    from apps.admin_api.permissions import active_user
    from apps.accounts.platform_authority import is_platform_superadmin
    from apps.accounts.rbac_memberships import _membership_for
    from apps.accounts.staff_identity import is_person

    if is_platform_superadmin(actor):
        return True
    if not is_person(actor) or not active_user(actor) or actor.is_tenant_dump_stub:
        return False
    return all(
        rbac.Action.MANAGE_MAKERSPACE in rbac.actions_for_membership(_membership_for(actor, target))
        for target in targets
    )


def has_row_standing(actor, makerspace_id):
    """Member, staff, organization member or grant holder of this space, whatever its lock state (rows, not rbac's action set)."""
    if getattr(actor, "is_superuser", False) or getattr(actor, "account_kind", None) == "platform":
        return True
    if MakerspaceMembership._base_manager.filter(makerspace_id=makerspace_id, user_id=actor.pk, status="active").exists():  # both tracks
        return True
    from apps.organizations.models import OrganizationMembership
    if OrganizationMembership.objects.filter(user_id=actor.pk, status="active",
                                             organization__makerspace_links__makerspace_id=makerspace_id).exists():
        return True
    from apps.makerspaces.resource_grant_sources import has_authority
    return has_authority(actor, makerspace_ids=[makerspace_id])


def check_native_notice_scope(request, actor, targets):
    grant = getattr(request, "validated_native_grant", None)
    if grant is None:
        return
    selected = getattr(request, "selected_makerspace_id", None)
    if selected is not None and set(targets) != {selected}:
        raise NotFound()
    if staff_grant_matches_targets(grant, targets):
        return
    if grant.authority == "member" and all(
        MakerspaceMembership.track_manager(MakerspaceMembership.Track.COMMUNITY).filter(
            user=actor, makerspace_id=target, status="active").exists()
        for target in targets
    ):
        return
    raise NotFound()


@contextmanager
def _discard_admission_writes():
    from apps.accounts.mfa_grace import read_only_grace

    with read_only_grace(), transaction.atomic():
        try:
            yield
        finally:
            transaction.set_rollback(True)


class PersonCredentialProbe:
    def __init__(self, authenticator, credentials):
        self.authenticator = authenticator
        self.credentials = credentials

    def authenticate(self, request):
        kind = type(self.authenticator)
        if kind not in self.credentials:
            try:
                self.credentials[kind] = self.authenticator.resolve_credential(request)
            except APIException as exc:
                self.credentials[kind] = exc
        resolved = self.credentials[kind]
        if isinstance(resolved, APIException):
            raise resolved
        if resolved is None:
            return None
        user, credential, claims, scopes, makerspace_id = resolved
        with _discard_admission_writes():
            admit_person(request, user, claims, scopes, makerspace_id, check_source_gate=False)
        request.person_credential = credential
        request.credential_makerspace_id = makerspace_id
        return user, credential

    def authenticate_header(self, request):
        return self.authenticator.authenticate_header(request)


class LockedJWTAuthentication(SpaceWorksJWTAuthentication):
    def __init__(self, paused_targets):
        super().__init__()
        self.paused_targets = paused_targets

    def authenticate(self, request):
        with _discard_admission_writes():
            match = request.resolver_match
            if isinstance(policy_for(match.view_name, request.method), Refused):
                # Preserve the explicit claim refusal before any target validation.
                return self._authenticate(request, record=False)
            return self.validate(request)

    def _enforce_surface(self, user, token, request, *, grant, restricted_ok):
        try:
            super()._enforce_surface(user, token, request, grant=grant, restricted_ok=restricted_ok)
        except (NotFound, PermissionDenied) as exc:
            if not self.paused_targets:
                raise
            if not isinstance(exc, NotFound) and (grant is None or exc.get_codes() != "permission_denied"):
                raise
            _admit_paused_staff_notice(request, user, token, grant, self.paused_targets)


def _admit_paused_staff_notice(request, user, token, grant, targets):
    """Recognize a retained staff row only when rendering a suspension notice."""
    from apps.accounts.delegated_routes import DELEGABLE, MEMBERSHIP_ONLY, route_class
    from apps.accounts.staff_identity import require_staff_mfa, staff_holder_q
    from apps.accounts.staff_network import assert_staff_network
    from apps.makerspaces.origin_scope import staff_origin_scope_allows
    from apps.makerspaces.origin_scope_routes import request_route_targets

    name, route_targets, invalid, _recognized = request_route_targets(request)
    if (
        invalid or route_targets != set(targets) or not staff_origin_scope_allows(request)
        or route_class(name) not in {DELEGABLE, MEMBERSHIP_ONLY}
        or token.get("surface") != "member"
        or (user.self_registered_at is not None and user.email_verified_at is None)
        or (grant is not None and not staff_grant_matches_targets(grant, targets))
    ):
        raise NotFound()
    holders = type(user)._base_manager.filter(pk=user.pk)
    from apps.accounts.rbac_organizations import _org_actions_for

    # As in an open space: any right through the organization counts, on the addresses an organization reaches.
    delegable = route_class(name) == DELEGABLE
    if not all(holders.filter(staff_holder_q(target)).exists()
               or (delegable and _org_actions_for(user, target, any_space_state=True)) for target in targets):
        raise NotFound()
    assert_staff_network(request, user, targets)
    require_staff_mfa(user, token, route=name)


def probe_binding(raw_request, parsed=Empty):
    if parsed is Empty:
        return request_binding(raw_request)
    # Bind using the already-parsed target and the raw request's identity.
    # Reading .user on a DRF Request would start authentication again.
    original_data = getattr(raw_request, "data", Empty)
    raw_request.data = parsed
    try:
        return request_binding(raw_request)
    finally:
        if original_data is Empty:
            del raw_request.data
        else:
            raw_request.data = original_data
