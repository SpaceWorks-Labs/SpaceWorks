"""Authentication for a refused write, sharing its ordinary credential budget."""

from contextlib import contextmanager

from django.db import transaction
from rest_framework.exceptions import APIException, NotFound, PermissionDenied

from apps.accounts.authentication import SpaceWorksJWTAuthentication
from apps.accounts.authentication_device import staff_grant_matches_targets
from apps.apiclients.person_auth import (
    OAuthPersonAuthentication,
    PersonalAccessTokenAuthentication,
    admit_person,
)


PERSON_AUTHENTICATORS = (PersonalAccessTokenAuthentication, OAuthPersonAuthentication)


@contextmanager
def _discard_admission_writes():
    # Staff admission can lazily create an MFA grace row and its audit entry.
    # A discarded probe must never start the person's grace period.
    with transaction.atomic():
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

    def record_activity(self, request):
        if isinstance(self.authenticator, PersonalAccessTokenAuthentication):
            self.authenticator._record_activity(request.auth)


class LockedJWTAuthentication(SpaceWorksJWTAuthentication):
    def __init__(self, paused_targets):
        super().__init__()
        self.paused_targets = paused_targets

    def authenticate(self, request):
        with _discard_admission_writes():
            return self.validate(request)

    def record_activity(self, request):
        if getattr(request, "claim_session", None) is not None:
            return
        if getattr(request, "device_grant", None) is not None:
            from apps.accounts.authentication_device import record_native_request
            from apps.accounts.restricted_admission import restricted_route_admitted

            record_native_request(request, request.user, request.auth,
                                  restricted_ok=restricted_route_admitted(request.user, request))
        else:
            from apps.accounts.channel_activity import note_web_request

            note_web_request(request, request.user, request.auth)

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
    if not all(holders.filter(staff_holder_q(target)).exists() for target in targets):
        raise NotFound()
    assert_staff_network(request, user, targets)
    require_staff_mfa(user, token, route=name)
