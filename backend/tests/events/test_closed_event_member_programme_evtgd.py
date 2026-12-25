"""EVT-GAP-D: the member-side programme commands on a CLOSED event (cancelled or completed).

The live proofs are the cx11a_a2/a3/a4 route tests. Each wrapper below runs the SAME test body, with its exact owner
effect, audit row, receipt, switch-off and foreign-actor assertions, against a world whose event was created
`cancelled` or `completed` (the event factory is patched everywhere it is bound). Whatever the original asserts about
the success path therefore must hold on a closed event too, or this fails. Decided contract (decision 1172): the
existing programme rows remain actionable under their own gates. New help requests require an open event.
"""
import sys
from contextlib import ExitStack

import pytest
from django.test import Client
from django.urls import Resolver404, resolve

from tests.events import checkin_helpers
from tests.events import test_application_member_routes_cx11a_a3 as application
from tests.events import test_asset_commands_cx11a_a4 as assets
from tests.events import test_contribution_member_routes_cx11a_a3 as contribution
from tests.events import test_contribution_staff_routes_cx11a_a3 as staff_config
from tests.events import test_gallery_routes_cx11a_a2 as gallery
from tests.events import test_mentoring_routes_cx11a_a2 as mentoring
from tests.events import test_peoples_choice_routes_cx11a_a2 as choice
from tests.events import test_prize_member_routes_cx11a_a2 as prize
from tests.events import test_shift_member_routes_cx11a_a3 as shift
from tests.events import test_sponsor_routes_cx11a_a2 as sponsor
from tests.events import test_submission_commands_cx11a_a4 as submission
from tests.events import test_submission_money_saved_cx11a_a4 as money
from tests.events import test_team_routes_cx11a_a3 as team

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
CLOSED = ["cancelled", "completed"]
credential_keys = application.credential_keys  # autouse: the application test needs its credential keys


@pytest.fixture
def prize_pii(transactional_db, settings):
    """The prize world needs real key custody; the autouse original must NOT be imported (it would prepare every test)."""
    from tests.encryption.conftest import enabled_encryption
    with enabled_encryption(), ExitStack() as preparation:
        settings.ACCOUNT_SAVED_DETAILS_ENABLED = True
        settings.ACCOUNT_PII_KEY_BROKER = "local"
        settings.ACCOUNT_PII_MASTER_KEY = settings.PII_MASTER_KEY
        settings.ACCOUNT_PII_MASTER_KEY_PREVIOUS = ""
        yield preparation


@pytest.fixture(params=CLOSED)
def closed(request, monkeypatch):
    original = checkin_helpers.make_event

    def make_closed(space, *args, **values):
        values.pop("status", None)
        return original(space, *args, status=request.param, **values)

    for module in list(sys.modules.values()):
        if getattr(module, "__name__", "").startswith("tests.") and getattr(module, "make_event", None) is original:
            monkeypatch.setattr(module, "make_event", make_closed)
    return request.param


@pytest.fixture
def hits(monkeypatch):
    """Every (VERB, url name) the borrowed test body sends over HTTP, so a wrapper proves it drove the route it claims."""
    seen = set()
    real = Client.request

    def spy(self, **request):
        try:
            seen.add((request["REQUEST_METHOD"], resolve(request["PATH_INFO"]).url_name))
        except Resolver404:
            pass
        return real(self, **request)

    monkeypatch.setattr(Client, "request", spy)
    return seen


def reached(seen, *routes):
    missing = [route for route in routes if route not in seen]
    assert not missing, f"the closed-event run never sent {missing}; it sent {sorted(seen)}"


