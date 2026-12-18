"""Generic OpenID Connect providers, so a deployment can bring its own identity server.

Google and Apple are hard-coded because their issuers, JWKS URLs and quirks are fixed.
Everything else worth supporting — Keycloak, Authentik, Azure AD, Okta, Google Workspace
via OIDC — differs only in *configuration*, and `social_jwt.decode_rs256_token` was
already written generically enough to verify any of them. This model is the missing
configuration, not a second verification path.

**Platform-scoped, and it must stay that way.** Identity resolves *before* a makerspace is
selected, so a per-tenant provider key would be unreachable at token-verification time and
would read as disabled for everyone (`test_a6_toggle_scoping.py` pins the same rule for
the built-in providers). A tenant configures its own Telegram/Slack/SMTP credentials
because those fire *after* a makerspace is known; identity cannot work that way.

The provider key stored on `SocialIdentity` is ``oidc:<slug>``, namespaced so a provider
named "google" cannot collide with the built-in one.
"""

from django.core.validators import URLValidator
from django.db import models, transaction
from django.utils.translation import gettext_lazy as _

from apps.apiclients.crypto import encrypt_secret
from apps.makerspaces.secrets import PREFIX as SECRET_PREFIX
from apps.makerspaces.secrets import decrypt_value

OIDC_PREFIX = "oidc:"


def provider_key(slug):
    """The `SocialIdentity.provider` value for an OIDC provider slug."""
    return f"{OIDC_PREFIX}{slug}"


def slug_from_provider_key(provider):
    """The slug for an ``oidc:`` provider key, or None if it is not one."""
    if isinstance(provider, str) and provider.startswith(OIDC_PREFIX):
        return provider[len(OIDC_PREFIX):]
    return None


class OidcProviderKind(models.TextChoices):
    """What a provider row verifies. ``oidc`` is a generic OpenID Connect server; the hosted
    kinds (`hosted_idp_config`) derive issuer, JWKS URL and audience from ONE input, so an
    operator cannot mistype them, and sign in through `social/hosted/<slug>/exchange`."""

    OIDC = "oidc", _("OpenID Connect")
    SUPABASE = "supabase", _("Supabase Auth")
    FIREBASE = "firebase", _("Firebase Auth")
    # A redirect-flow OIDC provider like ``oidc``: the Clerk frontend API is the issuer
    # (`clerk_config`), the OAuth application's client secret is stored encrypted.
    CLERK = "clerk", "Clerk"


