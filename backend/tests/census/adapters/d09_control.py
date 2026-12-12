"""D09 input adapters for the /control/ mounts the generated admin family leaves as named gaps.

The control-admin census (decision 621) credits the ModelAdmin add/change/delete/history mounts and
owns the session + CSRF + form-payload builders (`control_admin_http_census`: `client_for`, `send`,
`stamp_reauth`, `sample_row`, `minimal_row`, `state`). This module REUSES those builders for the rest:
site-level views, custom ModelAdmin views and changelist POST actions. Per mount it builds a concrete
valid and a concrete invalid input, then sends the invalid one through the real middleware with a
verified, recently re-authenticated superadmin and proves it is refused without a 5xx and without a
write. The valid input is never sent (its effect is a backup, a key rotation, an invitation); its field
names are tied to the view module's source so a rename turns the record red.
"""
import ast
import importlib
import inspect
from types import SimpleNamespace

from django.apps import apps
from django.urls import resolve, reverse

from tests.census import control_admin_family_census as family
from tests.census.adapters.d09_control_specs import NONE, SPECS, Spec
from tests.census.control_admin_http_census import (
    Actors, client_for, minimal_row, sample_row, send, stamp_reauth, state,
)

CATCH_ALL = "/control/census-no-such-page/"
FREE_KEYS = frozenset({"_selected_action", "csrfmiddlewaretoken"})


def actors():
    from apps.accounts.models import User
    root = User.objects.filter(username="census-control-root").first()
    if root is None:
        return Actors()
    return SimpleNamespace(root=root, member=User.objects.get(username="census-control-member"))


def object_for(label, who):
    if label is None:
        return None
    if label == "accounts.User":
        return who.member
    model = apps.get_model(label)
    return model._base_manager.order_by("pk").first() or minimal_row(model)


def literals(callback, extra=()):
    """Every string constant and assigned name in the view's module (and any form module beside it)."""
    modules = [inspect.getmodule(inspect.unwrap(callback)), *map(importlib.import_module, extra)]
    found = set()
    for module in modules:
        for node in ast.walk(ast.parse(inspect.getsource(module))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                found.add(node.value)
            elif isinstance(node, ast.Assign):
                found.update(t.id for t in node.targets if isinstance(t, ast.Name))
    return found


def changelist_spec(mount, row):
    actions, error = family.custom_actions(mount.admin)
    assert error is None and actions, (mount.operation.key, error)
    chosen = [str(row.pk)]
    return Spec(None, lambda _o: [], {"action": actions[0], "_selected_action": chosen},
                {"action": "__census_unknown__", "_selected_action": chosen},
                note="changelist action; the live action set is " + ", ".join(actions)), actions


def spec_for(operation, mount, who):
    """(spec, row, live action names) for one gap mount; the row is what the URL addresses."""
    if mount.admin is not None and mount.kind == "changelist":
        row = sample_row(mount.admin, who.root)
        spec, actions = changelist_spec(mount, row)
        return spec, row, actions
    spec = SPECS.get(operation.name, NONE)
    return spec, object_for(spec.label, who), ()


def url_for(operation, spec, row, *, bad=False):
    name = operation.name
    if name.endswith("<unnamed>"):
        url = CATCH_ALL
    elif name == "admin:app_list":
        url = reverse(name, kwargs={"app_label": "accounts"})
    elif mount_kind(operation) == "changelist":
        url = reverse(name)
    else:
        args = (spec.bad_args if bad and spec.bad_args else spec.args)(row)
        url = reverse(name, args=args)
    assert resolve(url).func is operation.callback, (operation.key, url, "resolved a different callback")
    return url


def mount_kind(operation):
    mount = family.mount_of(operation)
    return mount.kind if mount.admin is not None else family.SITE


def guard_keys(operation, spec, actions):
    if actions:
        assert spec.valid["action"] in actions
        return
    if not spec.form_keys:
        return
    unknown = set(spec.valid) - FREE_KEYS - literals(operation.callback, spec.modules)
    assert not unknown, (operation.key, "valid input names a field the view source never reads", unknown)


def prove_refusal(operation, spec, row, mount, who, actions):
    """Send the invalid input (or, for a non-POST verb, the empty request) through the real middleware."""
    from apps.accounts.models import User
    model = mount.admin.model if mount.admin is not None else (apps.get_model(spec.label) if spec.label else User)
    client = client_for() if spec.anonymous else client_for(who.root, verified=True)
    if spec.stamp and not spec.anonymous:
        stamp_reauth(client, who.root)
    bad = operation.method == "POST" and spec.bad_args is not None
    url = url_for(operation, spec, row, bad=bad)
    before = state(model)
    pii_post = operation.name == "admin:accounts_user_pii_reveal" and operation.method == "POST"
    if pii_post:
        # 1290 sweep: exact form outcome and no reveal grant on a short reason;
        # backend/apps/accounts/admin_pii_access.py:26,63,74
        from apps.accounts.admin_pii_access import PiiReasonForm
        from apps.accounts.models_pii_access import PlatformPiiAccessGrant

        form = PiiReasonForm(spec.valid)
        assert form.is_valid() is True
        assert form.cleaned_data == spec.valid
        grants = state(PlatformPiiAccessGrant)
    body = spec.invalid if operation.method == "POST" else None
    response = send(client, operation.method, url, body)
    assert response.status_code < 500, (operation.key, url, response.status_code)
    assert state(model) == before, (operation.key, url, "the refused input wrote")
    if pii_post:
        assert response.status_code == 200
        form = response.context_data["form"]
        assert type(form) is PiiReasonForm
        assert {field: [error.code for error in errors] for field, errors in form.errors.as_data().items()} == {
            "reason": ["min_length"],
        }
        assert state(PlatformPiiAccessGrant) == grants
        return {"status": 200, "field": "reason", "code": "min_length"}
    if bad:
        assert response.status_code in {403, 404}, (operation.key, url, response.status_code)
    return {"status": response.status_code}


def control_outcomes(operation):
    """Both transport slots for one /control/ gap mount; the control plane is browser-session only."""
    credited, gaps = family.partition()
    assert operation.key in gaps and operation.key not in credited, (operation.key, "not a /control/ gap mount")
    mount = family.mount_of(operation)
    who = actors()
    spec, row, actions = spec_for(operation, mount, who)
    guard_keys(operation, spec, actions)
    url = url_for(operation, spec, row)
    seen = prove_refusal(operation, spec, row, mount, who, actions)
    browser = {"path": url, "validated": True, "control_form": True, "refused": seen, "note": spec.note}
    native = {"path": url, "validated": True, "control_form": True,
              "note": "the control plane accepts a browser session only; no bearer transport exists"}
    return {"browser": browser, "native": native}
