"""Control-plane admin family, part 2: actors, committed requests, sample rows and form payloads.

Everything here is committed, real-middleware HTTP: no gate, CSRF, MFA, re-authentication or
permission is patched. A value that cannot be derived raises ``Gap`` naming the missing fact; an
assertion about observed behaviour is a plain ``AssertionError`` (a contract failure).
"""
import uuid
from datetime import date, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.validators import URLValidator
from django.contrib.admin.models import LogEntry
from django.db import models, transaction
from django.forms import CheckboxInput, FileInput, HiddenInput, MultiWidget
from django.test import Client, RequestFactory
from django.utils import timezone

TOKEN = "c" * 32  # 32 chars is a valid unmasked CSRF secret; cookie and header carry the same value.
PASSWORD = "Census control plane 621!"


class Gap(Exception):
    """A contract input is not derivable; the message is the missing fact."""


class Actors:
    def __init__(self):
        from apps.accounts.models import User

        self.root = User.objects.create_superuser(username="census-control-root", password=PASSWORD)
        self.member = User.objects.create_user(username="census-control-member", password=PASSWORD)
        self.restricted = User.objects.create_superuser(username="census-control-restricted", password=PASSWORD)
        status = next(value for value in User.AccessStatus.values if value != User.AccessStatus.ACTIVE)
        User.objects.filter(pk=self.restricted.pk).update(access_status=status)
        self.restricted.refresh_from_db()


def client_for(user=None, *, verified=False):
    client = Client(enforce_csrf_checks=True)
    client.cookies[settings.CSRF_COOKIE_NAME] = TOKEN
    if user is not None and verified:
        from tests.accounts.mfa_helpers import force_mfa_login
        force_mfa_login(client, user)
    elif user is not None:
        client.force_login(user)
    return client


def stamp_reauth(client, user):
    """Recent control re-authentication through the real service, as the reauth view does."""
    from apps.accounts import reauthentication

    request = RequestFactory().post("/mfa/reauth/")
    request.user, request.session = user, client.session
    reauthentication.stamp(request)


def clear_reauth():
    from apps.accounts.models_reauthentication import ReauthenticationSession
    ReauthenticationSession.objects.all().delete()


def send(client, verb, url, data=None, *, csrf=True):
    extra = {"HTTP_X_CSRFTOKEN": TOKEN} if csrf else {}
    call = getattr(client, verb.lower())
    return call(url, data or {}, **extra) if verb == "POST" else call(url, **extra)


def state(model):
    """Every row of the model plus Django's own admin log: an unchanged state is 'no write'."""
    return list(model._base_manager.order_by("pk").values()), LogEntry.objects.count()


def audit_count(action):
    from apps.audit.models import AuditLog
    return AuditLog.objects.filter(action=action).count()


def permissions(model_admin, user, obj=None, method="GET"):
    """The ModelAdmin's own verdicts for one HTTP method (a read-only admin may answer GET differently)."""
    request = getattr(RequestFactory(), method.lower())("/control/")
    request.user = user
    return {"add": model_admin.has_add_permission(request), "view": model_admin.has_view_permission(request, obj),
            "change": model_admin.has_change_permission(request, obj),
            "delete": model_admin.has_delete_permission(request, obj)}


def visible(model_admin, user):
    request = RequestFactory().get("/control/")
    request.user = user
    return model_admin.get_queryset(request)


def value_for(field):
    if field.choices:
        return field.flatchoices[0][0]
    kind = field.get_internal_type()
    if kind == "CharField" and "currency" in field.name:
        return "usd"  # the currency validators accept a lowercase ISO-4217 code only
    if kind == "CharField" and any(isinstance(v, URLValidator) for v in field.validators):
        return f"https://example.test/c{uuid.uuid4().hex[:10]}"[:field.max_length or 255]
    simple = {"BooleanField": False, "DateField": date.today(), "DateTimeField": timezone.now(),
              "TimeField": time(12), "UUIDField": uuid.uuid4(), "JSONField": {}, "BinaryField": b"x",
              "DurationField": timedelta(0), "GenericIPAddressField": "127.0.0.1", "FileField": "",
              "ImageField": "", "FilePathField": "", "FloatField": 1.0, "DecimalField": Decimal("1")}
    if kind in simple:
        return simple[kind]
    if kind.endswith("IntegerField"):
        return 1
    if kind in {"CharField", "TextField", "SlugField", "EmailField", "URLField"}:
        token = uuid.uuid4().hex[:10]
        text = {"EmailField": f"c{token}@example.test", "URLField": f"https://example.test/{token}"}.get(
            kind, "c" + token)
        return text[:field.max_length] if field.max_length else text
    raise Gap(f"{field.model._meta.label}.{field.name}: no derivable minimal value for {kind}")


