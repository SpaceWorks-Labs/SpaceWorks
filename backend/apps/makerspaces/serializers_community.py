"""Decision 223 (k), lane L3b: serializers for minors, guardian consent, volunteer hours and the join funnel.

Outputs are plain `Serializer`s fed by the `*_payload` functions, so the schema documents every field and
no model attribute is exposed by accident. The date of birth is NEVER serialized (staff see an age or an
"under age" declaration); guardian contact details go to staff and to the guardian's own account only.
"""
from rest_framework import serializers

from apps.makerspaces.community_policy import POLICY_FIELDS
from apps.makerspaces.guardian_change import ANOTHER_PERSON, GUARDIAN_CHANGES, record_version, signed_by
from apps.makerspaces.minors import age_of, current_consent
from apps.makerspaces.models import (
    CommunityPolicy, GuardianConsentTerms, MinorProfile, VolunteerCredit, VolunteerHourEntry,
)
from django.utils.translation import gettext


class CommunityPolicySerializer(serializers.ModelSerializer):
    currency = serializers.SerializerMethodField(help_text="The space currency volunteer_credit_amount is in.")

    class Meta:
        model = CommunityPolicy
        fields = (*POLICY_FIELDS, "currency")
        extra_kwargs = {name: {"required": False} for name in POLICY_FIELDS}

    def get_currency(self, policy) -> str:
        from apps.payments.models import MakerspacePaymentSettings

        stored = MakerspacePaymentSettings.objects.filter(makerspace_id=policy.makerspace_id)
        return stored.values_list("default_currency", flat=True).first() or "usd"

    def validate_volunteer_credit_amount(self, value):
        from apps.payments.money import exponent_ok

        if not exponent_ok(value, self.get_currency(self.instance)):
            raise serializers.ValidationError(gettext("This amount has more decimals than the currency allows."))
        return value


class GuardianTermsSerializer(serializers.ModelSerializer):
    class Meta:
        model = GuardianConsentTerms
        fields = ("id", "version", "body", "is_active", "created_at", "superseded_at")
        read_only_fields = fields


class GuardianTermsInputSerializer(serializers.Serializer):
    version = serializers.CharField(max_length=64)
    body = serializers.CharField(max_length=20000)


class MinorRecordInputSerializer(serializers.Serializer):
    user_id = serializers.IntegerField(required=False, min_value=1, max_value=9223372036854775807)
    user_email = serializers.EmailField(required=False, max_length=254)
    date_of_birth = serializers.CharField(required=False, allow_blank=True, max_length=10,
                                          help_text="YYYY-MM-DD. Leave blank and set declared_under_age instead.")
    declared_under_age = serializers.BooleanField(required=False, default=False)
    guardian_user_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    guardian_name = serializers.CharField(required=False, allow_blank=True, max_length=200)
    guardian_email = serializers.EmailField(required=False, allow_blank=True, max_length=254)
    guardian_phone = serializers.CharField(required=False, allow_blank=True, max_length=32)
    guardian_change = serializers.ChoiceField(
        choices=GUARDIAN_CHANGES, required=False,
        help_text="Is a changed or, once somebody signed, added guardian name, e-mail or phone a correction of the same guardian's details, or another "
                  "person? One answer covers the whole save. A correction keeps the consents and the connected account; "
                  "only a new e-mail that is not that account's disconnects it and ends the consents it signed, and there an "
                  "answer is required. Another person, or no answer, ends every consent.")
    remove_guardian = serializers.BooleanField(
        required=False, default=False,
        help_text="Take the guardian off an existing record. Ends every live consent. Send no other change with it.")
    record_version = serializers.CharField(
        required=False, max_length=80, help_text="`record_version` of the record to change. Without it a person who is "
                                                 "already recorded is refused with 409 `minor_already_recorded`; an older one with "
                                                 "409 `stale_minor_version`. Both answers carry the `current` record.")

    def validate(self, attrs):
        if not (attrs.get("user_id") or attrs.get("user_email")):
            raise serializers.ValidationError({"user_id": gettext("Name the person by id or e-mail.")})
        if attrs.get("remove_guardian") and any(attrs.get(name) for name in (
                "date_of_birth", "declared_under_age", "guardian_user_id", "guardian_name", "guardian_email", "guardian_phone")):
            raise serializers.ValidationError({"remove_guardian": gettext("Remove the guardian on its own, without other changes.")})
        if attrs.get("guardian_change") == ANOTHER_PERSON and not any(attrs.get(name) for name in (
                "guardian_user_id", "guardian_name", "guardian_email", "guardian_phone")):
            raise serializers.ValidationError({"guardian_change": gettext("Say who the other guardian is, or remove the guardian.")})
        return attrs


