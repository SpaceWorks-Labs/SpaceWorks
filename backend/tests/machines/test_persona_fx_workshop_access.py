"""persona-fx-workshop F2 and F4: the member's machine access. Database-free: the real functions run on unsaved rows."""

from datetime import datetime, timezone as utc
from types import SimpleNamespace as NS

import pytest

from apps.machines import notifications_machine_access as access, views_member_machine_access as page
from apps.makerspaces.models import Makerspace


def capture(monkeypatch, module):
    sent = []
    monkeypatch.setattr(module, "fanout", lambda **given: sent.append(given) or NS(scheduled=True, failed_counts={}))
    monkeypatch.setattr(module, "local_link", lambda *parts: "/link")
    return sent


def space():
    return Makerspace(pk=1, name="Lab", slug="lab", timezone="Europe/Berlin")


@pytest.mark.parametrize("event", ["granted", "revoked"])
def test_f4_an_access_without_an_end_says_nothing_about_expiry(monkeypatch, event):
    sent = capture(monkeypatch, access)
    monkeypatch.setattr(access, "version", lambda grant: "v")
    grant = NS(pk=1, makerspace=space(), machine_id=None, machine_type_id=3, machine_type=NS(name="Laser"), member=NS(),
               expires_at=None)
    access.notify_access.__wrapped__(grant, event)
    mistake = " Ask the machine's manager if you think this is a mistake." if event == "revoked" else ""
    assert sent[0]["own"]["text"] == f"Your access to Laser was {event}.{mistake}"
    grant.expires_at = datetime(2027, 1, 5, 12, tzinfo=utc.utc)
    access.notify_access.__wrapped__(grant, event)
    # r2 F3: an access that was taken back does not end later.
    expiry = "Expiry: Jan. 5, 2027, 1 p.m. CET."
    assert (expiry in sent[1]["own"]["text"]) is (event == "granted") and sent[1]["own"]["text"].count("Expiry") == (event == "granted")


@pytest.mark.parametrize(("enabled", "archived", "shown"), [(True, None, 5), (False, None, None), (True, "2026-12-01", None)])
def test_f2_a_required_test_is_linked_only_while_it_can_be_taken(monkeypatch, enabled, archived, shown):
    row = NS(pk=9, name="Laser A", required_quiz_id=5, required_quiz=NS(title="Laser safety", archived_at=archived))
    rows = NS(select_related=lambda *_a: NS(order_by=lambda *_b: [row]))
    monkeypatch.setattr(page, "Machine", NS(objects=NS(filter=lambda *_a, **_k: rows)))
    monkeypatch.setattr(page, "membership_feature_on", lambda _space, _key: enabled)
    monkeypatch.setattr(page, "passing_quiz_ids", lambda *_a: NS(filter=lambda **_k: NS(values_list=lambda *_c, **_d: NS(distinct=list))))
    [answer] = page._required_tests(None, space(), {9}, set())
    assert answer["quiz_id"] == shown and answer["passed"] is False


@pytest.mark.parametrize(("tests_on", "archived", "member", "shown"), [
    (True, None, True, 5), (False, None, True, None), (True, "2026-12-01", True, None), (True, None, False, None)])
def test_r2_f2_the_refusal_names_a_test_only_to_a_person_who_can_take_it(monkeypatch, tests_on, archived, member, shown):
    from apps.machines import views_sessions_member as sessions
    quiz = NS(pk=5, title="Laser safety", archived_at=archived)
    machine = NS(pk=9, name="Laser A", makerspace=space(), makerspace_id=1, machine_type_id=3, machine_type=NS(name="Laser"),
                 status="idle", required_quiz=quiz)
    monkeypatch.setattr("apps.makerspaces.membership_features.membership_feature_on", lambda _space, _key: tests_on)
    monkeypatch.setattr("apps.machines.access.is_active_member", lambda _user, _space_id: member)
    monkeypatch.setattr("apps.makerspaces.opening_hours.closing_time", lambda *_a: None)
    monkeypatch.setattr("apps.machines.job_policy.policy_for", lambda *_a: NS(session_max_minutes=60))
    monkeypatch.setattr(sessions, "_member", lambda request: NS(pk=7))
    monkeypatch.setattr(sessions, "_machine", lambda _user, _pk: machine)
    monkeypatch.setattr(sessions, "_may_instruct", lambda *_a: False)
    monkeypatch.setattr(sessions.billing, "billing_active", lambda _space: False)
    monkeypatch.setattr(sessions, "refusal", lambda *_a: {"code": "machine_quiz_required", "detail": "Pass the required test."})
    monkeypatch.setattr(sessions, "MachineSession", NS(objects=NS(filter=lambda **_k: NS(first=lambda: None))))
    answer = sessions.MemberSessionPreviewView().get(NS(), 9).data["refusal"]
    assert answer["quiz_id"] == shown and answer["quiz_title"] == ("Laser safety" if shown else None)
    assert ("cannot be taken right now" in answer["detail"]) is (shown is None)


def test_r2_f3_the_time_census_case_holds_without_a_database(monkeypatch):
    """The census runs this case through the savepoint wrapper, which needs PostgreSQL; the clock rule itself does not."""
    from tests.census.round11_r22b_07_census_D04 import _A, _expiry_exercise
    case = NS(name="new-york-day", now=datetime(2026, 12, 25, 12, tzinfo=utc.utc),
              bounds=(datetime(2026, 12, 25, 5, tzinfo=utc.utc), datetime(2026, 12, 26, 5, tzinfo=utc.utc)))
    exercise = _expiry_exercise(_A, "notify_access", ("version",), "granted", open_ended=("was granted.",))
    exercise(access.notify_access.__wrapped__, case, monkeypatch)
