from django.utils.translation import gettext
from rest_framework import serializers
from apps.core.input_bounds import MaxItemsValidator


class MembershipRequestCreateSerializer(serializers.Serializer):
    application_answers = serializers.JSONField(required=False, allow_null=True, validators=[MaxItemsValidator(200)])
    # X8: a publicly listed plan the applicant chose (`membership.public_plans`), and
    # X11: a multi-use invite link's code (`membership.admission_tools`).
    plan_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    invite_code = serializers.CharField(required=False, allow_blank=True, max_length=64)
    # Parity O-B1: the unit code from `?unit=CODE` (`membership.units`); inert while units are off.
    unit_code = serializers.CharField(required=False, allow_blank=True, max_length=6)
    # Parity O-B2: {phone, state_code, photo:{object_key, content_type, consent}} per the plan's `join_fields` modes.
    join_fields = serializers.JSONField(required=False, allow_null=True, validators=[MaxItemsValidator(200)])
    # Decision 960: {"<dimension id>": value id} for the dimensions the join form asks (`membership.groupings`).
    grouping_values = serializers.JSONField(required=False, allow_null=True, validators=[MaxItemsValidator(50)])
    website = serializers.CharField(required=False, allow_blank=True, write_only=True, max_length=200)

    def validate_website(self, value):
        if value:
            raise serializers.ValidationError(gettext("Invalid request."))
        return value


class MembershipOutcomeSerializer(serializers.Serializer):
    outcome = serializers.ChoiceField(choices=("joined", "requested"))
    membership_id = serializers.IntegerField(required=False)
    request_id = serializers.IntegerField(required=False)
    state = serializers.CharField()


class ClaimableInvitationSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    makerspace = serializers.DictField()
    inviter = serializers.CharField(allow_blank=True, allow_null=True)
    auto_activates = serializers.BooleanField()
    is_staff = serializers.BooleanField()
    role = serializers.CharField(allow_blank=True, allow_null=True)


class InvitationListSerializer(serializers.Serializer):
    invitations = ClaimableInvitationSerializer(many=True)


class InvitationClaimOutcomeSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    outcome = serializers.ChoiceField(choices=("active", "pending_approval", "awaiting_vouches", "awaiting_payment"))


class ReferralCreateSerializer(serializers.Serializer):
    invite_email = serializers.EmailField(max_length=254)


class ReferralOutcomeSerializer(serializers.Serializer):
    state = serializers.CharField()


class MyMembershipRowSerializer(serializers.Serializer):
    makerspace = serializers.DictField()
    membership_status = serializers.CharField()
    role = serializers.CharField()
    actions = serializers.ListField(child=serializers.CharField())
    can_refer = serializers.BooleanField()
    can_verify = serializers.BooleanField()
    verified_at = serializers.DateTimeField(allow_null=True)
    referrals_enabled = serializers.BooleanField()
    waiver_accepted = serializers.BooleanField()
    waiver_acceptance_required = serializers.BooleanField()


class MyMembershipRequestSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    makerspace = serializers.DictField()
    state = serializers.CharField()
    kind = serializers.CharField()
    admission_payment = serializers.DictField(allow_null=True)
    expires_at = serializers.DateTimeField(allow_null=True)


class MyMembershipsSerializer(serializers.Serializer):
    memberships = MyMembershipRowSerializer(many=True)
    requests = MyMembershipRequestSerializer(many=True)


class MemberWaiverResponseSerializer(serializers.Serializer):
    has_waiver = serializers.BooleanField()
    body = serializers.CharField(required=False)
    version = serializers.CharField(required=False)
    accepted_at = serializers.DateTimeField(required=False)
    reminded = serializers.IntegerField(required=False, help_text="After `remind`: how many members get the notice.")


class WaiverPublishSerializer(serializers.Serializer):
    body = serializers.CharField(required=False, allow_blank=True, max_length=50000)
    version = serializers.CharField(required=False, allow_blank=True, max_length=64)
    clear = serializers.BooleanField(required=False, default=False)
    remind = serializers.BooleanField(required=False, default=False)  # tell those who have not accepted

    def validate(self, attrs):
        if not attrs.get("clear") and not attrs.get("remind") and (not attrs.get("body") or not attrs.get("version")):
            raise serializers.ValidationError(gettext("Body and version are required unless clearing the waiver."))
        return attrs
