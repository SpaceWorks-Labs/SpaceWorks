"""Every sentence of the dump catalogue that promises a removal has a rule that does it.

A field with the one answer "reset" or "drop" is always emptied (`sanitize_record`). A field with two answers depends on
the row, so it must appear in one of the tables below, and each table is run here against the real code.
"""
import re
from importlib import import_module
from types import SimpleNamespace

import pytest
from django.apps import apps

from apps.tenant_migration.tenant_dump_catalog import FIELD_POLICIES
from apps.tenant_migration.tenant_dump_model_catalog import FIRST_PARTY_MODEL_RULES
from apps.tenant_migration.tenant_dump_raw import sanitize_record
from apps.tenant_migration.tenant_dump_source_projection import _close_conditional_rows, _source_row_allowed
from apps.tenant_migration.tenant_dump_stub_content import BLANKED
from apps.tenant_migration.tenant_dump_types import AuthorityDisposition as D, AuthorityField, ModelDisposition
from apps.tenant_migration.tenant_dump_user_rows import apply_user_closure
from tests.tenant_migration.dump_row_helpers import mark, raw_row
from tests.tenant_migration.test_dump_target_rules import BY_TARGET_RULE

MIXED = {edge for edge, rule in FIELD_POLICIES.items() if isinstance(rule, AuthorityField) and len(rule.dispositions) > 1
         and FIRST_PARTY_MODEL_RULES[edge[0]].disposition is ModelDisposition.PROJECT}
# Every made-up row of a person who stays whole has the id 1, every row of a person who travels as a stub the id 2.
OF_A_PERSON = {
    "accounts.User": "id", "makerspaces.MakerspaceMembership": "user_id", "makerspaces.MemberProfile": "membership_id",
    "makerspaces.MemberProject": "profile_id", "makerspaces.ProfileTimelineEntry": "profile_id",
    "makerspaces.PublicHandle": "user_id", "makerspaces.MembershipRequest": "user_id",
    "makerspaces.MemberCard": "membership_id", "id_programmes.IdProgrammeCard": "user_id",
    "events.EventIdCard": "person_id", "card_designs.CardPhotoRequest": "event_card_id",
    "member_answers.MemberAnswer": "membership_id", "forms_quiz.QuizAttempt": "membership_id",
    "events.AdmissionStageReviewer": "reviewer_id", "events.EventCrewMember": "member_id"}
STAFF_TRACK = {("makerspaces.MakerspaceMembership", name) for name in ("role", "assigned_role", "receives_notifications")}
WHOLE_ROW = {"apiclients.ApiKeyRequest", "integrations.NotificationDestination", "integrations.DestinationCategoryScope",
             "integrations.DestinationMachineScope", "integrations.DestinationMachineTypeScope"}
REQUEST_STATE = ("makerspaces.MembershipRequest", "state")
# Sentences that the code cannot follow as they stand. They wait for an answer; nothing may join them quietly.
UNDECIDED = {
    **{("makerspaces.InvitationRequest", name): "An invitation request names no account, so nobody can tell whose it is."
       for name in ("name", "email", "phone", "message")},
    ("makerspaces.MakerspaceMembership", "track"): "A revoked staff row of a stub keeps its track, as history."}
BY_PERSON = {edge for edge in MIXED if edge[0] in OF_A_PERSON} - STAFF_TRACK - BY_TARGET_RULE - set(UNDECIDED)
# Words of a removal in a rule that only keeps: the part that goes is another field or table, or is named here.
REMOVAL = re.compile(r"stub|full[- ]user|\bresets?\b|\bdrop|(?:not|never) travel|never do\b|(?:do|does) not\b|blank|clear"
                     r"|remov|fresh consent|only carried", re.I)
MAIL_SWITCH = "makerspaces.Makerspace.staff_notifications_enabled"
KEPT_WITH_SUCH_WORDS = {
    "A refund entitlement travels with the ledger it explains; approving one still needs live target authority, and an "
    "online refund cannot reach a provider whose handles were reset.": "payments.Refund.external_refund_id",
    "Authored history is retained; target publication and disclosures require fresh consent.": "test_dump_page_disclosures.test_page_disclosures",
    "Authored presentation with explicit disclosure resets.": "test_dump_page_disclosures.test_page_disclosures",
    "Curated presentation travels behind reset page release.": "events.EventPage.released",
    "Curated schedule intent travels behind the reset page release.": "events.EventPage.released",
    "Curated section intent travels behind the reset page release.": "events.EventPage.released",
    "Editorial intent travels behind reset release.": "bookings.BookingResourcePage.released",
    "Historical bookkeeping of the request; open requests are dropped on import.": "test_rows_that_stay_behind",
    "Only carried tenant staff digest preferences travel; delivery credentials do not.": "test_staff_choices",
    "Only carried tenant staff preferences travel; endpoints and channel credentials never do.": "test_staff_choices",
    "Tenant-authored reminder wording remains bounded by reset target delivery policy.": MAIL_SWITCH,
    "Tenant-authored wording remains bounded by reset target delivery policy.": MAIL_SWITCH,
    "The numbering counter and billing presentation travel with issued documents; mail permissions do not.":
        "payments.MakerspaceBillingSettings.max_reminders"}


