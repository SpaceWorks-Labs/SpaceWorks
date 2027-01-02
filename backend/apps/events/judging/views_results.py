"""Read/preview/finalize/release/correct result resources; GET never mutates."""

from drf_spectacular.utils import extend_schema_view
from rest_framework.response import Response
from apps.events.programme.commands import preview_command

from . import results_workflow
from .api_common import PrivateView, admin_event, schema
from .models_definitions import JudgingRound
from .models_results import EventResultRevision, ResultPublicationState, SponsorWinnerProposal
from .ports import runtime
from .prize_access import hide_outside_payments
from .prize_lineage import result_awards
from .serializers import PublishResultInput, ResultsInput, validated
from .serializers_read import PreviewInput, PreviewRead, ResultRead


class ResultsPreview(PrivateView):
    command_permission = None  # the Event Manager previews results

    @schema(summary="Read a preview of event results", response=PreviewRead)
    def get(self, request, pk):
        event = admin_event(request, pk, None)
        ids = list(JudgingRound.objects.filter(event=event).values_list("pk", flat=True))
        return Response(results_workflow.preview(pk, actor=request.user, round_ids=ids))

    @schema(summary="Preview results for selected rounds", request=PreviewInput, response=PreviewRead,
            description="An authorized retry returns the original preview. A round or snapshot that is no longer "
                        "eligible returns 404. Reusing the operation ID for different input returns "
                        "409 idempotency_conflict.")
    def post(self, request, pk):
        event = admin_event(request, pk, self.command_permission)
        values = validated(PreviewInput, request.data)
        return Response(preview_command(event=event, actor=request.user, command="results.preview",
            payload=values, permission=self.command_permission, authorize=runtime().require_programme,
            prepare_private=True, authorize_replay=results_workflow.require_preview_subjects,
            calculate=lambda event, actor: results_workflow.preview(event.pk, actor=actor, round_ids=values["round_ids"])))


class ResultState(PrivateView):
    command_permission = None  # finalize, publish and correct are Event Manager commands

    def get(self, request, pk):
        event = admin_event(request, pk, None)
        result = EventResultRevision.objects.filter(event=event).order_by("-version").first()
        published = bool(result) and ResultPublicationState.objects.filter(
            event=event, current_announcement__result=result).exists()
        return Response({"id": result.pk if result else 0, "event_id": pk, "version": result.version if result else 0,
            "state": "published" if published else "finalized" if result else "draft",
            "allowed_actions": (["correct", "publish"] if not published else ["correct", "unpublish"]) if result else ["finalize"],
            "aggregates": result.aggregates if result else {},
            "current_awards": hide_outside_payments(
                result_awards(result), request.user, event.makerspace_id) if result else [],
            "sponsor_proposals": list(SponsorWinnerProposal.objects.filter(event=event).order_by("pk")
                                       .values("id", "prize_id", "submission_snapshot_id", "created_at"))})


@extend_schema_view(get=schema(summary="Read event result status", response=ResultRead))
class ResultsFinalize(ResultState):
    @schema(summary="Finalize event results", request=ResultsInput, response=ResultRead)
    def post(self, request, pk):
        return Response(results_workflow.finalize(pk, actor=request.user, data=request.data))


@extend_schema_view(get=schema(summary="Read event result status", response=ResultRead))
class ResultsPublish(ResultState):
    @schema(summary="Publish finalized results", request=PublishResultInput, response=ResultRead)
    def post(self, request, pk):
        return Response(results_workflow.publish(pk, actor=request.user, data=request.data))


@extend_schema_view(get=schema(summary="Read event result status", response=ResultRead))
class ResultsCorrect(ResultState):
    @schema(summary="Correct finalized results", request=ResultsInput, response=ResultRead)
    def post(self, request, pk):
        return Response(results_workflow.finalize(pk, actor=request.user, data=request.data, correction=True))
