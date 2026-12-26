"""D09 lane A, shard 02: staff guardian-consent revoke (admin_api views_community_minors, decision 223)."""
from datetime import timedelta
from uuid import uuid4

from tests.census.generated_service_effects_census_D09 import Effect, register
from tests.census.generated_service_setup_census_D09 import enable_features

CONSENT = "makerspaces.GuardianConsent"


def _consent(space):
    from django.utils import timezone

    from apps.accounts.models import User
    from apps.makerspaces.models import GuardianConsent, GuardianConsentTerms, MinorProfile

    suffix = uuid4().hex[:10]
    minor = User.objects.create_user(username=f"d09-minor-{suffix}", email=f"d09-minor-{suffix}@example.test", password="password")
    profile = MinorProfile.objects.create(makerspace=space, user=minor, declared_under_age=True)
    terms = GuardianConsentTerms.objects.filter(makerspace=space, is_active=True).first() or GuardianConsentTerms.objects.create(
        makerspace=space, body="Census guardian terms", version="census-terms-1", is_active=True)
    now = timezone.now()
    return GuardianConsent.objects.create(
        profile=profile, makerspace=space, terms=terms, terms_version=terms.version, method="staff_recorded",
        signed_name="Census guardian", signed_at=now, valid_until=now + timedelta(days=30))


def consent_ready(world):
    enable_features(world, "membership.minors")
    return {"consent_id": _consent(world.space).pk}


def consent_foreign(world):
    return {"consent_id": _consent(world.other_space).pk}


register("apps.admin_api.views_community_minors.GuardianConsentRevokeView", "POST", Effect(
    graph_bound=384,
    audit=("membership.guardian_consent_revoked",), tables=(CONSENT,), rows={CONSENT: {}}, scope={CONSENT: {"makerspace": "space"}},
    after={CONSENT: {"revoked_at": "set", "revoked_by": "set"}}, sources=("apps.makerspaces.minors.revoke_consent",),
    actions=("manage_members",), gates=("membership", "membership.minors"), bodyless=True, object_keys=("consent_id",),
    foreign=consent_foreign, setup=consent_ready,
    outsider={"browser": (404, "not_found"), "native": (403, "permission_denied")},
))
