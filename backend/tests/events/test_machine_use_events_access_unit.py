"""Who the member's machine-use event picker answers. No database: every read is a stub."""
from types import SimpleNamespace
from unittest import mock

import pytest
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.events import views_machine_use as views

SPACE = SimpleNamespace(pk=7)


def _ask(monkeypatch, *, member, staff):
    memberships = mock.Mock()
    memberships.filter.return_value.exists.return_value = member
    monkeypatch.setattr(views.MakerspaceMembership, "objects", memberships)
    monkeypatch.setattr(views, "servable_queryset", lambda rows: rows)
    monkeypatch.setattr(views, "get_object_or_404", lambda rows, pk: SPACE)
    monkeypatch.setattr(views, "require_member_account", lambda user: None)
    monkeypatch.setattr(views, "has_staff_standing", lambda user, pk: staff and pk == SPACE.pk, raising=False)
    monkeypatch.setattr(views, "supervised_events", lambda user, space, machine_id: [
        SimpleNamespace(pk=44, title="Laser night", starts_at=None, ends_at=None)])
    monkeypatch.setattr(views, "eligible_events", lambda user, space: [])
    request = APIRequestFactory().get("/", {"machine_id": 3})
    force_authenticate(request, SimpleNamespace(pk=1, is_authenticated=True, is_active=True))
    return views.MemberMachineUseEventsView.as_view()(request, makerspace_id=SPACE.pk)


@pytest.mark.parametrize("member, staff", [(True, False), (False, True)])
def test_members_and_staff_of_the_space_are_answered(monkeypatch, member, staff):
    """Staff who are not members may open a supervised session, so its event picker answers them too."""
    answer = _ask(monkeypatch, member=member, staff=staff)
    assert answer.status_code == 200 and [row["id"] for row in answer.data] == [44]


def test_a_stranger_gets_not_found(monkeypatch):
    assert _ask(monkeypatch, member=False, staff=False).status_code == 404
