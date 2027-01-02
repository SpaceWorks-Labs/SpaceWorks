"""Actual scheduled-source and serializer flag policies across their full vocabulary."""
from datetime import timedelta

import pytest
from django.db import connection
from django.utils import timezone

from tests.census.round4_readers_census_D13 import PROJECTION_READERS, family_cases
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]
CASES = family_cases(PROJECTION_READERS, features=True)


@pytest.mark.parametrize('path,function,upstream', CASES,
                         ids=[f + '>' + key for _, f, key in CASES])
def test_scheduled_source_and_event_flags_read_live_features(path, function, upstream):
    assert connection.get_autocommit() and not connection.in_atomic_block
    key = upstream.removeprefix('feature:')
    space = world('d13-live-feature-projection', {'events'} if function.startswith('Event') else set(), features={key})
    event = None
    retained = ()
    if function.startswith('Event'):
        from apps.events.models import Event
        start = timezone.now() + timedelta(days=1)
        event = Event.objects.create(makerspace=space, title='D13 flags', starts_at=start,
                                     ends_at=start + timedelta(hours=1))
        retained = (Event.objects.filter(pk=event.pk),)

    def call():
        space.refresh_from_db()
        if event is None:
            from apps.makerspaces.scheduled_scope import source_configured
            return source_configured(space, key)
        from apps.events.serializers_event_details import EventAdminSerializer
        event.makerspace = space
        # A fresh serializer per phase is a new response. Never carry a flag cache
        # across settings changes and accidentally test an obsolete response.
        return EventAdminSerializer(context={})._feature_enabled(event, key)

    reader_cycle(space, upstream, call, expected_on=True, expected_off=False,
                 readers={(path, function)}, retained=retained)
