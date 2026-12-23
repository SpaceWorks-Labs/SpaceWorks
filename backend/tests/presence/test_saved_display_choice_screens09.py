"""screens-09 F4: a check-in that says nothing about the display keeps the person's own choice."""

from datetime import timedelta

import pytest
from django.http import QueryDict
from django.utils import timezone

from apps.presence import services
from apps.presence.models import PresencePreference, PresenceSession
from apps.presence.serializers import PresenceStartSerializer
from tests.return_helpers import make_space, make_user


@pytest.mark.parametrize("data", [{"duration_minutes": 60}, QueryDict("duration_minutes=60")])
def test_an_unsent_choice_is_not_read_as_show_me(data):
    serializer = PresenceStartSerializer(data=data)
    assert serializer.is_valid(), serializer.errors
    assert "hide_on_display" not in serializer.validated_data


def test_a_sent_choice_still_arrives():
    serializer = PresenceStartSerializer(data=QueryDict("duration_minutes=60&hide_on_display=false"))
    assert serializer.is_valid(), serializer.errors
    assert serializer.validated_data["hide_on_display"] is False


def _person(slug):
    space = make_space(slug)
    space.enabled_modules = sorted({*space.enabled_modules, "presence"})
    space.save(update_fields=["enabled_modules"])
    return space, make_user(f"{slug}-person", access_status="active")


@pytest.mark.django_db
def test_the_saved_choice_survives_a_check_in_that_does_not_mention_it():
    space, user = _person("keep-choice")
    PresencePreference.objects.create(makerspace=space, account=user, hide_on_display=True)
    row = services._create(user, space, None, 60, actor=user, status="guest")
    assert row.hide_on_display is True
    assert PresencePreference.objects.get(account=user, makerspace=space).hide_on_display is True


@pytest.mark.django_db
def test_a_running_hidden_visit_stays_hidden_when_it_is_replaced():
    """A claim visitor's choice lives only on the visit, so the next check-in must carry it."""
    space, user = _person("keep-visit")
    now = timezone.now()
    PresenceSession.objects.create(makerspace=space, account=user, member=user, status="guest",
                                   hide_on_display=True, started_at=now, expires_at=now + timedelta(hours=1))
    assert services._create(user, space, None, 120, actor=user, status="guest").hide_on_display is True
    assert services._create(user, space, None, 60, actor=user, status="guest", hide_on_display=False).hide_on_display is False
