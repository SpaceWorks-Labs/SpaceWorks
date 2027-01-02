"""A judge sees only their own live eligible assignments and private notes."""

from django.http import Http404
from django.utils import timezone
from django.utils.translation import gettext
from collections import Counter

from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.admin_api.list_options import page_schema

from .api_common import ERRORS, PAGE, PrivateView, admin_event, paginated, schema
from .boundary import envelope
from .conflicts import require_assignment
from .models_scoring import JudgeAssignment, JudgeScore
from .ports import runtime
from .scoring_workflow import rank, recuse_or_skip, require_withdrawal_target, score
from .serializers import RankInput, ReasonInput, ResultEnvelope, ScoreInput
from .serializers_read import AssignmentRead


def assignment_projection(actor, row, event):
    round = row.round
    round.event = event
    _, snapshot = require_assignment(actor, row, round)
    own_score = JudgeScore.objects.filter(assignment=row).first()
    batch_projects = []
    for peer in round.assignments.filter(judge_role_assignment_id=row.judge_role_assignment_id, batch=row.batch,
                                         state="assigned").order_by("pk"):
        try:
            _, project = require_assignment(actor, peer, round)
        except Http404:
            continue
        batch_projects.append({"snapshot_id": project.id, "title": project.title})
    can_score = round.state == "open" and row.state == "assigned" and (not round.closes_at or timezone.now() < round.closes_at)
    can_recuse = round.state == "open" and row.state in ("assigned", "scored") and (not round.closes_at or timezone.now() < round.closes_at)
    return envelope(row, round_id=round.pk, round_key=round.key, snapshot_id=snapshot.id, title=snapshot.title,
        closes_at=round.closes_at,
        description=snapshot.description, mode=round.mode, batch=row.batch, configuration=round.configuration,
        scores=own_score.criterion_values if own_score else {}, notes=own_score.notes if own_score else "",
        team_feedback=own_score.team_feedback if own_score else "", share_feedback=round.share_feedback,
        asset_ids=list(snapshot.judge_asset_ids), batch_projects=batch_projects,
        answers=[{"label": a[1], "value": a[3]} for a in snapshot.answers if a[4] != "staff_only"],
        allowed_actions=_actions(round.mode, can_score, can_recuse))


def _actions(mode, can_score, can_recuse):
    # Pairwise projects are compared in the pairwise view; here a judge may only declare a conflict later.
    if mode == "pairwise":
        return ["recuse"] if can_recuse else []
    return (["score" if mode == "weighted_1_5" else "rank"] if can_score else []) + (["recuse", "skip"] if can_recuse else [])


STATES = ("assigned", "scored", "skipped", "recused", "invalidated")
LIST_PARAMS = [*PAGE, OpenApiParameter("state", str, OpenApiParameter.QUERY, enum=list(STATES)),
               OpenApiParameter("q", str, OpenApiParameter.QUERY, description="Matches the project title.")]


class AssignmentList(PrivateView):
    @extend_schema(operation_id="api_v1_admin_events_judge_assignments_list",
                   summary="List my judging assignments", tags=["Event programme judging"], parameters=LIST_PARAMS, responses={200: page_schema(
        "JudgeAssignmentPage", AssignmentRead, state_counts=serializers.DictField(child=serializers.IntegerField())), **ERRORS},
                   description="The judge's own assignments, 24 per page. `state` and `q` filter the list; "
                               "`state_counts` counts the `q` matches per state so every tab shows its number.")
    def get(self, request, pk):
        event = admin_event(request, pk, "judge")
        state, text = request.query_params.get("state"), (request.query_params.get("q") or "").strip().casefold()
        if state not in (None, "") and state not in STATES:
            raise ValidationError({"state": gettext("Use one of %(states)s.") % {"states": ", ".join(STATES)}})
        roles = [j.role_assignment_id for j in runtime().judges(pk) if j.member_id == request.user.pk and j.active]
        rows = JudgeAssignment.objects.filter(event=event, judge_role_assignment_id__in=roles).select_related("round").order_by("pk")
        result = []
        for row in rows:
            try:
                result.append(assignment_projection(request.user, row, event))
            except Http404:
                continue
        matches = [item for item in result if not text or text in item["title"].casefold()]
        counts = Counter(item["state"] for item in matches)
        shown = [item for item in matches if not state or item["state"] == state]
        return paginated(request, shown, AssignmentRead, state_counts={name: counts.get(name, 0) for name in STATES})


class AssignmentDetail(PrivateView):
    @schema(summary="Read my judging assignment", response=AssignmentRead)
    def get(self, request, pk, assignment_id):
        event = admin_event(request, pk, "judge")
        row = JudgeAssignment.objects.filter(event=event, pk=assignment_id).select_related("round").first()
        if row is None:
            raise Http404
        return Response(AssignmentRead(assignment_projection(request.user, row, event)).data)


class AssignmentScore(PrivateView):
    command_permission = "judge"

    @schema(summary="Save or submit a judging score", request=ScoreInput, response=ResultEnvelope)
    def post(self, request, pk, assignment_id):
        return Response(score(pk, assignment_id, actor=request.user, data=request.data))


class AssignmentRank(PrivateView):
    command_permission = "judge"

    @schema(summary="Submit a top-three ballot", request=RankInput, response=ResultEnvelope)
    def post(self, request, pk, assignment_id):
        return Response(rank(pk, assignment_id, actor=request.user, data=request.data))


class AssignmentReason(PrivateView):
    command_permission = "judge"
    action = "recuse"

    def authorize_command(self, request, kwargs):
        event = admin_event(request, kwargs["pk"], self.command_permission)
        require_withdrawal_target(event.pk, kwargs["assignment_id"], request.user)

    def post(self, request, pk, assignment_id):
        return Response(recuse_or_skip(pk, assignment_id, actor=request.user, action=self.action, data=request.data))


@extend_schema_view(post=schema(summary="Recuse from a judging assignment", request=ReasonInput, response=ResultEnvelope))
class AssignmentRecuse(AssignmentReason):
    pass


@extend_schema_view(post=schema(summary="Skip a judging assignment", request=ReasonInput, response=ResultEnvelope))
class AssignmentSkip(AssignmentReason):
    action = "skip"
