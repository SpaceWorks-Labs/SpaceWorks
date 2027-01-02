from django import forms
from django.contrib import admin
from django.db import transaction
from unfold.admin import ModelAdmin

from apps.accounts.login_methods_validation import validate_login_methods
from apps.accounts.models_login_methods import PlatformLoginMethods
from apps.accounts.models_oidc import OidcProvider
from apps.accounts.models_oidc_browser import OidcBrowserAttempt
from apps.accounts.models_social import PlatformSocialAuthSettings, SocialIdentity
from apps.accounts.social_lockout import CONFIG_FIELDS, disabling_lockout_message
from config.admin_access import SuperuserOnlyModelAdmin
from config.admin_audit import AuditedControlChangeMixin
from django.utils.translation import gettext_lazy


class PlatformSocialAuthSettingsForm(forms.ModelForm):
    github_client_secret_raw = forms.CharField(
        required=False, widget=forms.PasswordInput(render_value=False),
        help_text="Write-only. Leave blank to keep the current encrypted GitHub secret.",
    )
    clear_github_client_secret = forms.BooleanField(required=False)
    apple_private_key_raw = forms.CharField(
        required=False,
        widget=forms.PasswordInput(render_value=False),
        help_text="Write-only. Leave blank to keep the current encrypted Apple key.",
    )

    class Meta:
        model = PlatformSocialAuthSettings
        exclude = ("apple_private_key", "github_client_secret")

    def clean(self):
        # Turning a provider OFF is the dangerous direction: accounts created through it
        # that never set a password have no other way in, and forgot-password cannot
        # help them (there is no usable password to reset). Checked here rather than in
        # the model so the superadmin sees it as a form error with the remedy attached.
        cleaned = super().clean()
        stored = PlatformSocialAuthSettings.objects.filter(pk=1).first()
        incoming = PlatformSocialAuthSettings(
            **{
                field: cleaned.get(field, getattr(stored, field, "") if stored else "")
                for field in CONFIG_FIELDS
            }
        )
        if cleaned.get("clear_github_client_secret"):
            incoming.github_client_secret = ""
        elif cleaned.get("github_client_secret_raw"):
            incoming.set_github_client_secret(cleaned["github_client_secret_raw"])
        message = disabling_lockout_message(stored, incoming)
        if message:
            raise forms.ValidationError(message)
        return cleaned

    def save(self, commit=True):
        row = super().save(commit=False)
        if self.cleaned_data.get("apple_private_key_raw"):
            row.set_apple_private_key(self.cleaned_data["apple_private_key_raw"])
        if self.cleaned_data.get("clear_github_client_secret"):
            row.set_github_client_secret("")
        elif self.cleaned_data.get("github_client_secret_raw"):
            row.set_github_client_secret(self.cleaned_data["github_client_secret_raw"])
        if commit:
            row.save()
            from apps.accounts.social_csp import clear_social_csp_cache

            clear_social_csp_cache()
        return row


@admin.register(PlatformSocialAuthSettings)
class PlatformSocialAuthSettingsAdmin(AuditedControlChangeMixin, SuperuserOnlyModelAdmin, ModelAdmin):
    audit_action = "platform.social_auth_settings_updated"
    form = PlatformSocialAuthSettingsForm

    def save_model(self, request, obj, form, change):
        from apps.accounts.social_csp import clear_social_csp_cache

        super().save_model(request, obj, form, change)
        transaction.on_commit(clear_social_csp_cache, robust=True)

    def has_add_permission(self, request):
        return super().has_add_permission(request) and not PlatformSocialAuthSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        # Disable providers through edits, which check for stranded accounts and audit changes.
        return False


class PlatformLoginMethodsForm(forms.ModelForm):
    class Meta:
        model = PlatformLoginMethods
        fields = "__all__"

    def clean(self):
        cleaned = super().clean()
        proposed = PlatformLoginMethods()
        for field in proposed._meta.fields:
            if field.name in cleaned:
                setattr(proposed, field.name, cleaned[field.name])
            elif self.instance is not None:
                setattr(proposed, field.name, getattr(self.instance, field.name))
        stored = PlatformLoginMethods.objects.filter(pk=self.instance.pk).first() if self.instance.pk else None
        validate_login_methods(proposed, current=stored)
        return cleaned


@admin.register(PlatformLoginMethods)
class PlatformLoginMethodsAdmin(AuditedControlChangeMixin, SuperuserOnlyModelAdmin, ModelAdmin):
    audit_action = "platform.login_methods_updated"
    """Which ways in this deployment offers. Platform-scoped, never a tenant feature."""

    readonly_fields = ("mfa_enabled", "google_enabled", "apple_enabled", "github_enabled", "clerk_enabled",
                       "sign_in_protection")
    form = PlatformLoginMethodsForm
    list_display = (
        "__str__", "password_enabled", "social_enabled", "phone_enabled",
        "self_registration_enabled", "mfa_enabled",
    )
    fieldsets = (
        ("Sign-in methods", {"fields": (
            "password_enabled", "social_enabled", "phone_enabled", "self_registration_enabled",
        )}),
        ("Installed providers", {"fields": ("google_enabled", "apple_enabled", "github_enabled", "clerk_enabled")}),
        ("Two-step sign-in", {"fields": ("mfa_enabled", "passkeys_enabled"), "description": (
            "The two-step switch governs MEMBER opt-in only: every staff role always needs two-step "
            "sign-in (an authenticator app or a passkey), whatever it says. Passkeys are offered, never "
            "required; turning them off keeps every passkey but stops their use.")}),
        ("Sign-in protection", {"fields": ("sign_in_protection",), "description": (
            "Deployment settings (environment), shown for reference. IP rules and automatic blocks "
            "are under Accounts.")}),
    )

    @admin.display(description=gettext_lazy("CAPTCHA and breached passwords"))
    def sign_in_protection(self, obj):
        from apps.accounts.login_methods_status import protection_summary

        return protection_summary()

    def has_add_permission(self, request):
        return super().has_add_permission(request) and not PlatformLoginMethods.objects.exists()

    def has_delete_permission(self, request, obj=None):
        """Deleting the row would silently re-enable every method.

        `load()` reads an absent row as "nothing configured", which is every switch on —
        correct for a deployment that has never touched them, and a surprise for one that
        deliberately turned two off.
        """
        return False


