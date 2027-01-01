"""One made-up row per exported model, built from its fields alone.

A new model or column is covered without a new test. The source's own checks and insert guards stay on:
a row they refuse could not exist, so the maker tries other values, and says which models it gave up on.
"""
import random
from datetime import date, time, timedelta
from decimal import Decimal
from uuid import uuid4

from django.apps import apps
from django.db import models, transaction
from django.utils import timezone

from apps.data_export.references import RAW_USER_REFERENCE_FIELDS

from tests.tenant_migration.made_up_shapes import SHAPES

ATTEMPTS = 40
ORGANIZATION = "organizations.Organization"  # not exported: a row links to it only when a test gives one


def _choices(field):
    return [value for value, _label in field.flatchoices if value not in (None, "")]


def _text(field, rng):
    limit = field.max_length or 40
    if isinstance(field, models.EmailField):
        return f"{uuid4().hex[:8]}@example.test"
    if isinstance(field, models.URLField):
        return f"https://example.test/{uuid4().hex[:8]}"
    if field.name.endswith("currency"):
        return rng.choice(["inr", "INR"])
    if "sha256" in field.name or "digest" in field.name or "fingerprint" in field.name:
        return (uuid4().hex * 2)[:limit]
    return rng.choice([uuid4().hex, "0" + uuid4().hex])[:limit]


def _scalar(field, rng):
    if choices := _choices(field):
        return rng.choice(choices)
    if field.has_default() and rng.random() < 0.7:
        return field.get_default()
    if isinstance(field, models.BooleanField):
        return rng.random() < 0.5
    if isinstance(field, models.DateTimeField):
        return timezone.now() + timedelta(hours=rng.randint(0, 48))
    if isinstance(field, models.DateField):
        return date(2026, 1, 1) + timedelta(days=rng.randint(0, 300))
    if isinstance(field, models.TimeField):
        return time(rng.randint(0, 23))
    if isinstance(field, models.DurationField):
        return timedelta(minutes=rng.randint(1, 90))
    if isinstance(field, models.DecimalField):
        return Decimal(rng.randint(0, 5))
    if isinstance(field, models.IntegerField):
        return rng.randint(0, 5)
    if isinstance(field, models.UUIDField):
        return uuid4()
    if isinstance(field, models.JSONField):
        return rng.choice([{}, []])
    if isinstance(field, models.BinaryField):
        return b"made up"
    if isinstance(field, models.GenericIPAddressField):
        return "192.0.2.1"
    return _text(field, rng)


def _values(model, made, rng, columns):
    values = dict(columns)
    for field in model._meta.local_concrete_fields:
        if field.auto_created or getattr(field, "generated", False) or isinstance(field, models.AutoField):
            continue
        if field.attname in columns:
            continue
        if field.is_relation:
            row = made.get(field.related_model._meta.label)
            if row is None and not field.null:
                raise LookupError(field.related_model._meta.label)
            # A pointer is filled as often as possible: an empty one proves nothing about the import.
            empty = field.null and field.related_model._meta.label != ORGANIZATION and rng.random() < 0.25
            values[field.attname] = None if row is None or empty else row.pk
        elif (model._meta.label, field.attname) in RAW_USER_REFERENCE_FIELDS:
            # A person kept as a plain number: the app only ever writes an account that exists.
            values[field.attname] = made["accounts.User"].pk
        elif field.null and rng.random() < 0.4:
            values[field.attname] = None
        elif field.blank and not field.null and isinstance(field, (models.CharField, models.TextField)) \
                and rng.random() < 0.5:
            values[field.attname] = ""
        else:
            values[field.attname] = _scalar(field, rng)
    return values


def _save(label, made, rng, **columns):
    model = apps.get_model(label)

    def another(other, **values):
        return _save(other, made, rng, **values)

    if label in SHAPES and not columns:
        columns = SHAPES[label](made, another)
    values = _values(model, made, rng, columns)
    marks = {name: values.pop(name) for name in list(values) if name.startswith("_")}
    row = model(**values)
    for name, value in marks.items():
        setattr(row, name, value)
    row.save(force_insert=True)
    return row


def make_rows(labels, made, organization=None):
    """Add a row to `made` for each label in order; answer {label: last refusal} for the rest.

    With an `organization`, every link to one is filled. A kind the database refuses with it (one owner only:
    a handle, card rules) is made without it in the second half of the attempts.
    """
    refused = {}
    for label in labels:
        if label in made:
            continue
        rng = random.Random(label)
        for attempt in range(ATTEMPTS):
            made.pop(ORGANIZATION, None)
            if organization is not None and attempt < ATTEMPTS // 2:
                made[ORGANIZATION] = organization
            try:
                with transaction.atomic():
                    row = _save(label, made, rng)
            except Exception as exc:  # whatever a model raises: the walk goes on and names the reason
                refused[label] = f"{type(exc).__name__}: {(str(exc).splitlines() or [''])[0][:160]}"
            else:
                made[label] = row
                refused.pop(label, None)
                break
    made.pop(ORGANIZATION, None)
    return refused
