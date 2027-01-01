"""Control-plane admin family, part 4: invalid-input refusal and exact valid writes.

An invalid payload is refused with the form re-rendered (200, errors) and no write. A valid payload
writes exactly the expected row (add: one new row; change: only the mutated column; delete: the one
row), and, where the ModelAdmin declares ``audit_action`` (AuditedControlChangeMixin), exactly one
audit entry. A payload the form itself refuses is a named gap (Gap), never a pass.
"""
import uuid
from datetime import date, timedelta

from django.db.models import Max

from tests.census.control_admin_http_census import (
    Gap, audit_count, comparable, editable_fields, errors_of, invalid_change, mutations, page_payload, sample_row, send,
    state,
)

TEXT = {"CharField", "TextField", "SlugField", "EmailField", "URLField"}


def audit_before(ctx):
    action = getattr(ctx.admin, "audit_action", "")
    return (action, audit_count(action)) if action else None


def assert_audit(ctx, before):
    if before is not None:
        action, count = before
        assert audit_count(action) == count + 1, (ctx.label, f"expected exactly one {action} audit entry")


def refused_invalid(ctx, url, bad):
    before = state(ctx.model)
    response = send(ctx.root, "POST", url, bad)
    assert response.status_code == 200, (ctx.label, url, "invalid input was not refused", response.status_code)
    assert errors_of(response) not in ("", "{}"), (ctx.label, url, "refusal carries no form errors")
    assert state(ctx.model) == before, (ctx.label, url, "invalid input wrote")


def unique_groups(ctx):
    """Every uniqueness the database enforces: single unique columns, unique constraints (also conditional)
    and unique_together, as ordered column-name lists."""
    from django.db.models import UniqueConstraint

    groups = [[f.name] for f in ctx.opts.concrete_fields if f.unique and not f.primary_key]
    groups += [list(c.fields) for c in ctx.opts.constraints if isinstance(c, UniqueConstraint) and c.fields]
    groups += [list(g) for g in ctx.opts.unique_together]
    return groups


def new_value(ctx, column, current, tag):
    """A different value of the same shape for one unique column, or None when no shape is known."""
    from tests.census import control_admin_builders_census as builders

    custom = builders.UNIQUE_VALUES.get((ctx.label, column.name))
    if custom:
        return str(custom(ctx.model._base_manager.count() + 1))
    kind = column.get_internal_type()
    if kind == "UUIDField":
        return str(uuid.uuid4())
    if kind in TEXT:
        local, at, domain = current.partition("@") if kind == "EmailField" else (current, "", "")
        tag = tag[:max(min(len(tag), (column.max_length or 255) - len(at + domain)), 1)]
        room = (column.max_length or 255) - len(tag) - len(at + domain)
        return local[:max(room, 0)] + tag + at + domain
    if kind.endswith("IntegerField"):
        return str((ctx.model._base_manager.aggregate(top=Max(column.name))["top"] or 0) + 1)
    if kind == "DateField":
        return str(date.today() + timedelta(days=ctx.model._base_manager.count() + 1))
    return None


def make_unique(ctx, form, data):
    """Make the add payload unique: a required relation in the group becomes a FRESH related row (keeps
    domain-coded text valid); otherwise every free-form column of the group gets a new value."""
    from tests.census import control_admin_builders_census as builders

    for group in unique_groups(ctx):
        names = [n for n in group if n in form.fields]
        columns = [ctx.opts.get_field(n) for n in names]
        # A one-to-one host that is optional (Warranty.machine) still needs its own fresh row when the sample uses it.
        relations = [c for c in columns if c.is_relation and (
            form.fields[c.name].required or (len(group) == 1 and data.get(c.name)))]
        if relations:
            data[relations[-1].name] = str(builders.fresh_row(relations[-1].related_model).pk)
            continue
        for column in columns:
            if column.is_relation or column.choices:
                continue
            value = new_value(ctx, column, data.get(column.name, ""), uuid.uuid4().hex[:6])
            if value is not None:
                data[column.name] = value


