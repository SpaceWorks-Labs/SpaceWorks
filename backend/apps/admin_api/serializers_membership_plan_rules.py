"""Validation of the release-2 plan fields (G16, X5, X6, X8, X9; decision 71).

Kept apart from the plan serializer so the shipped validation stays readable. Two
switches gate the new fields (#95): `membership.plan_rules` (type, renewal price and the
per-plan overrides) and `membership.public_plans` (public listing, slug and description).
A write that CHANGES one of them while its switch is off is refused with 403
`feature_disabled`; reads always show the stored values, so switching off loses nothing.
"""
from django.utils.translation import gettext
import re

from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from apps.makerspaces.membership_features import membership_feature_on
from apps.makerspaces.models_membership_rules import LateRenewal, PaymentMode, PlanType, RejoinRule

RULE_FIELDS = {
    "plan_type": PlanType.ROLLING, "fixed_end_date": None, "renewal_amount": None, "joining_fee": None,
    "rejoin_rule": None, "rejoin_after_days": None, "payment_timing": None, "join_mode": None,
    "application_schema": None, "late_renewal": LateRenewal.BACKDATE,
    # FEAT-RENEWAL
    "payment_mode": PaymentMode.ONLINE_OR_HAND, "payment_instructions": "", "renewal_requires_approval": False,
    "renewal_reask_answers": False, "renewal_reask_photo": False, "renewal_extra_grace_days": 0, "renew_into": None,
    "renewal_smart_group": None,
}
PUBLIC_FIELDS = {"is_public": False, "slug": "", "description": ""}
PHOTO_FIELDS = {"join_photo": "off"}  # parity O-B2, `membership.join_photo`
CONTACT_FIELDS = {"join_phone": "hidden", "join_state": "hidden"}  # `membership.join_contact_fields`
ORDER_FIELDS = {"join_order": None}  # decision 975, `membership.join_order`
_SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _gate(makerspace, attrs, fields, key, instance):
    if makerspace is None or membership_feature_on(makerspace, key):
        return
    # A change is a value that differs from what is stored (or the default on create);
    # re-sending stored values while the switch is off is not refused.
    changed = sorted(name for name, default in fields.items()
                     if name in attrs and attrs[name] != getattr(instance, name, default))
    if changed:
        raise PermissionDenied({"code": "feature_disabled", "feature": f"membership.{key}",
                                "detail": gettext("Turn on membership.%(key)s to use: %(value)s.") % {"key": key, "value": ", ".join(changed)}})


def validate_plan_rules(attrs, instance, makerspace):
    _gate(makerspace, attrs, RULE_FIELDS, "plan_rules", instance)
    _gate(makerspace, attrs, PUBLIC_FIELDS, "public_plans", instance)
    _gate(makerspace, attrs, PHOTO_FIELDS, "join_photo", instance)
    _gate(makerspace, attrs, CONTACT_FIELDS, "join_contact_fields", instance)
    _gate(makerspace, attrs, ORDER_FIELDS, "join_order", instance)

    def value(name):
        return attrs.get(name, getattr(instance, name, RULE_FIELDS.get(name)))

    plan_type = value("plan_type") or PlanType.ROLLING
    if plan_type == PlanType.FIXED_END and not value("fixed_end_date"):
        raise serializers.ValidationError({"fixed_end_date": gettext("A fixed-end plan needs its end date.")})
    if plan_type != PlanType.FIXED_END and value("fixed_end_date") is not None:
        raise serializers.ValidationError({"fixed_end_date": gettext("Only a fixed-end plan takes an end date.")})
    rule = value("rejoin_rule")
    if rule == RejoinRule.AFTER_LAPSE and not value("rejoin_after_days"):
        raise serializers.ValidationError({"rejoin_after_days": gettext("Say how many days without a membership count as a lapse.")})
    if rule != RejoinRule.AFTER_LAPSE and value("rejoin_after_days") is not None:
        raise serializers.ValidationError({"rejoin_after_days": gettext("Only the after-a-lapse rule takes a day count.")})
    _validate_payment_mode(value, makerspace, instance)
    _validate_renew_into(attrs, instance, makerspace)
    _validate_renewal_smart_group(attrs, instance, makerspace)
    slug = attrs.get("slug")
    if slug and not _SLUG.match(slug):
        raise serializers.ValidationError({"slug": gettext("Use lowercase letters, digits and single hyphens.")})
    if plan_type == PlanType.LIFETIME and value("auto_renew"):
        raise serializers.ValidationError({"auto_renew": gettext("A lifetime plan never renews.")})
    return attrs


def _validate_payment_mode(value, makerspace, instance):
    """Free plans charge nothing on any line; in-hand-only plans must tell the payer how to pay."""
    mode = value("payment_mode") or PaymentMode.ONLINE_OR_HAND
    if mode == PaymentMode.FREE:
        for name in ("amount", "renewal_amount", "joining_fee"):
            if (value(name) or 0) != 0:
                raise serializers.ValidationError({name: gettext("A free plan charges nothing. Clear this or choose a paid mode.")})
    if mode == PaymentMode.HAND_ONLY and not (value("payment_instructions") or "").strip():
        raise serializers.ValidationError({"payment_instructions": gettext(
            "Tell members how to pay: they will see this text and then say they have paid.")})


def _validate_renew_into(attrs, instance, makerspace):
    rule = attrs.get("renew_into")
    if rule is None or rule == getattr(instance, "renew_into", None):
        return
    allowed = {"target_plan_id", "age_at_least", "after_years"}
    if not isinstance(rule, dict) or set(rule) - allowed:
        raise serializers.ValidationError({"renew_into": gettext("Use a target plan and an age or years condition.")})
    for name, high in (("age_at_least", 120), ("after_years", 100)):
        if rule.get(name) is not None and (type(rule[name]) is not int or not 1 <= rule[name] <= high):
            raise serializers.ValidationError({"renew_into": gettext("Use a whole number between 1 and %(high)s.") % {"high": high}})
    if rule.get("age_at_least") is None and rule.get("after_years") is None:
        raise serializers.ValidationError({"renew_into": gettext("Choose when it applies: an age or years of membership.")})
    target = rule.get("target_plan_id")
    if type(target) is not int:
        raise serializers.ValidationError({"renew_into": gettext("Choose the plan to renew into.")})
    from apps.makerspaces.models import MembershipPlan
    plans = MembershipPlan.objects.filter(pk=target, archived_at__isnull=True)
    if makerspace is not None:
        plans = plans.filter(makerspace=makerspace)
    if not plans.exists() or (instance is not None and instance.pk == target):
        raise serializers.ValidationError({"renew_into": gettext("Choose a different plan in this makerspace.")})


def _validate_renewal_smart_group(attrs, instance, makerspace):
    """The eligible smart group is one of THIS space's live groups, and only while `membership.groupings` is on."""
    group = attrs.get("renewal_smart_group")
    if group is None:
        return
    if instance is not None and instance.renewal_smart_group_id == group.pk:
        return  # re-sending the stored value is not a change
    if makerspace is not None and not membership_feature_on(makerspace, "groupings"):
        raise PermissionDenied({"code": "feature_disabled", "feature": "membership.groupings",
                                "detail": gettext("Turn on membership.groupings to limit renewal to a smart group.")})
    if (makerspace is not None and group.makerspace_id != makerspace.pk) or group.archived_at is not None:
        raise serializers.ValidationError({"renewal_smart_group": gettext("Choose an active smart group in this makerspace.")})
