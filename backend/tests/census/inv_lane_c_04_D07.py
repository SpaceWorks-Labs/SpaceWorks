"""Lane C inventory shard, part 4 (C2): settlements, loan accountability, member refunds and refund policies.

Importing never touches the database. Rows come from the production writers: `maker_checker.propose` (second actor),
`evidence.services_upload.issue_upload` (return photo, storage double through its `presigner` parameter) and
`workflow.return_items` (the real return that records the damaged item), `services_refund_cases.request_refund`,
`create_gift` + `apply_reconciliation` (a paid charge), and the refund-policy serializer the staff PUT uses.
"""
from decimal import Decimal

MARK = "d07-lane-c4"
SETTLEMENT_ROUTES = frozenset({"settlement-confirm", "settlement-reject"})
LOAN_ROUTES = frozenset({"loan-accountability-charge"})
REFUND_ROUTES = frozenset({"member-refund-request", "member-refund-withdraw"})


def _admitted(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


def settlement(operation, world):
    """An AWAITING confirmation PROPOSED by a second staff person: the home actor is the checker (a second person is required)."""
    if operation.bare_name not in SETTLEMENT_ROUTES:
        return {}
    from datetime import timedelta
    from django.db import transaction
    from django.utils import timezone
    from apps.payments import maker_checker
    from apps.payments.donations.sponsors import raise_charge
    from apps.payments.models import Payment, SettlementConfirmation
    from tests.census.inv_lane_c_02_D07 import _sponsor
    from tests.census.inv_lane_c_03_D07 import second_staff
    maker = second_staff(world).user
    row = SettlementConfirmation.objects.filter(payment__makerspace=world.space, proposed_by=maker,
                                                status=SettlementConfirmation.Status.AWAITING).first()
    if row is None:
        with _admitted(world):
            _charge, payment = raise_charge(_sponsor(world), actor=world.actor, amount=Decimal("55.00"), description=MARK)
            with transaction.atomic():
                locked = Payment.objects.select_for_update(of=("self",)).get(pk=payment.pk)
                row = maker_checker.propose([locked], maker, {"method": "cash", "reference": MARK,
                                                              "received_at": timezone.now() - timedelta(hours=1)})[0]
    world.objects[row._meta.label] = row
    return {"confirmation_id": row.pk}


def loan_accountability(operation, world):
    """An issued loan whose item came back DAMAGED through `workflow.return_items`, with a return photo made by the evidence presign."""
    if operation.bare_name not in LOAN_ROUTES:
        return {}
    from apps.evidence.models import EvidencePhoto
    from apps.evidence.services_upload import issue_upload
    from apps.hardware_requests import workflow
    from apps.hardware_requests.models import RequesterAccountability
    from tests.return_helpers import make_issued_request, make_product
    row = RequesterAccountability.objects.filter(makerspace=world.space, request_item__product__name=f"{MARK}-lens").first()
    if row is None:
        product = make_product(world.space, name=f"{MARK}-lens")
        request = make_issued_request(world.space, world.actor, [(product, 1)])
        with _admitted(world):
            photo, _data = issue_upload(
                world.space, actor=world.actor, evidence_type=EvidencePhoto.EvidenceType.RETURN, content_type="image/png",
                consumption_state=EvidencePhoto.ConsumptionState.UNCONSUMED,
                presigner=lambda key, content_type, **options: {"url": "https://storage.example.test/" + key, "fields": {}})
            item = request.items.get()
            workflow.return_items(world.actor, request, photo.pk, "Checked at return.", request.assigned_box.code,
                                  [{"item_id": item.pk, "returned": 0, "damaged": 1, "missing": 0}])
        row = RequesterAccountability.objects.get(request=request)
    world.objects[row.request._meta.label] = row.request
    world.objects[row._meta.label] = row
    return {"request_id": row.request_id, "accountability_id": row.pk}


def paid_gift(world, amount):
    """A gift of the actor settled offline through the maker-checker writer (a PAID charge the member owns)."""
    from tests.census.inv_lane_c_02_D07 import _settle
    from tests.census.inv_lane_c_03_D07 import _donor
    from apps.payments.donations.models_donations import Donation
    from apps.payments.donations.services import create_gift
    from apps.payments.models import Payment
    donation = Donation.objects.filter(makerspace=world.space, donor=world.actor, amount=amount).first()
    if donation is None:
        with _admitted(world):
            donation, _payment = create_gift(world.space, _donor(world, "d07-lane-c-refund@example.test"), amount=amount,
                                             note=MARK, source=Donation.Source.DESK, actor=world.actor)
    return _settle(world, Payment.objects.get(makerspace=world.space, subject_type="donation", subject_id=donation.pk))


def member_refund(operation, world):
    if operation.bare_name not in REFUND_ROUTES:
        return {}
    from apps.payments.models import RefundCase
    from apps.payments.services_refund_cases import request_refund
    if operation.bare_name == "member-refund-request":
        return {"payment_id": paid_gift(world, Decimal("25.07")).pk}
    payment = paid_gift(world, Decimal("25.08"))
    case = RefundCase.objects.filter(payment=payment).first()
    if case is None:
        with _admitted(world):
            case = request_refund(payment, member=world.actor, reason=MARK)
    world.objects[case._meta.label] = case
    return {"case_id": case.pk}


def pay_link(operation, world):
    """A PENDING account-less charge (a sponsor's, `member=None`): the pay-link is for payers without an account."""
    if operation.bare_name != "payment-pay-link":
        return {}
    from apps.payments.donations.models_sponsors import SponsorshipCharge
    from apps.payments.donations.sponsors import raise_charge
    from apps.payments.models import Payment
    from tests.census.inv_lane_c_02_D07 import _sponsor
    sponsor = _sponsor(world)
    charge = SponsorshipCharge.objects.filter(makerspace=world.space, sponsor=sponsor, description=MARK + "-link").first()
    if charge is None:
        with _admitted(world):
            charge, _payment = raise_charge(sponsor, actor=world.actor, amount=Decimal("45.00"), description=MARK + "-link")
    return {"payment_id": Payment.objects.get(makerspace=world.space, subject_type="sponsorship", subject_id=charge.pk).pk}


def refund_policy(operation, world):
    """A per-plan membership refund policy written by the serializer the staff PUT uses."""
    if operation.bare_name != "refund-policy-plan":
        return {}
    from apps.makerspaces.models import MembershipPlan
    from apps.payments.models import MakerspacePaymentSettings, RefundPolicy
    from apps.payments.serializers_refund_policies import RefundPolicySerializer
    from tests.census.adapters.d07_models import local_row
    plan = MembershipPlan.objects.filter(makerspace=world.space).order_by("pk").first() or local_row(MembershipPlan, world)
    policy = RefundPolicy.objects.filter(makerspace=world.space, area="membership", plan=plan).first()
    if policy is None:
        payload = RefundPolicySerializer(
            RefundPolicy(makerspace=world.space, area="membership", plan=plan), data={"full_within_days": 14, "partial_percent": 50},
            context={"currency": MakerspacePaymentSettings.for_makerspace(world.space).default_currency, "area": "membership"})
        payload.is_valid(raise_exception=True)
        with _admitted(world):
            policy = payload.save(updated_by=world.actor)
    world.objects[policy._meta.label] = policy
    return {"plan_id": plan.pk}


BUILDERS = (settlement, loan_accountability, member_refund, refund_policy, pay_link)