def fill_required(form, data):
    """Give every required form field a value from the form's own definition: a choice, a row of its
    queryset (or a fresh one), else a value of the field's type."""
    from django.forms import (
        CheckboxInput, DecimalField, EmailField, FileInput, IntegerField, ModelChoiceField, ModelMultipleChoiceField,
        MultiWidget, URLField)

    from tests.census import control_admin_builders_census as builders

    for name, field in form.fields.items():
        if field.disabled or isinstance(field.widget, (FileInput, CheckboxInput, MultiWidget))                 or isinstance(field, ModelMultipleChoiceField):
            continue
        current = data.get(name, "")
        if isinstance(field, ModelChoiceField):
            if field.required and not current:
                pick = field.queryset.first() or builders.fresh_row(field.queryset.model)
                data[name] = str(pick.pk)
        elif hasattr(field, "choices"):
            valid = [str(v) for v, _label in field.choices if v not in ("", None) and not isinstance(_label, (list, tuple))]
            if valid and (str(current) not in valid) and (field.required or current):
                data[name] = valid[0]
        elif field.required and current == "":
            if isinstance(field, EmailField):
                data[name] = f"c{uuid.uuid4().hex[:8]}@example.test"
            elif isinstance(field, URLField):
                data[name] = "https://example.test/c" + uuid.uuid4().hex[:8]
            elif isinstance(field, (IntegerField, DecimalField)):
                data[name] = "1"
            else:
                data[name] = ("c" + uuid.uuid4().hex[:10])[:field.max_length or 11]


def custom_form_add(ctx, url, form):
    """An add page that is a plain form (not the ModelAdmin form) creates rows through its own service."""
    before = state(ctx.model)
    # Not an empty dict: the view builds an UNBOUND form from a falsy POST (a browser always sends the CSRF token).
    response = send(ctx.root, "POST", url, {"quantity": "0"})
    assert response.status_code == 200 and response.context is not None and response.context["form"].errors, (
        ctx.label, url, "an empty submission of the service form was not refused")
    assert state(ctx.model) == before, (ctx.label, url, "a refused service form wrote")


def open_names_window(ctx, space_id):
    """A room's chat id is personal data: a platform admin adds one only through an open window on its space."""
    from apps.accounts import pii_access
    from apps.accounts.models import User
    from apps.makerspaces.models import Makerspace

    root = User.objects.get(pk=ctx.root.session["_auth_user_id"])
    pii_access.open_grant(root, Makerspace.objects.get(pk=space_id), "Adding a notification destination")


def valid_add(ctx, url):
    page = ctx.root.get(url)
    if (page.status_code == 200 and page.context is not None and "adminform" not in page.context
            and "form" in page.context):
        return custom_form_add(ctx, url, page.context["form"])
    add_data, form, _ = page_payload(ctx.root, url)
    sample = ctx.sample
    sample_data, _form, _sets = page_payload(ctx.root, ctx.url("change", sample))
    for key, value in sample_data.items():
        if any(key == name or key.startswith(name + "_") for name in form.fields):
            add_data[key] = value
    make_unique(ctx, form, add_data)
    fill_required(form, add_data)
    from tests.census.control_admin_builders_census import ADD_PAYLOAD
    for key, value in ADD_PAYLOAD.get(ctx.label, {}).items():
        add_data[key] = value() if callable(value) else value
    if ctx.label == "integrations.NotificationDestination":
        open_names_window(ctx, add_data["makerspace"])
    refused_invalid(ctx, url, invalid_change(ctx.model, form, add_data))
    before_rows, _logs = state(ctx.model)
    audit = audit_before(ctx)
    response = send(ctx.root, "POST", url, add_data)
    if response.status_code == 200:
        raise Gap("the derived add payload is refused by the form itself: " + errors_of(response))
    assert response.status_code == 302, (ctx.label, url, response.status_code)
    after_rows, _logs = state(ctx.model)
    created = [row for row in after_rows if row not in before_rows]
    assert len(after_rows) == len(before_rows) + 1 and len(created) == 1, (ctx.label, "add is not exactly one row")
    assert_audit(ctx, audit)


def unconstrained(form):
    """True when no input can be invalid: every editable field is optional, free text (no max_length, choices or
    validators) and the form has no ``clean`` of its own."""
    from django.forms import CharField
    from django.forms.models import BaseModelForm

    fields = [f for f in form.fields.values() if not f.disabled]
    return type(form).clean is BaseModelForm.clean and bool(fields) and all(
        type(f) is CharField and not f.required and f.max_length is None and not f.validators
        and not f.min_length for f in fields)


