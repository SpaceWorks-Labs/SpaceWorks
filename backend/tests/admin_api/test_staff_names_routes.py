"""Decision 2375 through the real routes: the audit log and a minor's consents. Needs PostgreSQL."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.audit import services as audit
from apps.makerspaces import minors
from apps.makerspaces.models import GuardianConsent
from tests.admin_api.test_member_scope_b15 import World, _minor
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)
HIDDEN = "A colleague"


def _entries(client, world, **params):
    body = client.get(reverse("admin-audit-logs"), {"makerspace": world.space.pk, **params}).json()
    return {(row["actor"], row["actor_display"]) for row in body["results"] if row["action"] == "makerspace.features_updated"}


def test_a_limited_lead_reads_the_entry_without_the_name():
    world = World("names-audit")
    # A unit-limited reader is shown only entries about their own members (960, 2204); one about the space is not.
    audit.record(world.boss, "makerspace.features_updated", makerspace=world.space, target=world.space)
    lead, boss = authenticated_client(world.lead), authenticated_client(world.boss)
    assert _entries(lead, world) == set()
    audit.record(world.boss, "makerspace.features_updated", makerspace=world.space, target=world.near)
    named = {(world.boss.pk, world.boss.get_full_name() or world.boss.username)}
    assert _entries(boss, world) == named == _entries(boss, world, actor=world.boss.pk)
    assert _entries(lead, world) == {(None, HIDDEN)}
    assert _entries(lead, world, actor=world.boss.pk) == set()


def test_a_limited_lead_reads_a_consent_without_the_recorder():
    world = World("names-consent")
    minors.publish_terms(world.boss, world.space, "I consent.", "v1")
    child = _minor(world, world.near)
    minors.sign_consent(world.boss, child, "Guardian", accepted=True, method=GuardianConsent.Method.STAFF_RECORDED,
                        now=timezone.now() - timedelta(days=1))
    url = world.url("admin-minor-consent-record", profile_id=child.pk)
    row = authenticated_client(world.lead).get(url).json()[0]
    assert (row["signer"], row["recorded_by_name"]) == ("Guardian", HIDDEN)
    assert authenticated_client(world.boss).get(url).json()[0]["recorded_by_name"] not in ("", HIDDEN)


def test_a_full_manager_and_a_superadmin_find_who_did_it_and_a_limited_lead_does_not():
    world = World("names-find")
    root = User.objects.create_superuser(username="names-find-root", email="root@example.test", password="x")
    audit.record(world.boss, "makerspace.features_updated", makerspace=world.space, target=world.space)
    feed, people = world.url("admin-activity"), world.url("admin-activity-people")
    log = reverse("admin-audit-logs")

    def finds(reader):
        client = authenticated_client(reader)
        def rows(url, **params):
            return [row["id"] for row in client.get(url, params).json()["results"]]
        return [bool(rows(log, makerspace=world.space.pk, actor=world.boss.pk)),
                bool(rows(log, makerspace=world.space.pk, person="names-find-boss")),
                bool(rows(feed, actor=world.boss.pk)),
                world.boss.pk in rows(people, q="names-find-boss")]
    assert finds(world.boss) == [True] * 4
    assert finds(root) == [True] * 4
    assert finds(world.lead) == [False] * 4
