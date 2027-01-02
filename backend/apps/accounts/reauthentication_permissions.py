"""Reusable DRF boundary for sensitive browser mutations."""

from apps.accounts.reauthentication import RecentAuthenticationRequired, require_recent_reauth

# Stored secrets whose writing, replacing or clearing needs the password again (decisions 2227, 2238).
SECRET_FIELDS = frozenset({"smtp_password", "bounce_secret", "email_provider_config"})


def require_secret_step_up(request, values):
    """The one check for a route that writes a secret. ``values`` is the validated write."""
    if SECRET_FIELDS.isdisjoint(values):
        return
    if not hasattr(request, "auth"):  # no signed-in request behind this write, so nobody confirmed it
        raise RecentAuthenticationRequired()
    require_recent_reauth(request)


class RecentReauthenticationMixin:
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            require_recent_reauth(request)
