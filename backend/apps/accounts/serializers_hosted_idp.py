from rest_framework import serializers

from apps.accounts.models_social import SocialSurface

TOKEN_HELP = (
    "The raw hosted-service token: the Supabase access token from the redirect fragment, or the "
    "Firebase ID token. Verified server-side; it must be fresh (issued within 5 minutes) and is "
    "single-use."
)
NONCE_HELP = "A member web nonce from POST /auth/social/nonce for provider `oidc:<slug>`, burned on use."


class HostedIdpExchangeSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=16384, write_only=True, trim_whitespace=False, help_text=TOKEN_HELP)
    nonce = serializers.CharField(max_length=512, write_only=True, help_text=NONCE_HELP)
    surface = serializers.ChoiceField(
        choices=SocialSurface.choices, default=SocialSurface.MEMBER,
        help_text="Member only. `staff` is refused with 403 social_invalid: staff sign in with a password.",
    )


class HostedIdpLinkSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=16384, write_only=True, trim_whitespace=False, help_text=TOKEN_HELP)
    nonce = serializers.CharField(max_length=512, write_only=True, help_text=NONCE_HELP)