M = "events-programme-member-"
A = "events-programme-admin-"
ROUTES = {
    "application": {"withdraw": [("POST", M + "application-withdraw")],
                    "date-review": [("POST", M + "application-date-review")]},
    "role": {"withdraw": [("POST", M + "role-application-withdraw")],
             "date-review": [("POST", M + "role-application-date-review")],
             "decline": [("POST", M + "role-application-decline")]},
    "shift": {"signup-withdraw": [("POST", M + "shift-signup-withdraw")],
              "signup-check-in": [("POST", M + "shift-signup-check-in")],
              "signup-check-out": [("POST", M + "shift-signup-check-out")]},
    "team": {"create": [("POST", M + "teams-list")], "edit": [("PATCH", M + "teams-detail")],
             "join-request": [("POST", M + "teams-join-request")],
             "accept": [("POST", M + "teams-accept")],
             "decline-request": [("POST", M + "team-decline-request")],
             "remove-member": [("POST", M + "team-remove-member")],
             "comments-post": [("POST", M + "team-comments")],
             "finder-me-patch": [("PATCH", M + "team-finder-me")]},
    "gallery": {"grant": [("POST", M + "gallery-consent-grant")],
                "withdraw": [("POST", M + "gallery-consent-withdraw")]},
    "help": {"help-collection:post": [("POST", M + "help-collection")],
             "help-comments:post": [("POST", M + "help-comments")],
             "help-cancel": [("POST", M + "help-cancel")], "help-reopen": [("POST", M + "help-reopen")],
             "office-hours-booking-create": [("POST", M + "office-hours-booking-create")],
             "office-hours-booking-cancel": [("POST", M + "office-hours-booking-cancel")]},
    "resume-consent": {"resume-consents:post": [("POST", M + "resume-consents")],
                       "resume-consent-revoke": [("POST", M + "resume-consent-revoke")]},
    "winner": {"prize-split": [("POST", M + "prize-split")], "prize-share-confirm": [("POST", M + "prize-share-confirm")],
               "prize-share-decline": [("POST", M + "prize-share-decline")], "prize-claim": [("POST", M + "prize-claim")],
               "prize-claim-remove": [("POST", M + "prize-claim-remove")]},
    "posting": {"posting-create": [("POST", A + "volunteer-postings-list")],
                "posting-edit": [("PATCH", A + "volunteer-postings-detail")]},
}


@pytest.mark.parametrize("operation", ["withdraw", "date-review"])
def test_application_commands_apply_on_a_closed_event(closed, operation, hits):
    application.test_member_application_retains_exact_owner_effect_and_refuses_switch_off(operation, False)
    reached(hits, *ROUTES["application"].get(operation, []))


@pytest.mark.parametrize("operation", ["withdraw", "date-review", "decline"])
def test_role_application_commands_apply_on_a_closed_event(closed, operation, hits):
    contribution.test_role_owner_effect_is_retained_and_each_switch_hides_only_its_surface(operation, "volunteer", False)
    reached(hits, *ROUTES["role"][operation])


@pytest.mark.parametrize("operation", ["signup-withdraw", "signup-check-in", "signup-check-out"])
def test_shift_commands_apply_on_a_closed_event(closed, operation, hits):
    shift.test_shift_surface_keeps_signup_attendance_hours_and_refuses_disabled_effect(operation, False)
    reached(hits, *ROUTES["shift"][operation])


@pytest.mark.parametrize("operation", ["create", "edit", "invite", "join-request", "accept", "decline-request", "leave",
                                       "lock", "cancel", "remove-member", "comments-post", "finder-me-patch"])
def test_team_commands_apply_on_a_closed_event(closed, operation, hits):
    team.test_team_command_retains_effect_and_replay_is_refused_before_receipts_off(operation, False)
    reached(hits, *ROUTES["team"].get(operation, []))


@pytest.mark.parametrize("operation", ["help-collection:post", "help-comments:post", "help-cancel", "help-reopen",
                                       "office-hours-booking-create", "office-hours-booking-cancel"])
def test_help_and_office_hours_commands_enforce_closed_event_contract(closed, operation, hits):
    if operation == "help-collection:post":
        from tests.events.route_helpers_cx11a_a2 import audits, command, model, participant, staff_world
        from tests.events.route_helpers_cx11a_a3 import send
        from tests.events.checkin_helpers import make_member
        from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
        from tests.modules.switch_matrix_object_helpers import response_pair

        space, _, _, rows = staff_world(False)
        event, actor, team = rows["event"], rows["membership"].user, rows["team"]
        application = model("HackathonApplication").objects.get(event=event, member=actor)
        application.state, application.registration = "confirmed", rows["registration"]
        application.save(update_fields=["state", "registration"])
        team.state = "locked"
        team.save(update_fields=["state"])
        rows["help"].state = "cancelled"
        rows["help"].save(update_fields=["state"])
        inputs = command(0, team_id=team.pk, type_key=rows["help_type"].key, summary="A new question")
        route = {"makerspace_id": space.pk, "pk": event.pk}
        outsider = member_client(make_member(space, username="closed-help-outsider"), False)
        foreign = send(outsider, "member-help-collection", route, inputs)
        assert response_pair(foreign) == (404, "not_found"), foreign.data
        response = send(participant(rows, False), "member-help-collection", route, inputs)
        assert response_pair(response) == (409, "event_help_unavailable"), response.data
        assert list(model("EventHelpRequest").objects.filter(event=event).values_list("pk", flat=True)) == [rows["help"].pk]
        assert not model("EventCommandReceipt").objects.filter(event=event, operation_uuid=inputs["operation_id"]).exists()
        assert not audits(space, actor, "event.programme.help.raise_team").exists()
    else:
        mentoring.test_member_help_and_office_hours_keep_owned_rows_across_each_switch(operation, False)
    reached(hits, *ROUTES["help"][operation])


