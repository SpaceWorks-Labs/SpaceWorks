"""A platform account changes its own password in `/control/` (aud-security P2-F10).

Django's stock view only saves the hash. This one ends every other session, token and device grant, writes the audit
row and sends the "password changed" alert, exactly like the API route; the session making the change stays open.
"""

from django.contrib import admin
from django.contrib.auth.views import PasswordChangeView
from django.db import transaction
from django.http import HttpResponse
from django.urls import reverse
from django.utils.translation import gettext
from unfold.forms import AdminOwnPasswordChangeForm

from apps.accounts import device_memory, secret_guess, security_alerts
from apps.accounts.credential_revocation import revoke_sessions_only
from apps.audit import services as audit
from apps.core.lock_order import enter_pii_fence


class ControlPasswordChangeView(PasswordChangeView):
    form_class = AdminOwnPasswordChangeForm

    def post(self, request, *args, **kwargs):
        if secret_guess.exhausted(secret_guess.SESSION, request.user.username):
            return HttpResponse(gettext("Too many attempts. Try again later."), status=429)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        if "old_password" in form.errors:
            secret_guess.step_up_failed(self.request, self.request.user)
        return super().form_invalid(form)

    def form_valid(self, form):
        user = self.request.user
        device = device_memory.lookup(self.request, user)
        with transaction.atomic():
            enter_pii_fence(())  # The full save below asks for it, and it comes before the account lock.
            revoke_sessions_only(user, reason="account.password_changed", actor=user)
            response = super().form_valid(form)  # saves the password and keeps this Django session signed in
            audit.record(user, "user.password_changed", target=user, meta={"via": "control"})
            device_memory.restore(device)
            security_alerts.password_changed(user)
        self.request.session["credential_generation"] = user.credential_generation
        return response


def password_was_set(request, target):
    """A superadmin set ``target``'s password on its user page (aud-security R7). Runs in the caller's transaction,
    after the hash changed. An account whose password had to be replaced may be in someone else's hands, so every
    session, token and device grant ends; only the superadmin's own browser stays signed in on their own account."""
    own = target.pk == request.user.pk
    device = device_memory.lookup(request, target) if own else None
    revoke_sessions_only(target, reason="account.password_changed", actor=request.user)
    audit.record(request.user, "user.password_changed", target=target, meta={"via": "control"})
    device_memory.restore(device)
    security_alerts.password_changed(target)
    if own:
        # The revocation above deleted this browser's session row too; without a new one the answer is an error page.
        request.session.cycle_key()
        request.session["credential_generation"] = target.credential_generation


def password_change(request, extra_context=None):
    site = admin.site
    request.current_app = site.name
    options = {"success_url": reverse("admin:password_change_done", current_app=site.name),
               "extra_context": {**site.each_context(request), **(extra_context or {})}}
    if site.password_change_template is not None:
        options["template_name"] = site.password_change_template
    return ControlPasswordChangeView.as_view(**options)(request)
