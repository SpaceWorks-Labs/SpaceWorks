"""Control-plane admin family, part 3: the gate and no-write contracts, one runner per URL kind.

Per ModelAdmin x kind, for every write verb: a non-superadmin member gets the middleware's 403, an
anonymous caller or a restricted superadmin (decision 361: no session) is redirected exactly as
the control plane decides (sign-in, or the re-authentication step for a sensitive POST), a request without a CSRF token is
refused 403, and no row (nor the admin log) changes. The superadmin outcome is derived from the
ModelAdmin's own permission methods. The valid/invalid write contracts live in
``control_admin_writes_census.py``.
"""
from urllib.parse import urlencode

from django.contrib.admin.utils import quote
from django.db import connection
from django.test import RequestFactory
from django.urls import resolve, reverse

from tests.census import control_admin_family_census as family
from tests.census import control_admin_writes_census as writes
from tests.census.control_admin_http_census import (
    Actors, Gap, client_for, clear_reauth, permissions, sample_row, send, stamp_reauth, state,
)

ORDER = ("changelist", "history", "object_redirect", "add", "change", "delete")


def immutable_tables():
    """Tables guarded by an append-only/immutable trigger, from the live database."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT DISTINCT c.relname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
            "JOIN pg_namespace n ON n.oid = c.relnamespace JOIN pg_proc p ON p.oid = t.tgfoid "
            "WHERE NOT t.tgisinternal AND n.nspname = current_schema() "
            "AND p.prosrc ILIKE %s", ["%append-only/immutable table%"])
        return frozenset(row[0] for row in cursor.fetchall())


class Ctx:
    def __init__(self, model_admin):
        self.admin, self.model = model_admin, model_admin.model
        self.label, self.opts = self.model._meta.label, self.model._meta
        self.actors = Actors()
        self.root = client_for(self.actors.root, verified=True)
        self.immutable = self.opts.db_table in immutable_tables()
        self._sample = None

    @property
    def sample(self):
        # A cached row a delete runner removed (a singleton's "fresh" row IS the sample) is rebuilt.
        if self._sample is not None and not self.model._base_manager.filter(pk=self._sample.pk).exists():
            self._sample = None
        if self._sample is None:
            self._sample = sample_row(self.admin, self.actors.root)
        return self._sample

    def perms(self, obj=None, method="GET"):
        return permissions(self.admin, self.actors.root, obj, method)

    def request(self):
        request = RequestFactory().get("/control/")
        request.user = self.actors.root
        return request

    def url(self, kind, obj=None):
        args = None if obj is None else [quote(obj.pk)]
        return reverse(f"admin:{self.opts.app_label}_{self.opts.model_name}_{kind}", args=args)

    def sensitive(self, url, data):
        from apps.accounts.reauthentication_control import sensitive_control_request
        return sensitive_control_request(RequestFactory().post(url, data), resolve(url).func)

    def stamp(self):
        stamp_reauth(self.root, self.actors.root)


def reauth_redirect(url):
    return "/mfa/reauth/?" + urlencode({"next": url})


def gates(ctx, url, verb, data=None):
    data = data or {}
    # Signing the census actors in stamps `last_login` on their own User rows: that is the harness, not the
    # request under test, so the snapshot is taken once every client exists.
    member, restricted_client = client_for(ctx.actors.member), client_for(ctx.actors.restricted)
    before = state(ctx.model)
    response = send(member, verb, url, data)
    assert response.status_code == 403, (ctx.label, verb, url, "non-superadmin member", response.status_code)
    anonymous = send(client_for(), verb, url, data)
    expected = reauth_redirect(url) if verb == "POST" and ctx.sensitive(url, data) else "/control/login/?next=" + url
    assert (anonymous.status_code, getattr(anonymous, "url", None)) == (302, expected), (ctx.label, verb, url)
    # Decision 361: a restricted or suspended PLATFORM account holds no session at all (only a
    # person may), so it meets the control plane exactly as an anonymous visitor does.
    restricted = send(restricted_client, verb, url, data)
    assert (restricted.status_code, getattr(restricted, "url", None)) == (302, expected), (
        ctx.label, verb, url, "restricted superadmin", restricted.status_code)
    refused = send(ctx.root, verb, url, data, csrf=False)
    assert refused.status_code == 403, (ctx.label, verb, url, "missing CSRF token", refused.status_code)
    assert state(ctx.model) == before, (ctx.label, verb, url, "a refused request wrote")


def reauth_gate(ctx, url, data):
    """A sensitive POST without recent control re-authentication is sent to the step-up page, writing nothing."""
    if not ctx.sensitive(url, data):
        return
    clear_reauth()
    before = state(ctx.model)
    response = send(ctx.root, "POST", url, data)
    assert (response.status_code, getattr(response, "url", None)) == (302, reauth_redirect(url)), (ctx.label, url)
    assert state(ctx.model) == before, (ctx.label, url, "write before re-authentication")


def other_verbs(ctx, url, expected, redirect=None):
    for verb in ("PUT", "PATCH", "DELETE"):
        gates(ctx, url, verb)
        before = state(ctx.model)
        response = send(ctx.root, verb, url)
        assert response.status_code == expected, (ctx.label, verb, url, response.status_code, expected)
        if redirect:
            assert response.url == redirect, (ctx.label, verb, url, response.url)
        assert state(ctx.model) == before, (ctx.label, verb, url, "a read verb wrote")


def post_no_write(ctx, url, expected, redirect=None, data=None):
    data = data or {}
    gates(ctx, url, "POST", data)
    reauth_gate(ctx, url, data)
    ctx.stamp()
    before = state(ctx.model)
    response = send(ctx.root, "POST", url, data)
    assert response.status_code == expected, (ctx.label, url, response.status_code, expected)
    if redirect:
        assert response.url == redirect, (ctx.label, url, response.url)
    assert state(ctx.model) == before, (ctx.label, url, "POST wrote")


def changelist(ctx):
    url, perms = ctx.url("changelist"), ctx.perms()
    expected = 200 if perms["view"] or perms["change"] else 403
    probe = send(ctx.root, "GET", url)
    if probe.status_code == 302 and probe.url.startswith("/control/") and not probe.url.startswith("/control/login"):
        # The ModelAdmin replaces its changelist with a redirect to its own page (e.g. the backup keys page):
        # every verb meets the same redirect and none writes.
        other_verbs(ctx, url, 302, redirect=probe.url)
        post_no_write(ctx, url, 302, redirect=probe.url)
        return
    other_verbs(ctx, url, expected)
    post_no_write(ctx, url, expected)
    if expected != 200:
        return
    actions = set(ctx.admin.get_actions(ctx.request()))
    custom, _error = family.custom_actions(ctx.admin)
    # A custom action is a named gap in the partition (its effect and audit oracle are not derivable); the
    # statically derived set must name every one the live admin offers.
    assert actions - {"delete_selected"} <= set(custom or ()), (ctx.label, "changelist action the partition missed", actions)
    if not actions:
        return
    sample = ctx.sample  # built BEFORE the snapshot: creating it is not the unknown action's write
    before = state(ctx.model)
    unknown = {"action": "__census_unknown__", "_selected_action": [str(sample.pk)], "index": "0"}
    response = send(ctx.root, "POST", url, unknown)
    assert (response.status_code, getattr(response, "url", None)) == (302, url), (ctx.label, "unknown action")
    assert state(ctx.model) == before, (ctx.label, "unknown action wrote")
    if not custom:
        writes.delete_selected(ctx, url)


def history(ctx):
    obj = ctx.sample
    url, perms = ctx.url("history", obj), ctx.perms(obj)
    expected = 200 if perms["view"] or perms["change"] else 403
    other_verbs(ctx, url, expected)
    post_no_write(ctx, url, expected)


def object_redirect(ctx):
    obj = ctx.sample
    target = ctx.url("change", obj)
    url = target.removesuffix("change/")
    other_verbs(ctx, url, 302, redirect=target)
    post_no_write(ctx, url, 302, redirect=target)


def add(ctx):
    ctx.sample  # a singleton admin offers add only while its table is empty: judge it with the sample present
    url, perms = ctx.url("add"), ctx.perms()
    other_verbs(ctx, url, 200 if perms["add"] else 403)
    if not ctx.perms(method="POST")["add"]:
        post_no_write(ctx, url, 403)
        return
    gates(ctx, url, "POST")
    reauth_gate(ctx, url, {})
    if ctx.label == "integrations.NotificationDestination":
        # Its chat id is personal data: a platform admin adds one only through an open window on the space.
        from apps.accounts import pii_access
        from apps.accounts.models import User
        root = User.objects.get(pk=ctx.root.session["_auth_user_id"])
        pii_access.open_grant(root, ctx.sample.makerspace, "Adding a notification destination")
    ctx.stamp()
    writes.valid_add(ctx, url)


def change(ctx):
    obj = ctx.sample
    url, perms = ctx.url("change", obj), ctx.perms(obj)
    write = ctx.perms(obj, "POST")  # a read-only admin may allow the GET and refuse the POST
    if ctx.immutable:
        assert not perms["change"] and not perms["delete"], (
            ctx.label, "append-only/immutable table is editable or deletable through /control/", perms)
    other_verbs(ctx, url, 200 if perms["view"] or perms["change"] else 403)
    if not write["change"]:
        post_no_write(ctx, url, 403)
        return
    gates(ctx, url, "POST")
    reauth_gate(ctx, url, {})
    ctx.stamp()
    writes.valid_change(ctx, url, obj)


def delete(ctx):
    obj = ctx.sample
    url, perms = ctx.url("delete", obj), ctx.perms(obj)
    other_verbs(ctx, url, 200 if perms["delete"] else 403)
    if not ctx.perms(obj, "POST")["delete"]:
        post_no_write(ctx, url, 403)
        return
    gates(ctx, url, "POST")
    reauth_gate(ctx, url, {})
    ctx.stamp()
    writes.valid_delete(ctx)


RUNNERS = {"changelist": changelist, "history": history, "object_redirect": object_redirect,
           "add": add, "change": change, "delete": delete}


def run_admin(model_admin, kinds):
    """Run every credited kind for one ModelAdmin; Gap = a named underivable fact, AssertionError = failure."""
    ctx = Ctx(model_admin)
    for kind in ORDER:
        if kind in kinds:
            try:
                RUNNERS[kind](ctx)
            except Gap as gap:
                raise Gap(f"{ctx.label} {kind}: {gap}") from gap
    return ctx.label
