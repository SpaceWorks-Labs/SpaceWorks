"""backend-B21 F2, F7 and suspicion 5: a person's own export is complete, and holds nobody else."""

import re
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.utils import timezone

from apps.data_export import subject_left_out as left_out
from apps.data_export.datasets import DATASET_SPECS, DATASETS
from apps.data_export.subject_archive import HOLDER_PRIVATE, project_subject_row
from apps.data_export.subject_people_roles import PARTS
from apps.data_export.subject_person_paths import OWN_ROWS, PATHS, PRIVACY_WINDOW, REACHED_THROUGH, own_value
from apps.data_export.subject_private_columns import AUTHORED, PRIVATE_COLUMNS
from apps.data_export.subject_runtime import RUNTIME_FIELDS, runtime_record
from apps.data_export.subject_selectors import SUBJECT_PATHS
from apps.data_export.types import Fidelity
from apps.events.hackathons.review_models import ApplicationDecision
from apps.integrations.models_contract import NotificationEnvelope
from apps.machines.models import MachineServiceRequest
from apps.maintenance.incidents.models import Incident
from apps.makerspaces.models_minors import GuardianConsent, MinorProfile
from apps.makerspaces.models_lost_found import LostFoundItem

ME, OTHER = 7, 8


def _dataset(label):
    return next(row for row in DATASETS.values() if row.model == label and row.fidelity is Fidelity.PORTABLE)


def _lands_on_a_person(label, path):
    model = apps.get_model(label)
    for step in path.split("__"):
        model = model._meta.get_field(step).related_model
    return model._meta.label == "accounts.User"


def test_every_model_with_a_person_in_it_is_exported_or_says_why_not():
    found = left_out.problems()
    assert not found, "\n".join(found)


def test_the_guard_notices_a_new_model_a_second_column_and_a_stale_reason(monkeypatch):
    links = left_out.person_links()
    changed = {label: set(columns) for label, columns in links.items() if label != "accounts.UserMFA"}
    changed["sample.NewDiary"], changed["sample.StaffLog"] = {"writer"}, {"created_by"}
    changed["shop.ShopOrder"].add("refunded_by")
    monkeypatch.setattr(left_out, "person_links", lambda: changed)
    assert left_out.problems() == [
        "sample.NewDiary (writer): give it a path, a role or a reason",
        "sample.StaffLog (created_by): give it a path, a role or a reason",
        "shop.ShopOrder (refunded_by): give it a path, a role or a reason",
        "accounts.UserMFA.user: decided, but no person is in it"]


def test_the_guard_notices_a_dropped_path_of_an_exported_model(monkeypatch):
    paths = tuple(path for path in SUBJECT_PATHS["maintenance.Incident"] if path != "reporter")
    monkeypatch.setitem(SUBJECT_PATHS, "maintenance.Incident", paths)
    assert left_out.problems() == ["maintenance.Incident (reporter): give it a path, a role or a reason"]


def test_the_guard_notices_a_model_that_only_hangs_off_somebodys_row(monkeypatch):
    # The shape of a new model whose one link is the application of a person.
    decided = {link: why for link, why in left_out.NOT_FOLLOWED.items() if link[0] != "events.AdmissionStageAssignment"}
    monkeypatch.setattr(left_out, "NOT_FOLLOWED", decided)
    monkeypatch.setattr(left_out, "person_links", _without("events.AdmissionStageAssignment"))
    assert left_out.problems() == ["events.AdmissionStageAssignment (application): give it a path, a role or a reason"]


def _without(label):
    links = left_out.person_links()
    links.pop(label)
    return lambda: links


def test_the_guard_notices_new_free_text(monkeypatch):
    words = left_out.READABLE_TEXT
    monkeypatch.setattr(left_out, "READABLE_TEXT", {**words, "payments.Donation": words["payments.Donation"] - {"donor_note"}})
    assert left_out.problems() == [
        "payments.Donation.donor_note: new free text. Say whether it can name others or is a staff note"]


@pytest.mark.parametrize("label", sorted(PATHS))
def test_each_path_ends_at_the_person_and_has_a_dataset(label):
    assert label in DATASET_SPECS and set(PATHS[label]) <= set(SUBJECT_PATHS[label])
    assert all(_lands_on_a_person(label, path) for path in PATHS[label])


def test_own_rows_name_real_columns_and_are_in_no_other_part():
    for label, spec in OWN_ROWS.items():
        columns = {field.attname for field in apps.get_model(label)._meta.concrete_fields}
        assert set(spec.fields) - columns == ({"opened_by"} if label == PRIVACY_WINDOW else set()), label
        assert not spec.makerspace or "__" in spec.makerspace or f"{spec.makerspace}_id" in columns, label
        assert all(_lands_on_a_person(label, path) for path in spec.paths), label
        assert label not in {*SUBJECT_PATHS, *RUNTIME_FIELDS, *REACHED_THROUGH}, label


