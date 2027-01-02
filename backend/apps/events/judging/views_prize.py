"""Hack-money prize money HTTP adapters (#180 G3-G6/G8/G16, #181 G7). Nothing here moves money:
payouts stay hand-recorded, recoveries never charge anyone, claims are masked on every read."""

from drf_spectacular.utils import extend_schema_view
from rest_framework.response import Response

from apps.accounts.reauthentication import require_recent_reauth
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.payments.payout_session import require_full_session, require_own_payout_session
from apps.makerspaces.space_relation import hide_from_strangers

from . import prize_claims, prize_outcomes, prize_reads, prize_shares
from .api_common import MemberView, PrivateView, StaffPayoutView, paginated, schema
from .prize_access import admit_finance_read, finance_event, payee_action, read_key
from .serializers import CommandInput
from .serializers_prize import (
    AwardSplitRead, PrizeClaimInput, ClaimRead, ForfeitInput, FulfilInput, MyPrizeRead, OutcomeRead, PrizePoolRead,
    PublicPrizeRead, RecoveryResolveInput, RevealInput, RevealRead, ShareRespondInput, SplitInput, StaffClaimRow,
)


class AdminPrizeSplit(StaffPayoutView):
    @schema(summary="Record an agreed prize split", request=SplitInput, response=AwardSplitRead,
            description="Staff record a split the team agreed (every share confirmed). events.prize_claims. "
                        "409 payout_exists once a payout stands. "
                        "403 full_session_required outside an interactive browser session.")
    def post(self, request, pk, award_id):
        return Response(prize_shares.record_split(pk, award_id, actor=request.user, data=request.data))


class PrizeFulfil(StaffPayoutView):
    @schema(summary="Record prize fulfilment", request=FulfilInput, response=OutcomeRead, status=201,
            description="A non-cash prize handed over or shipped, or a sponsor_direct prize the sponsor paid. "
                        "Never a ledger entry. "
                        "403 full_session_required outside an interactive browser session.")
    def post(self, request, pk, award_id):
        return Response(prize_outcomes.fulfil(pk, award_id, actor=request.user, data=request.data), status=201)


class PrizeForfeit(StaffPayoutView):
    @schema(summary="Forfeit a prize or share", request=ForfeitInput, response=OutcomeRead, status=201,
            description="After the claim window: an unpaid prize or share is forfeited. No ledger effect. "
                        "403 full_session_required outside an interactive browser session.")
    def post(self, request, pk, award_id):
        return Response(prize_outcomes.forfeit(pk, award_id, actor=request.user, data=request.data), status=201)


class PrizeOutcomes(PrivateView):
    @schema(summary="List prize outcomes", response=OutcomeRead(many=True), page=True,
            description="Fulfilments, sponsor payments, forfeits and recoveries (record_payment or the Event Manager). "
                        "403 full_session_required outside an interactive browser session.")
    def get(self, request, pk):
        require_full_session(request)  # 224(c): what was paid or is owed back, per person, session-only
        return paginated(request, prize_outcomes.listing(
            finance_event(request.user, pk), actor=request.user), OutcomeRead)


class PrizeRecoveryResolve(StaffPayoutView):
    @schema(summary="Resolve a prize recovery", request=RecoveryResolveInput, response=OutcomeRead, status=201,
            description="Close a recovery: 'repaid' writes a ledger receipt (prize_recovery); 'waived' needs a note. "
                        "403 full_session_required outside an interactive browser session.")
    def post(self, request, pk, outcome_id):
        return Response(prize_outcomes.resolve_recovery(pk, outcome_id, actor=request.user, data=request.data),
                        status=201)


class PrizeClaims(PrivateView):
    @schema(summary="List masked prize claims", response=StaffClaimRow(many=True), page=True,
            description="Every share with its claim: payee details and PAN are masked, never shown in full. "
                        "403 full_session_required outside an interactive browser session.")
    def get(self, request, pk):
        require_full_session(request)  # 224(c): payee details are payee money, session-only (decision 296 review)
        event = finance_event(request.user, pk)
        admit_finance_read(event, request.user, lambda fresh: finance_event(request.user, fresh.pk))
        with read_key(event.makerspace_id):
            return paginated(request, prize_reads.staff_claims(event, actor=request.user), StaffClaimRow)


class PrizeClaimVerify(StaffPayoutView):
    @schema(summary="Verify the winner's payee details", request=CommandInput, response=ClaimRead, description="Finance confirms a winner's payee details. "
                        "403 full_session_required outside an interactive browser session.")
    def post(self, request, pk, share_id):
        return Response(prize_claims.verify(pk, share_id, actor=request.user, data=request.data))


