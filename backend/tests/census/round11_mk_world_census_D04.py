"""Round 11 lane ``mk`` (decision 760): ONE shared persisted makerspace world for every ``round11_mk_NN`` shard.

``mk_world(case)`` returns a persisted tenant in a NON-UTC zone (``seed_world`` pins America/New_York) with
a staff actor, a community member with an active membership, a monthly plan and one open term, plus a
second, unrelated tenant (``stranger``) so scoping is asserted wherever a function reads rows.

``fill(model, ctx, **given)`` is the generic minimal-row builder: it creates ONE persisted row of any model,
filling every required column (recursing through required foreign keys, reusing ``ctx`` rows by model),
so a shape table only names the model and the boundary field. ``stamp`` moves a column to the boundary
instant after creation (``auto_now_add`` columns cannot be passed to ``create``). ``frozen_datetime`` /
``freeze_module`` pin the module-level ``datetime.now(UTC)`` that the platform quota month reads.
"""
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4

from django.db import models
from django.utils import timezone

from tests.census.adapters.d04_world import seed_world


@dataclass
class MkWorld:
    base: object
    space: object
    actor: object
    member: object
    plan: object
    term: object
    stranger: object

    @property
    def ctx(self):
        from apps.accounts.models import User
        from apps.makerspaces.models import Makerspace
        return {Makerspace: self.space, User: self.actor}


def mk_world(case):
    """Space + staff + member (community membership, monthly plan, one open term) + a stranger tenant."""
    from apps.accounts.models import User
    from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipTerm
    from tests.fixed_roles.helpers import assign_builtin_roles

    base, stranger = seed_world(case.now), seed_world(case.now)
    start, end = case.bounds
    member = User.objects.create_user(username="mk-" + uuid4().hex[:12], email=f"{uuid4().hex[:12]}@example.test")
    membership = assign_builtin_roles(member, base.space, "member")
    plan = MembershipPlan.objects.create(makerspace=base.space, name="Census monthly", interval="monthly", amount=0)
    term = MembershipTerm.objects.create(membership=MakerspaceMembership.objects.get(pk=membership.pk), plan=plan,
                                         starts_at=start, ends_at=end)
    return MkWorld(base, base.space, base.actor, member, plan, term, stranger)


def _scalar(field):
    if isinstance(field, (models.DateTimeField,)):
        return timezone.now()
    if isinstance(field, models.DateField):
        return date(2024, 1, 1)
    if isinstance(field, models.TimeField):
        return time(0, 0)
    if isinstance(field, models.DurationField):
        return timedelta(0)
    if isinstance(field, models.DecimalField):
        return Decimal("0")
    if isinstance(field, models.FloatField):
        return 0.0
    if isinstance(field, models.BooleanField):
        return False
    if isinstance(field, models.IntegerField):
        return 0
    if isinstance(field, models.JSONField):
        return {}
    if isinstance(field, models.UUIDField):
        return uuid4()
    if isinstance(field, models.BinaryField):
        return b""
    if isinstance(field, models.GenericIPAddressField):
        return "127.0.0.1"
    if isinstance(field, models.FileField):
        return ""
    if isinstance(field, models.EmailField):
        return (uuid4().hex[:10] + "@example.test")[:field.max_length]
    if isinstance(field, models.URLField):
        return "https://example.test/" + uuid4().hex[:8]
    if field.choices:
        return next(iter(field.choices))[0]
    if isinstance(field, (models.CharField, models.TextField)):
        return uuid4().hex[: getattr(field, "max_length", None) or 32] if field.unique else ""
    raise TypeError(f"census filler cannot build {field.model.__name__}.{field.name} ({type(field).__name__})")


def fill(model, ctx=None, **given):
    """Create one persisted ``model`` row; ``ctx`` maps a model class to the row every required FK to it reuses."""
    ctx = dict(ctx or {})
    values = dict(given)
    for field in model._meta.concrete_fields:
        if field.name in values or field.attname in values or isinstance(field, models.AutoField):
            continue
        if getattr(field, "auto_now", False) or getattr(field, "auto_now_add", False):
            continue
        if field.has_default() or (field.null and not field.primary_key):
            continue
        if field.is_relation:
            target = field.related_model
            if target._meta.label_lower == "accounts.user" and target not in ctx:
                values[field.name] = target.objects.create_user(username="f-" + uuid4().hex[:14],
                                                                email=uuid4().hex[:12] + "@example.test")
            else:
                values[field.name] = ctx.get(target) or fill(target, ctx)
            continue
        if isinstance(field, (models.CharField, models.TextField)) and not (field.unique or field.choices):
            continue  # the empty string is the column's own default
        values[field.name] = _scalar(field)
    return model.objects.create(**values)


def stamp(row, **columns):
    """Move columns to boundary instants without touching ``auto_now`` machinery (a queryset UPDATE)."""
    type(row).objects.filter(pk=row.pk).update(**columns)
    return row


def frozen_datetime(at):
    """A ``datetime`` subclass whose ``now`` is ``at`` - what a module with ``from datetime import datetime`` reads."""
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return at.astimezone(tz) if tz is not None else at.replace(tzinfo=None)
    return Frozen


def freeze_module(patch, module, at):
    patch.setattr(module, "datetime", frozen_datetime(at))


def utc_month_start(at):
    return datetime(at.year, at.month, 1, tzinfo=UTC)
