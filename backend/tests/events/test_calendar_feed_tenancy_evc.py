"""EVT-CITE: tenancy of `member-event-calendar-feed` DELETE (revoking the member's own event-calendar feed link).

The home control (rule 1215): a member of space A who owns a feed there revokes it with 204, so the route does answer a
real own object with a non-404, and
the foreign and the missing space both answer 403 `permission_denied` (not a 404, but identical: no existence oracle). Then a member who belongs only to space B, aiming at A's id, gets exactly what a
missing makerspace id gets: the same status and the same body, and A's feed is untouched.
"""
import pytest
from django.urls import reverse

from apps.events.models import MemberCalendarFeed
from tests.events.checkin_helpers import client_for, make_member, make_space

pytestmark = pytest.mark.django_db


def _issue(space, member):
    response = client_for(member).post(reverse("member-event-calendar-feed", kwargs={"makerspace_id": space.pk}),
                                       {"confirm_bearer_risk": True}, format="json")
    assert response.status_code == 200, response.data
    return MemberCalendarFeed.objects.get(membership__user=member, membership__makerspace=space)


def test_a_foreign_space_answers_a_revoke_exactly_like_a_missing_space_and_the_home_revoke_is_204():
    home, other = make_space("evc-feed-home"), make_space("evc-feed-other")
    owner, outsider = make_member(home, "evc-feed-owner"), make_member(other, "evc-feed-outsider")
    feed = _issue(home, owner)
    foreign = client_for(outsider).delete(reverse("member-event-calendar-feed", kwargs={"makerspace_id": home.pk}))
    missing = client_for(outsider).delete(reverse("member-event-calendar-feed", kwargs={"makerspace_id": home.pk + 1000000}))
    assert foreign.status_code == missing.status_code == 403, (foreign.data, missing.data)
    assert foreign.data["code"] == "permission_denied"
    assert foreign.data == missing.data
    feed.refresh_from_db()
    assert feed.revoked_at is None
    mine = client_for(owner).delete(reverse("member-event-calendar-feed", kwargs={"makerspace_id": home.pk}))
    assert mine.status_code == 204
    feed.refresh_from_db()
    assert feed.revoked_at is not None