@admin.register(SocialIdentity)
class SocialIdentityAdmin(SuperuserOnlyModelAdmin, ModelAdmin):
    list_display = ("user", "provider", "created_at")
    list_filter = ("provider",)
    search_fields = ("user__username",)
    readonly_fields = ("user", "provider", "provider_sub", "created_at", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class OidcProviderForm(forms.ModelForm):
    client_secret_raw = forms.CharField(
        required=False, widget=forms.PasswordInput(render_value=False),
        help_text="Clerk only. Write-only: leave blank to keep the current encrypted secret.",
    )
    clear_client_secret = forms.BooleanField(required=False)

    class Meta:
        model = OidcProvider
        exclude = ("client_secret",)
        help_texts = {
            "kind": "Supabase Auth and Firebase Auth derive issuer, JWKS URL and client id from one input.",
            "hosted_project": ("Supabase: the project URL (https://<ref>.supabase.co). Firebase: the project ID. "
                               "Clerk: the frontend API URL (https://clerk.example.com)."),
            "upstream_providers": "Hosted kinds: the sign-in choices to offer, e.g. [\"google\", \"github\"].",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("issuer", "jwks_url", "client_id"):
            self.fields[name].required = False
            self.fields[name].help_text = "Generic OIDC only; derived for Supabase, Firebase and Clerk."
        # Clerk keeps the operator-typed client id (the OAuth application's), only issuer and JWKS derive.
        self.fields["client_id"].help_text = "Generic OIDC and Clerk: the client ID. Derived for Supabase and Firebase."

    def clean(self):
        # Same refusals as the web console: never re-point linked sign-ins, never strand anyone.
        from apps.accounts.hosted_idp_config import derive_hosted_fields
        from apps.accounts.oidc_provider_guards import oidc_change_refusal, proposed_row

        cleaned = super().clean()
        if cleaned.get("kind", "oidc") != "oidc":
            # Derived before the model's own validation runs, so a hosted row never needs them typed.
            derived = OidcProvider(**{name: cleaned.get(name, "") for name in (
                "kind", "hosted_project", "firebase_api_key", "firebase_auth_domain", "client_id")})
            derive_hosted_fields(derived)
            cleaned.update(issuer=derived.issuer, jwks_url=derived.jwks_url, client_id=derived.client_id,
                           hosted_project=derived.hosted_project)
        stored = OidcProvider.objects.filter(pk=self.instance.pk).first() if self.instance.pk else None
        if stored is not None:
            names = {field.name for field in OidcProvider._meta.concrete_fields}
            values = {name: value for name, value in cleaned.items() if name in names}
            message = oidc_change_refusal(stored, proposed_row(stored, values))
            if message:
                raise forms.ValidationError(message)
        return cleaned

    def save(self, commit=True):
        row = super().save(commit=False)
        if row.kind == "clerk" and not row.pk:
            # Decision 1054, O1: a new Clerk row starts with auto-link OFF; edit the row to turn it on.
            row.allow_auto_link = False
        if row.kind == "clerk":
            if self.cleaned_data.get("clear_client_secret"):
                row.set_client_secret("")
            elif self.cleaned_data.get("client_secret_raw"):
                row.set_client_secret(self.cleaned_data["client_secret_raw"])
        if commit:
            row.save()
        return row


@admin.register(OidcProvider)
class OidcProviderAdmin(AuditedControlChangeMixin, SuperuserOnlyModelAdmin, ModelAdmin):
    audit_action = "platform.oidc_provider_saved"
    form = OidcProviderForm
    """Deployment-configured OpenID Connect providers.

    Superadmin-only and platform-scoped, like the built-in providers and for the same
    reason: identity resolves before a makerspace is selected, so a per-tenant provider
    would be unreachable at token-verification time.
    """

    list_display = ("display_name", "slug", "kind", "issuer", "is_enabled", "allow_auto_link")
    list_filter = ("kind", "is_enabled", "allow_auto_link")
    search_fields = ("slug", "display_name", "issuer")
    readonly_fields = ("created_at", "updated_at")

    def has_delete_permission(self, request, obj=None):
        """Deleting the provider row would orphan every SocialIdentity that names it.

        Those users would keep a stored identity pointing at a provider the deployment
        can no longer resolve, and any who never set a password could not recover --
        the same lockout `social_lockout` refuses for the built-ins. Disable it instead:
        the row stays, the login stops, and re-enabling restores it.
        """
        return False


@admin.register(OidcBrowserAttempt)
class OidcBrowserAttemptAdmin(SuperuserOnlyModelAdmin, ModelAdmin):
    list_display = ("id", "provider", "created_at", "expires_at", "consumed_at")
    list_filter = ("provider", "consumed_at")
    fields = (
        "provider",
        "intended_user",
        "intended_membership",
        "created_at",
        "expires_at",
        "consumed_at",
    )
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
