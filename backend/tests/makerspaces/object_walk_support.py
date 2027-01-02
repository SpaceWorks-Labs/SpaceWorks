"""What the object walk needs: every route addressed by an id without a space, and one object of any model."""
import itertools
import re
import uuid
from datetime import date, time, timedelta
from decimal import Decimal

from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import models, transaction
from django.urls import resolve
from django.utils import timezone

from apps.makerspaces.models import Makerspace
from apps.makerspaces.origin_scope_routes import MODEL_LOOKUPS
from apps.tenant_migration.hidden_space_caller import HOLDER_FIELDS
from apps.tenant_migration.http_tenant_resolution import declaration_for
from tests.makerspaces.test_stranger_walk_2447 import ADDRESSED, WORDS, _routes

METHODS = ("get", "post", "put", "patch", "delete")
PARAM = re.compile(r"<(?:(\w+):)?(\w+)>")
_serial = itertools.count(1)


def object_routes():
    """(route, url name, view, methods) for every API route that takes an id and names no space or event."""
    for route, entry in _routes():
        view = getattr(entry.callback, "cls", None)
        if route.startswith("api/v1") and view is not None and PARAM.search(route) and not ADDRESSED.search(route):
            yield route, entry.name, view, tuple(m for m in METHODS if hasattr(view, m))


def _pick(label, field="pk", key="pk"):
    return key, label, field


_SPACE_PAGES = ("admin-makerspace",) + tuple("makerspace-public-page-" + s for s in (
    "asset", "assets", "editor", "handle-availability", "handle", "preview", "publish", "revisions", "unpublish"))
_PROGRAMME = ("context", "crew", "gallery-assets", "gallery-detail", "gallery-list", "peoples-choice", "prizes",
              "results", "volunteer-postings", "member-card-photo")
_CARD = ("download", "email", "face", "font", "holder-photo", "photo-accept", "photo-cleanup", "photo-cutout",
         "photo-discard", "rotate-link", "settings", "wallet")
_PAYEE = ("payee-file-complete", "payee-file-create", "payee-file-detail", "payee-reveal", "payout-detail",
          "payout-payee")
#: Addresses the registry resolves by other means than a model lookup, and the object each one selects.
SELECTED = {
    **{name: _pick("makerspaces.Makerspace") for name in _SPACE_PAGES},
    **{"events-programme-public-" + n: _pick("events.Event", "public_token", "public_token") for n in _PROGRAMME},
    **{"events-programme-public-certificate-" + n: _pick("events.EventAttendanceCertificate", "serial",
                                                          "verification_id")
       for n in ("verify", "share-card", "share-image")},
    "events-programme-series-guests": _pick("events.EventSeries"),
    **{"member-card-" + n: _pick("makerspaces.MemberCard", key="card_id") for n in _CARD},
    **{"member-event-" + n: _pick("payments.EventPayoutObligation", key="obligation_id") for n in _PAYEE},
    "member-machine-session-preview": _pick("machines.Machine", key="machine_id"),
    "member-machine-session-start": _pick("machines.Machine", key="machine_id"),
    "member-supervised-session-open": _pick("machines.Machine", key="machine_id"),
    "member-machine-service-owner": _pick("machines.MachineServiceRequest", "public_token", "public_token"),
    "public-machine-service-status": _pick("machines.MachineServiceRequest", "public_token", "public_token"),
    "public-printer-service-status": _pick("machines.MachineServiceRequest", "public_token", "public_token"),
    "integration-booking-detail": _pick("bookings.Booking"),
    "integration-booking-resource-detail": _pick("bookings.BookableSpace"),
    "integration-booking-resource-reservations": _pick("bookings.BookableSpace"),
    "integration-order-detail": _pick("events.EventOrder"),
    "payment-document-download": _pick("payments.PaymentDocument", key="document_id"),
    "public-event-code": _pick("events.Event", "public_token", "public_token"),
    "public-event-short-code": _pick("events.EventShortLink", "code", "code"),
    "admin-oauth-app": _pick("apiclients.OAuthAppRegistration"),
    "admin-user-reset-password": _pick("accounts.User"),
    **{"kiosk-" + n: _pick("makerspaces.StationCredential", "public_token", "public_token")
       for n in ("replay-execute", "replay-prepare", "station-command-online", "station-evidence-prepare",
                 "station-operator-lease", "station-work-package")},
}


