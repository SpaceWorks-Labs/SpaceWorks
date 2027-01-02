"""Reviewed CX11A object contracts; no expectations are learned from HTTP responses.

``alternatives`` describes the admission engine's real either/or gate. During a
single-alternative proof the other alternative is disabled before the on probe.
"""
from dataclasses import dataclass

from tests.modules.switch_matrix_object_contracts import Operation as BaseOperation


@dataclass(frozen=True)
class Operation(BaseOperation):
    params: tuple = ()
    alternatives: tuple = ()
    extra_features: tuple = ()
    command: bool = False
    # 481/494: scoped browser objects conceal absent standing.
    foreign_browser: tuple = (404, "not_found")
    # 494/524: native grants keep the fixed selection/device refusal.
    foreign_native: tuple = (403, "permission_denied")
    # 224(c): what was paid or is owed per person is read in an interactive browser session only; a device token is
    # refused before any switch or standing is looked at.
    browser_only: bool = False


MODULES = {"event": "events", "membership": "membership", "title": "membership",
           "invite": "membership", "programme": "membership", "programme_card": "membership",
           "staff_card": "membership", "space": "membership", "unit": "membership",
           "plan": "membership", "erasure": "membership"}
ADMISSION = ("events.hackathons", "events.applications")
P = "events-programme-admin-"


def event(name, method="GET", feature=None, **kwargs):
    # 506/524: event-ID staff surfaces use identical missing/foreign 403s. Decision 591(e): the staff
    # application routes keep the canonical 404 for a browser outsider (surface_policy._conceal_outsider).
    refusal = (404, "not_found") if name.startswith("application") else (403, "permission_denied")
    return Operation("event", P + name, method, feature, foreign_browser=refusal, **kwargs)


def admission(name, method="GET", **kwargs):
    return event(name, method, "events.hackathons", alternatives=ADMISSION,
                 feature_code="not_found", **kwargs)


def judging(name, method="GET", **kwargs):
    return admission(name, method, command=method != "GET", **kwargs)


def member(target, name, method="GET", feature=None, **kwargs):
    return Operation(target, "admin-" + name, method,
                     "membership." + feature if feature else None, **kwargs)