class OidcProvider(models.Model):
    """One configured OpenID Connect identity provider.

    ``client_secret`` is deliberately absent. Browser login uses authorization code plus
    PKCE, so this deployment is a public client; the token's signature is verified against
    the configured JWKS without introducing a server secret that could leak.
    """

    slug = models.SlugField(max_length=40, unique=True)
    display_name = models.CharField(max_length=80)
    kind = models.CharField(max_length=16, choices=OidcProviderKind.choices, default=OidcProviderKind.OIDC, db_default="oidc")
    # Hosted kinds only, all PUBLIC identifiers (never secrets): the Supabase project URL (or its
    # custom auth domain), or the Firebase project ID. Issuer, JWKS URL and audience derive from it.
    hosted_project = models.CharField(max_length=255, blank=True, default="", db_default="")
    # Firebase only: the browser SDK's public web API key and auth domain.
    firebase_api_key = models.CharField(max_length=128, blank=True, default="", db_default="")
    firebase_auth_domain = models.CharField(max_length=255, blank=True, default="", db_default="")
    # The upstream sign-in choices the hosted service offers (`google`, `github`, ...).
    upstream_providers = models.JSONField(default=list, db_default=[], blank=True)
    # Exact `iss` claim. Compared verbatim, never normalized -- a provider that issues a
    # trailing slash and a config that omits it are different issuers, and quietly
    # accepting both is how an issuer check stops being a check.
    issuer = models.CharField(max_length=255, validators=[URLValidator(schemes=["https"])])
    jwks_url = models.CharField(max_length=255, validators=[URLValidator(schemes=["https"])])
    # The `aud` claim to require: this deployment's client id at the provider.
    client_id = models.CharField(max_length=255)
    # Clerk only: the OAuth application's client secret, Fernet-encrypted, write-only everywhere.
    client_secret = models.TextField(blank=True, default="", db_default="")
    is_enabled = models.BooleanField(default=True)
    # Auto-linking still additionally requires the provider to assert `email_verified`
    # AND the local account's email to be verified -- this only allows it to be
    # considered. An operator running an IdP that does not verify email should clear it.
    # Clerk rows start with this OFF (decision 1054, O1): see `views_platform_oidc` and `admin_social`.
    allow_auto_link = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_name", "id"]
        verbose_name = "OIDC provider"
        verbose_name_plural = "OIDC providers"

    def __str__(self):
        return f"{self.display_name} ({self.slug})"

    @property
    def provider_key(self):
        return provider_key(self.slug)

    @property
    def is_hosted(self):
        """Supabase/Firebase: exchange-only kinds. Clerk redirects like a generic OIDC server."""
        return self.kind in (OidcProviderKind.SUPABASE, OidcProviderKind.FIREBASE)

    def set_client_secret(self, raw):
        # Always encrypts the operator's value: a raw secret that merely starts with "fernet:" is a
        # secret, not ciphertext, so `encrypt_value`'s already-encrypted shortcut is not used.
        self.client_secret = SECRET_PREFIX + encrypt_secret(str(raw)).decode() if raw else ""

    def get_client_secret(self):
        return decrypt_value(self.client_secret) if self.client_secret else ""

    @property
    def client_secret_set(self):
        return bool(self.client_secret)

    def save(self, *args, **kwargs):
        # Every write path (/control/, the console API, `add_identity_provider`) derives the
        # verification fields here, so a hosted row can never carry a hand-typed issuer.
        from apps.accounts.hosted_idp_config import derive_hosted_fields

        derive_hosted_fields(self)
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = {*kwargs["update_fields"], "issuer", "jwks_url", "client_id"}
        # The stored row is read FOR UPDATE inside the same transaction as the write, so two concurrent
        # superadmin edits cannot both compare against the same stored secret and issuer.
        with transaction.atomic():
            self._blank_secret_when_repointed()
            if self.secret_blanked and kwargs.get("update_fields") is not None:
                kwargs["update_fields"].add("client_secret")
            super().save(*args, **kwargs)
        from apps.accounts.social_csp import clear_social_csp_cache

        clear_social_csp_cache()

    def _blank_secret_when_repointed(self):
        """A stored secret never follows a changed Clerk issuer or a kind that leaves Clerk (decision 1054, V2).

        The write-only secret could otherwise be sent to a host the operator typed afterwards, which is a
        way to read it. A new secret supplied in the same save differs from the stored one and is kept.
        """
        self.secret_blanked = False
        if self.pk is None or not self.client_secret:
            return
        stored = (type(self).objects.select_for_update().filter(pk=self.pk)
                  .values("kind", "issuer", "client_secret").first())
        if stored is None or stored["client_secret"] != self.client_secret:
            return
        if (stored["kind"] == OidcProviderKind.CLERK
                and (self.kind != OidcProviderKind.CLERK or stored["issuer"] != self.issuer)):
            self.client_secret = ""
            self.secret_blanked = True

    def clean(self):
        from django.core.exceptions import ValidationError

        from apps.accounts.hosted_idp_config import hosted_config_problem

        problem = hosted_config_problem(self)
        if problem:
            raise ValidationError(problem)

    @property
    def is_configured(self):
        """Blank configuration fails closed, matching the built-in providers."""
        return self.configured_for_policy()

    def configured_for_policy(self, *, clerk_enabled=None):
        """Check readiness against the current switch or a proposed Clerk setting."""
        from apps.accounts.hosted_idp_config import hosted_config_problem

        if self.kind == OidcProviderKind.CLERK:
            if clerk_enabled is None:
                from apps.accounts.login_methods import clerk_login_enabled

                clerk_enabled = clerk_login_enabled()
            if not clerk_enabled:  # opt-in, default off, fail closed
                return False
        return bool(
            self.is_enabled
            and self.issuer.strip()
            and self.jwks_url.strip()
            and self.client_id.strip()
            and hosted_config_problem(self) is None
        )


def enabled_providers(*, clerk_enabled=None):
    """Configured providers, for the public config payload and the login dispatch."""
    return [row for row in OidcProvider.objects.filter(is_enabled=True)
            if row.configured_for_policy(clerk_enabled=clerk_enabled)]


def provider_for_slug(slug):
    """A configured provider, or None. Never returns a disabled or half-filled row."""
    row = OidcProvider.objects.filter(slug=slug, is_enabled=True).first()
    return row if row is not None and row.is_configured else None


def redirect_provider_for_slug(slug):
    """A configured GENERIC OIDC provider, or None.

    For the flows only an OpenID Connect server supports -- discovery plus authorization-code
    redirect (browser sign-in, linking, reauthentication, account restore) and nonce-carrying ID
    tokens. A Supabase/Firebase row signs in only through `social/hosted/<slug>/exchange`.
    """
    row = provider_for_slug(slug)
    return row if row is not None and not row.is_hosted else None
