"""Who holds an archived row after two accounts were merged (backend-B16-r2 F3), without a database."""
import json
import re
from importlib import import_module

import pytest
from django.apps import apps

from apps.backup.space_restore_merges import MergeFollow
from apps.backup.space_restore_plan import KEPT_LIVE, SpaceArchive, file_name, restorable_labels
from apps.backup.space_restore_ties import PRESENTATION, TIED, TIES
from apps.backup.space_restore_users import user_fk_names
from tests.backup.migration_guards import before_insert_guards

GUARDS = import_module("apps.backup.migrations._space_restore_member_guards")
SHELL, PERSON, OTHER = 11, 12, 13


@pytest.fixture
def follow(tmp_path, monkeypatch):
    def make(**tables):
        (tmp_path / "tenant").mkdir()
        (tmp_path / "manifest.json").write_text(json.dumps({"scope": "makerspace", "makerspace_id": 1}))
        for label, rows in tables.items():
            stored = [{"pk": pk, "fields": fields} for pk, fields in rows.items()]
            (tmp_path / "tenant" / file_name(label.replace("__", "."))).write_text(json.dumps(stored))
        merges = MergeFollow(SpaceArchive(tmp_path))
        monkeypatch.setattr(merges, "survivor", lambda user: PERSON if user == SHELL else user)
        return merges
    return make


def _person(merges, label, name, pk):
    row = next(row for row in merges.archive.rows(label) if row["pk"] == pk)
    source = row["fields"][name]
    return merges.resolve(apps.get_model(label), name, row["fields"], source, merges.survivor(source), pk)


def test_history_that_stays_on_the_merged_account_stays_there(follow):
    merges = follow()
    label, name = next((label, name) for label in restorable_labels() for name in user_fk_names(apps.get_model(label))
                       if (label, name) not in TIED and _rule(label, name) == "keep_on_shell")
    assert merges.resolve(apps.get_model(label), name, {name: SHELL}, SHELL, PERSON, 1) == SHELL
    assert merges.kept_on_shell == merges.followed == 0


def _rule(label, name):
    from apps.accounts.merge_registry import disposition_for
    return disposition_for(label, name)


def test_a_certificate_stays_with_its_registration(follow):
    """Both were registered: the merged account keeps its registration, so also its certificate."""
    merges = follow(
        events__EventRegistration={1: {"event": 5, "member": SHELL}, 2: {"event": 5, "member": PERSON},
                                   3: {"event": 6, "member": SHELL}, 4: {"event": 5, "member": OTHER}},
        events__EventAttendanceCertificate={
            1: {"registration": 1, "recipient_member": SHELL}, 2: {"registration": 2, "recipient_member": PERSON},
            3: {"registration": 3, "recipient_member": SHELL}, 4: {"registration": 4, "recipient_member": OTHER}})
    for pk, expected in {1: SHELL, 2: PERSON, 3: PERSON, 4: OTHER}.items():
        assert _person(merges, "events.EventRegistration", "member", pk) == expected
        assert _person(merges, "events.EventAttendanceCertificate", "recipient_member", pk) == expected


def test_one_taken_place_keeps_everything_tied_to_it_together(follow):
    """The person applied without registering; the merged account registered, applied and led a team."""
    merges = follow(
        events__EventRegistration={1: {"event": 5, "member": SHELL}},
        events__HackathonApplication={1: {"event": 5, "member": SHELL, "registration": 1},
                                      2: {"event": 5, "member": PERSON, "registration": None}},
        events__HackathonTeam={1: {"event": 5, "leader": SHELL}},
        events__HackathonTeamMember={1: {"event": 5, "team": 1, "application": 1, "member": SHELL}})
    assert {_person(merges, *node, 1) for node in (
        ("events.EventRegistration", "member"), ("events.HackathonApplication", "member"),
        ("events.HackathonTeam", "leader"), ("events.HackathonTeamMember", "member"))} == {SHELL}
    assert _person(merges, "events.HackathonApplication", "member", 2) == PERSON


def test_a_backup_made_after_the_merge_is_made_whole_again(follow):
    """The merge left the certificate on the shell and moved its registration: the guard wants one person."""
    merges = follow(events__EventRegistration={1: {"event": 5, "member": PERSON}},
                    events__EventAttendanceCertificate={1: {"registration": 1, "recipient_member": SHELL}})
    assert _person(merges, "events.EventRegistration", "member", 1) == PERSON
    assert _person(merges, "events.EventAttendanceCertificate", "recipient_member", 1) == PERSON


def test_history_alone_stays_and_a_two_step_tie_is_followed(follow):
    merges = follow(
        event_reimbursements__GrantRequest={1: {"event": 5, "member": SHELL, "registration": None, "application": None}},
        event_reimbursements__GrantAward={1: {"request": 1}},
        event_reimbursements__ReimbursementClaim={1: {"event": 5, "award": 1, "member": SHELL}})
    assert _person(merges, "event_reimbursements.GrantRequest", "member", 1) == SHELL
    assert _person(merges, "event_reimbursements.ReimbursementClaim", "member", 1) == SHELL


