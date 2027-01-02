"""aud-security P2-F2: emailed codes never move staff authority out of an account with a second factor."""

from types import SimpleNamespace
from unittest import mock

import pytest
from django.apps import apps

from apps.accounts import account_merge_authority as authority, merge_registry
from apps.accounts.staff_identity import has_staff_role
from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership, ModuleSettingsGrant
from apps.organizations.models import Organization, OrganizationMembership
from tests.accounts.merge_helpers import (  # noqa: F401 -- fixtures
    client_for, confirm, converted, keys_and_clean_cache, make_membership, outbox, person, proved_by_codes,
    proved_by_factor, space,
)
from tests.accounts.mfa_helpers import enrolled


def test_every_authority_reference_is_a_real_classified_column():
    for (label, column), condition in authority.AUTHORITY.items():
        model = apps.get_model(label)
        field = next(field for field in model._meta.concrete_fields if field.attname == column)
        assert merge_registry.disposition_for(label, field.name) != merge_registry.KEEP_ON_SHELL
        str(model._base_manager.filter(condition).query)  # the condition names real fields


@pytest.mark.parametrize("method,factor,expected", [
    ("email_codes", True, True), ("email_codes", False, False), ("credentials", True, False)])
def test_only_unproven_second_factors_withhold_authority(method, factor, expected):
    with (mock.patch("apps.accounts.account_merge_preview.has_factor", return_value=factor),
          mock.patch.object(authority, "new_factor", return_value=False)):
        assert authority.withheld(SimpleNamespace(method=method), SimpleNamespace(pk=1)) is expected


def _staffed(slug):
    host, club = space(f"{slug}-host"), space(f"{slug}-club")
    survivor, source = person(f"{slug}-survivor"), converted(f"{slug}-source", makerspace=host)
    make_membership(source, club)
    ModuleSettingsGrant.objects.create(makerspace=host, module="events", grantee=source, granted_by=source)
    organization = Organization.objects.create(name=slug, slug=slug)
    OrganizationMembership.objects.create(organization=organization, user=source, governance_actions=["manage_members"])
    _row, secret = enrolled(source)
    return host, club, survivor, source, secret


def _authority_of(user):
    return (has_staff_role(user), ModuleSettingsGrant.objects.filter(grantee=user, revoked_at__isnull=True).exists(),
            OrganizationMembership.objects.filter(user=user, status="active").exists())


@pytest.mark.django_db
def test_emailed_codes_move_member_data_but_no_staff_authority(outbox):
    host, club, survivor, source, _secret = _staffed("mw-codes")
    client = client_for(survivor)
    preview, done = confirm(client, proved_by_codes(client, outbox, survivor, source.email, source.username))
    diff = preview.data["privilege_diff"]
    assert diff["authority_withheld"] is True and diff["roles_gained"] == [] and not preview.data["grace_opens"]
    assert [row["makerspace"]["id"] for row in diff["roles_withheld"]] == [host.pk]
    assert done.status_code == 200, done.data
    assert done.data["roles_gained"] == [] and done.data["grace_opened"] is False
    assert MakerspaceMembership.objects.filter(user=survivor, makerspace=club, status="active").exists()
    assert _authority_of(survivor) == (False, False, False)
    left = MakerspaceMembership.staff_tracks.get(user=source, makerspace=host)
    assert left.status == "revoked"
    assert not ModuleSettingsGrant.objects.filter(grantee=source, revoked_at__isnull=True).exists()


@pytest.mark.django_db
def test_the_proven_second_factor_moves_staff_authority(outbox):
    _host, _club, survivor, source, secret = _staffed("mw-factor")
    client = client_for(survivor)
    preview, done = confirm(client, proved_by_factor(client, source, secret))
    assert preview.data["privilege_diff"]["authority_withheld"] is False
    assert done.status_code == 200, done.data
    assert _authority_of(survivor) == (True, True, True)


@pytest.mark.django_db
def test_each_affected_space_and_the_accepted_proof_are_audited(outbox):
    """aud-security P2-F22 and P2-F23."""
    host, club, survivor, source, secret = _staffed("mw-audit")
    client = client_for(survivor)
    intent = proved_by_factor(client, source, secret)
    proved = AuditLog.objects.get(action="account.merge_proved")
    assert proved.meta["method"] == "credentials" and proved.actor_id == survivor.pk
    _preview, done = confirm(client, intent)
    entries = {row.makerspace_id: row.meta for row in AuditLog.objects.filter(action="membership.account_merged")}
    assert set(entries) == {host.pk, club.pk}
    assert entries[host.pk]["source_id"] == source.pk
    assert entries[host.pk]["record_types"] == ["makerspaces.MakerspaceMembership", "makerspaces.ModuleSettingsGrant"]
    assert entries[club.pk]["record_id"] == str(done.data["record_id"])
