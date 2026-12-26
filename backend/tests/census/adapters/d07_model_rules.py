"""Derive fixture facts from model constraints and the permanent track registry.

These are construction rules, never response/action oracles. Every resulting row
still passes full_clean, normal save and immediate deferred-constraint checking.
"""
from datetime import timedelta
from functools import lru_cache
from importlib import import_module
from itertools import product

from django.core.exceptions import ValidationError
from django.db import models


@lru_cache(maxsize=1)
def track_foreign_keys():
    # Read the frozen registry without executing migration operations.
    module = import_module("apps.makerspaces.migrations.0114_membership_track")
    return {(table, column): track for table, column, track in module.TRACK_FKS}


def relation_row(model, field, world, lineage):
    from tests.census.adapters.d07_models import local_row

    track = track_foreign_keys().get((model._meta.db_table, field.column))
    if track is None:
        return local_row(field.remote_field.model, world, lineage)
    membership = field.remote_field.model
    role = world.space.roles.get(slug="member" if track == "community" else "space_manager")
    row, _created = membership.track_manager(track).get_or_create(
        makerspace=world.space, user=world.actor,
        defaults={"role": role.legacy_role or "custom", "assigned_role": role})
    assert row.track == track
    world.objects[f"{membership._meta.label}:{track}"] = row
    return row


def holder_membership(model, world):
    """The card holder's own membership on the card's track (the FK is nullable only for redacted history)."""
    from apps.makerspaces.models import MakerspaceMembership
    track = "community" if model._meta.label == "makerspaces.MemberCard" else "staff"
    role = world.space.roles.get(slug="member" if track == "community" else "space_manager")
    row, _created = MakerspaceMembership.track_manager(track).get_or_create(
        makerspace=world.space, user=world.actor,
        defaults={"role": role.legacy_role or "custom", "assigned_role": role})
    assert row.track == track
    world.objects[f"{MakerspaceMembership._meta.label}:{track}"] = row
    return row


def live_card_for(model, world):
    """The holder's existing live card, or None.

    Both card models carry a `uniq_live_*_card_per_membership` constraint; a second fixture for the same holder
    violates it, so a card left by an earlier probe in this module's database is reused, never duplicated.
    """
    if model._meta.label not in {"makerspaces.MemberCard", "card_designs.StaffCard"}:
        return None
    membership = holder_membership(model, world)
    return model._default_manager.filter(membership=membership, revoked_at__isnull=True).first()


def branches(condition, negated=False):
    """Finite Q alternatives; no guessed domain values or validator suppression."""
    if not isinstance(condition, models.Q):
        return [[condition]]
    negated ^= condition.negated
    join = condition.connector
    if negated:
        join = {"AND": "OR", "OR": "AND"}.get(join, join)
    children = [branches(child, negated) if isinstance(child, models.Q)
                else [[(child[0], child[1], negated)]] for child in condition.children]
    if join == "OR":
        return [branch for child in children for branch in child]
    if join == "AND":
        return [sum(parts, []) for parts in product(*children)]
    return [[]]  # Unsupported Q connector remains checked by the real constraint.


def apply_branch(row, branch, world, lineage):
    from tests.census.adapters.d07_models import field_value

    for leaf in branch:
        if not isinstance(leaf, tuple) or len(leaf) != 3:
            continue
        lookup, value, negated = leaf
        name, _separator, operator = lookup.partition("__")
        if "__" in operator:
            continue  # A joined-field fact needs a semantic owner adapter.
        field = row._meta.get_field(name)
        if operator == "isnull":
            if bool(value) != negated:
                setattr(row, name, None)
            elif getattr(row, field.attname) is None:
                setattr(row, name, field_value(type(row), field, world, lineage))
        elif not negated and operator in {"", "exact"} and not isinstance(value, models.F):
            setattr(row, name, value)
        elif negated and operator in {"", "exact"} and isinstance(value, bool):
            setattr(row, name, not value)
        elif negated and operator in {"", "exact"} and field.choices:
            alternatives = [choice for choice, _label in field.flatchoices if choice != value]
            if alternatives:
                setattr(row, name, alternatives[0])
        elif operator == "in" and not negated and value:
            setattr(row, name, next(iter(value)))
        elif not negated and operator in {"gt", "gte", "lt", "lte"}:
            if isinstance(value, models.F):
                value = getattr(row, value.name)
            if value is None:
                continue
            delta = timedelta(minutes=1) if hasattr(value, "isoformat") else 1
            candidate = value if operator in {"gte", "lte"} else value + (delta if operator == "gt" else -delta)
            current = getattr(row, name)
            if current is None or not {"gt": lambda: current > value, "gte": lambda: current >= value,
                                       "lt": lambda: current < value, "lte": lambda: current <= value}[operator]():
                setattr(row, name, candidate)


