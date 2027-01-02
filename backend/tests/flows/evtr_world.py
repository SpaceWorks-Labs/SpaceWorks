"""EVT-ROLES world: real sub-objects for the events routes keyed by a sub-object id (decisions 733, 1069, 1168).

Not named ``matrix_*`` so the coverage guard does not load it. One world per route (rolled back after the test).
Space A (own manager, plain member, machine-manager staff, an event, a series) and space B (foreign manager).
``World.ids(route)`` fills every ``<param>`` of a route; a param nobody can build returns ``UNBUILT`` and the route is
reported, never silently skipped. Builders are lazy: only the sub-objects a route names are created.
"""
from __future__ import annotations

from datetime import time, timedelta
from uuid import uuid4

from django.apps import apps
from django.utils import timezone

from .evtr_world_more import MoreBuilders

from .evtr_unbuilt import UNBUILT  # noqa: E402


def _m(name):
    return apps.get_model("events", name)


class World(MoreBuilders):
    def __init__(self):
        from tests.account_split.sweep_g2_helpers import staff_user
        from tests.accounts.account_factories import make_staff
        from tests.events.checkin_helpers import make_event, make_member
        from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
        self.a = live_space("evtr-a", MODULE_KEYS)
        self.b = live_space("evtr-b", MODULE_KEYS)
        self.own = make_staff(self.a, username="evtr-own", access_status="active")
        self.c = live_space("evtr-c", MODULE_KEYS)
        self.foreign = make_staff(self.b, username="evtr-foreign", access_status="active")
        self.outsider = make_staff(self.c, username="evtr-outsider", access_status="active")
        self.machine = staff_user(self.a, "evtr-machine", staff_role="machine_manager")
        self.plain = make_member(self.a, username="evtr-plain")
        self.machine_b = staff_user(self.b, "evtr-machine-b", staff_role="machine_manager")
        self.plain_b = make_member(self.b, username="evtr-plain-b")
        self.peer = make_member(self.a, username="evtr-peer")  # a second member of A who owns nothing
        self.foreign_member = make_member(self.b, username="evtr-fmember")
        self.event = make_event(self.a)
        self.cache: dict = {}
        self.errors: dict = {}
        self.config()  # an event with its hackathon programme row, so the programme routes reach their object lookups

    # -- core rows -----------------------------------------------------------------------------------------
    def once(self, name, build):
        if name not in self.cache:
            try:
                self.cache[name] = build()
            except Exception as exc:  # noqa: BLE001 - reported as UNBUILT with the reason, never swallowed silently
                self.errors[name] = f"{type(exc).__name__}: {str(exc)[:160]}"
                self.cache[name] = UNBUILT
        return self.cache[name]

    def borrower(self):
        from tests.events.checkin_helpers import make_member
        return self.once("borrower", lambda: make_member(self.a, username="evtr-borrower"))

    def config(self):
        def build():
            from apps.events.hackathons.admission_models import HackathonConfig
            cfg = HackathonConfig.objects.create(event=self.event, enabled=True, attendance_required=False,
                review_rubric={"revision": 1, "criteria": [{"key": "quality", "label": "Quality",
                    "anchors": {str(n): str(n) for n in range(1, 6)}}]})
            _m("HackathonCocRevision").objects.create(event=self.event, revision=cfg.coc_revision, body="Code")
            return cfg
        return self.once("config", build)

    def team(self):
        def build():
            from tests.events.programme.mentoring.helpers import led_team
            self.config()
            return led_team(self.event, self.borrower(), "Evtr team")
        return self.once("team", build)

    def application(self):
        return self.once("application", lambda: _m("HackathonApplication").objects.get(
            event=self.event, member=(self.team(), self.borrower())[1]))

    def snapshot(self):
        def build():
            from apps.events.submissions.models_projects import HackathonSubmission
            team = self.team()
            sub = HackathonSubmission.objects.create(event=self.event, team=team, title="Evtr submission")
            snap = _m("SubmissionSnapshot").objects.create(submission=sub, sequence=1, submitted_by=self.borrower(),
                sealed_member_ids=[self.borrower().pk], content_sha256="a" * 64,
                project={"title": "Evtr", "description": "Evtr", "public_requested": True})
            sub.current_snapshot, sub.state, sub.triage = snap, "submitted", "eligible"
            sub.save(update_fields=["current_snapshot", "state", "triage"])
            return snap
        return self.once("snapshot", build)

    def track(self):
        from apps.events.judging.models_definitions import HackathonTrack
        return self.once("track", lambda: HackathonTrack.objects.create(event=self.event, name="Evtr track"))

    def prize_row(self):
        from apps.events.judging.models_definitions import HackathonPrize
        return self.once("prize_row", lambda: HackathonPrize.objects.create(event=self.event, name="Evtr prize"))

    def round(self, mode="top3"):
        from apps.events.judging.models_definitions import JudgingRound
        return self.once(f"round-{mode}", lambda: JudgingRound.objects.create(
            event=self.event, key=f"evtr-{mode}", mode=mode))

    def role(self):
        return self.once("role", lambda: _m("EventRoleAssignment").objects.create(
            event=self.event, makerspace=self.a, member=self.own, role="mentor", state="approved",
            approved_by=self.own))

    def rows(self):
        """The ``rows`` mapping the A2 judging/prize world helpers expect."""
        from apps.makerspaces.models import MakerspaceMembership
        return {"event": self.event, "space": self.a, "role": self.role(), "prize": self.prize_row(),
                "snapshot": self.snapshot(), "round": self.round(), "pairwise_round": self.round("pairwise"),
                "membership": MakerspaceMembership.objects.get(makerspace=self.a, user=self.borrower())}

    def award(self):
        def build():
            from tests.events.prize_world_cx11a_a2 import prize
            award, share, _claim = prize(self.rows())
            self.cache["share"] = share
            return award
        return self.once("award", build)

    def share(self):
        self.award()
        return self.cache.get("share", UNBUILT)

    def judge_assignment(self):
        def build():
            from tests.events.judging_world_cx11a_a2 import assignment, judge_role, open_round
            rows = self.rows()
            judge = judge_role(rows)
            return assignment(rows, open_round(rows), judge)
        return self.once("judge_assignment", build)

    def payout(self):
        def build():
            from tests.events.prize_world_cx11a_a2 import paid
            rows, award = self.rows(), self.award()
            if award is UNBUILT:
                raise RuntimeError("no award")
            paid(rows, award)
            return _m("HackathonPrizePayout").objects.get(event=self.event, kind="payout")
        return self.once("payout", build)

    def campaign(self):
        def build():
            from apps.events.programme.broadcast_content import pack
            return _m("EventBroadcast").objects.create(event=self.event, makerspace=self.a, created_by=self.own,
                subject="Evtr", body=pack("Evtr", "Message", ctas=[], design="classic"),
                render_schema_version=2, statuses=["registered"])
        return self.once("campaign", build)

    def registration(self):
        def build():
            return _m("EventRegistration").objects.create(event=self.event, member=self.borrower(),
                name="Evtr borrower", email="evtr-reg@example.test", phone="1234567890")
        return self.once("registration", build)

    def checkin_list(self):
        return self.once("checkin_list", lambda: _m("EventCheckInList").objects.create(
            event=self.event, makerspace=self.a, name="Evtr list", created_by=self.own))

    def help_row(self):
        def build():
            from apps.events.mentoring.models_queue import EventHelpRequest, EventHelpType
            kind = EventHelpType.objects.create(event=self.event, makerspace=self.a, key="evtr", label="Evtr")
            return EventHelpRequest.objects.create(event=self.event, makerspace=self.a, team=self.team(), type=kind,
                raised_by=self.borrower(), origin="team", summary="Evtr help", exclusive_until=timezone.now())
        return self.once("help", build)

    def crew(self):
        return self.once("crew", lambda: _m("EventCrewMember").objects.create(
            makerspace=self.a, event=self.event, member=self.borrower(), state="applied"))

    def category(self):
        from apps.events.models_categories import EventCategory
        return self.once("category", lambda: EventCategory.objects.create(makerspace=self.a, name="Evtr", slug="evtr"))

    def id_card(self):
        return self.once("id_card", lambda: _m("EventIdCard").objects.create(
            event=self.event, makerspace=self.a, registration=self.registration(), person=self.borrower(),
            valid_until=timezone.now() + timedelta(days=2)))

    def collaboration(self):
        return self.once("collaboration", lambda: _m("EventCollaborator").objects.create(
            event=self.event, makerspace=self.b, status="invited", invited_by=self.own))

    def series_collaboration(self):
        from apps.events.models_series import EventSeriesCollaborator
        return self.once("series_collaboration", lambda: EventSeriesCollaborator.objects.create(
            series=self.series(), makerspace=self.b, status="invited", invited_by=self.own))

    def series(self):
        from apps.events.models_series import EventSeries
        return self.once("series", lambda: EventSeries.objects.create(
            makerspace=self.a, title="Evtr series", recurrence_timezone="UTC",
            dtstart_local_date=timezone.now().date(), dtstart_local_time=time(10),
            recurrence_rule="FREQ=WEEKLY;COUNT=2", duration_minutes=60))

    def sponsor(self):
        return self.once("sponsor", lambda: _m("EventSponsor").objects.create(
            event=self.event, makerspace=self.a, label="Evtr sponsor"))

    def staff_grant(self):
        def build():
            return _m("EventStaffGrant").objects.create(event=self.event, makerspace=self.a, user=self.borrower(),
                granted_by=self.own, permissions=["check_in"])
        return self.once("staff_grant", build)

    # -- route parameter resolution --------------------------------------------------------------------------
    def value(self, name, route, series_route):
        direct = {"event_id": lambda: self.event.pk, "makerspace_id": lambda: self.a.pk,
                  "makerspace_slug": lambda: self.a.slug, "public_token": lambda: self.event.public_token,
                  "team_id": self.team, "campaign_id": self.campaign, "track_id": self.track,
                  "prize_id": self.prize_row, "award_id": self.award, "share_id": self.share,
                  "payout_id": self.payout, "posting_id": self.posting, "shift_id": self.shift, "signup_id": self.signup,
                  "response_id": self.stage_response, "list_id": self.checkin_list, "help_id": self.help_row,
                  "crew_id": self.crew, "registration_id": self.registration, "application_id": self.application,
                  "sponsor_id": self.sponsor, "series_id": self.series, "form_key": lambda: "registration", "slug": lambda: "evtr-session"}
        if name == "pk":
            if series_route:
                return self.series().pk
            if "event-categories" in route:
                return self.category()
            if "event-id-cards" in route:
                return self.id_card()
            if "event-collaborations" in route:
                return self.collaboration()
            if "event-series-collaborations" in route:
                return self.series_collaboration()
            if "event-staff-grants" in route:
                return self.staff_grant()
            if "/event-registrations/" in route:
                return self.registration()
            if "/certificates/<pk>" in route:
                return self.certificate()
            if "event-certificates" in route:
                return self.certificate()
            if "/events/<pk>" in route:
                return self.event
            return UNBUILT  # certificates, staff invites, machine-use rows: no builder yet (reported, not skipped)
        if name == "round_id":
            return self.round("pairwise") if "pairwise" in route else self.round()
        if name == "assignment_id" and "judge-assignments" in route:
            return self.judge_assignment()
        if name == "assignment_id" and "/role-applications/" in route:
            return self.volunteer()
        if name == "assignment_id" and "/my-reviews/" in route:
            return self.stage_review()
        if name == "assignment_id" and "/stage-assignments/" in route:
            return self.stage_assignment()
        if name == "artwork_id":
            return self.library_artwork() if "event-certificate-library" in route else self.cert_artwork()
        if name == "template_id":
            return self.library_template()
        if name == "scan_id":
            return self.scan()
        if name == "asset_id" and "/website/assets/" in route:
            return self.page_asset(series_route)
        if name == "outcome_id":
            return self.outcome()
        if name == "certificate_id":
            return self.certificate()
        if name == "stage_form_id":
            return self.stage_form()
        if name == "stage_id":
            return self.admission_stage()
        if name in direct:
            built = direct[name]()
            return built
        return UNBUILT

    def ids(self, route):
        import re
        series_route = "/event-series/" in route
        out = {}
        for name in re.findall(r"<(\w+)>", route):
            built = self.value(name, route, series_route)
            if built is UNBUILT:
                return None, name
            out[name] = built if isinstance(built, (str, int)) else built.pk
        return out, None


__all__ = ["World", "UNBUILT"]
