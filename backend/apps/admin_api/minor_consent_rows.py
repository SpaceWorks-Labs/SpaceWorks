"""The guardian consents of one minor, as staff read them."""
from django.utils import timezone

from apps.accounts.rbac import Action
from apps.makerspaces.colleague_names import namer
from apps.makerspaces.serializers_community import user_name


def _consent_row(consent, now, name_for=None):
    """`name_for` (`colleague_names.namer`) decides which colleague is named (2375); the guardian always is."""
    return {"id": consent.pk, "terms_version": consent.terms_version, "method": consent.method,
            "signed_at": consent.signed_at, "valid_until": consent.valid_until, "revoked_at": consent.revoked_at,
            "signer": consent.signed_name or (user_name(consent.guardian_user) if consent.guardian_user_id else ""),
            "recorded_by_name": name_for(consent.recorded_by, user_name(consent.recorded_by))
            if consent.recorded_by_id else "",
            "revoked_by_name": name_for(consent.revoked_by, user_name(consent.revoked_by))
            if consent.revoked_by_id else "",
            "is_live": consent.revoked_at is None and consent.valid_until > now}


def consent_rows(profile, actor, space_id):
    now, name_for = timezone.now(), namer(actor, space_id, Action.MANAGE_MEMBERS)
    return [_consent_row(consent, now, name_for)
            for consent in profile.consents.select_related("guardian_user", "recorded_by", "revoked_by")]
