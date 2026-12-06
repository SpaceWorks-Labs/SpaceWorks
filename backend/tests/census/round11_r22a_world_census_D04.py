"""Round 22A shared worlds (decision 760 rules; D04 round 22A, accounts / integrations / devices / hosting): reusable heavy worlds in a NON-UTC (New York) space.

* ``utc_probes(case)``       ``(midnight, (d, d+1, d+1 days))`` the UTC midnight after the scenario day and the UTC dates a deployment-UTC counter must show at ``-1us / 0 / +1us``.
* ``step_probes(case)``      ``(t0, probe clocks)`` the first TOTP 30 s step edge after the scenario clock and the clocks ``t0 - 1us`` / ``t0``.
* ``totp_world(case)``       ``(user, secret)`` a persisted community member and a fresh base32 secret.
* ``mfa_row(user, secret)``  a persisted ``UserMFA`` row whose Fernet ciphertext holds ``secret``.
* ``probes(case)``           ``(end - 1us, end, end + 1us)`` around the scenario's New York local midnight.
"""
from datetime import UTC, datetime, timedelta

from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE

DAY = timedelta(days=1)
STEP = 30


def probes(case):
    end = case.bounds[1]
    return end - EDGE, end, end + EDGE


def utc_probes(case):
    midnight = datetime(case.date.year, case.date.month, case.date.day, tzinfo=UTC) + DAY
    return midnight, (case.date, case.date + DAY, case.date + DAY)


def step_probes(case):
    stamp = int(case.now.timestamp())
    t0 = datetime.fromtimestamp(stamp - stamp % STEP + STEP, tz=UTC)
    return t0, (t0 - EDGE, t0)


def totp_world(case):
    from apps.accounts.mfa_crypto import new_secret
    return mk_world(case).member, new_secret()


def mfa_row(user, secret, **extra):
    from apps.accounts.models_mfa import UserMFA
    from apps.makerspaces.secrets import encrypt_value
    row, _ = UserMFA.objects.get_or_create(user=user)
    row.secret = encrypt_value(secret)
    for name, value in extra.items():
        setattr(row, name, value)
    row.save()
    return row


class _Capture:
    _credentials = {}

    def force_authenticate(self, user=None, token=None):
        self.user, self.token = user, token


def reauth_world(patch, *, totp=False):
    """``(request, user, secret)``: a verified browser session of a person (``force_recent_authenticate``), with an enrolled TOTP factor when ``totp``.

    The request carries the session token the production binding reads, the login origin, and the person's password is ``login_risk_helpers.PASSWORD``."""
    from types import SimpleNamespace as NS
    from uuid import uuid4
    from tests.accounts.login_risk_helpers import ORIGIN, person
    from tests.accounts.mfa_helpers import enrolled
    from tests.accounts.reauth_helpers import force_recent_authenticate
    user = person("r22a-" + uuid4().hex[:10])
    secret = enrolled(user)[1] if totp else None
    capture = _Capture()
    force_recent_authenticate(capture, user)
    return NS(user=user, auth=capture.token, headers={"Origin": ORIGIN}, META={"HTTP_ORIGIN": ORIGIN}, path="/"), user, secret


def adapter_world(_case=None, **options):
    """``tests.parity_0120.adapter_api.adapter_case`` without its LAST http call.

    The census harness refuses an HTTP request while the test transaction still holds source-gate advisory locks, and the adapter's signed ``hello`` takes one, so the machine binding
    (``adapter_case``'s fifth request) is created through the ORM instead. Returns the case dict plus ``principal`` (the signed identity of the enrolled device) and ``binding`` (the row)."""
    from uuid import uuid4
    from django.urls import reverse
    from apps.devices.models import AdapterBinding, Device
    from apps.devices.principal import DevicePrincipal
    from tests.devices.helpers import enroll, staff_client
    from tests.parity_0120.adapter_api.adapter_case import CHILDREN, SimAdapter, enable
    from tests.return_helpers import make_space
    from tests.test_machine_service_workflow import machine
    caps = options.get("caps", ("status", "events", "control", "access.authorize", "usage.log", "maintenance.report", "safety"))
    extra = options.get("extra", ())
    slug = "r22a-" + uuid4().hex[:10]
    space = make_space(slug)
    enable(space, features=options.get("features", ("machines.integrations", *CHILDREN)))
    manager, client = staff_client(space, f"{slug}-manager")
    created = client.post(reverse("devices:admin-device-list", args=[space.pk]), {"kind": "adapter", "name": "Bridge 1"}, format="json")
    assert created.status_code == 201, created.data
    response, private, _public = enroll(created.data["enrollment"])
    assert response.status_code == 200, response.data
    device = Device.objects.get(pk=created.data["device"]["id"])
    assert SimAdapter(device, private).hello([*caps, *extra]).status_code == 200
    target = machine(space)
    binding = AdapterBinding.objects.create(makerspace=space, device=device, target_type="machine", machine=target, capabilities=list(caps[1:]), created_by=manager)
    return {"space": space, "manager": manager, "client": client, "machine": target, "binding_id": str(binding.pk), "binding": binding, "device": device,
            "principal": DevicePrincipal.from_device(device)}


__all__ = ["adapter_world", "reauth_world", "DAY", "EDGE", "STEP", "freeze", "mfa_row", "mk_world", "probes", "step_probes", "totp_world", "utc_probes"]
