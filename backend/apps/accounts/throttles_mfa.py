from collections.abc import Mapping

from rest_framework.throttling import SimpleRateThrottle

from apps.accounts.audit_events import fingerprint


def normalized_challenge(data):
    value = data.get("challenge") if isinstance(data, Mapping) else None
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return ""
    return str(value).strip()[:200]


class MFAChallengeThrottle(SimpleRateThrottle):
    scope = "mfa_challenge"

    def get_cache_key(self, request, view):
        value = normalized_challenge(request.data)
        return self.cache_format % {"scope": self.scope, "ident": fingerprint(value)}


class MFAUserThrottle(SimpleRateThrottle):
    """Keep the budget across new challenges and changes of IP address."""
    scope = "mfa_user"

    def get_cache_key(self, request, view):
        from apps.accounts.mfa_challenges import digest
        from apps.accounts.models_mfa import MFAChallenge
        raw = normalized_challenge(request.data)
        user_id = MFAChallenge.objects.filter(token_digest=digest(raw)).values_list("user_id", flat=True).first()
        if user_id is None:
            return None
        return self.cache_format % {"scope": self.scope, "ident": fingerprint(user_id)}
