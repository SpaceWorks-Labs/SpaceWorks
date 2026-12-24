"""screens-04-r2 F3: whoever may manage smart groups reads the questions a rule can match, by wording."""
import pytest
from django.urls import reverse

from apps.groupings.smart_questions import questions_of
from apps.makerspaces.membership_admission_settings import settings_for
from tests.accounts.account_factories import make_staff
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client

SCHEMA = [{"id": "q_trade", "label": "Your trade", "type": "single_choice", "options": ["wood", "metal"], "required": False},
          {"id": "q_ok", "label": "Agree?", "type": "yes_no", "options": [], "required": False}]


def test_only_questions_a_rule_can_match_are_listed():
    trade = {"id": "q_trade", "label": "Your trade", "options": [{"value": "wood", "label": "wood"}, {"value": "metal", "label": "metal"}]}
    assert questions_of(SCHEMA) == [trade]
    assert questions_of(None) == [] and questions_of({"version": 2}) == []
    second = {"version": 2, "questions": [
        {"id": "a", "label": "Area", "type": "dropdown", "options": [{"id": "n", "label": "North"}]},
        {"id": "h", "label": "Health", "type": "long_text", "sensitive": True}]}
    assert questions_of(second) == [{"id": "a", "label": "Area", "options": [{"value": "n", "label": "North"}]}]


@pytest.mark.django_db
def test_a_member_manager_reads_them_and_other_staff_do_not():
    from apps.accounts import rbac
    from apps.makerspaces.models import MakerspaceMembership, MakerspaceRole
    space, other = live_space("sq-space", MODULE_KEYS), live_space("sq-other", MODULE_KEYS)
    boss = make_staff(space, username="sq-boss")
    policy = settings_for(space)
    policy.application_schema = SCHEMA
    policy.save()
    role = MakerspaceRole.objects.create(makerspace=space, name="Members desk", slug="sq-desk", granted_actions=[rbac.Action.MANAGE_MEMBERS])
    desk = make_staff(space, username="sq-desk")
    MakerspaceMembership.staff_tracks.filter(user=desk).update(assigned_role=role, role="custom")
    path = reverse("admin-smart-questions", args=[space.pk])
    assert [row["id"] for row in authenticated_client(boss).get(path).json()] == ["q_trade"]
    assert [row["label"] for row in authenticated_client(desk).get(path).json()] == ["Your trade"]
    assert authenticated_client(desk).get(reverse("admin-membership-admission", args=[space.pk])).status_code == 403
    assert authenticated_client(make_staff(other, username="sq-away")).get(path).status_code == 404
