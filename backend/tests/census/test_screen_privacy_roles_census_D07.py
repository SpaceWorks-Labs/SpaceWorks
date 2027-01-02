"""Each local staff role can set its own screen privacy in its own space."""
from functools import partial

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from apps.presence.models import PresencePreference
from tests.census.guard_census_D07 import no_domain_writes
from tests.census.inventory_census_D07 import MISSING, answer, clients_for
from tests.fixed_roles.helpers import staff_account
from tests.fixed_roles.test_role_access_matrix import STORED
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.rbac_f6_helpers import community_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_tenancy]
ROUTE = "admin-presence-my-screen-privacy"
SCREEN_PRIVACY_ROLE_CASES = {(ROUTE, "GET"), (ROUTE, "PATCH")}
HIDDEN = {"hidden_from_screens": True}
VISIBLE = {"hidden_from_screens": False}


@pytest.mark.parametrize("transport", ["browser", "native"])
@pytest.mark.parametrize("role", sorted(STORED))
def test_screen_privacy_writes_only_the_local_staff_members_own_preference(role, transport):
    home = live_space("d07-privacy-home", MODULE_KEYS)
    away = live_space("d07-privacy-away", MODULE_KEYS)
    actor = (community_member(home, "privacy-member").user if role == "member"
             else staff_account(home, "d07-privacy-actor", role))
    colleague = staff_account(home, "d07-privacy-colleague", "space_manager")
    PresencePreference.objects.create(makerspace=home, account=colleague, hidden_from_screens=True)
    PresencePreference.objects.create(makerspace=away, account=actor, hidden_from_screens=True)
    client = clients_for(actor, home)[transport]
    url = reverse(ROUTE, args=[home.pk])
    change = partial(client.patch, data=HIDDEN, format="json")
    own = PresencePreference.objects.filter(account=actor, makerspace=home)
    audits = AuditLog.objects.filter(actor=actor, action="presence.preference_updated")
    before = list(PresencePreference.objects.order_by("pk").values())

    if role == "member":
        with no_domain_writes(route_name=ROUTE):
            for call in (client.get, change):
                response = call(url)
                # A community member has tenant standing and no staff admission.
                assert answer(response) == (403, "permission_denied"), response.data
        assert list(PresencePreference.objects.order_by("pk").values()) == before
        assert not audits.exists()
        return

    with no_domain_writes(route_name=ROUTE):
        start = client.get(url)
        assert answer(start) == (200, None) and start.data == VISIBLE
        assert start["Cache-Control"] == "private, no-store"
        if transport == "browser":
            for call in (client.get, change):
                foreign, missing = (call(reverse(ROUTE, args=[pk])) for pk in (away.pk, MISSING))
                assert answer(foreign) == answer(missing) == (404, "not_found")
                assert foreign.data == missing.data
    assert list(PresencePreference.objects.order_by("pk").values()) == before

    saved = change(url)
    assert answer(saved) == (200, None) and saved.data == HIDDEN
    row = own.get()
    assert row.hidden_from_screens and not row.hide_on_display
    receipt = audits.get()
    assert (receipt.makerspace_id, receipt.target_id, receipt.meta) == (
        home.pk, str(row.pk), {"hidden_from_screens": {"before": False, "after": True}},
    )
    with no_domain_writes(route_name=ROUTE):
        readback = client.get(url)
        assert answer(readback) == (200, None) and readback.data == HIDDEN
        assert readback["Cache-Control"] == "private, no-store"
    assert list(PresencePreference.objects.exclude(pk=row.pk).order_by("pk").values()) == before

    if transport == "browser":
        Makerspace.objects.filter(pk=home.pk).update(archived_at=timezone.now())
        with no_domain_writes(route_name=ROUTE):
            for call in (client.get, change):
                archived, absent = (call(reverse(ROUTE, args=[pk])) for pk in (home.pk, MISSING))
                assert answer(archived) == answer(absent) == (404, "not_found")
                assert archived.data == absent.data
