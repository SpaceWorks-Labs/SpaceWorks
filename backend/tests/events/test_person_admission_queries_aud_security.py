"""aud-security P2-F1, without a database: the admission rule names the host space, the event and accepted co-hosts only."""
from types import SimpleNamespace
from unittest import mock

import pytest
from django.http import Http404

from apps.events import person_admission


def _event(series_id=None):
    return SimpleNamespace(pk=31, makerspace_id=7, series_id=series_id, registration_audience="accounts")


def test_known_people_are_tied_to_the_host_space_and_this_event():
    from apps.organizations.audience import active_accounts

    sql = str(active_accounts().filter(person_admission._known(_event(series_id=5)), pk=3).query)
    for table in ("makerspaces_makerspacemembership", "events_eventregistration", "events_eventcrewmember",
                  "events_eventroleassignment", "events_eventstaffgrant"):
        assert table in sql
    assert '"makerspace_id" IN (7)' in sql and sql.count("EXISTS") == 5


@pytest.mark.parametrize("resolve", [person_admission.registrable_account, person_admission.crew_account])
def test_an_unlisted_account_is_a_plain_404(resolve):
    accounts = mock.Mock()
    accounts.filter.return_value.first.return_value = None
    with mock.patch.object(person_admission, "active_accounts", return_value=accounts), pytest.raises(Http404) as refused:
        resolve(_event(), 99)
    assert "User" not in str(refused.value)
