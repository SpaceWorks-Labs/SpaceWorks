"""Decision 977: the closed eligibility rule language and its validator.

    {"audience": "public|signed_in|members|plans|units|smart_group|organisation|certified_for|staff|invite",
     "plan_ids": [..], "unit_ids": [..], "smart_group_id": 3, "organisation_ids": [..], "certification_type_ids": [..],
     "min_age": 16, "guardian_consent": true, "good_standing": true,
     "member_priority_days": 7}

`organisation` with no ids means "an organisation that owns this space"; `member_priority_days` lets non-members act
only when the start is at most that many days away (members are never held back). Anything else is a 400
`eligibility_invalid`. Every id must belong to the space.
"""
from django.utils.translation import gettext
from rest_framework.exceptions import APIException

AREAS = ("booking", "event", "loan", "machine", "shop", "guest_pass", "public_inventory", "volunteering")
AUDIENCES = ("public", "signed_in", "members", "plans", "units", "smart_group", "organisation", "certified_for",
             "staff", "invite")
# What each area does today, shown on the settings page. No stored row means "keep this".
LEGACY_AUDIENCE = {"booking": "members", "event": "members", "loan": "members", "machine": "members",
                   "shop": "public", "guest_pass": "signed_in", "public_inventory": "public",
                   "volunteering": "members"}
# Areas whose items a manager may override one by one, and the key prefix of each.
ITEM_PREFIX = {"booking": "room", "event": "event", "loan": "product", "machine": "machine_type",
               "shop": "product", "volunteering": "role", "public_inventory": "product"}
IDS = {"plan_ids": "plans", "unit_ids": "units", "organisation_ids": "organisations",
       "certification_type_ids": "certifications"}
KEYS = {"audience", "smart_group_id", "min_age", "guardian_consent", "good_standing", "member_priority_days", *IDS}


class EligibilityError(APIException):
    status_code = 400
    default_code = "eligibility_invalid"
    default_detail = "This rule is not valid."

    def __init__(self, detail, field="rule"):
        super().__init__({field: [detail], "code": "eligibility_invalid"})


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _ids(value, key):
    if not isinstance(value, list) or len(value) > 50 or not all(_is_int(v) for v in value):
        raise EligibilityError(gettext("%(key)s must be a short list of ids.") % {"key": key}, key)
    return sorted(set(value))


def validate(rule, space):
    if not isinstance(rule, dict):
        raise EligibilityError(gettext("A rule must be an object."))
    unknown = set(rule) - KEYS
    if unknown:
        raise EligibilityError(gettext("Unknown rule keys: %(keys)s.") % {"keys": ", ".join(sorted(unknown))})
    audience = rule.get("audience")
    if audience not in AUDIENCES:
        raise EligibilityError(gettext("Choose who can use this."), "audience")
    out = {"audience": audience}
    for key in IDS:
        if key in rule:
            out[key] = _ids(rule[key], key)
    _own(out, audience, space)
    if audience == "smart_group":
        from apps.groupings.models import SmartGroup
        gid = rule.get("smart_group_id")
        if not _is_int(gid) or not SmartGroup.objects.filter(
                pk=gid, makerspace=space, archived_at__isnull=True).exists():
            raise EligibilityError(gettext("Choose a smart group of this space."), "smart_group_id")
        out["smart_group_id"] = gid
    for key, low, high in (("min_age", 1, 120), ("member_priority_days", 0, 365)):
        if rule.get(key) is not None:
            if not _is_int(rule[key]) or not low <= rule[key] <= high:
                raise EligibilityError(gettext("%(key)s is out of range.") % {"key": key}, key)
            out[key] = rule[key]
    for key in ("guardian_consent", "good_standing"):
        if key in rule:
            if not isinstance(rule[key], bool):
                raise EligibilityError(gettext("%(key)s must be true or false.") % {"key": key}, key)
            out[key] = rule[key]
    return out


def _count(model, space, ids, field="pk"):
    return model.objects.filter(makerspace=space, **{f"{field}__in": ids}).values(field).distinct().count()


def _own(out, audience, space):
    """Each id list is required by exactly one audience and must belong to the space."""
    from apps.machines.models_certifications import CertificationType
    from apps.makerspaces.models_member_units import MemberUnit
    from apps.makerspaces.models_membership_plans import MembershipPlan
    from apps.organizations.models import OrganizationMakerspace
    required = {"plans": "plan_ids", "units": "unit_ids", "certified_for": "certification_type_ids"}
    if audience in required and not out.get(required[audience]):
        raise EligibilityError(gettext("Pick at least one."), required[audience])
    checks = (("plan_ids", MembershipPlan, "pk", gettext("A plan does not belong to this space.")),
              ("unit_ids", MemberUnit, "pk", gettext("A unit does not belong to this space.")),
              ("certification_type_ids", CertificationType, "pk",
               gettext("A certification does not belong to this space.")),
              ("organisation_ids", OrganizationMakerspace, "organization_id",
               gettext("An organisation is not linked to this space.")))
    for key, model, field, message in checks:
        if out.get(key) and _count(model, space, out[key], field) != len(out[key]):
            raise EligibilityError(message, key)
