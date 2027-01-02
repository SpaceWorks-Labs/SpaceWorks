"""Decision 977: the Space Manager's "Who can use" settings.

* `GET admin/makerspaces/<id>/eligibility` -- every area's built-in audience, its default rule and item overrides.
* `PUT admin/makerspaces/<id>/eligibility/<area>` -- set or clear (rule null) the area default or one item override.

Requires `manage_makerspace`; a foreign or hidden space answers 404 like every other settings route.
"""
from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.views_member_memberships import _makerspace
from apps.admin_api.views_roles import ERRORS
from apps.groupings import eligibility_services as services
from apps.groupings.eligibility_schema import EligibilityError
from apps.makerspaces.member_unit_scope import require_space_wide

TAG = "Admin eligibility"

def _rule_fields():
    return inline_serializer("EligibilityRule", {
        "audience": serializers.CharField(), "plan_ids": serializers.ListField(child=serializers.IntegerField(), required=False),
        "unit_ids": serializers.ListField(child=serializers.IntegerField(), required=False),
        "organisation_ids": serializers.ListField(child=serializers.IntegerField(), required=False),
        "certification_type_ids": serializers.ListField(child=serializers.IntegerField(), required=False),
        "smart_group_id": serializers.IntegerField(required=False),
        "min_age": serializers.IntegerField(required=False), "guardian_consent": serializers.BooleanField(required=False),
        "good_standing": serializers.BooleanField(required=False),
        "member_priority_days": serializers.IntegerField(required=False)})


# One serializer CLASS, instanced with different flags: inline_serializer() builds a NEW class per call, and three classes
# named "EligibilityRule" collide as OpenAPI components (the contract guard refuses duplicate component names).
_RuleClass = type(_rule_fields())


def rule_serializer(**kwargs):
    return _RuleClass(**kwargs)


def area_serializer(**kwargs):
    return inline_serializer("EligibilityArea", {
        "area": serializers.CharField(), "legacy_audience": serializers.CharField(),
        "default": rule_serializer(allow_null=True), "item_prefix": serializers.CharField(allow_null=True),
        "overrides": inline_serializer("EligibilityOverride", {
            "item_key": serializers.CharField(),
            "item_name": serializers.CharField(allow_null=True, help_text="Null when the item no longer exists."),
            "rule": rule_serializer()}, many=True)}, **kwargs)


SnapshotSerializer = inline_serializer("EligibilitySettings", {
    "areas": area_serializer(many=True), "audiences": serializers.ListField(child=serializers.CharField()),
    "choices": serializers.DictField(child=serializers.ListField(child=serializers.DictField()))})
WriteSerializer = inline_serializer("EligibilityWrite", {
    "item_key": serializers.CharField(required=False, allow_blank=True, max_length=64),
    "rule": rule_serializer(allow_null=True)})


class EligibilitySettingsView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Who can use: settings for every area",
                   description="Requires manage_makerspace. `legacy_audience` is what the area does when no rule is set.",
                   responses={200: SnapshotSerializer, **ERRORS})
    def get(self, request, makerspace_id):
        space = _makerspace(request.user, makerspace_id, rbac.Action.MANAGE_MAKERSPACE)
        return Response(services.snapshot(space))


class EligibilityAreaView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Set or clear one Who-can-use rule",
                   description="`rule: null` clears it (the area's built-in behaviour returns). 400 "
                               "`eligibility_invalid` for an unknown area/item or an id of another space.",
                   request=WriteSerializer, responses={200: SnapshotSerializer, **ERRORS})
    def put(self, request, makerspace_id, area):
        space = _makerspace(request.user, makerspace_id, rbac.Action.MANAGE_MAKERSPACE)
        require_space_wide(request.user, space.pk, rbac.Action.MANAGE_MAKERSPACE)  # decision 2252
        data = request.data
        if not isinstance(data, dict) or "rule" not in data:
            raise EligibilityError(gettext("Use an object."))
        return Response(services.set_rule(request.user, space, area, item_key=data.get("item_key", ""),
                                          rule=data["rule"]))
