"""Staff view of People's choice ballots and the void action (#181 S3).

Staff see who voted (to spot throwaway or duplicate accounts), never which project each person
chose; rows are ordered by the opaque handle, not by time. A void needs a reason, keeps the row
(so the voter cannot vote again) and is final once the result is published.
"""

from django.utils.translation import gettext
from django.db.models import Exists, OuterRef
from django.http import Http404
from django.utils import timezone

from apps.audit.services import record
from apps.events import unit_scope
from .boundary import command, mutation
from .errors import ProgrammeError, require_version
from .feature import PEOPLES_CHOICE, require_capability
from .models_peoples_choice import PeoplesChoiceVote
from .models_scoring import JudgingReason
from .peoples_choice import attended, result_for, staff_event
from .serializers import validated
from .serializers_peoples_choice import PeoplesChoiceVoidInput, PeoplesChoiceVoteRowRead


def row_projection(vote, *, published, attended):
    voter = vote.voter
    name = (voter.display_name or voter.username) if voter else "Deleted account"
    return {"handle": vote.handle, "voter_name": name, "attended": attended,
            "changed": vote.changed_at is not None, "voided": vote.voided_at is not None,
            "void_reason": vote.void_reason.body if vote.void_reason_id else None, "version": vote.version,
            "allowed_actions": [] if published or vote.voided_at else ["void"]}


def listing(event_id, *, actor):
    event = staff_event(actor, event_id)
    from apps.events.models import EventRegistration
    attendance = EventRegistration.objects.filter(event=event, status=EventRegistration.Status.ATTENDED,
                                                  member_id=OuterRef("voter_id"))
    rows = (PeoplesChoiceVote.objects.filter(event=event).select_related("voter", "void_reason")
            .annotate(attended=Exists(attendance)).order_by("handle"))
    rows = unit_scope.narrow(rows, actor, event.makerspace_id, "voter_id")  # voters are named (2196)
    return event, rows, result_for(event) is not None


def void(event_id, handle, *, actor, data):
    values = validated(PeoplesChoiceVoidInput, data)
    with mutation(event_id, actor, gallery=True, capability_command="judging.peoples_choice_ballots.void", capability_context={'data': data}) as (event, _):
        require_capability(event, PEOPLES_CHOICE)

        def run():
            if result_for(event) is not None:
                raise ProgrammeError("already_published", gettext("The People's choice result is published; ballots are final."))
            vote = PeoplesChoiceVote.objects.select_for_update().filter(event=event, handle=handle).first()
            if vote is None:
                raise Http404
            unit_scope.require(actor, event.makerspace_id, vote.voter_id)
            require_version(vote, values["expected_version"])
            if vote.voided_at is not None:
                raise ProgrammeError("already_voided", gettext("This vote is already voided."))
            vote.void_reason = JudgingReason.objects.create(event=event, makerspace_id=event.makerspace_id,
                                                            actor=actor, body=values["reason"])
            vote.voided_at, vote.voided_by, vote.version = timezone.now(), actor, vote.version + 1
            vote.save(update_fields=["void_reason", "voided_at", "voided_by", "version"])
            record(actor, "event.peoples_choice.vote_voided", makerspace=event.makerspace, target=vote,
                   meta={"event_id": event.pk, "vote_id": vote.pk})
            # JSON-safe for the command receipt; the view masks the name for a superadmin.
            has_attended = vote.voter_id is not None and attended(event, vote.voter_id)
            return PeoplesChoiceVoteRowRead(row_projection(vote, published=False, attended=has_attended)).data
        return command(event, actor, values, path=f"peoples-choice/votes/{handle}/void", run=run)
