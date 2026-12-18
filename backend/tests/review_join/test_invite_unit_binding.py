"""SECURITY-REVIEW-JOIN F-6: an invite link's preset unit is not authoritative.

Groupings: 'the invitation wins over the applicant's own choice'. Units: `resolve_join_unit` lets the applicant's own
`unit_code` override the link's unit, so an invitation minted for unit A (handed out by A's unit-scoped lead) lets the
holder land in unit B, outside that lead's scope. The link's unit must win (test FAILS: unit B is returned).
"""
import pytest

from apps.makerspaces import membership_join_units as units
from apps.makerspaces.membership_invite_links import create_link
from apps.makerspaces.models_member_units import MemberUnit
from tests.makerspaces.test_membership_j1 import manager, space, user

pytestmark = pytest.mark.django_db


def test_invite_unit_beats_the_applicants_unit_code():
    makerspace = space("rj-invite-units")
    makerspace.enabled_features = sorted(set(makerspace.enabled_features) | {"membership.units", "membership.admission_tools"})
    makerspace.save(update_fields=["enabled_features", "updated_at"])
    boss = manager(makerspace, "rj-invite-boss")
    a = MemberUnit.objects.create(makerspace=makerspace, code="AAA", slug="aaa", name="A", path="/AAA/")
    b = MemberUnit.objects.create(makerspace=makerspace, code="BBB", slug="bbb", name="B", path="/BBB/")
    _link, code = create_link(boss, makerspace, unit_id=a.pk)
    chosen = units.resolve_join_unit(makerspace, user("rj-applicant"), None, unit_code=b.code, invite_code=code)
    assert chosen is not None and chosen.pk == a.pk, chosen