OPERATIONS = (
    # Programme operations have no extra feature gate.
    event("programme-readiness"), event("programme-live"), event("programme-publishing"),
    event("programme-publishing", "PATCH", command=True,
          body=(("expected_version", 1), ("page_state", "offline"))),
    admission("hackathon"), admission("applications"),
    admission("hackathon", "PATCH", command=True, body=(("expected_version", 1), ("rsvp_days", 5))),
    admission("application-review-assign", "POST", status=400, code="invalid_input"),
    admission("application-decisions-preview", "POST", status=400, code="invalid_input"),
    admission("application-decisions-stage", "POST", status=400, code="invalid_input"),
    admission("application-decisions-release", "POST", status=400, code="invalid_input"),
    admission("application-decisions-cancel", "POST", status=400, code="invalid_input"),
    event("teams", feature="events.hackathons", feature_code="not_found"),
    event("team-detail", feature="events.hackathons", feature_code="not_found", params=(("team_id", "team"),)),
    event("team-rename", "POST", "events.hackathons", params=(("team_id", "team"),),
          feature_code="not_found", command=True, extra_features=("events.team_moderation",),
          body=(("expected_version", 1), ("name", "Changed team"))),
    event("team-move-member", "POST", "events.hackathons", status=400, code="invalid_input",
          feature_code="not_found", params=(("team_id", "team"),)),
    # The object is a real draft project, not a nonexistent submission ID.
    event("submissions", feature="events.hackathons", feature_code="not_found"),
    event("submission-detail", feature="events.hackathons", feature_code="not_found",
          params=(("submission_id", "submission"),)),
    event("submissions-integrity-list", feature="events.submission_integrity", feature_code="not_found"),
    event("submissions-integrity", feature="events.submission_integrity", feature_code="not_found",
          params=(("submission_id", "submission"),)),
    event("submission-stages", feature="events.hackathons", feature_code="not_found", module_code="not_found"),
    # Judging reads require either admission switch; team-only behavior is tested separately.
    judging("tracks-list"), judging("tracks-detail", params=(("track_id", "track"),)),
    judging("prizes-list"), judging("prizes-detail", params=(("prize_id", "prize"),)),
    judging("judging-rounds-list"), judging("judging-rounds-detail", params=(("round_id", "round"),)),
    judging("judge-assignments-list"), judging("programme-options"), judging("results-preview"),
    judging("tracks-list", "POST", status=201, body=(("expected_version", 0), ("name", "New track"))),
    judging("tracks-detail", "PATCH", params=(("track_id", "track"),),
            body=(("expected_version", 1), ("name", "Changed track"))),
    judging("prizes-list", "POST", status=201, body=(("expected_version", 0), ("name", "New prize"))),
    judging("prizes-detail", "PATCH", params=(("prize_id", "prize"),),
            body=(("expected_version", 1), ("name", "Changed prize"))),
    judging("judging-rounds-list", "POST", status=201,
            body=(("expected_version", 0), ("key", "new-round"), ("mode", "top3"))),
    judging("judging-rounds-detail", "PATCH", params=(("round_id", "round"),),
            body=(("expected_version", 1), ("judging_minutes", 60))),
    *(judging("judging-rounds-" + action, "POST", params=(("round_id", "round"),),
              status=409, code="invalid_transition", body=(("expected_version", 1),))
      for action in ("close", "finalize")),
    *(judging("results-" + action) for action in ("finalize", "publish", "correct")),
    event("finalists-list", feature="events.finalists", feature_code="not_found"),
    event("pairwise-rounds-list", feature="events.pairwise_judging", feature_code="not_found"),
    event("pairwise-standings", feature="events.pairwise_judging", feature_code="not_found",
          params=(("round_id", "pairwise_round"),)),
    admission("gallery-list"),
    event("scores-export", feature="events.scores_export", feature_code="not_found"),
    event("staff-list", feature="events.saved_views", feature_code="not_found", params=(("list_key", "=guests"),)),
    event("staff-list-presets", feature="events.saved_views", feature_code="not_found", params=(("list_key", "=guests"),)),
    event("staff-list-export", feature="events.saved_views", feature_code="not_found", params=(("list_key", "=teams"),)),
    event("application-stages", feature="events.application_stages", feature_code="not_found"),
    event("application-stages", "POST", "events.application_stages", status=400, code="invalid_input", feature_code="not_found"),
    event("application-stage-detail", "PATCH", "events.application_stages", status=400, code="invalid_input",
          feature_code="not_found", params=(("stage_id", "admission_stage"),)),
    event("application-stage-progress", feature="events.application_stages", feature_code="not_found",
          params=(("stage_id", "admission_stage"),)),
    event("attendance-confirmation", feature="events.attendance_confirmation", feature_code="not_found"),
    event("attendance-confirmation", "POST", "events.attendance_confirmation", status=201,
          feature_code="not_found", body=(("kind", "confirmation"),)),
    event("participation-settings"),
    event("participation-settings", "PATCH", body=(("crew_signup_open", True),)),
    event("peoples-choice", feature="events.peoples_choice", feature_code="not_found",
          extra_features=("events.project_gallery",)),
    event("peoples-choice-standings", feature="events.peoples_choice", feature_code="not_found"),
    event("peoples-choice-votes", feature="events.peoples_choice", feature_code="not_found"),
    event("peoples-choice", "PATCH", "events.peoples_choice", command=True, feature_code="not_found",
          body=(("expected_version", 0), ("enabled", True))),
    event("team-charges-missing", feature="events.paid_teams", feature_code="not_found"),
    event("prize-pool", feature="events.prize_payouts", feature_code="not_found", module_code="not_found",
          browser_only=True),
    event("prize-outcomes", feature="events.prize_payouts", feature_code="not_found", module_code="not_found",
          browser_only=True),
    event("gallery-publish", "POST", "events.project_gallery", command=True, feature_code="not_found",
          body=(("expected_version", 0), ("snapshot_ids", ["$snapshot"]))),
    event("crew", feature="events.crew", feature_code="not_found"),
    event("crew-catering", feature="events.crew", feature_code="not_found"),
    event("crew", "POST", "events.crew", status=400, code="invalid_input", feature_code="not_found"),
    event("checkin-lists", feature="events.checkin_lists", feature_code="not_found"),
    event("checkin-lists", "POST", "events.checkin_lists", status=201, feature_code="not_found",
          body=(("name", "New retained list"),)),
    event("checkin-list-detail", "PATCH", "events.checkin_lists", feature_code="not_found",
          params=(("list_id", "checkin_list"),), body=(("name", "Changed retained list"),)),
    event("checkin-list-lookup", feature="events.checkin_lists", feature_code="not_found",
          params=(("list_id", "checkin_list"),), body=(("registration_id", "$registration"),)),
    event("broadcasts-detail", feature="events.broadcasts", params=(("campaign_id", "campaign"),)),
    event("broadcasts-detail", "DELETE", "events.broadcasts", status=204, params=(("campaign_id", "campaign"),)),
    event("broadcasts-tallies", feature="events.broadcasts", params=(("campaign_id", "campaign"),)),
    event("broadcasts-preview", "POST", "events.broadcasts", command=True,
          params=(("campaign_id", "campaign"),), body=(("expected_version", 1),)),
    event("broadcast-templates", feature="events.broadcast_templates", feature_code="not_found"),
    event("roles-list"), event("roles", params=(("assignment_id", "role"),)),
    event("roles-list", "POST", status=400, code="invalid_input"),
    event("roles", "PATCH", status=400, code="invalid_input", params=(("assignment_id", "role"),)),
    event("volunteer-postings-list"), event("volunteer-postings-detail", params=(("posting_id", "posting"),)),
    event("shifts-list"), event("shifts-detail", params=(("shift_id", "shift"),)),
    *(event("shift-signup-" + action, "POST", "events.volunteering", status=400, code="invalid_input",
            params=(("signup_id", "signup"),))
      for action in ("approve", "withdraw", "check-in", "check-out", "verify-hours", "adjust-hours")),
    # Mentoring's shared guard is typed; alert-room configuration conceals its extra gate.
    event("help-collection", feature="events.mentoring"),
    event("help-teams", feature="events.mentoring"),
    event("help-detail", feature="events.mentoring", params=(("help_id", "help"),)),
    event("help-comments", feature="events.mentoring", params=(("help_id", "help"),)),
    event("help-comments", "POST", "events.mentoring", status=400, code="invalid_input",
          params=(("help_id", "help"),)),
    *(event("help-" + action, "POST", "events.mentoring", status=400, code="invalid_input",
            params=(("help_id", "help"),)) for action in ("claim", "release", "resolve", "reopen", "assign", "renew")),
    event("help-collection", "POST", "events.mentoring", status=400, code="invalid_input"),
    event("mentor-assignments-list", feature="events.mentoring"),
    event("mentor-assignments-list", "POST", "events.mentoring", status=400, code="invalid_input"),
    *(event("mentor-assignments-" + action, "POST", "events.mentoring", status=400, code="invalid_input",
            params=(("assignment_id", "mentor_assignment"),)) for action in ("activate", "end")),
    event("mentor-analytics", feature="events.mentoring"),
    event("mentor-assignments-preview", "POST", "events.mentoring", status=400, code="invalid_input"),
    event("mentor-assignments-assign", "POST", "events.mentoring", status=400, code="invalid_input"),
    event("mentor-rounds-list", feature="events.mentor_rounds"),
    event("mentor-rounds-detail", feature="events.mentor_rounds", params=(("round_id", "mentor_round"),)),
    event("mentor-rounds-list", "POST", "events.mentor_rounds", status=400, code="invalid_input"),
    event("mentor-rounds-detail", "PATCH", "events.mentor_rounds", status=400, code="invalid_input",
          params=(("round_id", "mentor_round"),)),
    event("mentor-conflicts", feature="events.mentoring"),
    event("mentor-conflicts", "POST", "events.mentoring", status=400, code="invalid_input"),
    event("mentor-profiles", feature="events.mentoring", params=(("assignment_id", "role"),)),
    event("mentor-profiles", "PATCH", "events.mentoring", status=400, code="invalid_input",
          params=(("assignment_id", "role"),)),
    event("teams-export", feature="events.mentoring"),
    *(event("mentor-rounds-" + action, "POST", "events.mentor_rounds", status=400, code="invalid_input",
            params=(("round_id", "mentor_round"),)) for action in ("open", "close", "skip")),
    *(event("mentor-rounds-teams-" + action, "POST", "events.mentor_rounds", status=400, code="invalid_input",
            params=(("round_id", "mentor_round"), ("team_id", "team")))
      for action in ("claim", "heartbeat", "submit", "release")),
    event("mentor-attention-mute", "POST", "events.mentor_rounds", status=400, code="invalid_input"),
    event("mentor-rounds-nominations", "POST", "events.mentor_rounds", status=400, code="invalid_input",
          params=(("round_id", "mentor_round"),)),
    event("help-types-list", feature="events.mentoring"),
    event("help-types-detail", feature="events.mentoring", params=(("type_id", "help_type"),)),
    event("help-types-list", "POST", "events.mentoring", status=400, code="invalid_input"),
    event("help-types-detail", "PATCH", "events.mentoring", status=400, code="invalid_input",
          params=(("type_id", "help_type"),)),
    event("mentor-alert-routes", feature="events.mentor_chat_alerts", feature_code="not_found"),
    event("mentor-alert-routes", "PUT", "events.mentor_chat_alerts", feature_code="not_found",
          body=(("destination_ids", []),)),
    event("teams-import-preview", "POST", "events.mentoring", status=400, code="invalid_input"),
    event("teams-import-commit", "POST", "events.mentoring", status=400, code="invalid_input"),
    # Per-membership records and their nested display-only title assignment.
    member("membership", "membership-record", feature="records"),
    member("membership", "membership-record", "PUT", "records", body=(("staff_notes", "Changed retained note"),)),
    member("membership", "membership-title-assignments", feature="titles"),
    member("membership", "membership-title-assignments", "POST", "titles", body=(("title_id", "$title"),)),
    member("membership", "membership-title-unassign", "DELETE", "titles", params=(("title_id", "title"),)),
    member("membership", "membership-consents", feature="consent"),
    member("membership", "membership-history", feature="history"),
    member("title", "membership-title-detail", "PATCH", "titles", body=(("name", "Changed title"),)),
    member("title", "membership-title-detail", "DELETE", "titles"),
    member("space", "membership-invite-links", feature="admission_tools"),
    member("space", "membership-invite-links", "POST", "admission_tools", status=201, body=(("label", "Retained invite"),)),
    member("invite", "membership-invite-link-revoke", "POST", "admission_tools"),
    member("space", "membership-renewal-worklist", feature="renewal_desk"),
    member("space", "membership-erasure-requests", feature="erasure"),
    member("space", "member-imported", feature="import"),
    member("space", "member-units", feature="units"),
    member("space", "member-unit-levels", "PUT", "units", body=(("levels", ["Group"]),)),
    member("space", "member-units", "POST", "units", status=201, body=(("name", "New unit"), ("code", "NEW"))),
    member("unit", "member-unit", feature="units", params=(("makerspace_id", "space"),)),
    member("unit", "member-unit", "PATCH", "units", params=(("makerspace_id", "space"),), body=(("name", "Changed unit"),)),
    *(member("unit", "member-unit-" + action, "POST", "units", params=(("makerspace_id", "space"),))
      for action in ("archive", "restore")),
    member("space", "membership-summary", feature="monthly_summary"),
    member("space", "membership-summary", "PUT", "monthly_summary", body=(("opted_out", True),)),
    member("space", "member-register", feature="register_tools"),
    member("erasure", "membership-erasure-reject", "POST", "erasure", body=(("note", "Retained decision"),)),
    member("space", "membership-plans"),
    member("plan", "membership-plan-detail", "PATCH", body=(("name", "Changed retained plan"),)),
    member("plan", "membership-plan-archive", "POST"),
    member("plan", "membership-plan-archive", "DELETE"),
    member("membership", "membership-terms"),
    # Programme/card access resolves a scoped existing object before concealing off state.
    member("programme", "id-programme", feature="id_programmes", feature_code="not_found", module_code="not_found"),
    member("programme", "id-programme", "PATCH", "id_programmes", body=(("description", "Changed retained programme"),),
           feature_code="not_found", module_code="not_found"),
    member("programme", "id-programme-cards", feature="id_programmes", feature_code="not_found", module_code="not_found"),
    member("programme", "id-programme-approval", feature="id_programmes", feature_code="not_found", module_code="not_found"),
    member("programme", "id-programme-approval", "PUT", "id_programmes", body=(("required", False),),
           feature_code="not_found", module_code="not_found"),
    member("programme_card", "id-programme-card", feature="id_programmes", feature_code="not_found", module_code="not_found"),
    member("programme_card", "id-programme-card", "PATCH", "id_programmes", body=(("name", "Changed holder"),),
           feature_code="not_found", module_code="not_found"),
    member("programme_card", "id-programme-card", "DELETE", "id_programmes", status=204,
           feature_code="not_found", module_code="not_found"),
    member("space", "staff-cards", feature="staff_cards"),
    member("staff_card", "staff-card", feature="staff_cards"),
    member("staff_card", "staff-card-reissue", "POST", "staff_cards"),
    member("staff_card", "staff-card-revoke", "POST", "staff_cards", body=(("reason", "lost"),)),
    member("space", "staff-card-settings", feature="staff_cards"),
    member("space", "staff-card-settings", "PUT", "staff_cards", body=(("prefix", "TEAM"), ("pattern", "{PREFIX}-{SEQ:4}"))),
    member("space", "staff-card-jobs", feature="staff_cards"),
    member("space", "card-number-schemes", feature="card_numbering", feature_code="not_found"),
    member("space", "card-number-schemes", "PUT", "card_numbering", feature_code="not_found",
           body=(("prefix", "MEM"), ("pattern", "{PREFIX}-{SEQ:4}"))),
    member("space", "card-number-scheme-title", "PUT", "card_numbering", feature_code="not_found",
           params=(("title_id", "title"),), body=(("prefix", "TTL"), ("pattern", "{PREFIX}-{SEQ:4}"))),
)

SHARDS = 6


def keys_for(operation):
    features = operation.alternatives or ((operation.feature,) if operation.feature else ())
    return (MODULES[operation.target], *features, *operation.extra_features)


def object_cases(shard, shards=SHARDS):
    return [(index, key, native) for index, op in enumerate(OPERATIONS)
            for key in keys_for(op) for native in (False, True)][shard::shards]


def case_id(case):
    index, key, native = case
    op = OPERATIONS[index]
    return f"{'native' if native else 'web'}:{key}:{op.method}:{op.name}"


def route_kwargs(operation, objects=None):
    """Also used by the fast structural guard, without building any database objects."""
    def pk(key):
        return objects[key].pk if objects else 1
    kwargs = {"makerspace_id": pk("space")} if operation.target == "space" else {"pk": pk(operation.target)}
    kwargs.update({name: key[1:] if key.startswith("=") else pk(key) for name, key in operation.params})
    return kwargs