@pytest.mark.parametrize("label", sorted(PARTS))
def test_each_part_starts_at_a_person_and_names_exported_columns(label):
    copied = {column.sources[0] for column in _dataset(label).columns}
    for path, names in PARTS[label].items():
        assert _lands_on_a_person(label, path) and path in SUBJECT_PATHS[label]
        assert set(names.split()) <= copied, (path, set(names.split()) - copied)


def test_left_out_columns_exist_and_no_key_is_copied():
    looks_secret = re.compile(r"(?<!daily_)digest|secret|token|fingerprint(?!_version)|(object|staging|verification|dedup|idempotency)_key$|sha256")
    for label in {*SUBJECT_PATHS, *REACHED_THROUGH, *PRIVATE_COLUMNS} - set(RUNTIME_FIELDS):
        fields = {field.name for field in apps.get_model(label)._meta.concrete_fields}
        hidden = set(" ".join(PRIVATE_COLUMNS.get(label, {}).values()).split())
        copied = {column.sources[0] for column in _dataset(label).columns} - hidden - HOLDER_PRIVATE.get(label, set())
        assert not {name for name in copied if looks_secret.search(name)}, label
        assert hidden <= fields, (label, hidden - fields)
    for label, spec in OWN_ROWS.items():
        assert not {name for name in spec.fields if looks_secret.search(name)}, label


def test_the_file_says_what_it_leaves_out_and_why():
    report = left_out.left_out_report()
    assert all(row["why"] and row["kinds"] for row in report["records"])
    assert any("accounts.UserMFA" in row["kinds"] for row in report["records"])
    assert any("shop.ShopStockMovement" in row["kinds"] for row in report["records"])  # staff work is named too
    assert "role" in report["people"]
    withheld = {(row["kind"], name) for row in report["fields"] for name in row["fields"]}
    assert {("integrations.NotificationEnvelope", "message_body"), ("integrations.MessagingDelivery", "context"),
            ("makerspaces.MinorProfile", "guardian_name")} <= withheld
    assert {"kind": "makerspaces.MembershipRecord", "fields": ["staff_notes"]}.items() <= next(
        row for row in report["fields"] if row["kind"] == "makerspaces.MembershipRecord").items()


def _incident(**people):
    row = Incident(pk=1, makerspace_id=4, kind="injury", title="Cut finger", description="Ben slipped",
                   location="Wood shop", involved_note="Ben Ode", resolution_note="Staff: careless", **people)
    return project_subject_row(_dataset("maintenance.Incident"), row, ME)


def test_a_sponsor_learns_only_that_something_happened():
    data = _incident(involved_user_id=OTHER, sponsor_user_id=ME)
    assert data["kind"] == "injury" and "occurred_at" in data
    assert not {"Cut finger", "Ben slipped", "Wood shop", "Ben Ode", "Staff: careless", OTHER} & set(data.values())


def test_the_person_involved_learns_that_it_was_recorded_not_what_the_reporter_wrote():
    data = _incident(involved_user_id=ME, reporter_id=OTHER, sponsor_user_id=OTHER)
    assert data["kind"] == "injury" and "severity" in data and "status" in data and "occurred_at" in data
    assert not {"Cut finger", "Ben slipped", "Wood shop", "Ben Ode", "Staff: careless", OTHER} & set(data.values())


def test_the_reporter_gets_their_own_words_and_nobody_elses():
    data = _incident(involved_user_id=OTHER, reporter_id=ME)
    assert data["title"] == "Cut finger" and data["description"] == "Ben slipped"
    assert not {"Ben Ode", "Staff: careless", OTHER} & set(data.values())


def test_a_guardian_gets_what_they_signed_and_the_child_only_that_there_is_a_guardian():
    child = MinorProfile(pk=3, makerspace_id=4, user_id=OTHER, guardian_user_id=ME, guardian_name="Gale Guardian",
                         guardian_email="gale@example.test", guardian_phone="555", date_of_birth="2015-01-02")
    consent = GuardianConsent(pk=5, makerspace_id=4, profile=child, guardian_user_id=ME, signed_name="Gale Guardian",
                              method="guardian_account", terms_version="v1", recorded_by_id=OTHER)
    own = {"Gale Guardian", "gale@example.test", "555"}
    theirs = project_subject_row(_dataset("makerspaces.MinorProfile"), child, ME)
    signed = project_subject_row(_dataset("makerspaces.GuardianConsent"), consent, ME)
    assert own <= set(theirs.values()) and signed["signed_name"] == "Gale Guardian"
    assert not {"2015-01-02", OTHER} & {*theirs.values(), *signed.values()}
    childs = project_subject_row(_dataset("makerspaces.MinorProfile"), child, OTHER)
    childs_consent = project_subject_row(_dataset("makerspaces.GuardianConsent"), consent, OTHER)
    assert childs["guardian_recorded"] is True and childs["guardian_user_id"] == "guardian"
    assert childs["date_of_birth"] == "2015-01-02" and childs_consent["terms_version"] == "v1"
    assert not {*own, ME} & {*childs.values(), *childs_consent.values()}