def selector(route, name, method):
    """(url kwarg, model label, field) that the tenant registry says this address selects, or why there is none."""
    if name in SELECTED:
        return SELECTED[name]
    url = "/" + PARAM.sub(lambda m: "00000000-0000-0000-0000-000000000000" if m[1] == "uuid" else "1", route)
    declaration = declaration_for(resolve(url), method.upper())
    if declaration is None:
        return "no tenant declaration"
    if declaration.resolver == "object":
        key, label, field, _owner = declaration.selector
        return key, label, field
    if declaration.resolver == "origin" and name in MODEL_LOOKUPS:
        keys = [m[2] for m in PARAM.finditer(route)]
        key = next((k for k in ("pk", "product_pk") if k in keys), keys[0])
        return key, MODEL_LOOKUPS[name][0], "pk"
    return f"resolver {declaration.resolver}"


def address(route, key, value):
    return "/" + PARAM.sub(lambda m: str(value) if m[2] == key else _filler(m[1], m[2]), route)


def missing_value(real):
    if isinstance(real, int):
        return 2147483647
    if isinstance(real, uuid.UUID):
        return uuid.UUID(int=7)
    return "nosuchvalue" * 4


def _filler(kind, name):
    if name == "kind":
        return "member_card"
    if kind == "int":
        return "1"
    if kind == "uuid":
        return str(uuid.UUID(int=1))
    return WORDS.get(name, "x")


class Builder:
    """One object per model, all in one space; foreign keys are built the same way."""

    def __init__(self, space, owner):
        self.space, self.made = space, {Makerspace: space, get_user_model(): owner}

    def get(self, label):
        return self._make(apps.get_model(label), ())

    def _make(self, model, path):
        if model in self.made:
            return self.made[model]
        if model in path:
            raise ValueError(f"cycle at {model.__name__}")
        failure = None
        for variant in self._variants(model):
            try:
                with transaction.atomic():
                    row = model(**{**self._values(model, (*path, model)), **variant})
                    model._base_manager.bulk_create([row])
                self.made[model] = row
                return row
            except Exception as exc:  # the next variant may satisfy the constraint
                failure = exc
        raise ValueError(f"{model.__name__}: {type(failure).__name__}: {str(failure)[:90]}")

    def _variants(self, model):
        yield {}
        for field in model._meta.concrete_fields:
            if field.choices:
                for choice, _label in field.flatchoices:
                    yield {field.attname: choice}
            elif field.null and not field.primary_key and not field.is_relation:
                yield {field.attname: self._scalar(field)}

    def _values(self, model, path):
        values = {}
        for field in model._meta.concrete_fields:
            if field.primary_key and (isinstance(field, models.AutoField) or field.has_default()):
                continue
            if field.is_relation:
                target = field.related_model
                if target is Makerspace:
                    values[field.name] = self.space
                elif target is get_user_model() and field.name in HOLDER_FIELDS:
                    values[field.name] = self.made[target]  # the object is somebody's: the owner caller
                elif not field.null:
                    values[field.name] = self._make(target, path)
                continue
            if not field.has_default() and not field.null:
                values[field.attname] = self._scalar(field)
        return values

    def _scalar(self, field):
        number = next(_serial)
        if field.choices:
            return field.flatchoices[0][0]
        if isinstance(field, models.UUIDField):
            return uuid.uuid4()
        if isinstance(field, (models.CharField, models.TextField)):
            text = f"w{number}x{uuid.uuid4().hex}"  # letters and digits: code columns check their shape
            return text[:field.max_length] if field.max_length else text
        if isinstance(field, models.BooleanField):
            return False
        if isinstance(field, models.DateTimeField):
            return timezone.now() + timedelta(days=1, seconds=number)
        if isinstance(field, models.DateField):
            return date.today() + timedelta(days=1)
        if isinstance(field, models.TimeField):
            return time(10, 0)
        if isinstance(field, models.DecimalField):
            return Decimal("1")
        if isinstance(field, (models.IntegerField, models.FloatField)):
            return 1
        if isinstance(field, models.DurationField):
            return timedelta(hours=1)
        if isinstance(field, models.JSONField):
            return {}
        if isinstance(field, models.BinaryField):
            return b"0" * 32
        return f"w{number}"