def _two_people():
    rows = {"events.EventRegistration": ()}
    for label, holder in OF_A_PERSON.items():
        marks = {field.attname: mark(field) for field in apps.get_model(label)._meta.concrete_fields}
        rows[label] = tuple({**marks, "id": person, holder: person} for person in (1, 2))
    closure = SimpleNamespace(stubbed_user_ids={2}, included=(), refused=(),
                              stubbed=({"emitted_user_pk": 2, "user_ref": "ref"},))
    return rows, apply_user_closure(rows, closure)


def test_every_conditional_promise_has_a_rule():
    assert MIXED == (BY_TARGET_RULE | BY_PERSON | STAFF_TRACK | set(UNDECIDED) | {REQUEST_STATE}
                     | {edge for edge in MIXED if edge[0] in WHOLE_ROW})
    assert {label for label, _name in BY_PERSON} == set(OF_A_PERSON) - {"makerspaces.MakerspaceMembership"}


@pytest.mark.parametrize("label,name", sorted(BY_PERSON))
def test_a_stub_loses_what_the_catalogue_says_and_a_whole_person_keeps_it(label, name):
    before, after = _two_people()
    column = apps.get_model(label)._meta.get_field(name).attname
    marked = {row["id"]: row[column] for row in before[label]}
    kept = {row["id"]: row[column] for row in after[label]}
    assert kept[1] == marked[1]
    if (label, name) != ("accounts.User", "id"):  # the empty account keeps its number, which other rows name
        assert 2 not in kept or kept[2] != marked[2]


def test_a_member_card_is_left_as_the_app_itself_leaves_a_redacted_one():
    from apps.makerspaces.member_card_services import _REDACTED

    assert BLANKED["makerspaces.MemberCard"] == _REDACTED


def test_an_event_card_without_an_account_belongs_to_the_person_who_registered():
    card = {"id": 7, "person_id": None, "registration_id": 5, "printed_name": "Asha", "photo_object_key": "face.png"}
    rows = {"events.EventRegistration": ({"id": 5, "member_id": 2},), "events.EventIdCard": (card,)}
    (left,) = apply_user_closure(rows, SimpleNamespace(stubbed_user_ids={2}))["events.EventIdCard"]
    assert (left["printed_name"], left["photo_object_key"]) == ("", "")


@pytest.mark.parametrize("label,name", sorted(STAFF_TRACK))
def test_only_a_staff_row_keeps_its_role(label, name):
    field = apps.get_model(label)._meta.get_field(name)
    row = raw_row(label, **{field.attname: False if name == "receives_notifications" else 9})
    assert sanitize_record(field.model, row).values[field.column] != row[field.attname]
    assert sanitize_record(field.model, {**row, "_staff_account": True}).values[field.column] == row[field.attname]


def test_rows_that_stay_behind():
    assert not _source_row_allowed("apiclients.ApiKeyRequest", {"status": "pending"}, 1, None)
    assert not _source_row_allowed("integrations.NotificationDestination", {"channel": "slack"}, 1, None)
    for state in ("requested", "invited", "changes_requested", "awaiting_vouches", "accepted_awaiting_form", "held"):
        assert not _source_row_allowed(REQUEST_STATE[0], {"state": state}, 1, None)
    scopes = WHOLE_ROW - {"apiclients.ApiKeyRequest", "integrations.NotificationDestination"}
    rows = {"integrations.NotificationDestination": ({"id": 1},),
            **{label: ({"id": 1, "destination_id": 1}, {"id": 2, "destination_id": 2}) for label in scopes}}
    _close_conditional_rows(rows)
    assert {label: [row["id"] for row in rows[label]] for label in scopes} == {label: [1] for label in scopes}


@pytest.mark.django_db
def test_staff_choices():
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration.tenant_dump_staff import prepare_staff_rows

    space = Makerspace.objects.create(name="Choices", slug="dump-choices")
    role = space.roles.exclude(slug="member").filter(is_protected=True).first()
    labels = ("notifications.MemberNotificationPreference", "notifications.NotificationPreference")
    rows = prepare_staff_rows(
        {"makerspaces.MakerspaceMembership": ({"id": 1, "user_id": 1, "track": "staff", "assigned_role_id": role.pk},
                                              {"id": 2, "user_id": 2, "track": "community"}),
         **{label: ({"user_id": 1}, {"user_id": 2}) for label in labels}}, space.pk, using="default")
    assert {label: rows[label] for label in labels} == {label: ({"user_id": 1},) for label in labels}


def test_a_rule_that_only_keeps_does_not_speak_of_a_removal_that_nobody_does():
    found = {rule.reason for rule in FIELD_POLICIES.values()
             if isinstance(rule, AuthorityField) and rule.dispositions == (D.PRESERVE,) and REMOVAL.search(rule.reason)}
    assert found == set(KEPT_WITH_SUCH_WORDS)
    for proof in KEPT_WITH_SUCH_WORDS.values():
        module, _, test = proof.rpartition(".")
        if test.startswith("test_"):
            assert callable(getattr(import_module(f"tests.tenant_migration.{module or __name__.rpartition('.')[2]}"), test))
        else:
            label, _, name = proof.rpartition(".")
            assert D.PRESERVE not in FIELD_POLICIES[(label, name)].dispositions
