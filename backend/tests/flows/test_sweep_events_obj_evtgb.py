"""EVT-GAP-B role and tenancy sweep for events routes whose <pk> is a SUB-OBJECT (decisions 1094, 1150, 1168).

The EVT-GAP-A sweep sends the event id as <pk>, so these routes answered 404 to everyone (vacuous). Here each
route is driven with a REAL object of space A:
* roles   -- (decisions 733/1204: the Member-role row has no STAFF standing, so it gets the missing-id 404; the
             machine manager has standing and gets 403) anonymous, a plain Member-role staff row and a machine manager must be refused (401/403/404);
* tenancy -- space B's manager sends the same request for the real id and for a missing id: identical answers.
`own` (space A's manager) is the positive control. Observations are pinned in sweep_events_obj_expected.json;
while that file is missing the module only prints SWEEPOBJ lines (discovery).
"""
import json
from datetime import time
from pathlib import Path

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db
MISSING = 999999991
PIN = Path(__file__).with_name("sweep_events_obj_expected.json")
DISCOVER = not PIN.exists()
EXPECTED = {} if DISCOVER else json.loads(PIN.read_text(encoding="utf-8"))
REFUSALS = (401, 403, 404)
REG = ("PATCH", "reg")
OBJECTS = {
    "admin-event-registration-answers": ("PATCH", "reg"),
    **{f"admin-event-registration-{n}": ("POST", "reg") for n in (
        "approve", "cancel", "collect-payment", "correct-attendance", "mark-attended", "pay-link", "promote", "reject", "restore")},
    "admin-event-invite-revoke": ("POST", "invite"),
    "admin-event-promo-revoke": ("POST", "promo"),
    "admin-event-series-invite-revoke": ("POST", "series_invite"),
    "admin-event-staff-grant-detail": ("PATCH", "grant"),
    "admin-event-staff-grant-revoke": ("POST", "grant"),
    "admin-event-speaker-remove": ("POST", "speaker"),
}


def _world():
    from apps.events.invites import create_invite
    from apps.events.models import EventRegistration, EventSeries
    from apps.events.promos import create_promo
    from apps.events import series_invites
    from apps.makerspaces.capabilities import FEATURE_DEFINITIONS
    from tests.account_split.sweep_g2_helpers import staff_user
    from tests.events.ticketing_helpers import event_space, open_event
    feats = sorted({d.key for d in FEATURE_DEFINITIONS if d.key.startswith(("events.", "charges."))})
    spaces = []
    for slug in ("sweepobj-a", "sweepobj-b"):
        space = event_space(slug)
        space.enabled_features = sorted(set(space.enabled_features) | set(feats))
        space.save(update_fields=["enabled_features"])
        spaces.append(space)
    a, b = spaces
    own = staff_user(a, "sweepobj-own")
    event = open_event(a)
    series = EventSeries.objects.create(
        makerspace=a, title="Sweep series", recurrence_timezone="UTC", dtstart_local_date=timezone.now().date(),
        dtstart_local_time=time(10), recurrence_rule="FREQ=WEEKLY;COUNT=2", duration_minutes=60)
    from apps.events.models import EventStaffGrant
    from apps.events.speaker_identity_models import EventSpeaker
    from tests.events.ticketing_helpers import account
    grant = EventStaffGrant.objects.create(makerspace=a, event=event, user=account("sweepobj-grantee"), granted_by=own,
                                           permissions=["edit_details"])
    ids = {
        "grant": grant.pk,
        "speaker": EventSpeaker.objects.create(makerspace=a, event=event, display_name="Speaker").pk,
        "reg": EventRegistration.objects.create(event=event, name="G", email="g@example.test", phone="1", status="registered").pk,
        "invite": create_invite(event, actor=own)[0].pk,
        "promo": create_promo(event, actor=own, percent_off=20)[0].pk,
        "series_invite": series_invites.add(series, actor=own, emails=["s@example.test"])[0][0].pk,
    }
    return {"ids": ids, "own": own, "foreign": staff_user(b, "sweepobj-foreign"),
            "member": staff_user(a, "sweepobj-member", staff_role="custom"),
            "machine": staff_user(a, "sweepobj-machine", staff_role="machine_manager")}


def _call(user, name, pk):
    from tests.accounts.reauth_helpers import force_recent_authenticate
    client = APIClient()
    if user is not None:
        force_recent_authenticate(client, user)  # the staff-grant routes demand a recent re-authentication
    verb, _kind = OBJECTS[name]
    response = client.generic(verb, reverse(name, args=[pk]), "{}", content_type="application/json")
    data = getattr(response, "data", None)
    code = data.get("code") if isinstance(data, dict) and response.status_code >= 400 else None
    return [response.status_code, code]


def _discovering(name):
    return DISCOVER


def _pin(label, name, observed):
    key = f"{label}|{name}"
    if _discovering(name):
        print("SWEEPOBJ:" + json.dumps([key, observed]))
        return
    assert observed == EXPECTED[key], (key, observed)


@pytest.mark.parametrize("name", sorted(OBJECTS))
def test_roles_obj(name):
    w = _world()
    pk = w["ids"][OBJECTS[name][1]]
    for label, user in (("anon", None), ("member", w["member"]), ("machine", w["machine"])):
        observed = _call(user, name, pk)
        _pin(label, name, observed)
        if not _discovering(name):
            assert observed[0] in REFUSALS, (label, name, observed)


@pytest.mark.parametrize("name", sorted(OBJECTS))
def test_tenancy_obj_foreign_id_equals_missing_id(name):
    w = _world()
    pk = w["ids"][OBJECTS[name][1]]
    real, absent, own = _call(w["foreign"], name, pk), _call(w["foreign"], name, MISSING), _call(w["own"], name, pk)
    _pin("foreign", name, real)
    _pin("missing", name, absent)
    _pin("own", name, own)
    if not _discovering(name):
        assert real == absent and real[0] == 404, (name, real, absent)
        assert own[0] != 404, f"{name}: the owner must reach the object, else the 404 above is vacuous: {own}"
