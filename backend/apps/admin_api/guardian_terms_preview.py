"""Line-web-02-r2 F5 (decision 2093): the dry run of publishing new guardian-consent text.

Publishing supersedes the active text, so every live consent on it stops counting and every named guardian
account is asked to sign again (`minors.publish_terms` -> `notify_terms_changed`). The dry run counts both from
the same rows those functions read, writes nothing and audits nothing; the publish itself stays in
`minors.publish_terms`. Counts only: never a name, a birth date or a contact detail.
"""
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from apps.makerspaces.models import GuardianConsent, GuardianConsentTerms, MinorProfile
from apps.makerspaces.serializers_community import GuardianTermsInputSerializer


class GuardianTermsPublishInputSerializer(GuardianTermsInputSerializer):
    dry_run = serializers.BooleanField(
        required=False, default=False,
        help_text="When true nothing is published: the response is the 200 count of what publishing would do.")


class GuardianTermsPublishPreviewSerializer(serializers.Serializer):
    consents_lapsing = serializers.IntegerField(
        help_text="Recorded minors whose live consent on the current text stops counting once the new text is "
                  "published.")
    guardians_emailed = serializers.IntegerField(
        help_text="Guardian accounts asked by e-mail to sign the new text (one per account, however many minors).")


def publish_preview(space, *, version, now=None):
    # The publish's own duplicate check, run early so the form shows it before the confirmation.
    if GuardianConsentTerms.objects.filter(makerspace=space, version=version.strip()).exists():
        raise ValidationError({"version": gettext("This version already exists.")})
    now = now or timezone.now()
    profiles = MinorProfile.objects.filter(makerspace=space, cleared_at__isnull=True)
    active = GuardianConsentTerms.objects.filter(makerspace=space, is_active=True).first()
    lapsing = 0
    if active is not None:
        live = GuardianConsent.objects.filter(makerspace=space, terms=active, revoked_at__isnull=True,
                                              valid_until__gt=now)
        lapsing = profiles.filter(pk__in=live.values("profile_id")).count()
    # `.order_by()` drops the model ordering, which would otherwise join the DISTINCT.
    guardians = profiles.filter(guardian_user__isnull=False).order_by().values("guardian_user_id").distinct().count()
    return {"consents_lapsing": lapsing, "guardians_emailed": guardians}
