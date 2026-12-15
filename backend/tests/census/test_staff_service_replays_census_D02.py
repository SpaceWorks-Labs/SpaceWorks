"""Staff service retries preserve one reviewed write and its receipt."""
from datetime import timedelta
from urllib.parse import urlsplit

import pytest
from cryptography.fernet import Fernet
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces.models import VolunteerHourEntry
from apps.presence.display_pairing import digest
from apps.presence.models_display import DisplayScreen
from tests.census.adapters.d02_replay import prepare_replay, world_for
from tests.census.adapters.d02_telemetry import for_request
from tests.census.effects_census_D02 import unchanged
from tests.census.inventory_census_D07 import answer
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.rbac_f6_helpers import community_member
from tests.return_helpers import make_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_audit]
CASES = (
    "apps.admin_api.views_community_volunteer.VolunteerHoursListView:POST",
    "apps.presence.views_display_admin.DisplayProvisionView:POST",
)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_staff_volunteer_hours_replay_one_approved_entry_and_refuse_changed_minutes(transport):
    space = live_space("d02-volunteer-hours", MODULE_KEYS, features={"membership.volunteer_credit"})
    manager = make_member("d02-volunteer-manager", space)
    member = community_member(space, "d02-volunteer").user
    world = world_for(space, manager, member=member)
    url = reverse("admin-volunteer-hours", args=[space.pk])
    worked_on = timezone.now().date() - timedelta(days=1)
    request = prepare_replay(world, url, transport=transport,
                             values={"member_id": member.pk, "minutes": 45, "worked_on": worked_on.isoformat()})
    request.telemetry = for_request(world, url, request.prepared.world.native_grant)
    different = request.changed({"minutes": 46})
    assert different.headers == request.headers
    entries = VolunteerHourEntry.objects.filter(makerspace=space, member=member)
    audits = AuditLog.objects.filter(makerspace=space, actor=manager, action="membership.volunteer_hours_logged")
    assert entries.count() == audits.count() == 0

    first = request.send()
    assert answer(first) == (201, None), first.data
    row, receipt = entries.get(), audits.get()
    assert (row.minutes, row.worked_on, row.status, row.reviewed_by_id) == (45, worked_on, "approved", manager.pk)
    assert (first.data["id"], first.data["member"], first.data["minutes"], first.data["status"]) == (
        row.pk, member.pk, 45, "approved",
    )
    assert (receipt.target_id, receipt.meta["minutes"], receipt.meta["by_staff"]) == (str(row.pk), 45, True)
    assert receipt.meta["idempotency_key_fingerprint"] and receipt.meta["idempotency_payload_fingerprint"]

    before = request.effects()
    replay = request.send()
    assert answer(replay) == (200, None) and replay.data == first.data
    conflict = different.send()
    assert answer(conflict) == (409, "idempotency_key_reused"), conflict.data
    assert entries.get().pk == row.pk and audits.get().pk == receipt.pk
    unchanged(before)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_display_provision_replays_the_same_link_and_refuses_changed_name(transport, settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    settings.PUBLIC_APP_BASE_URL = "https://display.example.test"
    space = live_space("d02-display-link", MODULE_KEYS, features={"presence.public_display"})
    manager = make_member("d02-display-manager", space)
    world = world_for(space, manager)
    url = reverse("admin-presence-display-link", args=[space.pk])
    request = prepare_replay(world, url, transport=transport, values={"name": "Lobby", "panels": ["here_now"]})
    request.telemetry = for_request(world, url, request.prepared.world.native_grant)
    different = request.changed({"name": "Workshop"})
    assert different.headers == request.headers
    displays = DisplayScreen.objects.filter(makerspace=space)
    audits = AuditLog.objects.filter(makerspace=space, actor=manager, action="presence.display_provisioned")
    assert displays.count() == audits.count() == 0

    first = request.send()
    assert answer(first) == (201, None), first.data
    row, receipt = displays.get(), audits.get()
    assert (first.data["id"], row.name, row.panels, first.data["has_link"]) == (row.pk, "Lobby", ["here_now"], True)
    address = urlsplit(first.data["url"])
    assert (address.scheme, address.netloc, address.path, address.query) == ("https", "display.example.test", "/display", "")
    assert address.fragment.startswith("k=")
    assert digest(address.fragment.removeprefix("k=")) == row.token_digest == row.provision_token_digest
    assert receipt.target_id == str(row.pk) and receipt.meta == {"panels": ["here_now"]}

    before = request.effects()
    replay = request.send()
    assert answer(replay) == (201, None) and replay.data == first.data
    conflict = different.send()
    assert answer(conflict) == (409, "idempotency_key_reused"), conflict.data
    assert displays.get().pk == row.pk and audits.get().pk == receipt.pk
    unchanged(before)
