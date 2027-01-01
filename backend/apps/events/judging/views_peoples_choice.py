"""People's choice HTTP adapters (#181 S3). Every write delegates to a workflow holding the event lock,
the command receipt and the audit; the vote route also carries its own per-account throttle."""

from drf_spectacular.utils import extend_schema_view
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from apps.payments.payout_session import require_full_session
from apps.events.submissions.gallery_projection import public_event
from . import peoples_choice as config
from . import peoples_choice_ballots as ballots
from . import peoples_choice_payouts as pc_payouts
from . import peoples_choice_results as results
from . import peoples_choice_votes as votes
from .api_common import MemberView, PrivateView, StaffPayoutView, schema
from .serializers import CommandInput
from .serializers_l21b import PayoutRead
from .serializers_peoples_choice import (
    PeoplesChoiceBallotRead, PeoplesChoiceConfigInput, PeoplesChoiceConfigRead, PeoplesChoicePayableWinnersRead,
    PeoplesChoicePayoutInput, PeoplesChoicePublicRead, PeoplesChoiceStandingsRead, PeoplesChoiceVoidInput,
    PeoplesChoiceVoteInput, PeoplesChoiceVoteRowRead,
)
from apps.events.submissions.gallery_views import PublicGalleryBase


@extend_schema_view(get=schema(summary="Read People's Choice settings", response=PeoplesChoiceConfigRead),
                    patch=schema(summary="Update People's Choice settings", request=PeoplesChoiceConfigInput, response=PeoplesChoiceConfigRead,
                                 description="Switch the award on or off, the audience (any signed-in member, or "
                                             "checked-in attendees only), the voting window, an optional prize and "
                                             "the voting-open email (off by default). Final once published."))
class PeoplesChoiceSettings(PrivateView):
    command_permission = "manage_hackathon"
    http_method_names = ["get", "patch", "head", "options"]

    def get(self, request, pk):
        return Response(config.read(pk, actor=request.user))

    def patch(self, request, pk):
        return Response(config.update(pk, actor=request.user, data=request.data))


class PeoplesChoiceStandings(PrivateView):
    @schema(summary="Read People's Choice standings", response=PeoplesChoiceStandingsRead, description="Staff only: the live count before publication, else the "
                                                "published standings. Never shown to voters or the public early.")
    def get(self, request, pk):
        return Response(PeoplesChoiceStandingsRead(results.standings(pk, actor=request.user)).data)


class PeoplesChoicePublish(PrivateView):
    command_permission = "manage_hackathon"

    @schema(summary="Publish the People's Choice results", request=CommandInput, response=PeoplesChoiceStandingsRead,
            description="Publish once, after voting closes; expected_version is the settings version. "
                        "Freezes the count, names the joint winners and ends voting. 409 already_published.")
    def post(self, request, pk):
        return Response(results.publish(pk, actor=request.user, data=request.data))


class PeoplesChoiceVotes(PrivateView):
    @schema(summary="List People's Choice ballots", response=PeoplesChoiceVoteRowRead(many=True), page=True,
            description="Who voted (to spot abuse), never which project each person chose.")
    def get(self, request, pk):
        event, rows, published = ballots.listing(pk, actor=request.user)
        paginator = PageNumberPagination()
        paginator.page_size = 24
        page = paginator.paginate_queryset(rows, request)
        context = {"request": request, "makerspace_id": event.makerspace_id}
        results = [ballots.row_projection(row, published=published, attended=row.attended) for row in page]
        return paginator.get_paginated_response(PeoplesChoiceVoteRowRead(results, many=True, context=context).data)


class PeoplesChoiceVoteVoid(PrivateView):
    command_permission = "manage_hackathon"

    @schema(summary="Void a People's Choice ballot", request=PeoplesChoiceVoidInput, response=PeoplesChoiceVoteRowRead,
            description="Void one ballot with a reason; the row stays, so that person cannot vote again.")
    def post(self, request, pk, handle):
        row = ballots.void(pk, handle, actor=request.user, data=request.data)
        context = {"request": request, "makerspace_id": config.staff_event(request.user, pk).makerspace_id}
        return Response(PeoplesChoiceVoteRowRead(row, context=context).data)


@extend_schema_view(get=schema(summary="List payable People's Choice winners", response=PeoplesChoicePayableWinnersRead),
                    post=schema(summary="Record a People's Choice payout", request=PeoplesChoicePayoutInput, response=PayoutRead, status=201,
                                description="Record a People's choice prize payout by hand (record_payment or the "
                                            "Event Manager); one L5 ledger expense. Reverse it on the L21b route. "
                                            "403 full_session_required outside an interactive browser session."))
class PeoplesChoicePayouts(StaffPayoutView):
    def get(self, request, pk):
        require_full_session(request)  # 224(c): prize payouts are payee money, session-only
        return Response({"winners": pc_payouts.payable(pk, actor=request.user)})

    def post(self, request, pk):
        return Response(pc_payouts.record_payout(pk, actor=request.user, data=request.data), status=201)


class MemberPeoplesChoice(MemberView):
    @schema(summary="Read my People's Choice ballot", response=PeoplesChoiceBallotRead, description="Your ballot: whether you can vote now and why not, the project you "
                                             "chose, and your own team's projects. No counts.")
    def get(self, request, pk, makerspace_id):
        event = self.event(request, pk, makerspace_id)
        return Response(PeoplesChoiceBallotRead(votes.ballot(event, actor=request.user)).data)


class MemberPeoplesChoiceVote(MemberView):
    throttle_scope = "peoples_choice_vote"
    standing_gate = False  # an unaffiliated account may vote (486 / #181 S3): no event standing to require

    @schema(summary="Cast or change my People's Choice vote", request=PeoplesChoiceVoteInput, response=PeoplesChoiceBallotRead,
            description="Cast or change your one vote (expected_version is your ballot's version, 0 at first). "
                        "403 own_project, attendees_only, voided, closed; per-account throttle.")
    def post(self, request, pk, makerspace_id):
        self.event(request, pk, makerspace_id)
        return Response(votes.cast(pk, actor=request.user, data=request.data))


class PublicPeoplesChoice(PublicGalleryBase):
    @schema(summary="Read the public People's Choice award", response=PeoplesChoicePublicRead, public=True)
    def get(self, request, public_token):
        event = public_event(public_token=public_token, request_context=request)
        return Response(PeoplesChoicePublicRead(results.public_projection(event)).data)
