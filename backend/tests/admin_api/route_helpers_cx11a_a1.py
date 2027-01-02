"""A1 retained commands: real MFA/native selection, independent switches, SQL tripwire."""
from dataclasses import dataclass

from django.apps import apps
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from apps.accounts.mfa_crypto import totp
from apps.accounts.models_mfa import UserMFA
from apps.makerspaces.secrets import decrypt_value

from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership, MakerspaceRole
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_member
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot


def model(name, area="makerspaces"):
    return apps.get_model(area, name)


def setup(native):
    space = live_space("a1-route-space", MODULE_KEYS)
    password = "A1 real session verification 528!"
    actor = make_staff(space, username="a1-manager", password=password, access_status="active")
    client = client_for(actor, space, native)
    # Keep the real native family, MFA and tenant binding while acquiring server-owned step-up.
    if native:
        secret = decrypt_value(UserMFA.objects.get(user=actor).secret)
        verified = client.post("/api/v1/auth/reauth", {"password": password,
            "code": totp(secret, int(timezone.now().timestamp() // 30))}, format="json")
        assert response_pair(verified) == (200, None), verified.data
        assert verified.data["verified"] is True
    other = live_space("a1-foreign-space", MODULE_KEYS)
    outsider = make_staff(other, username="a1-foreign-manager", password=password, access_status="active")
    foreign = client_for(outsider, other, native)
    if native:
        secret = decrypt_value(UserMFA.objects.get(user=outsider).secret)
        verified = foreign.post("/api/v1/auth/reauth", {"password": password,
            "code": totp(secret, int(timezone.now().timestamp() // 30))}, format="json")
        assert response_pair(verified) == (200, None), verified.data
    members = [make_member(space, username=f"a1-member-{i}") for i in range(2)]
    memberships = [MakerspaceMembership.objects.get(makerspace=space, user=m) for m in members]
    return space, actor, client, foreign, memberships


def role(space, slug="member"):
    return MakerspaceRole.objects.get(makerspace=space, slug=slug)


@dataclass
class Command:
    name: str
    method: str
    kwargs: dict
    body: object
    inspect: object
    status: int = 200
    audit: str = ""
    request_format: str = "json"
    foreign_browser: tuple = (404, "not_found")
    missing_browser: tuple = (404, "not_found")
    off_feature: str = ""

    def send(self, client, *, missing=False):
        kwargs = dict(self.kwargs)
        data = self.body() if callable(self.body) else self.body
        if missing:
            # Paired missing/foreign probes preserve 481/494, including device refusals.
            if "makerspace_id" in kwargs:
                kwargs["makerspace_id"] = 2147483647
            elif kwargs:
                kwargs[next(iter(kwargs))] = 2147483647
            else:
                data = {**data, "makerspace_id": 2147483647}
        cache.clear()
        return getattr(client, self.method)(reverse(self.name, kwargs=kwargs), data or {},
                                          format=self.request_format)


def snapshot(space):
    result = domain_snapshot()
    # The shared hash omits Makerspace to allow switch edits. Retain ALL its other columns too.
    row = type(space).objects.filter(pk=space.pk).values().get()
    for name in ("enabled_modules", "enabled_features", "updated_at"):
        row.pop(name, None)
    result["space"] = row
    for area, name in (("boxes", "QrCode"), ("boxes", "QrScanEvent"),
                       ("accounts", "MemberClaimCode")):
        result[f"{area}.{name}"] = list(model(name, area).objects.order_by("pk").values())
    return result


def success(command, client, actor, space):
    before = set(AuditLog.objects.values_list("pk", flat=True))
    response = command.send(client)
    assert response_pair(response) == (command.status, None), (command.name, getattr(response, "data", None))
    command.inspect(response)
    added = AuditLog.objects.exclude(pk__in=before)
    if command.audit:
        assert list(added.filter(action=command.audit).values_list("actor_id", "makerspace_id")) == [
            (actor.pk, space.pk)]
    elif command.method == "get":
        assert list(added) == []
    return response


def outsiders(command, foreign, native):
    # Decision 494/524: devices retain selection refusals. Browser object scoping is 404.
    with no_domain_writes():
        denied = command.send(foreign)
        missing = command.send(foreign, missing=True)
    expected = (403, "permission_denied") if native else command.foreign_browser
    missing_expected = (403, "permission_denied") if native else command.missing_browser
    assert response_pair(denied) == expected, (command.name, getattr(denied, "data", None))
    assert response_pair(missing) == missing_expected, (command.name, getattr(missing, "data", None))
    if not native and expected == missing_expected:
        assert denied.content == missing.content


def cycle(world, native, switch, commands, *, off=None, core=False, off_inspect=None, replay_off=None):
    """Retain command 0's actual write, refuse its retry AND fresh command 1, then apply 1.

    Equivalent second subjects let terminal commands run again after restoration without
    undoing or deleting the first command's evidence, history, receipt or audit.
    """
    space, actor, client, foreign, _ = world
    first, second = commands[:2]
    outsiders(first, foreign, native)
    initial_response = success(first, client, actor, space)
    space.refresh_from_db()
    retained = snapshot(space)
    audit_history = list(AuditLog.objects.order_by("pk").values())
    field, original = disable(space, switch)
    try:
        outsiders(first, foreign, native)
        if core:
            # Core identity/RBAC/ledger contracts intentionally survive module switches.
            success(second, client, actor, space)
        else:
            refusal = off or (404, "feature_disabled" if "." in switch else "module_disabled")
            for index, command in enumerate(commands):
                expected = replay_off if index == 0 and replay_off is not None else refusal
                with no_domain_writes():
                    response = command.send(client)
                assert response_pair(response) == expected, (command.name, switch, getattr(response, "data", None))
                if expected[1] == "module_disabled":
                    assert response.data["module"] == "membership"
                elif expected == (404, "feature_disabled"):
                    assert response.data["feature"] == (command.off_feature or switch)
                if off_inspect:
                    off_inspect(response)
            assert snapshot(space) == retained
    finally:
        restore(space, field, original)
    outsiders(first, foreign, native)
    if not core:
        assert snapshot(space) == retained
    success(commands[2] if core else second, client, actor, space)
    if core and (first.name, first.method) not in {
            ("admin-financial-year", "put"), ("admin-makerspace-waiver", "put")}:
        first.inspect(initial_response)
    assert list(AuditLog.objects.filter(pk__in=[r["id"] for r in audit_history]).order_by("pk").values()) == audit_history
