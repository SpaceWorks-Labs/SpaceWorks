"""Django admin's session bridge: password session has no control authority until MFA."""

from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from rest_framework.exceptions import APIException
from rest_framework.throttling import SimpleRateThrottle

from apps.accounts import mfa_challenges, mfa_policy
from apps.accounts.audit_events import fingerprint
from apps.accounts.mfa_sessions import context
from apps.accounts.staff_identity import context_label, is_platform


class ControlMFAThrottle(SimpleRateThrottle):
    scope = "mfa_verify"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": fingerprint(
            f"control:{self.get_ident(request)}:{request.user.pk}")}


def session_verified(request):
    try:
        user = request.user
        from apps.accounts.surface_policy import assert_surface
        assert_surface(user, "control")
        if (request.session.get("account_kind") != context_label(user)
                or request.session.get("account_id") != str(user.pk)
                or request.session.get("credential_generation") != user.credential_generation):
            return False
        mfa_policy.assert_verified(request.user, {
            "mfa_version": request.session.get("mfa_version"),
            "mfa_source": request.session.get("mfa_source"),
        })
        return True
    except APIException:
        return False


def stamp_password_session(sender, request, user, **kwargs):
    """Version even password-only admin sessions so host MFA resets revoke them."""
    if not is_platform(user):
        return
    request.session["account_kind"] = context_label(user)
    request.session["account_id"] = str(user.pk)
    request.session["credential_generation"] = user.credential_generation
    if (user.is_superuser and user.is_active and user.access_status == "active" and user.retired_at is None
            and not user.is_tenant_dump_stub and not user.must_change_password and not mfa_policy.needs_challenge(user)):
        row = mfa_policy.credential(user)
        request.session["mfa_version"] = str(row.version) if row else ""
        request.session["mfa_source"] = mfa_policy.source_for(user)
        from apps.accounts.login_risk import record_success
        record_success(request, user, method="password", web=True)


@login_required(login_url="/control/login/")
@csrf_protect
@never_cache
def control_mfa(request):
    user = request.user
    if (not is_platform(user) or user.retired_at is not None
            or not user.is_superuser or not user.is_active or user.access_status != "active"
            or user.is_tenant_dump_stub or user.must_change_password):
        return HttpResponseForbidden()
    if session_verified(request):
        return redirect("/control/")
    if not mfa_policy.needs_challenge(user):
        logout(request)
        return redirect("/control/login/")
    if not ControlMFAThrottle().allow_request(request, None):
        return render(request, "accounts/control_mfa.html", {"error": "Too many attempts. Try again later."}, status=429)
    challenge = request.session.get("mfa_challenge")
    if not challenge:
        challenge = mfa_challenges.start(user, context=context(request, surface="control"))["challenge"]
        request.session["mfa_challenge"] = challenge
    row = mfa_policy.credential(user)
    enrolling = not bool(row and row.enabled_at)
    data = {"enrolling": enrolling}
    try:
        if request.method == "POST":
            code = str(request.POST.get("code", ""))[:64]
            result = mfa_challenges.finish(challenge, code, request, enrolling=enrolling)
            request.session.cycle_key()
            request.session["mfa_version"] = result["mfa_version"]
            request.session["mfa_source"] = mfa_policy.VERIFIED
            request.session.pop("mfa_challenge", None)
            from apps.accounts.login_risk import record_success
            from apps.accounts.device_memory import attach
            record_success(request, user, method="password", web=True)
            if result.get("recovery_codes"):
                return attach(render(request, "accounts/control_mfa.html", {"recovery_codes": result["recovery_codes"]}), request)
            return attach(redirect("/control/"), request)
        if enrolling:
            data.update(mfa_challenges.enroll(challenge, request))
    except APIException as exc:
        # Restart requires a fresh password login; do not endlessly reset the attempt cap.
        held = isinstance(exc.detail, dict) and str(exc.detail.get("code")) == "mfa_held"
        data["error"] = (exc.detail["detail"] if held
                         else "Verification failed. If this challenge expired, sign out and sign in again.")
    return render(request, "accounts/control_mfa.html", data)