@pytest.mark.parametrize(("collector", "sees_name"), [(ME, True), (OTHER, False)])
def test_a_job_collected_by_somebody_else_does_not_name_them(collector, sees_name):
    row = MachineServiceRequest(pk=1, makerspace_id=4, member_id=ME, title="Bracket", collected_by_id=collector,
                                collected_by_name="Casey Collector")
    data = project_subject_row(_dataset("machines.MachineServiceRequest"), row, ME)
    assert data["title"] == "Bracket" and ("Casey Collector" in data.values()) is sees_name
    assert (OTHER in data.values()) is False
    row.member_id, row.collected_by_id = OTHER, ME
    part = project_subject_row(_dataset("machines.MachineServiceRequest"), row, ME)
    assert "Casey Collector" in part.values() and not {"Bracket", OTHER} & set(part.values())


@pytest.mark.parametrize(("audience", "source", "stored", "copied"), [
    ("requester", "bookings.lifecycle", "", True), ("staff", "bookings.lifecycle", "", False),
    ("new", "bookings.lifecycle", "", False), ("member", "membership.lifecycle", "", True),
    ("member", "events.grant_staff", "", False), ("member", "bookings.grant_alert", "", False),
    ("member", "bookings.outcome", "", False), ("requester", "bookings.outcome", "", True),
    ("member", "retired.source", "", False),  # an older row nobody can tell: the text stays out
    ("requester", "retired.source", "recipient", True), ("member", "membership.lifecycle", "staff", False)])
def test_a_staff_members_file_names_the_message_but_not_its_text(audience, source, stored, copied):
    label = "integrations.NotificationEnvelope"
    row = NotificationEnvelope(pk=1, makerspace_id=4, recipient_id=ME, feature="bookings", event="requested",
                               audience=audience, source_kind=source, written_for=stored,
                               message_body="Bea Booker asked for the wood shop")
    data = runtime_record(label, row, {ME})
    assert data["event"] == "requested" and ("message_body" in data) is copied


def test_a_window_on_the_whole_space_is_listed_without_a_reason_that_can_name_others():
    grant = SimpleNamespace(subject_id=None, reason="Checking what Bea wrote", opened_at="then")
    assert own_value(PRIVACY_WINDOW, grant, "opened_by") == "platform staff"
    assert own_value(PRIVACY_WINDOW, grant, "opened_at") == "then"
    assert "Bea" not in own_value(PRIVACY_WINDOW, grant, "reason")
    grant.subject_id = ME
    assert own_value(PRIVACY_WINDOW, grant, "reason") == "Checking what Bea wrote"


def test_words_that_belong_to_one_person_name_a_real_link_and_real_columns():
    for label, groups in AUTHORED.items():
        fields = {field.name for field in apps.get_model(label)._meta.concrete_fields}
        for whose, (_reason, names) in groups.items():
            assert _lands_on_a_person(label, whose) and set(names.split()) <= fields, label


def test_an_unsent_decision_is_not_given_away():
    row = ApplicationDecision(pk=1, batch_id=2, application_id=3, outcome="reject", reason_code="capacity")
    data = project_subject_row(_dataset("events.ApplicationDecision"), row, ME)
    assert not {"reject", "capacity"} & set(data.values())
    row.sent_at = timezone.now()
    assert "reject" in project_subject_row(_dataset("events.ApplicationDecision"), row, ME).values()


@pytest.mark.parametrize(("asked", "collected", "sees_note", "sees_name"), [
    (ME, OTHER, True, False), (OTHER, ME, False, True), (ME, ME, True, True)])
def test_a_lost_item_shows_each_person_only_their_own_part(asked, collected, sees_note, sees_name):
    row = LostFoundItem(pk=1, makerspace_id=4, description="Blue bag", details="Holds a passport",
                        claim_requested_by_id=asked, claim_note="Red tag inside", claimed_by_id=collected,
                        claimed_by_name="Collected by name", disposal_note="Binned")
    values = set(project_subject_row(_dataset("makerspaces.LostFoundItem"), row, ME).values())
    assert "Blue bag" in values and not {"Holds a passport", "Binned", OTHER} & values
    assert ("Red tag inside" in values) is sees_note
    assert ("Collected by name" in values) is sees_name


def test_a_removed_module_does_not_stop_the_export(monkeypatch):
    from apps.data_export import subject_person_paths as paths
    monkeypatch.setattr(paths, "OWN_ROWS", {"gone.Model": paths.OwnRows(("user",), ("id",))})
    monkeypatch.setattr("apps.accounts.staff_identity.actor_ids_for", lambda user: {ME})
    assert list(paths.own_rows(SimpleNamespace(pk=ME), 4)) == []