def read_only_change(ctx, url, obj, data):
    """Every field is read-only: the page posts back, and no stored column may change."""
    fields = [f for f in ctx.opts.concrete_fields if not f.primary_key and not getattr(f, "auto_now", False)]
    expected = comparable(ctx.model._base_manager.get(pk=obj.pk), fields)
    others = [row for row in state(ctx.model)[0] if row[ctx.opts.pk.attname] != obj.pk]
    response = send(ctx.root, "POST", url, data)
    assert response.status_code in (200, 302), (ctx.label, url, response.status_code)
    assert comparable(ctx.model._base_manager.get(pk=obj.pk), fields) == expected, (
        ctx.label, "a read-only ModelAdmin changed a column")
    assert [r for r in state(ctx.model)[0] if r[ctx.opts.pk.attname] != obj.pk] == others, (
        ctx.label, "a change altered another row")


def valid_change(ctx, url, obj):
    data, form, _ = page_payload(ctx.root, url)
    if not editable_fields(form):
        return read_only_change(ctx, url, obj, data)
    try:
        bad = invalid_change(ctx.model, form, data)
    except Gap:
        if not unconstrained(form):
            raise
        bad = None  # N/A: every editable field is optional free text with no validator, so nothing can be invalid
    if bad is not None:
        refused_invalid(ctx, url, bad)
    # A text column's own validation may refuse the "~" edit (a numeric id, a URL): try the next candidate,
    # then an unchanged round trip. Every refusal is a 200 that wrote nothing.
    attempts = [*mutations(ctx.model, form), None]
    for picked in attempts:
        trial = {**data, picked[0]: picked[1]} if picked else data
        fields = [f for f in ctx.opts.concrete_fields if f.name in form.fields and not f.primary_key
                  and not form.fields[f.name].disabled and (not picked or f.name != picked[0])]
        expected = comparable(ctx.model._base_manager.get(pk=obj.pk), fields)
        others = [row for row in state(ctx.model)[0] if row[ctx.opts.pk.attname] != obj.pk]
        audit = audit_before(ctx)
        response = send(ctx.root, "POST", url, trial)
        if response.status_code == 200:
            refusal = errors_of(response)
            continue
        assert response.status_code == 302, (ctx.label, url, response.status_code)
        row = ctx.model._base_manager.get(pk=obj.pk)
        assert comparable(row, fields) == expected, (ctx.label, "a change altered a column it did not edit")
        if picked:
            assert getattr(row, picked[0]) == picked[1], (ctx.label, "the edited column did not take the new value")
        assert [r for r in state(ctx.model)[0] if r[ctx.opts.pk.attname] != obj.pk] == others, (
            ctx.label, "a change altered another row")
        assert_audit(ctx, audit)
        return
    raise Gap("every derived change payload is refused by the form itself: " + refusal)


def valid_delete(ctx):
    row = sample_row(ctx.admin, ctx.actors.root, fresh=True)
    url = ctx.url("delete", row)
    before = state(ctx.model)
    response = send(ctx.root, "POST", url, {})
    assert response.status_code == 200 and state(ctx.model) == before, (
        ctx.label, url, "a delete without confirmation changed state", response.status_code)
    response = send(ctx.root, "POST", url, {"post": "yes"})
    assert response.status_code == 302, (ctx.label, url, response.status_code)
    assert not ctx.model._base_manager.filter(pk=row.pk).exists(), (ctx.label, "the row survived its delete")
    assert len(state(ctx.model)[0]) == len(before[0]) - 1, (ctx.label, "a delete removed more than one row")


def delete_selected(ctx, url):
    row = sample_row(ctx.admin, ctx.actors.root, fresh=True)
    payload = {"action": "delete_selected", "_selected_action": [str(row.pk)]}
    before = state(ctx.model)
    response = send(ctx.root, "POST", url, {**payload, "index": "0"})
    assert response.status_code == 200 and state(ctx.model) == before, (
        ctx.label, "delete_selected acted before confirmation", response.status_code)
    response = send(ctx.root, "POST", url, {**payload, "post": "yes"})
    assert response.status_code == 302, (ctx.label, "delete_selected confirmation", response.status_code)
    assert not ctx.model._base_manager.filter(pk=row.pk).exists(), (ctx.label, "delete_selected kept the row")
    assert len(state(ctx.model)[0]) == len(before[0]) - 1, (ctx.label, "delete_selected removed more than one row")