class ConsentInputSerializer(serializers.Serializer):
    signed_name = serializers.CharField(max_length=200)
    accepted = serializers.BooleanField()
    terms_version = serializers.CharField(
        required=False, max_length=64, help_text="`version` of the text the guardian read. When a newer one is published, "
                                                 "nothing is signed: 409 `guardian_terms_changed`.")
    operation_id = serializers.CharField(required=False, allow_blank=True, max_length=64)


class MinorVersionInputSerializer(serializers.Serializer):
    record_version = serializers.CharField(
        required=False, max_length=80, help_text="`record_version` of the record this was decided on. An older one is "
                                                 "refused with 409 `stale_minor_version` and the `current` record.")


class DeskConsentInputSerializer(MinorVersionInputSerializer, ConsentInputSerializer):
    pass


class GuardianLinkInputSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=512, help_text="The `#guardian=` part of the e-mailed link.")


class ConsentSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    terms_version = serializers.CharField()
    method = serializers.CharField()
    signed_at = serializers.DateTimeField()
    valid_until = serializers.DateTimeField()
    revoked_at = serializers.DateTimeField(allow_null=True)


class ConsentHistorySerializer(ConsentSerializer):
    """One consent of a minor's history, live, expired or revoked (staff view)."""
    terms_version = serializers.CharField()
    signer = serializers.CharField(help_text="The name typed as the signature, or the guardian account's name.")
    recorded_by_name = serializers.CharField(allow_blank=True, help_text="Staff member who recorded a desk signature.")
    revoked_by_name = serializers.CharField(allow_blank=True)
    is_live = serializers.BooleanField(help_text="Signed, not revoked and not expired: the consent that admits the minor.")


class MinorProfileSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    record_version = serializers.CharField(help_text="Send it back with a change; it names this state of the record and its consent.")
    user_id = serializers.IntegerField()
    user_name = serializers.CharField()
    age = serializers.IntegerField(allow_null=True, help_text="Whole years; null when only 'under age' was declared.")
    declared_under_age = serializers.BooleanField()
    guardian_user_id = serializers.IntegerField(allow_null=True)
    guardian_account_name = serializers.CharField(allow_blank=True, help_text="Name of the linked guardian account.")
    guardian_account_email = serializers.CharField(
        allow_blank=True, help_text="Address of the linked guardian account; blank when the viewer may not read that person's details.")
    guardian_name = serializers.CharField(allow_blank=True)
    guardian_email = serializers.CharField(allow_blank=True)
    guardian_phone = serializers.CharField(allow_blank=True)
    guardian_refused = serializers.BooleanField(
        help_text="The owner of the recorded address, or of the connected account, said they are not the guardian: they are never asked for this record.")
    consent_state = serializers.ChoiceField(choices=("valid", "none"))
    consent_valid_until = serializers.DateTimeField(allow_null=True)
    consent_terms_version = serializers.CharField(allow_null=True)
    current_consent_id = serializers.IntegerField(allow_null=True, help_text="The live consent a staff member may revoke.")
    current_consent_version = serializers.CharField(allow_null=True)
    current_consent_signed_at = serializers.DateTimeField(allow_null=True)
    current_consent_signer = serializers.CharField(
        allow_blank=True, help_text="Name written as the signature; blank without a current consent or when signatures differ.")
    cleared_at = serializers.DateTimeField(allow_null=True)
    created_at = serializers.DateTimeField()
    guardian_link_sent = serializers.BooleanField(
        required=False, help_text="Only after a save with a new guardian e-mail, or a resend: did a single-use link "
                                  "to sign online go to that address? It never says whether an account exists under that address.")
    guardian_asked = serializers.BooleanField(
        required=False, help_text="Only after asking a connected guardian to sign again: is the notice on its way?")


class GuardianDependentSerializer(serializers.Serializer):
    profile_id = serializers.IntegerField()
    dependent_name = serializers.CharField()
    consent_state = serializers.ChoiceField(choices=("valid", "none"))
    consent_valid_until = serializers.DateTimeField(allow_null=True)
    consents = ConsentSerializer(many=True)