def minimal_row(model, depth=0):
    """A row built from the model's own required columns only; related rows are reused or built.

    Models whose constraints the columns cannot show come from ``control_admin_builders_census``.
    """
    from tests.census import control_admin_builders_census as builders

    builder = builders.BUILDERS.get(model._meta.label)
    return builder() if builder else derive_row(model, depth)


def derive_row(model, depth=0, **given):
    from tests.census import control_admin_builders_census as builders

    label = model._meta.label
    if depth > 4:
        raise Gap(f"{label}: required relations nest deeper than four levels")
    overrides = {**builders.OVERRIDES.get(label, {}), **given}
    fresh = builders.relation_only_unique_fields(model)
    values = {}
    for field in model._meta.concrete_fields:
        if field.name in overrides or (
                isinstance(field, models.AutoField) or field.has_default() or field.has_db_default() or field.null
                or getattr(field, "auto_now", False) or getattr(field, "auto_now_add", False)
                or field.generated or (field.blank and field.empty_strings_allowed)):
            continue
        if field.is_relation:
            if field.primary_key and getattr(field.remote_field, "parent_link", False):
                raise Gap(f"{label}: multi-table child needs its parent row's own columns")
            values[field.name] = builders.related_row(field.related_model, depth, field, field.name in fresh)
        else:
            values[field.name] = value_for(field)
    for name, value in overrides.items():
        values[name] = value() if callable(value) else value
    try:
        with transaction.atomic():
            return model._base_manager.create(**values)
    except Exception as error:  # noqa: BLE001 - a refused minimal row is a named gap, not a verdict
        raise Gap(f"{label}: minimal row refused: {type(error).__name__}: {error}") from error


def sample_row(model_admin, user, *, fresh=False):
    existing = None if fresh else visible(model_admin, user).first()
    if existing is not None:
        return existing
    row = minimal_row(model_admin.model)
    if not visible(model_admin, user).filter(pk=row.pk).exists():
        raise Gap(f"{model_admin.model._meta.label}: the derived row is outside the ModelAdmin queryset")
    return row


def serialise(form, data):
    """Put a form's current values into POST shape; widget-aware, nothing invented."""
    for bound in form:
        field, widget, name = bound.field, bound.field.widget, bound.html_name
        if isinstance(widget, FileInput) or field.disabled:
            continue
        value = bound.value()
        if isinstance(widget, MultiWidget):
            parts = value if isinstance(value, (list, tuple)) else widget.decompress(value)
            data.update({f"{name}_{i}": str(part) for i, part in enumerate(parts or ()) if part not in (None, "")})
        elif isinstance(widget, CheckboxInput):
            if value:
                data[name] = "on"
        elif getattr(widget, "allow_multiple_selected", False):
            data[name] = [str(item) for item in (value or ())]
        elif value is not None:
            shown = widget.format_value(value)
            shown = shown[0] if isinstance(shown, (list, tuple)) and shown else shown
            data[name] = "" if shown is None else str(shown)


def page_payload(client, url):
    """GET an add/change page and return (POST data, main form, formsets) exactly as the browser would."""
    try:
        response = client.get(url)
    except Exception as error:  # noqa: BLE001
        raise Gap(f"GET {url} raised {type(error).__name__}: {error}") from error
    if response.status_code != 200 or response.context is None or "adminform" not in response.context:
        raise Gap(f"GET {url} returned {response.status_code} without an admin form")
    form, data = response.context["adminform"].form, {}
    serialise(form, data)
    formsets = [item.formset for item in response.context["inline_admin_formsets"]]
    for formset in formsets:
        serialise(formset.management_form, data)
        for inline in formset.forms:
            serialise(inline, data)
    return data, form, formsets