def satisfy_constraints(row, world, lineage):
    for constraint in row._meta.constraints:
        if not isinstance(constraint, models.CheckConstraint):
            continue
        try:
            constraint.validate(type(row), row)
            continue
        except ValidationError:
            pass
        saved = {field.attname: getattr(row, field.attname) for field in row._meta.concrete_fields}
        for branch in branches(constraint.condition):
            for name, value in saved.items():
                setattr(row, name, value)
            apply_branch(row, branch, world, lineage)
            try:
                constraint.validate(type(row), row)
                break
            except ValidationError:
                continue
        else:
            for name, value in saved.items():
                setattr(row, name, value)
            constraint.validate(type(row), row)  # Keep the original named gap.


def semantic_values(model, world):
    """Only formats not represented by ORM fields/constraints need recipes."""
    label = model._meta.label
    if label == "operations.StocktakeLine":  # a count line names exactly one of product or asset
        from apps.inventory.models import InventoryProduct
        from tests.census.adapters.d07_models import local_row
        return {"product": local_row(InventoryProduct, world), "asset": None}
    if label == "makerspaces.MakerspaceMembership":
        role = world.space.roles.get(slug="member")
        return {"track": "community", "role": role.legacy_role or "custom",
                "assigned_role": role, "user": world.actor}
    if label in {"card_designs.CardDesign", "card_designs.CardTemplate"}:
        from apps.card_designs.default_templates import default_document
        document = default_document("member_cards")
        return {"document": document, **({"stock": document["stock"]} if label.endswith("CardTemplate") else {})}
    if label in {"makerspaces.MemberCard", "card_designs.StaffCard"}:
        # A live card belongs to a member; a null membership is only the redacted record of a deleted one.
        return {"membership": holder_membership(model, world)}
    if label == "events.EventSeries":
        # A timezone and RRULE are languages, not generic character fields.
        return {"recurrence_timezone": "UTC", "recurrence_rule": "FREQ=DAILY;COUNT=1"}
    if label == "payments.LedgerEntry":
        # A manual entry's category is a member of its kind's own allowed set (model.clean), not a free slug.
        return {"kind": model.Kind.RECEIPT, "category": model.RECEIPT_CATEGORIES[0]}
    if label == "machines.MachineType":
        # A custom (per-lab) type must carry its structural contract (apps/machines/metering.validate_type_config).
        return {"capability_config": {"metering_unit": "minutes", "requires_booking": False}}
    if label == "machines.MachineMaterial":
        # 1290 sweep: bind a material with a valid colour list; backend/apps/machines/models_materials.py:7-17
        return {"colours": ["Natural"]}
    if label == "oauth2_provider.Application":
        # Authorization-code applications require a concrete redirect URI even
        # though the model stores its space-separated grammar as plain text.
        return {"redirect_uris": "https://example.com/oauth/callback"}
    return {}


def workflow_row(model, world):
    """Derived tree paths and revision snapshots come from their real writers."""
    from tests.census.adapters.d07_workflow_rows import constructed_row
    constructed = constructed_row(model, world)
    if constructed is not None:
        return constructed
    if model._meta.label == "forms_quiz.Quiz":  # round 13: the writer validates the form schema
        from tests.census.adapters.d07_route_inputs_r13 import quiz_row
        return quiz_row(world)
    if model._meta.label == "forms_quiz.QuizAttempt":
        from tests.census.adapters.d07_route_inputs_r13 import attempt_row
        return attempt_row(world)
    if model._meta.label == "makerspaces.MemberUnit":
        from apps.makerspaces.member_units import create_unit
        return create_unit(world.actor, world.space, name="Census branch")
    if model._meta.label == "card_designs.CardDesignRevision":
        from apps.card_designs import designs
        from apps.card_designs.default_templates import minimal, bold
        from apps.card_designs.models import CardDesign
        from tests.census.adapters.d07_models import local_row
        design = local_row(CardDesign, world)
        document = minimal(design.domain)
        if document == design.document:
            document = bold(design.domain)
        saved = designs.save(world.actor, design, document, expected_revision=design.revision)
        return model.objects.get(design=saved, revision=saved.revision)
    return None