class PrizeClaimReveal(PrivateView):
    @staticmethod
    def require_reveal_session(request):
        require_full_session(request)
        require_recent_reauth(request)

    @schema(summary="Reveal the winner's payee details", request=RevealInput, response=RevealRead,
            description="Finance reads one winner's full payee details and PAN to pay them. Audited on every "
                        "release with its reason (never the values). 404 once the details are cleared. "
                        "409 idempotency_conflict if the operation ID is reused for different input. "
                        "403 full_session_required outside an interactive browser session; 403 "
                        "recent_reauth_required until the account was re-verified in the last ten minutes.")
    def post(self, request, pk, share_id):
        self.require_reveal_session(request)
        return Response(prize_claims.reveal(pk, share_id, actor=request.user, data=request.data))


class PrizePool(PrivateView):
    @schema(summary="Read the event prize pool", response=PrizePoolRead, description="G8: announced cash, sponsorship earmarked to the pool, paid, "
                                                "tax recorded, owed and recovered. "
                                                "403 full_session_required outside an interactive browser session.")
    def get(self, request, pk):
        require_full_session(request)  # 224(c): totals of prize payouts are payee money too, session-only
        event = finance_event(request.user, pk)  # decision 2237: the pool is money of every unit
        require_space_wide(request.user, event.makerspace_id, payee_action(request.user, event.makerspace_id))
        return Response(PrizePoolRead(prize_reads.prize_pool(event)).data)


class OwnPayoutView(MemberView):
    """A member's own prize money: the answer holds shares or payee details, so no token or API client (2458)."""

    def authorize_command(self, request, kwargs):
        require_own_payout_session(request)
        super().authorize_command(request, kwargs)


class MemberPrizeSplit(OwnPayoutView):
    @schema(summary="Propose a prize split", request=SplitInput, response=AwardSplitRead,
            description="The winning team's leader proposes how the prize is shared; members confirm each share. "
                        "403 full_session_required for access tokens and API clients.")
    def post(self, request, pk, makerspace_id, award_id):
        self.event(request, pk, makerspace_id)
        return Response(prize_shares.propose(pk, award_id, actor=request.user, data=request.data))


class MemberShareConfirm(OwnPayoutView):
    accept = True

    @schema(summary="Confirm my prize share", request=ShareRespondInput, response=AwardSplitRead,
            description="Answer a proposed prize share. 403 full_session_required for access tokens and API clients.")
    def post(self, request, pk, makerspace_id, share_id):
        self.event(request, pk, makerspace_id)
        return Response(prize_shares.respond(pk, share_id, actor=request.user, data=request.data, accept=self.accept))


@extend_schema_view(post=schema(summary="Decline my prize share", request=ShareRespondInput,
                                response=AwardSplitRead,
                                description="Answer a proposed prize share. 403 full_session_required for access tokens and API clients."))
class MemberShareDecline(MemberShareConfirm):
    accept = False


class MemberPrizeClaim(OwnPayoutView):
    @schema(summary="Submit my prize claim", request=PrizeClaimInput, response=ClaimRead,
            description="Give where to be paid (the space's accepted payee templates) and, optionally, a PAN. "
                        "Encrypted; returned masked. 409 claim_window_closed after the window."
                        " 403 full_session_required for access tokens and API clients.")
    def post(self, request, pk, makerspace_id, award_id):
        self.event(request, pk, makerspace_id)
        return Response(prize_claims.submit(pk, award_id, actor=request.user, data=request.data))


class MemberPrizeClaimRemove(OwnPayoutView):
    @schema(summary="Remove my prize claim details", request=CommandInput, response=ClaimRead,
            description="Remove my payee details and PAN while unpaid. 403 full_session_required for access tokens and API clients.")
    def post(self, request, pk, makerspace_id, award_id):
        self.event(request, pk, makerspace_id)
        return Response(prize_claims.remove(pk, award_id, actor=request.user, data=request.data))


class MyPrizes(MemberView):
    @schema(summary="List my event prizes", response=MyPrizeRead(many=True), page=True,
            description="My prizes in this space: status, my share, my payout (gross, tax, net) and my claim, masked. "
                        "403 full_session_required for access tokens and API clients.")
    def get(self, request, makerspace_id):
        require_own_payout_session(request)
        from .boundary import active_member
        active_member(request.user)
        hide_from_strangers(request.user, makerspace_id)  # a paused space is "not found", so is a missing one
        return paginated(request, prize_reads.my_prizes(request.user, makerspace_id), MyPrizeRead)


class PublicPrizes(PrivateView):
    from rest_framework.permissions import AllowAny
    permission_classes = [AllowAny]
    authentication_classes = []

    @schema(summary="List public event prizes", response=PublicPrizeRead(many=True), public=True,
            description="The event's prizes with kinds and amounts, only with 'show prize amounts publicly' on.")
    def get(self, request, public_token):
        from apps.events.submissions.gallery_projection import public_event
        event = public_event(public_token=public_token, request_context=request, gallery=False)
        return Response(PublicPrizeRead(prize_reads.public_prizes(event), many=True).data)
