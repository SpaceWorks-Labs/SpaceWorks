from collections import defaultdict

from django.utils.translation import gettext
from apps.admin_api.serializers_role_sets import MembershipRoleSetMixin
from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field, inline_serializer
from apps.accounts import rbac
from apps.accounts.platform_authority import is_platform_superadmin

from apps.admin_api.member_request_filters import is_unclaimed_invitation
from apps.admin_api.serializers_payment_summary import PaymentSummaryMixin
from apps.makerspaces.models import MakerspaceMembership, MembershipRequest, MembershipVouch
from apps.makerspaces.waiver_state import active_waiver_for, current_acceptance
from apps.makerspaces.serializers_admission import AdmissionPaymentSerializer, VouchSerializer
from apps.makerspaces.membership_answer_disclosure import listed_answers, private_answers_state


def _active_vouches(actor, makerspace_id, user_ids):
    rows = rbac.scope_by_action(actor, rbac.Action.MANAGE_MEMBERS, MembershipVouch.objects.all())
    return rows.filter(
        makerspace_id=makerspace_id, request__user_id__in=user_ids, request__state="active",
    ).select_related("voucher")


def roster_vouches(actor, makerspace_id, user_ids):
    by_user = defaultdict(list)
    for row in _active_vouches(actor, makerspace_id, user_ids).select_related("request"):
        by_user[row.request.user_id].append(row)
    return by_user


class RoleIdSerializer(serializers.Serializer):
    role_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)


class InvitationSerializer(RoleIdSerializer):
    invite_email = serializers.EmailField(max_length=254)


class ApproveRequestSerializer(RoleIdSerializer):
    # Optional: approving with a plan opens the membership's first term in the same call.
    plan_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)


class RevokeSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class WitnessWaiverRequestSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, dict) or data:
            raise serializers.ValidationError(
                {"detail": gettext("This endpoint does not accept request fields.")}
            )
        return {}


class WitnessWaiverResponseSerializer(serializers.Serializer):
    membership_id = serializers.IntegerField()
    waiver_id = serializers.IntegerField()
    waiver_version = serializers.CharField()
    witnessed_at = serializers.DateTimeField()


class AdminMembershipSerializer(MembershipRoleSetMixin, PaymentSummaryMixin, serializers.ModelSerializer):
    user = serializers.SerializerMethodField()
    payment = serializers.SerializerMethodField()
    assigned_role = serializers.SerializerMethodField()
    waiver_current = serializers.SerializerMethodField()
    waiver_required = serializers.SerializerMethodField()
    vouches = serializers.SerializerMethodField()

    role_ids = serializers.SerializerMethodField()
    roles = serializers.SerializerMethodField()

    class Meta:
        model = MakerspaceMembership
        fields = ("id", "status", "user", "assigned_role", "role_ids", "roles", "can_refer", "can_verify", "verified_at", "activated_at", "revoked_at", "revocation_reason", "waiver_accepted_at", "waiver_version_accepted", "waiver_current", "waiver_required", "payment", "vouches")

    @extend_schema_field(VouchSerializer(many=True))
    def get_vouches(self, obj):
        if "vouches_by_user" in self.context:
            rows = self.context["vouches_by_user"].get(obj.user_id, ())
        else:
            rows = _active_vouches(self.context.get("actor"), obj.makerspace_id, [obj.user_id])
        return VouchSerializer(rows, many=True).data

    @extend_schema_field(inline_serializer("AdminMembershipUser", {
        "id": serializers.IntegerField(),
        "username": serializers.CharField(),
        "email": serializers.EmailField(),
        "display_name": serializers.CharField(),
        "is_walk_in": serializers.BooleanField(help_text="A desk record: staff typed its e-mail and nobody confirmed it."),
    }))
    def get_user(self, obj):
        return {"id": obj.user_id, "username": obj.user.username, "email": obj.user.email,
                "display_name": obj.user.display_name, "is_walk_in": obj.user.is_walk_in}

    @extend_schema_field(inline_serializer("AdminMembershipRole", {
        "id": serializers.IntegerField(),
        "name": serializers.CharField(),
        "slug": serializers.CharField(),
    }, allow_null=True))
    def get_assigned_role(self, obj):
        if not obj.assigned_role_id:
            return None
        return {"id": obj.assigned_role_id, "name": obj.assigned_role.name, "slug": obj.assigned_role.slug}

    def _active_waiver(self, obj):
        # Resolved once per serializer instance, per makerspace: a roster is one
        # response, and caching on the membership rows instead would let a superseded
        # waiver keep reading as current.
        if "active_waiver" in self.context:
            return self.context["active_waiver"]
        cache = getattr(self, "_active_waiver_cache", None)
        if cache is None:
            cache = self._active_waiver_cache = {}
        if obj.makerspace_id not in cache:
            cache[obj.makerspace_id] = active_waiver_for(obj.makerspace_id)
        return cache[obj.makerspace_id]

    @extend_schema_field(serializers.BooleanField())
    def get_waiver_current(self, obj):
        return current_acceptance(obj, active_waiver=self._active_waiver(obj))

    @extend_schema_field(serializers.BooleanField())
    def get_waiver_required(self, obj):
        return self._active_waiver(obj) is not None