@pytest.mark.parametrize("operation", ["grant", "withdraw"])
def test_gallery_consent_commands_apply_on_a_closed_event(closed, operation, hits):
    gallery.test_gallery_member_consent_keeps_owned_generation_and_revision(operation, "events", False)
    reached(hits, *ROUTES["gallery"][operation])


@pytest.mark.parametrize("operation", ["resume-consents:post", "resume-consent-revoke"])
def test_resume_consent_commands_apply_on_a_closed_event(closed, operation, monkeypatch, hits):
    sponsor.test_resume_owner_commands_retain_asset_bound_consent_and_append_only_history(operation, "events", False)
    reached(hits, *ROUTES["resume-consent"][operation])


def test_peoples_choice_vote_applies_on_a_closed_event(closed, hits):
    choice.test_choice_member_and_public_consumers_allow_no_host_standing_and_hide_off("vote", False)
    reached(hits, ("POST", M + "peoples-choice-vote"))


@pytest.mark.parametrize("participant", [False, True])
def test_upload_commands_apply_on_a_closed_event(closed, participant, monkeypatch, hits):
    assets.test_upload_create_detail_complete_abort_and_resume_delete_keep_work_and_receipts(
        False, "events", participant, monkeypatch)
    if participant:
        reached(hits, ("POST", M + "participant-resumes"), ("POST", M + "participant-resume-complete"),
                ("POST", M + "participant-resume-abort"), ("DELETE", M + "participant-resume-detail"))
    else:
        reached(hits, ("POST", M + "teams-assets-list"), ("POST", M + "teams-assets-complete"),
                ("POST", M + "teams-assets-abort"))


def test_multipart_parts_and_resume_apply_on_a_closed_event(closed, monkeypatch, hits):
    assets.test_multipart_parts_and_resume_refresh_real_staging_grant_and_keep_upload(False, "events", monkeypatch)
    reached(hits, ("POST", M + "teams-assets-parts"), ("POST", M + "teams-assets-resume"))


def test_project_save_submit_withdraw_apply_on_a_closed_event(closed, hits):
    submission.test_project_save_submit_amend_triage_withdraw_retains_snapshots_and_receipts(False, "events")
    reached(hits, ("PATCH", M + "teams-submission"), ("POST", M + "teams-submission-submit"),
            ("POST", M + "teams-submission-withdraw"))


def test_entry_fee_debt_is_recorded_on_a_closed_event(closed, hits):
    money.test_entry_fee_records_exact_unclaimed_debt_and_charge_projection_tracks_switches(False, "events")
    reached(hits, ("POST", M + "teams-entry-fee"))


def test_from_saved_resume_copy_applies_on_a_closed_event(closed, settings, hits):
    money.test_from_saved_creates_independent_participant_copy_and_receipt_is_refused_off(False, "events", settings)
    reached(hits, ("POST", M + "participant-resume-from-saved"))


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("operation", ["prize-split", "prize-share-confirm", "prize-share-decline", "prize-claim",
                                       "prize-claim-remove"])
def test_winner_commands_apply_on_a_closed_event(closed, operation, settings, prize_pii, hits):
    prize.test_winner_commands_keep_owned_share_claim_and_safe_audit(operation, False, settings, prize_pii)
    reached(hits, *ROUTES["winner"][operation])


@pytest.mark.parametrize("operation", ["posting-create", "posting-edit"])
def test_volunteer_posting_commands_apply_on_a_closed_event(closed, operation, hits):
    staff_config.test_contributor_configuration_writes_retained_version_and_audit(operation, "volunteer", False)
    reached(hits, *ROUTES["posting"][operation])
