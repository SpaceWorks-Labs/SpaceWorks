"""Decision 2335: until an invited guest takes part, staff read only the address the member typed (no database)."""
import re
from pathlib import Path
from types import SimpleNamespace as Row

import pytest

from apps.admin_api import views_guest_passes as desk
from apps.makerspaces import guest_pass_invites as invites, guest_pass_staff_invites as offers
from apps.makerspaces.models import GuestPass, GuestPassInvite, Makerspace

APPS = Path(__file__).resolve().parents[2] / "apps"
#: Files that read passes without showing staff anything about an invited guest.
NOT_SHOWN = {
    "accounts/guest_rows.py": "asks whether a space still holds a live pass before a record goes; no row is shown",
    "admin_api/views_member_privacy_requests.py": "walk-ins this space recorded itself",
    "card_designs/wallet/guest.py": "the holder's own pass, or the code the guest shows",
    "card_designs/wallet/views_guest.py": "the holder's own pass",
    "events/guest_pass_adapter.py": "event passes",
    "events/guest_pass_event_changes.py": "event passes",
    "events/guest_pass_reconcile.py": "event passes only; the hourly sweep gets back a number",
    "events/guest_pass_registration.py": "event passes",
    "events/transfers.py": "event passes",
    "events/views_event_loans_passes.py": "event passes",
    "hardware_requests/guest_liability.py": "guests who borrowed",
    "makerspaces/guest_erasure.py": "an approved erasure ends the walk-in's passes",
    "makerspaces/guest_pass_day.py": "day passes",
    "makerspaces/guest_pass_issue.py": "issuing",
    "makerspaces/guest_pass_lifecycle.py": "changes to one pass",
    "makerspaces/guest_pass_purge.py": "deletion of a space",
    "makerspaces/guest_pass_queries.py": "one guest's own passes",
    "makerspaces/guest_pass_sponsoring.py": "settling an invitation",
    "makerspaces/join_funnel.py": "people who attended",
    "makerspaces/notifications_guest_passes.py": "messages to the holder and the sponsor",
    "makerspaces/space_relation.py": "the signed-in caller's own passes; only that caller learns yes or no",
    "makerspaces/views_guest_passes.py": "the holder and the sponsor",
    "payments/subject_validation.py": "checks a charge",
    "presence/guest_guard.py": "one guest's own passes",
}


def _readers():
    for path in APPS.rglob("*.py"):
        if "migrations" not in path.parts:
            source = path.read_text(encoding="utf-8")
            if re.search(r"\bGuestPass\.objects\b|guest_passes__", source):
                yield path.relative_to(APPS).as_posix(), source


def test_every_place_that_reads_passes_leaves_unknown_guests_out_or_says_why_not():
    found = dict(_readers())
    missing = [name for name, source in found.items() if name not in NOT_SHOWN and "known_to_staff(" not in source]
    assert missing == [], "wrap the query in guest_pass_invites.known_to_staff"
    assert set(NOT_SHOWN) - set(found) == set()


def test_the_rule_is_about_members_invitations_whose_guest_did_nothing():
    sql = str(invites.known_to_staff(GuestPass.objects.all()).query)
    for part in ("issuing_intent", "waiver_accepted_at", "presence_presencesession", "started_at"):
        assert part in sql
    assert "presence_presencesession" in str(invites.unknown_to_staff().query)


@pytest.mark.parametrize("name", ["audit/area_scope.py", "integrations/delivery_views.py", "admin_api/views_email_logs.py",
                                  "data_export/runner.py", "integrations/health_status.py", "maintenance/incidents/views.py"])
def test_audit_mail_exports_and_incident_links_use_the_rule_too(name):
    source = (APPS / name).read_text(encoding="utf-8")
    assert re.search(r"without_unknown_guests\(|without_unknown_mail\(|readable_by_staff\(|known_to_staff\(", source)


def test_staff_cannot_name_an_unknown_guest_by_account_number(monkeypatch):
    class Passes(list):
        def exists(self):
            return bool(self)

    monkeypatch.setattr(invites, "known_to_staff", lambda rows: Passes())
    assert invites.staff_may_use(None) is False and invites.staff_may_use(Row(pk=4)) is False
    monkeypatch.setattr(invites, "known_to_staff", lambda rows: Passes([1]))
    assert invites.staff_may_use(Row(pk=4)) is True
    assert "not staff_may_use(" in (APPS / "hardware_requests/direct_loan_views.py").read_text(encoding="utf-8")


def test_the_sponsors_own_export_leaves_them_out_but_the_guests_own_does_not():
    from apps.data_export import subject_selectors
    source = Path(subject_selectors.__file__).read_text(encoding="utf-8")
    assert "Q(holder_id__in=ids) | Q(pk__in=known_to_staff(" in source


def test_the_analytics_view_leaves_them_out():
    from apps.analytics.catalogue.access_safety import VIEWS
    source = next(view.source for view in VIEWS if view.name == "guest_passes")
    assert "issuing_intent ->> 'operation'" in source and "waiver_accepted_at IS NOT NULL" in source


class Found:
    """A queryset that remembers its conditions and holds nobody."""

    def __init__(self, seen):
        self.seen = seen

    def filter(self, *args, **kwargs):
        self.seen.extend(str(part) for part in args)
        return self

    def distinct(self):
        return self

    def first(self):
        return None