class GuardianConsentPageSerializer(serializers.Serializer):
    terms = GuardianTermsSerializer(allow_null=True)
    dependents = GuardianDependentSerializer(many=True)


def user_name(user, *, include_username=True):
    if user is None:
        return ""
    return user.display_name or user.get_full_name() or (user.username if include_username else "")


def staff_minor_payload(profile):
    consent = current_consent(profile)
    return {"id": profile.pk, "record_version": record_version(profile, consent), "user_id": profile.user_id, "user_name": user_name(profile.user),
            "age": age_of(profile), "declared_under_age": profile.declared_under_age,
            "guardian_user_id": profile.guardian_user_id, "guardian_account_name": user_name(profile.guardian_user),
            "guardian_account_email": "",  # filled by `with_guardian_accounts` for a viewer who may read it
            "guardian_name": profile.guardian_name,
            "guardian_email": profile.guardian_email, "guardian_phone": profile.guardian_phone,
            "guardian_refused": False,  # filled by `with_guardian_accounts`
            "consent_state": "valid" if consent else "none",
            "consent_valid_until": consent.valid_until if consent else None,
            "consent_terms_version": consent.terms_version if consent else None,
            "current_consent_id": consent.pk if consent else None,
            "current_consent_version": consent.terms_version if consent else None,
            "current_consent_signed_at": consent.signed_at if consent else None,
            "current_consent_signer": (signed_by(profile) or "") if consent else "",
            "cleared_at": profile.cleared_at, "created_at": profile.created_at}


def dependent_payload(profile):
    consents = [{"id": c.pk, "terms_version": c.terms_version, "method": c.method, "signed_at": c.signed_at,
                 "valid_until": c.valid_until, "revoked_at": c.revoked_at}
                for c in profile.consents.all()[:20]]
    current = current_consent(profile)
    return {"profile_id": profile.pk, "dependent_name": user_name(profile.user),
            "consent_state": "valid" if current else "none",
            "consent_valid_until": current.valid_until if current else None, "consents": consents}


class VolunteerEntrySerializer(serializers.ModelSerializer):
    member_name = serializers.SerializerMethodField()

    class Meta:
        model = VolunteerHourEntry
        fields = ("id", "member", "member_name", "minutes", "worked_on", "description", "source", "status",
                  "reviewed_at", "review_note", "created_at")
        read_only_fields = fields

    def get_member_name(self, obj) -> str:
        return user_name(obj.member)


class VolunteerLogInputSerializer(serializers.Serializer):
    member_id = serializers.IntegerField(required=False, help_text="Staff only: the member the hours belong to.", min_value=1, max_value=9223372036854775807)
    minutes = serializers.IntegerField(min_value=1, max_value=1440)
    worked_on = serializers.DateField()
    description = serializers.CharField(required=False, allow_blank=True, max_length=200)


class VolunteerDecisionSerializer(serializers.Serializer):
    approve = serializers.BooleanField()
    note = serializers.CharField(required=False, allow_blank=True, max_length=200)


class VolunteerImportResultSerializer(serializers.Serializer):
    created = serializers.IntegerField()


class VolunteerCreditSerializer(serializers.ModelSerializer):
    member_name = serializers.SerializerMethodField()

    class Meta:
        model = VolunteerCredit
        fields = ("id", "member", "member_name", "kind", "amount", "days", "currency", "status", "minutes_converted",
                  "applied_payment", "applied_amount", "applied_at", "created_at")
        read_only_fields = fields

    def get_member_name(self, obj) -> str:
        return user_name(obj.member)


class VoidInputSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=200)


class JoinPrefillSerializer(serializers.Serializer):
    name = serializers.CharField(allow_blank=True)
    email = serializers.CharField(allow_blank=True)
    phone = serializers.CharField(allow_blank=True)
    source = serializers.ChoiceField(choices=("event", "guest_pass"))
    source_ref = serializers.IntegerField()
    source_label = serializers.CharField()


class MinorProfileListSerializer(serializers.Serializer):
    results = MinorProfileSerializer(many=True)


def minors_queryset(makerspace):
    return MinorProfile.objects.filter(makerspace=makerspace).select_related("user", "guardian_user").order_by("-created_at", "-pk")