def test_a_membership_never_waits_for_a_badge_choice(follow):
    merges = follow(
        makerspaces__MakerspaceMembership={1: {"makerspace": 1, "user": SHELL, "track": "community"}},
        events__EventMemberPresentation={
            1: {"event": 5, "member": SHELL, "selected_membership": 1, "selected_profile": 1, "public_card_consent": True},
            2: {"event": 5, "member": PERSON, "selected_membership": None}})
    assert _person(merges, "makerspaces.MakerspaceMembership", "user", 1) == PERSON
    assert _person(merges, PRESENTATION, "member", 1) == SHELL
    row = merges.archive.rows(PRESENTATION)[0]["fields"]
    assert row["selected_membership"] is row["selected_profile"] is None and row["public_card_consent"] is False


def test_walk_every_person_a_guard_compares_with_another_row_is_tied():
    models = {apps.get_model(label)._meta.db_table: apps.get_model(label) for label in (*restorable_labels(), *KEPT_LIVE)}
    compared = set()
    for (table, _function), body in before_insert_guards().items():
        for name in user_fk_names(models[table]) if table in models else ():
            other = r"(?:\w+\.)?(?:subject_member|member_id|owner_member_id|user_id|owner_id)"
            if re.search(rf"(?<![\w.]){other}\s*=\s*NEW\.{name}_id\b|NEW\.{name}_id IS DISTINCT FROM {other}\b", body):
                compared.add((models[table]._meta.label, name))
    # Both sides of a finance attachment are history that never moves.
    assert compared - {("payments.FinanceAttachment", "owner_member"), (PRESENTATION, "member")} == set(TIES)


def test_the_keys_of_every_tie_lead_to_the_row_it_names():
    for (label, name), parents in TIES.items():
        assert apps.get_model(label)._meta.get_field(name).related_model._meta.label == "accounts.User"
        for path, parent_label, parent_name in parents:
            model = apps.get_model(label)
            for key in path:
                model = model._meta.get_field(key).related_model
            assert model._meta.label == parent_label and parent_name in user_fk_names(model)


def test_a_merged_account_passes_the_member_check_only_for_the_space_being_restored():
    assert "account_kind='member'" not in GUARDS.GUARDS
    assert "space::text = current_setting('app.space_restore_makerspace_id', true)" in GUARDS.MEMBER_IDENTITY
    refusals = re.compile(r"RAISE EXCEPTION '([^']+)'")
    assert refusals.findall(GUARDS.FORWARD) == refusals.findall(GUARDS.REVERSE)
    assert GUARDS.REVERSE.count("space_restore_member_identity") == 1  # only the DROP
    assert GUARDS.REVERSE.count("account_kind='member'") == GUARDS.GUARDS.count("space_restore_member_identity(") == 24
    tables = {apps.get_model(label)._meta.db_table for label in (*restorable_labels(), *KEPT_LIVE)}
    asking = {function for (table, function), body in before_insert_guards().items()
              if table in tables and "account_kind" in body}
    assert not asking, f"these guards refuse a merged account during a restore: {sorted(asking)}"


@pytest.mark.django_db(transaction=True)
def test_two_certified_registrations_of_one_person_come_back_after_a_merge(tmp_path):
    from django.conf import settings

    from apps.backup import storage
    from apps.encryption.preparation import prepare_tenants
    from apps.events.models import Event, EventAttendanceCertificate, EventRegistration
    from tests.backup.space_restore_helpers import build_space_archive, make_user, seed_space
    from tests.backup.test_person_projection import _merge, _restore
    from tests.encryption.conftest import enabled_encryption

    with enabled_encryption():
        survivor, shell = make_user("twice-survivor"), make_user("twice-shell")
        space, _request = seed_space("twice-space", survivor)
        event = Event.objects.get(makerspace=space)
        with prepare_tenants((space.pk,)):
            second = EventRegistration.objects.create(event=event, name="Second", email="second@example.test",
                                                      phone="+15550003333", member=shell)
        first = EventRegistration.objects.get(event=event, member=survivor)
        for registration in (first, second):
            EventAttendanceCertificate.objects.create(
                registration=registration, event=event, recipient_member=registration.member, revision=1,
                recipient_name="Person", event_title=event.title, event_starts_at=event.starts_at,
                event_ends_at=event.ends_at, issuer_name=space.name, object_key=f"events/{registration.pk}.pdf")
            # The archive captures each certificate file, so both exist in the private bucket.
            storage.client().put_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME,
                                        Key=f"events/{registration.pk}.pdf", Body=b"%PDF-1.4 certificate")
        archive = build_space_archive(space, tmp_path / "archive")
        _merge(shell, survivor)
        _restore(space, archive)

        for registration, owner in ((first, survivor), (second, shell)):
            assert EventRegistration.objects.get(pk=registration.pk).member_id == owner.pk
            assert EventAttendanceCertificate.objects.get(registration=registration).recipient_member_id == owner.pk
