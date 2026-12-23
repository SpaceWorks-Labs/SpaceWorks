"""Decision 977: audited reads and writes of the "Who can use" settings.

The Space Manager (`manage_makerspace`) edits them. A write runs under the makerspace row lock and the tenant write
gate, validates the rule against the space, and records ids and the audience only (never names or conditions).
`rule=None` removes the row, i.e. goes back to the area's built-in behaviour.
"""
from django.apps import apps as django_apps
from django.db import transaction
from django.utils.translation import gettext

from apps.core.lock_order import lock_makerspace
from apps.audit import services as audit
from apps.core.ascii_int import ascii_int
from apps.groupings import eligibility_schema as schema
from apps.groupings.models_eligibility import EligibilityPolicy

MAX_OVERRIDES_PER_AREA = 200


# What an override's `<prefix>:<id>` names, per area: app label, model and its display field.
ITEM_MODELS = {
    "booking": ("bookings", "BookableSpace", "name"), "event": ("events", "Event", "title"),
    "loan": ("inventory", "InventoryProduct", "name"), "machine": ("machines", "MachineType", "name"),
    "shop": ("shop", "ShopProduct", "name"), "volunteering": ("events", "EventRolePosting", "title"),
    "public_inventory": ("inventory", "InventoryProduct", "name"),
}


def item_names(space, rows):
    """`{(area, item_key): name}` for overrides whose item still exists in this space (one query per area)."""
    wanted = {}
    for row in rows:
        pk = ascii_int(row.item_key.partition(":")[2])
        if pk is not None and row.area in ITEM_MODELS:
            wanted.setdefault(row.area, {})[pk] = row.item_key
    names = {}
    for area, keys in wanted.items():
        label, model, field = ITEM_MODELS[area]
        if not django_apps.is_installed(f"apps.{label}"):
            continue
        found = django_apps.get_model(label, model).objects.filter(makerspace=space, pk__in=keys)
        names.update({(area, keys[pk]): name for pk, name in found.values_list("pk", field)})
    return names


def snapshot(space):
    rows = list(EligibilityPolicy.objects.filter(makerspace=space))
    names = item_names(space, rows)
    areas = []
    for area in schema.AREAS:
        mine = [row for row in rows if row.area == area]
        default = next((row.rule for row in mine if row.item_key == ""), None)
        areas.append({
            "area": area, "legacy_audience": schema.LEGACY_AUDIENCE[area], "default": default,
            "item_prefix": schema.ITEM_PREFIX.get(area),
            "overrides": [{"item_key": row.item_key, "item_name": names.get((area, row.item_key)), "rule": row.rule}
                          for row in mine if row.item_key],
        })
    return {"areas": areas, "audiences": list(schema.AUDIENCES), "choices": choices(space)}


def choices(space):
    """What each picker on the settings page can offer: names and ids of this space only."""
    from apps.groupings.models import SmartGroup
    from apps.machines.models_certifications import CertificationType
    from apps.makerspaces.models_member_units import MemberUnit
    from apps.makerspaces.models_membership_plans import MembershipPlan
    from apps.organizations.models import Organization
    pairs = lambda rows: [{"id": pk, "name": name} for pk, name in rows]  # noqa: E731
    return {
        "plans": pairs(MembershipPlan.objects.filter(makerspace=space).values_list("pk", "name")),
        "units": pairs(MemberUnit.objects.filter(makerspace=space).order_by("path").values_list("pk", "name")),
        "smart_groups": pairs(SmartGroup.objects.filter(makerspace=space, archived_at__isnull=True)
                              .values_list("pk", "name")),
        "organisations": pairs(Organization.objects.filter(
            makerspace_links__makerspace=space, is_active=True).distinct().values_list("pk", "name")),
        "certifications": pairs(CertificationType.objects.filter(makerspace=space).values_list("pk", "name")),
    }


def _item_key(area, item_key):
    if not isinstance(item_key, str) or len(item_key) > 64:
        raise schema.EligibilityError(gettext("This area has no such item."), "item_key")
    item_key = item_key.strip()
    if not item_key:
        return ""
    prefix = schema.ITEM_PREFIX.get(area)
    head, _, tail = item_key.partition(":")
    pk = ascii_int(tail)
    if prefix is None or head != prefix or pk is None or tail != tail.strip():
        raise schema.EligibilityError(gettext("This area has no such item."), "item_key")
    return f"{prefix}:{pk}"


@transaction.atomic
def set_rule(actor, space, area, *, item_key="", rule=None):
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    if area not in schema.AREAS:
        raise schema.EligibilityError(gettext("Unknown area."), "area")
    assert_write_allowed(space.pk)
    space = lock_makerspace(space.pk, role="write")
    key = _item_key(area, item_key)
    existing = EligibilityPolicy.objects.filter(makerspace=space, area=area, item_key=key).first()
    before = existing.rule.get("audience") if existing else None
    if rule is None:
        if existing:
            existing.delete()
        after = None
    else:
        clean = schema.validate(rule, space)
        if existing is None and key and EligibilityPolicy.objects.filter(
                makerspace=space, area=area).exclude(item_key="").count() >= MAX_OVERRIDES_PER_AREA:
            raise schema.EligibilityError(gettext("Too many item overrides for this area."), "item_key")
        EligibilityPolicy.objects.update_or_create(makerspace=space, area=area, item_key=key,
                                                   defaults={"rule": clean})
        after = clean["audience"]
    audit.record(actor, "eligibility.policy_updated", makerspace=space, target=space,
                 meta={"area": area, "item_key": key, "from_audience": before, "to_audience": after})
    return snapshot(space)
