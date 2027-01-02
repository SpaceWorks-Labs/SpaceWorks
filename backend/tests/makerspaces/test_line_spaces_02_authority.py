"""Regressions for module purge, staff authority and member-facing names."""
from datetime import timedelta
from unittest.mock import Mock

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts import rbac
from apps.accounts.rbac_actions import Action
from apps.audit.models import AuditLog
from apps.events import event_authority, services_staff_grants
from apps.makerspaces import settings_authority_effective
from apps.makerspaces.models import GuestPass, Makerspace, MembershipErasureRequest
from apps.makerspaces.models_settings_authority import ModuleSettingsGrant
from apps.makerspaces.module_install import install_module, uninstall_module
from apps.makerspaces.module_purge import purge_module
from apps.makerspaces.scheduled_scope import source_configured
from apps.makerspaces.settings_authority_registry import MODULE_MANAGER_ACTIONS
from apps.operations.models import StockTransfer, StockTransferLine
from tests.events.collab_helpers import client_for
from tests.events.staff_grant_helpers import grant_fixture
from tests.fixed_roles.helpers import staff_account
from tests.makerspaces.l4_helpers import features_on, member
from tests.makerspaces.test_guest_pass_api import _on as enable_guest_passes
from tests.makerspaces.test_module_purge import superadmin
from tests.return_helpers import authenticated_client, make_product, make_space, make_user


@pytest.mark.django_db(transaction=True)
def test_stock_transfer_module_purge_keeps_counterpart_owned_transfer_and_line():
    purged = make_space("transfer-purged")
    counterpart = make_space("transfer-counterpart")
    owned = StockTransfer.objects.create(makerspace=purged, source_makerspace=purged,
                                        destination_makerspace=counterpart)
    retained = StockTransfer.objects.create(makerspace=counterpart, source_makerspace=counterpart,
                                           destination_makerspace=purged)
    retained_line = StockTransferLine.objects.create(
        transfer=retained, product=make_product(counterpart), quantity=1,
    )

    actor = superadmin("transfer-purge-admin")
    uninstall_module(purged, "stock_transfers", actor)  # only a switched-off module is purged
    purge_module(purged, "stock_transfers", actor)

    assert not StockTransfer.objects.filter(pk=owned.pk).exists()
    assert StockTransfer.objects.filter(pk=retained.pk, destination_makerspace=purged).exists()
    assert StockTransferLine.objects.filter(pk=retained_line.pk, transfer=retained).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("has_name", [True, False])
def test_guest_and_sponsor_see_names_without_exposing_logins(has_name):
    space = make_space("named-guest")
    install_module(space, "membership")
    enable_guest_passes(space)
    guest_name = "Ada Guest" if has_name else ""
    sponsor_name = "Ash Sponsor" if has_name else ""
    sponsor = member("named-sponsor", space, display_name=sponsor_name)
    guest = make_user("private-guest-login", display_name=guest_name, access_status="active")
    manager = staff_account(space, "guest-roster-manager", "space_manager")
    now = timezone.now()
    GuestPass.objects.create(
        makerspace=space, holder=guest, sponsor=sponsor.user, sponsor_membership=sponsor,
        kind="sponsored", status="active", valid_from=now, valid_until=now + timedelta(hours=1), pass_date=now.date(),
    )

    hosted = authenticated_client(sponsor.user).get(reverse("member-sponsored-guests", args=[space.pk]))
    assert hosted.status_code == 200, hosted.data
    assert hosted.json()[0]["guest_name"] == (guest_name or "p***@e.com")  # decision 2278: never a blank row
    assert guest.username not in hosted.content.decode()

    held = authenticated_client(guest).get(reverse("member-guest-passes", args=[space.pk]))
    assert held.status_code == 200, held.data
    assert held.json()["passes"][0]["sponsor_name"] == sponsor_name
    assert sponsor.user.username not in held.content.decode()

    roster = authenticated_client(manager).get(reverse("admin-guest-passes", args=[space.pk]))
    assert roster.status_code == 200, roster.data
    assert roster.json()["results"][0]["holder_name"] == (guest_name or guest.username)
    assert roster.json()["results"][0]["sponsor_name"] == (sponsor_name or sponsor.user.username)


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["space_manager", "shop_manager", "machine_manager"])
def test_effective_settings_reuses_tenant_authority_for_all_keys(role, monkeypatch):
    space = make_space(f"effective-{role}")
    actor = staff_account(space, "settings-reader", role)
    target = {"shop_manager": "shop", "machine_manager": "machines"}.get(role)
    grant = ModuleSettingsGrant.objects.create(makerspace=space, module=target, grantee=actor) if target else None
    permission_check = Mock(wraps=rbac.can)
    covers_all = Mock(return_value=True)
    monkeypatch.setattr(rbac, "can", permission_check)
    monkeypatch.setattr(settings_authority_effective, "machine_scope_covers_all", covers_all)

    modules = settings_authority_effective.effective(actor, space)["modules"]

    if role == "space_manager":
        assert permission_check.call_count == 1
        assert {row["module"] for row in modules} == set(MODULE_MANAGER_ACTIONS)
        assert all(key["via"] == "space_manager" for row in modules for key in row["keys"])
        covers_all.assert_not_called()
    else:
        row, = modules
        assert row["module"] == target and row["grant_id"] == grant.pk
        assert any(key["editable"] for key in row["keys"])
        assert {call.args[1] for call in permission_check.call_args_list} == {
            Action.MANAGE_MAKERSPACE, *MODULE_MANAGER_ACTIONS.values(),
        }
        assert permission_check.call_count == 1 + len(MODULE_MANAGER_ACTIONS)
        if role == "machine_manager":
            covers_all.assert_called_once_with(actor, space)
        else:
            covers_all.assert_not_called()


@pytest.mark.django_db
def test_revoking_a_redeemed_event_invite_refuses_and_leaves_grant_and_audit_intact():
    _, manager, user, event, old_grant = grant_fixture(slug="revoke-redeemed-invite")
    old_grant.delete()
    invite, token = services_staff_grants.create_invite(event, actor=manager, permissions=["check_in"])
    services_staff_grants.redeem_invite(token, actor=user)
    url = reverse("admin-event-staff-invite-revoke", args=[invite.pk])

    response = client_for(manager).post(url, {}, format="json")

    assert response.status_code == 400 and response.data["code"] == "invite_already_redeemed"
    invite.refresh_from_db()
    assert invite.redeemed_at is not None and invite.revoked_at is None
    assert not AuditLog.objects.filter(action="event.staff_grant_invite_revoked").exists()
    assert event_authority.can(user, event, "check_in")


def test_scheduled_machine_service_honours_the_legacy_module_key():
    assert source_configured(Makerspace(enabled_modules=["printing"]), "machine_service") is True
    assert source_configured(Makerspace(enabled_modules=[]), "machine_service") is False


@pytest.mark.django_db
def test_erasure_requester_can_read_the_staff_decision_note():
    space = make_space("erasure-own-decision")
    install_module(space, "membership")
    features_on(space, "erasure")
    membership = member("erasure-own-decision", space)
    MembershipErasureRequest.objects.create(
        makerspace=space, membership=membership, status="rejected", decision_note="Open loan first",
    )

    response = authenticated_client(membership.user).get(reverse("member-erasure-requests", args=[space.pk]))

    assert response.status_code == 200, response.data
    row, = response.data
    assert row["decision_note"] == "Open loan first"
    assert set(row) == {"id", "status", "member_note", "decision_note", "created_at", "decided_at"}
