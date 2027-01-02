"""Owner history is core and identity-bound, independent of membership/Events."""
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.response import Response
from apps.accounts.account_kind_guards import require_member_account
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.origin_scope import origin_scoped_makerspace_id
from apps.makerspaces.servability import servable_q
from .authority import require_payout_session
from .http import PrivateView, obligation, body, paginate
from . import serializers as s
from . import serializers_responses as r
from . import payee_workflow
from .obligation_models import EventPayoutObligation
from .queries import allowed_actions, summary
from .reason_codes import reason_codes
from .retention_policy import payee_purge_days


class MemberPayoutListView(PrivateView):
    @extend_schema(tags=["Event payouts"], summary="List my event payouts", responses={200: r.PayoutPage, **s.ERRORS})
    def get(self, request):
        actor = require_payout_session(request)
        require_member_account(actor)
        # The list is narrowed to the rows the detail view would authorize, never checked row by
        # row: one space the member is restricted in must not hide what every other space owes.
        restricted = MakerspaceMembership.objects.filter(user=actor).exclude(status="active")
        rows = (EventPayoutObligation.objects.filter(servable_q("makerspace"), owner_member=actor)
                .exclude(makerspace_id__in=restricted.values("makerspace_id"))
                .select_related("makerspace", "current_revision").order_by("-created_at", "pk"))
        origin_id = origin_scoped_makerspace_id(request)
        if origin_id is not None:
            rows = rows.filter(makerspace_id=origin_id)
        return paginate(request, rows, lambda row: summary(row, request=request, owner=True))


class MemberPayoutDetailView(PrivateView):
    @extend_schema(tags=["Event payouts"], summary="Get my event payout", responses={200: r.MemberPayoutDetail, **s.ERRORS})
    def get(self, request, obligation_id):
        row = obligation(request, obligation_id, owner=True)
        return Response({**summary(row, request=request, owner=True), "payee": payee_workflow.detail_projection(payee_workflow.current(row)),
            "entries": list(row.entries.values("id", "amount_minor", "currency", "method", "reference", "paid_at", "amends_id", "is_void")),
            "reason_codes": reason_codes()})


class MemberPayeeView(PrivateView):
    @extend_schema(tags=["Event payouts"], summary="Get my payee details and routing options",
                   responses={200: r.OwnerPayeeContext, **s.ERRORS})
    def get(self, request, obligation_id):
        from .templates import configured_templates, template_descriptors
        row = obligation(request, obligation_id, owner=True)
        return Response({"payee": payee_workflow.detail_projection(payee_workflow.current(row)),
            "templates": sorted(configured_templates(row.makerspace_id)[0]),
            "routing_document_methods": sorted(configured_templates(row.makerspace_id)[1]),
            "template_definitions": template_descriptors(row.makerspace_id) if row.state == "open" else [],
            "disclosure_version": 1, "disclosure": "Routing details are used for this obligation and are visible to finance. "
                f"Details and routing documents are purged {payee_purge_days()} days after full payment or finance cancellation, unless a finance hold applies. "
                "They are not saved to Saved details.",
            # The owner's actions on this obligation, so the form can gate on the published names (F13).
            "allowed_actions": allowed_actions(row, request=request, owner=True)})

    @extend_schema(tags=["Event payouts"], summary="Submit my payee details",
                   request=s.OwnerPayeeCommand, responses={200: s.PayoutResultSerializer, **s.ERRORS})
    def put(self, request, obligation_id):
        obligation(request, obligation_id, owner=True)
        return Response(payee_workflow.put(request=request, obligation_id=obligation_id, data=body(request, s.OwnerPayeeCommand)))

    @extend_schema(tags=["Event payouts"], summary="Delete my eligible payee details", request=s.OwnerPayeeDeleteCommand,
                   responses={200: s.PayoutResultSerializer, **s.ERRORS, 423: OpenApiResponse(s.ErrorSerializer, description=(
                       "payee_retained_for_unpaid_obligation: money is still owed, so the details are kept; "
                       "payee_retention_active: the post-payment retention window has not elapsed (1226)."))})
    def delete(self, request, obligation_id):
        obligation(request, obligation_id, owner=True)  # authorize before the body: a stranger's bad body is the same 404
        return Response(payee_workflow.delete(request=request, obligation_id=obligation_id,
            data=body(request, s.OwnerPayeeDeleteCommand)))


class MemberPayeeRevealView(PrivateView):
    @extend_schema(tags=["Event payouts"], summary="Reveal my payee details",
                   request=s.PayeeRevealCommand, responses={200: s.RevealSerializer, **s.ERRORS})
    def post(self, request, obligation_id):
        obligation(request, obligation_id, owner=True)
        return Response(payee_workflow.reveal(request=request, obligation_id=obligation_id,
            data=body(request, s.PayeeRevealCommand), owner=True))