def errors_of(response):
    ctx = response.context
    if ctx is None or "adminform" not in ctx:
        return ""
    found = dict(ctx["adminform"].form.errors)
    found.update({f"inline{i}": formset.errors for i, item in enumerate(ctx["inline_admin_formsets"])
                  for formset in [item.formset] if any(formset.errors) or formset.non_form_errors()})
    return str(found)


def _renders_a_bad_value(widget):
    """Autocomplete and raw-id widgets look the submitted value up on re-render, so a non-pk string crashes them."""
    from django.contrib.admin.widgets import AutocompleteMixin, ForeignKeyRawIdWidget

    inner = getattr(widget, "widget", widget)  # RelatedFieldWidgetWrapper
    return isinstance(inner, (AutocompleteMixin, ForeignKeyRawIdWidget))


def invalid_change(model, form, data):
    """A copy of ``data`` the form must refuse, or Gap naming why none is derivable.

    Derived from the form's own validation: a required field left blank, a value past max_length, a value
    outside the choices/number, else - for a form whose only fields are switches - the form's own ``clean``
    (every switch off).
    """
    usable = [(name, field) for name, field in form.fields.items()
              if not isinstance(field.widget, (CheckboxInput, FileInput, HiddenInput, MultiWidget))
              and not field.disabled]
    for name, field in usable:
        if field.required:
            return {**data, name: ""}
    for name, field in usable:
        if _renders_a_bad_value(field.widget):
            continue
        if getattr(field, "max_length", None):
            return {**data, name: "x" * (field.max_length + 1)}
        if hasattr(field, "choices") or "Integer" in type(field).__name__:
            return {**data, name: "__census_invalid__"}
    from django.core.validators import ProhibitNullCharactersValidator
    for name, field in usable:
        # A NUL byte is a concrete invalid input for every field carrying this validator.
        if not _renders_a_bad_value(field.widget) and any(
                isinstance(v, ProhibitNullCharactersValidator) for v in field.validators):
            return {**data, name: "a" + chr(0) + "b"}
    from django.forms.models import BaseModelForm
    switches = [name for name, field in form.fields.items()
                if isinstance(field.widget, CheckboxInput) and not field.disabled]
    if switches and type(form).clean is not BaseModelForm.clean:
        from tests.census.control_admin_builders_census import INVALID_SEEDS
        seed = INVALID_SEEDS.get(model._meta.label)
        if seed:
            seed()  # the state the form's clean() judges the change against
        return {key: value for key, value in data.items() if key not in switches}
    raise Gap(f"{model._meta.label}: no form field with a derivable invalid value")


def editable_fields(form):
    """Names of the form fields a person can change (none for a read-only ModelAdmin)."""
    return [name for name, field in form.fields.items() if not field.disabled]


def mutations(model, form):
    """(field name, new text) candidates for plain editable text columns, most plain first."""
    unique = {name for constraint in model._meta.total_unique_constraints for name in constraint.fields}
    for name, field in form.fields.items():
        try:
            column = model._meta.get_field(name)
        except Exception:  # noqa: BLE001 - extra non-model form field
            continue
        if (type(column) in (models.CharField, models.TextField) and not column.choices and not column.unique
                and not column.primary_key and name not in unique and not field.disabled and column.editable
                and not isinstance(field.widget, (HiddenInput, MultiWidget))):
            current = form[name].value() or ""
            limit = column.max_length
            yield name, (current[:-1] + "~" if current.endswith("~") or (limit and len(current) >= limit)
                         else current + "~")


def comparable(row, fields):
    out = {}
    for field in fields:
        value = getattr(row, field.attname)
        out[field.attname] = value.replace(microsecond=0) if hasattr(value, "microsecond") and hasattr(
            value, "replace") else value
    return out