class MembershipCapabilitiesSerializer(serializers.Serializer):
    can_refer = serializers.BooleanField(required=False)
    can_verify = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError(gettext("Provide at least one capability."))
        return attrs


class MembershipRequestSerializer(serializers.ModelSerializer):
    user = serializers.SerializerMethodField()
    assigned_role = serializers.SerializerMethodField()
    application_answers = serializers.SerializerMethodField(
        help_text="Decision 2329: a private answer keeps its question and says `withheld`, without its text.")
    private_answers = serializers.SerializerMethodField(
        help_text="`stored`: a sensitive answer exists; `readable`: this caller may read it, one application at a time.")
    vouches = VouchSerializer(many=True)
    admission_payment = serializers.SerializerMethodField()

    class Meta:
        model = MembershipRequest
        fields = ("id", "kind", "state", "invite_email", "user", "assigned_role", "decision_note", "created_at", "decided_at",
                  "application_answers", "private_answers", "vouches", "admission_payment", "expires_at",
                  "changes_note", "changes_requested_at", "changes_rounds",
                  "form_due_at", "form_completed_at", "hold_note", "hold_until", "via_invite")

    @extend_schema_field(AdmissionPaymentSerializer(allow_null=True))
    def get_admission_payment(self, obj):
        # Roster authority does not confer finance visibility. Applicant responses
        # use their own serializer and continue to show the debt they own.
        payment = self.context.get("payments_by_subject_id", {}).get(obj.pk)
        if (payment is None or payment.pk != obj.admission_payment_id
                or payment.makerspace_id != obj.makerspace_id or payment.member_id != obj.user_id):
            return None
        return AdmissionPaymentSerializer(payment).data

    @extend_schema_field(serializers.JSONField(allow_null=True))
    def get_application_answers(self, obj):
        return listed_answers(obj, self.context.get("application_forms"))

    @extend_schema_field(serializers.ChoiceField(choices=("none", "stored", "readable")))
    def get_private_answers(self, obj):
        return private_answers_state(listed_answers(obj, self.context.get("application_forms")),
                                     can_read=self.context.get("reads_private_answers", False))

    @extend_schema_field(inline_serializer("MembershipRequestUser", {
        "id": serializers.IntegerField(),
        "username": serializers.CharField(),
        "email": serializers.EmailField(),
    }, allow_null=True))
    def get_user(self, obj):
        # The platform admin sees it: only they may admit an account that could not confirm its address.
        if not obj.user_id or (is_unclaimed_invitation(obj) and not is_platform_superadmin(self.context.get("actor"))):
            return None
        return {"id": obj.user_id, "username": obj.user.username, "email": obj.user.email}

    @extend_schema_field(inline_serializer("MembershipRequestRole", {
        "id": serializers.IntegerField(),
        "name": serializers.CharField(),
    }, allow_null=True))
    def get_assigned_role(self, obj):
        return {"id": obj.assigned_role_id, "name": obj.assigned_role.name} if obj.assigned_role_id else None
