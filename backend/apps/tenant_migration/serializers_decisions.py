"""The per-person decisions of an import, as the console sends them and the decisions file holds them."""
from django.utils.translation import gettext
from rest_framework import serializers

from .models_import_job import ImportIdentityDecision


class ImportIdentityDecisionSerializer(serializers.Serializer):
    source_user_id = serializers.CharField(max_length=255)
    identity_resolution = serializers.ChoiceField(
        choices=ImportIdentityDecision.IdentityResolution.choices
    )
    membership_disposition = serializers.ChoiceField(
        choices=ImportIdentityDecision.MembershipDisposition.choices
    )
    target_user_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    grant_staff_roles = serializers.BooleanField(
        required=False, default=False,
        help_text="link_existing only: keep the person's staff-track roles ACTIVE. Without it a "
                  "linked person's staff roles arrive revoked (audited tenant_migration.staff_roles_granted).",
    )
    without_address = serializers.BooleanField(
        required=False, default=False,
        help_text="create_walk_in only: the address belongs to somebody else here, so the person arrives as a "
                  "walk-in without it and without a sign-in, and can claim the records later. A submit that would "
                  "create such a person with a sign-in is refused with 400, code address_held_here and address_held, "
                  "the list of their archived ids.",
    )
    other_address = serializers.BooleanField(
        required=False, default=False,
        help_text="link_existing only: confirms that the account here is the same person although its address differs "
                  "from the archived one, or one of them has none. A submit without it is refused with 400, code "
                  "address_differs and address_differs, the list of their archived ids.",
    )

    def validate(self, attrs):
        target = attrs.get("target_user_id")
        linked = attrs["identity_resolution"] == "link_existing"
        if linked != (target is not None):
            raise serializers.ValidationError(
                {"target_user_id": gettext("Required only for link_existing decisions.")}
            )
        if attrs.get("grant_staff_roles") and not linked:
            raise serializers.ValidationError(
                {"grant_staff_roles": gettext("Only a linked person's staff roles take an explicit grant.")}
            )
        if attrs.get("without_address") and linked:
            raise serializers.ValidationError(
                {"without_address": gettext("Only a newly created person can arrive without the address.")}
            )
        if attrs.get("other_address") and not linked:
            raise serializers.ValidationError(
                {"other_address": gettext("Only a link to an account here can confirm another address.")}
            )
        return attrs


class ImportDecisionListSerializer(serializers.Serializer):
    decisions = ImportIdentityDecisionSerializer(many=True, max_length=20000)

    def validate_decisions(self, values):
        source_ids = [item["source_user_id"] for item in values]
        targets = [item["target_user_id"] for item in values if item.get("target_user_id")]
        if len(source_ids) != len(set(source_ids)):
            raise serializers.ValidationError(gettext("Each source identity may appear only once."))
        if len(targets) != len(set(targets)):
            raise serializers.ValidationError(gettext("A target account may be linked only once."))
        from apps.accounts.models import User

        existing = set(User.objects.filter(pk__in=targets).values_list("pk", flat=True))
        if existing != set(targets):
            raise serializers.ValidationError(gettext("A linked target account does not exist."))
        return values
