"""Explicit machine access in module seeds, before function autouse fixtures run."""
from decimal import Decimal

from apps.machines.models import Machine, MachineType
from apps.machines.service_workflow import submit
from apps.payments.models import Payment
from apps.payments.services import create_payment
from tests.payments.account_helpers import make_payer
from tests.payments.test_models import configured_settings
from tests.payments.test_razorpay_provider import configure_razorpay
from tests.return_helpers import enable_online_rail, make_space


def settlement_world(slug, *, vendor="stripe"):
    space = make_space(slug)
    enable_online_rail(space, "machines")
    (configure_razorpay if vendor == "razorpay" else configured_settings)(space)
    payer = make_payer(slug + "-payer", space)
    kind = MachineType.objects.create(makerspace=space, slug="d02-paid", name="D02 paid type")
    # This row's real access policy admits members. Never patch the access guard.
    machine = Machine.objects.create(makerspace=space, machine_type=kind,
                                     name="D02 paid machine", open_to_all_members=True)
    subject = submit(machine, payer, member=payer, actor=payer, requester_name=payer.username,
                     contact_email=payer.email, contact_phone="", title="D02 webhook settlement")
    payment = create_payment(makerspace=space, subject_type=Payment.SubjectType.MACHINE_SERVICE_REQUEST,
        subject_id=subject.pk, member=payer, amount=Decimal("12.50" if vendor == "razorpay" else "5.00"),
        currency="inr" if vendor == "razorpay" else "usd", created_by=payer)
    if vendor == "razorpay":
        payment.online_rail = Payment.OnlineRail.NATIVE_PAYMENT_INTENT
        payment.external_order_id = "order_settlement"
        payment.save()
    else:
        Payment.objects.filter(pk=payment.pk).update(stripe_checkout_session_id="cs_census_d02")
    return space, payer, payment
