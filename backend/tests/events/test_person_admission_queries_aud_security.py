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


@pytest.mark.parametrize("door", ["registrable", "proposable"])
def test_naming_one_person_never_reads_the_whole_audience(monkeypatch, door):
    """backend-B24 r2 F11: the audience question is asked about that one id, however many people are eligible."""
    from apps.accounts.models import User
    from apps.events import organization_audience

    asked = []

    def eligible(_scope, queryset=None):
        asked.append(queryset)
        return User.objects.none()

    monkeypatch.setattr(organization_audience, "eligible_event_accounts", eligible)
    monkeypatch.setattr(person_admission, "eligible_accounts", eligible)
    monkeypatch.setattr(person_admission, "_get", lambda _event, member_id, _others=None: member_id)
    event = _event()
    if door == "registrable":
        event.registration_audience = organization_audience.AUDIENCE
        assert person_admission.registrable_account(event, 99) == 99
    else:
        monkeypatch.setattr("apps.events.models_collaborators.EventCollaborator.objects",
                            mock.Mock(filter=lambda **_: mock.Mock(values_list=lambda *_, **__: [])))
        event.organizers = mock.Mock()
        assert person_admission.proposable_account(event, 99) == 99
    (queryset,) = asked
    assert '"id" = 99' in str(queryset.query)


def test_a_proposal_reaches_the_accepted_co_hosts_and_nothing_else(monkeypatch):
    """backend-B24 r2 F3: the person's membership belongs to the co-host, so that space is bound for the lookup."""
    from apps.accounts.models import User
    from apps.tenant_rls.context import current, tenant_context

    seen, asked = [], []
    monkeypatch.setattr(person_admission, "eligible_accounts", lambda *_: User.objects.none())
    monkeypatch.setattr(person_admission, "_get", lambda *_: seen.append(current().scope) or "person")
    monkeypatch.setattr("apps.events.models_collaborators.EventCollaborator.objects", mock.Mock(
        filter=lambda **values: asked.append(values) or mock.Mock(values_list=lambda *_, **__: [8, 9])))
    event = _event()
    event.organizers = mock.Mock()
    with tenant_context(7):
        assert person_admission.proposable_account(event, 99) == "person"
        assert current().scope == {7}
    assert seen == [{7, 8, 9}]
    assert asked == [{"event_id": 31, "status": "accepted"}]


def test_only_the_persons_own_steps_share_their_contact():
    """R6: neither a registration nor a crew place made by staff opens the account's own email and phone."""
    from apps.organizations.audience import active_accounts

    asked = []

    class Accounts:
        def filter(self, rule, **_named):
            asked.append(str(active_accounts().filter(rule).query))
            return SimpleNamespace(exists=lambda: False)

    with mock.patch.object(person_admission, "active_accounts", Accounts):
        assert person_admission.shares_contact(_event(), SimpleNamespace(pk=3)) is False
    sql, = asked
    assert "events_eventregistration" not in sql and sql.count("EXISTS") == 4
    assert '"origin" = signup' in sql and '"origin" = self' in sql
