"""unit-scope-4 F3 (decision 2240): machine cards, PINs and access records follow the unit of their person."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.devices.models import AdapterAccessLog, AdapterCredential, AdapterUsageLog
from apps.machines.models import MachineSession
from tests.fixed_roles.helpers import staff_account
from tests.parity_0120.adapter_api.adapter_case import adapter_case
from tests.rbac_f6_helpers import community_member
from tests.return_helpers import authenticated_client
from tests.unit_scope_helpers import confine, member_of, units

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def world():
    case = adapter_case("us4-cards")
    space = case["space"]
    inside, outside = units(space)
    lead = staff_account(space, "cards-lead")
    confine(space, lead, inside)
    case["near"], case["far"] = member_of(space, "near", inside).user, member_of(space, "far", outside).user
    case["lead"] = authenticated_client(lead)
    return case


def _cards(case, pk=None):
    if pk:
        return reverse("devices:admin-adapter-credential-detail", args=[pk])
    return reverse("devices:admin-adapter-credentials", args=[case["space"].pk])


def _pin(client, case, user_id, secret="739152"):
    return client.post(_cards(case), {"user_id": user_id, "kind": "pin", "secret": secret}, format="json")


def test_a_lead_gives_reads_and_removes_cards_of_their_own_unit_only(world):
    lead, boss = world["lead"], world["client"]
    theirs = _pin(boss, world, world["far"].pk)
    assert theirs.status_code == 201, theirs.content
    missing, far = _pin(lead, world, 987654321, "482913"), _pin(lead, world, world["far"].pk, "482913")
    assert missing.status_code == far.status_code == 404 and missing.json() == far.json()
    mine = _pin(lead, world, world["near"].pk)
    assert mine.status_code == 201, mine.content
    assert [row["id"] for row in lead.get(_cards(world)).json()] == [mine.json()["id"]]
    assert lead.get(_cards(world), {"user_id": world["far"].pk}).json() == []
    assert lead.delete(_cards(world, theirs.json()["id"])).status_code == 404
    live = AdapterCredential.objects.filter(makerspace=world["space"], disabled_at__isnull=True)
    assert {row.user_id for row in live} == {world["near"].pk, world["far"].pk}
    assert len(boss.get(_cards(world)).json()) == 2
    assert boss.delete(_cards(world, theirs.json()["id"])).status_code < 300


def test_access_and_usage_records_follow_the_person(world):
    space, device, now = world["space"], world["device"], timezone.now()
    common = {"makerspace": space, "device": device, "binding_id": world["binding_id"]}
    for user in (world["near"], world["far"], None):
        AdapterAccessLog.objects.create(**common, member=user, credential_type="nfc", allowed=user is not None,
                                        reason="" if user else "unknown_credential")
        session = MachineSession.objects.create(makerspace=space, machine=world["machine"], member=user,
            machine_type=world["machine"].machine_type, source="device", started_at=now, ended_at=now)
        AdapterUsageLog.objects.create(**common, operation_id=uuid4(), session_id_snapshot=session.pk,
            started_at=now - timedelta(minutes=5), ended_at=now, outcome="completed")
    AdapterUsageLog.objects.create(**common, operation_id=uuid4(), started_at=now, ended_at=now, outcome="completed")
    access = reverse("devices:admin-adapter-access-decisions", args=[device.pk])
    usage = reverse("devices:admin-adapter-usage", args=[device.pk])
    assert [row["member"] for row in world["lead"].get(access).json()["results"]] == [world["near"].pk]
    assert world["client"].get(access).json()["count"] == 3
    # The near member's session and the machine's own record, never another unit's session.
    assert world["lead"].get(usage).json()["count"] == 2
    assert world["client"].get(usage).json()["count"] == 4


def test_a_space_without_unit_limits_works_as_before():
    case = adapter_case("us4-cards-plain")
    person = community_member(case["space"], "plain").user
    assert _pin(case["client"], case, person.pk).status_code == 201
    assert len(case["client"].get(_cards(case)).json()) == 1