def test_an_unused_invited_pass_is_no_tie_to_the_space(monkeypatch):
    """aud-security-3-r4: staff who are members too invited an address and read from 201 or 202 whether it has an account."""
    asked, seen = [], []
    rows = Row(order_by=lambda: Row(values=lambda column: "HOLDERS STAFF KNOW"))
    monkeypatch.setattr(desk, "known_to_staff", lambda passes: asked.append(passes.model) or rows)
    monkeypatch.setattr(desk.User, "objects", Found(seen))
    monkeypatch.setattr(desk, "narrow_user_queryset", lambda users, *args: users)
    monkeypatch.setattr(desk, "person_by_email", lambda users, email, field: None)
    monkeypatch.setattr(desk, "is_narrowed", lambda *args: False)
    assert desk._resolve_user(Row(pk=1), {"holder_email": "ada@x.test"}, Makerspace(pk=5)) is None
    assert asked == [GuestPass] and "HOLDERS STAFF KNOW" in " ".join(seen)
    assert "guest_passes__makerspace" not in " ".join(seen)


@pytest.mark.parametrize("origin", GuestPassInvite.Origin.values)
def test_staff_take_a_members_invitation_back_and_the_worker_ends_the_pass(monkeypatch, origin):
    queued, saved = [], []
    row = Row(origin=origin, withdrawn_at=None, settled_at="done", invite_key="k",
              save=lambda update_fields: saved.append(set(update_fields)))
    query = Row(select_for_update=lambda **kw: Row(filter=lambda **kw: Row(first=lambda: row)))
    monkeypatch.setattr(offers.transaction, "atomic", lambda: __import__("contextlib").nullcontext())
    monkeypatch.setattr(offers, "require_membership_feature_locked", lambda space, key: space)
    monkeypatch.setattr(offers, "listed", lambda *args: query)
    monkeypatch.setattr(offers, "queue", queued.append)
    monkeypatch.setattr(offers.audit, "record", lambda *args, **kwargs: None)
    assert offers.withdraw(Row(pk=1), Row(pk=5), 3) is True
    assert row.withdrawn_at and saved == [{"withdrawn_at", "settled_at"}]
    by_member = origin == GuestPassInvite.Origin.MEMBER
    assert (queued, row.settled_at) == (([row], None) if by_member else ([], "done"))


def test_an_invitation_takes_a_place_in_the_day_limit_whatever_the_address_is():
    """aud-security-3-r5 F3: counting only passes told a member or staff whether the address has an account."""
    from django.db.models import Q

    passes, invitations = invites.counted_for_limit(Q(makerspace_id=5))
    assert (passes.model, invitations.model) == (GuestPass, GuestPassInvite)
    assert str(passes.query) == str(invites.known_to_staff(GuestPass.objects.filter(Q(makerspace_id=5))).query)
    waiting = str(invitations.query)
    assert "IS NULL" in waiting and "IN (SELECT" in waiting  # no pass at all, or one staff do not know
    assert "withdrawn_at" not in waiting.split("WHERE", 1)[1].split("SELECT", 1)[0]


def test_both_limit_counters_add_the_two_up(monkeypatch):
    from apps.makerspaces import limits_usage, usage_snapshot_grouped

    monkeypatch.setattr(limits_usage, "_local_day_bounds_for", lambda space: (1, 2))
    monkeypatch.setattr(invites, "counted_for_limit", lambda within: (Row(count=lambda: 3), Row(count=lambda: 4)))
    assert limits_usage._guest_passes(Makerspace(pk=5)) == 7
    monkeypatch.setattr(usage_snapshot_grouped, "_today_q", lambda spaces: None)
    monkeypatch.setattr(invites, "counted_for_limit", lambda within: ({5: 3}, {5: 4, 6: 1}))
    monkeypatch.setattr(usage_snapshot_grouped, "_grouped", lambda rows, **_more: rows)
    assert usage_snapshot_grouped._guest_passes([Makerspace(pk=5)]) == {5: 7, 6: 1}


@pytest.mark.parametrize("operation,adding", [("sponsored", 0), ("staff", 1), ("event", 1)])
def test_the_pass_of_an_invitation_does_not_ask_for_a_second_place(monkeypatch, operation, adding):
    from apps.makerspaces import guest_pass_issue as issue

    class Asked(Exception):
        pass

    def quota(space, key, *, adding):
        raise Asked(key, adding)
    monkeypatch.setattr("apps.groupings.eligibility.require", lambda *args: None)
    monkeypatch.setattr(issue, "replay_pass", lambda *args, **kwargs: None)
    monkeypatch.setattr(issue, "_check_guest", lambda *args: None)
    monkeypatch.setattr(issue, "check_quota", quota)
    with pytest.raises(Asked) as caught:
        issue.create_pass(Makerspace(pk=5), Row(pk=2), "sponsored", 1, 2, 3, issuer=Row(pk=1), sponsor=Row(pk=1),
                          policy=Row(), intent={"operation": operation})
    assert caught.value.args == ("guest_passes", adding)


def test_mail_health_reads_only_the_mails_staff_may_see():
    source = (APPS / "integrations/health_status.py").read_text(encoding="utf-8")
    assert source.count("EmailLog.objects") == 1 and "without_unknown_mail(EmailLog.objects" in source
