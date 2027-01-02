from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from apps.accounts.models import User
from apps.accounts.tokens import SpaceWorksRefreshToken




from apps.accounts.serializers_payload import user_payload
from apps.accounts.constants import VERIFICATION_ONLY_SURFACE

class LoginSerializer(TokenObtainPairSerializer):
    """One password door for every person; the superadmin only from a platform origin.

    Release 2 dropped ``context``, ``makerspace`` and ``surface`` (one account per person):
    the account decides the session, and staff authority is resolved per request.
    """

    token_class = SpaceWorksRefreshToken

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # SimpleJWT declares both credentials unbounded. The identifier is a username, email or phone
        # (254 is the longest valid email); 4096 is the repo-wide password ceiling.
        self.fields[self.username_field] = serializers.CharField(write_only=True, max_length=254)
        self.fields["password"] = serializers.CharField(write_only=True, max_length=4096, style={"input_type": "password"})

    def validate(self, attrs):
        # Django/axes records failed password attempts during authenticate(). Commit
        # that accounting before raising; rolling it back would disable lockout.
        failure = None
        with transaction.atomic():
            try:
                data = self._validate_credentials(attrs)
            except AuthenticationFailed as exc:
                failure = exc
        if failure is not None:
            from apps.accounts.login_context import closed_refusal
            raise (closed_refusal() if failure.get_codes() == "no_active_account" else None) or failure
        return data

    def _validate_credentials(self, attrs):
        from apps.accounts.login_context import resolve_login
        request = self.context.get("request")
        candidate, surface = resolve_login(attrs, request)
        # Password reset holds this same account lock through credential change and
        # revocation. Old password verification cannot mint a post-reset session.
        candidate = User.objects.select_for_update(no_key=True).get(pk=candidate.pk)
        from rest_framework_simplejwt.serializers import TokenObtainSerializer
        data = TokenObtainSerializer.validate(self, attrs)
        if self.user.pk != candidate.pk:
            raise AuthenticationFailed(self.error_messages["no_active_account"], code="no_active_account")
        from apps.accounts.surface_policy import assert_surface
        assert_surface(self.user, surface, request)
        from apps.backup.recovery import assert_token_issuance_allowed
        assert_token_issuance_allowed(self.user)
        if (
            self.user.self_registered_at is not None
            and self.user.email_verified_at is None
        ):
            surface = VERIFICATION_ONLY_SURFACE

        from apps.accounts.mfa_policy import needs_challenge
        from apps.accounts.mfa_challenges import start
        from apps.accounts.mfa_sessions import context
        if needs_challenge(self.user):
            return start(self.user, context=context(request, surface=surface, login_method="password"))
        # S-B: an unusual sign-in by someone without a factor proves the mailbox first.
        from apps.accounts.login_risk import record_success, step_up
        risk = step_up(request, self.user, method="password",
                       context=context(request, surface=surface, login_method="password"))
        if risk is not None:
            return risk
        record_success(request, self.user, method="password", web=True)
        refresh = self.token_class.for_user(self.user)
        refresh["surface"] = surface
        data["refresh"] = str(refresh)
        data["access"] = str(refresh.access_token)
        data["surface"] = surface
        data["user"] = user_payload(self.user, request=request, session_authority=surface)
        return data

