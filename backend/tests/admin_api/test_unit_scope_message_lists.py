"""unit-scope-2 F6 (decision 2252): who gets the space's messages is read narrowed and never changed by a lead."""
import pytest
from django.urls import reverse

from apps.integrations.models_recipients import NotificationRecipient, NotificationRecipientKind
from apps.makerspaces.models import MakerspaceMembership
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_space
from tests.unit_scope_helpers import confine, member_of, refused, units

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def world():
    space = make_space("us2-lists")
    space.enabled_modules = sorted({*(space.enabled_modules or []), "membership", "notifications"})
    space.save(update_fields=["enabled_modules"])
    people = {name: staff_account(space, f"lists-{name}") for name in ("boss", "lead", "in", "out")}
    inside, outside = units(space)
    for name, unit in (("lead", inside), ("in", inside), ("out", outside)):
        confine(space, people[name], unit)
    return space, people, inside, outside


def _url(name, space, **kwargs):
    return reverse(name, kwargs={"makerspace_id": space.pk, **kwargs})


def _row(space, user):
    return MakerspaceMembership.staff_tracks.get(makerspace=space, user=user)


def test_message_recipients_are_narrowed_and_not_changed(world):
    space, people, *_ = world
    lead, boss = authenticated_client(people["lead"]), authenticated_client(people["boss"])
    url = _url("admin-notification-recipients", space)
    rows = {row["id"] for row in lead.get(url).json()}
    assert rows == {_row(space, people[name]).pk for name in ("lead", "in")}
    assert len(boss.get(url).json()) == 4
    assert refused(lead.patch(url, {"recipients": []}, format="json"))
    assert not refused(boss.patch(url, {"recipients": []}, format="json"))


def test_recipient_rules_hide_other_units_people_and_say_they_are_read_only(world):
    space, people, inside, outside = world
    near, far = member_of(space, "rule-near", inside).user, member_of(space, "rule-far", outside).user
    for user in (near, far):
        NotificationRecipient.objects.create(makerspace=space, feature="hardware_requests", event="accepted",
                                             kind=NotificationRecipientKind.USER, user=user)
    lead, boss = authenticated_client(people["lead"]), authenticated_client(people["boss"])
    url = _url("admin-notification-recipient-rules", space)
    seen, everything = lead.get(url).json(), boss.get(url).json()
    assert (seen["can_edit"], everything["can_edit"]) == (False, True)
    assert [row["user_id"] for row in seen["rules"]] == [near.pk]
    assert sum(marker["count"] for marker in seen["managed_policy_markers"]) == 1
    assert far.username not in str(seen) and people["out"].username not in str(seen)
    assert len(everything["rules"]) == 2
    assert refused(lead.put(url, {"feature": "hardware_requests", "event": "accepted", "rules": []}, format="json"))
    assert NotificationRecipient.objects.filter(makerspace=space).count() == 2


def test_staff_limits_are_read_only_inside_the_unit(world):
    space, people, *_ = world
    lead, boss = authenticated_client(people["lead"]), authenticated_client(people["boss"])
    for name in ("admin-staff-unit-scope", "admin-staff-grouping-scope"):
        url = lambda who: _url(name, space, membership_id=_row(space, people[who]).pk)
        if boss.get(url("out")).status_code != 200:
            continue  # groupings are off in this space; the unit route is on
        assert lead.get(url("in")).status_code == 200
        assert lead.get(url("out")).status_code == lead.get(url("boss")).status_code == 404
    unit = _url("admin-staff-unit-scope", space, membership_id=_row(space, people["in"]).pk)
    assert lead.put(unit, {"unit_id": None}, format="json").status_code == 403
