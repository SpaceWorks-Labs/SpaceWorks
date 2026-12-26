"""Fixture facts for D09 mounts whose full input depends on owned rows."""
from contextlib import ExitStack, contextmanager
from datetime import timedelta
from decimal import Decimal


MACHINE_PAYMENTS = {"admin-machine-service-payment-mark-offline", "admin-machine-service-payment-waive"}
PENDING_PAYMENTS = {"payment-reconciliation-mark-offline", "payment-reconciliation-bulk-mark-offline",
                    "payment-reconciliation-bulk-waive"}
REFUND_CASES = {"refund-case-approve", "admin-bulk-refund-cases"}
ADMISSION = {"member-admission-form", "membership-request-resubmit"}


@contextmanager
def mount_inputs(operation, world):
    from django.test import override_settings
    from pytest import MonkeyPatch
    from tests.census.adapters.d07_sweep_batch02_rows import RETURN_ROUTES, return_command, return_evidence_io
    from tests.census.adapters.d09_event_mounts import event_mount_inputs, owns_event_mount
    from tests.census.adapters.d09_protocol_mounts import protocol_inputs

    name = operation.name.rsplit(":", 1)[-1]
    bindings, values = {}, {}
    with ExitStack() as stack:
        if owns_event_mount(operation):
            stack.enter_context(override_settings())
            bindings, values = event_mount_inputs(operation, world)
        elif name in MACHINE_PAYMENTS | PENDING_PAYMENTS | REFUND_CASES | {"member-issues"}:
            bindings, values = money_inputs(name, world)
        elif name in ADMISSION:
            values = admission_inputs(name, world)
        elif name == "admin-quiz-attempt-grade":
            bindings, values = quiz_grade_inputs(world)
        elif name == "events-programme-admin-application-stage-review-submit":
            # 1290 sweep: each transport's review panel has its own applicant;
            # backend/apps/events/hackathons/views_stage_reviews.py:43-54
            from tests.organizations import test_org_authority

            make_user = test_org_authority.make_user
            patch = stack.enter_context(MonkeyPatch.context())
            patch.setattr(test_org_authority, "make_user",
                          lambda username, **fields: make_user(f"{username}-{world.space.pk}", **fields))
        elif name in RETURN_ROUTES:
            # 1290 sweep: use actual issued stock and its reserved return evidence; backend/apps/hardware_requests/serializers_handover.py:77-106
            bindings, values = return_command(world, stack.enter_context(return_evidence_io()))
        elif name == "public-tool-return":
            values = public_return_inputs(world, stack.enter_context(return_evidence_io()))
        elif name == "admin-card-photo-batch-files":
            # 1290 sweep: retain private bytes through the real photo-batch intake; backend/apps/card_designs/photo_batch.py:84-133
            from tests.census.adapters.d07_sweep_batch05_cards import storage

            stack.enter_context(storage())
        elif (name, operation.method) == ("admin-platform-firebase-web-settings", "PATCH"):
            # 1290 sweep: the web project must match the local deployment credential;
            # backend/apps/integrations/views_firebase_web_settings.py:27-35
            from django.conf import settings
            from tests.accounts.mfa_helpers import _TEST_KEY

            stack.enter_context(override_settings(API_CLIENT_ENC_KEY=settings.API_CLIENT_ENC_KEY or _TEST_KEY))
            bindings, values = protocol_inputs(name, operation.method, world)
        elif name == "auth-account-merge-prove":
            # 1290 sweep: let the real proof writer issue both codes, capturing only delivery;
            # backend/apps/accounts/account_merge_proofs.py:41-77, backend/apps/accounts/views_account_merge.py:73-84
            from django.conf import settings
            from types import SimpleNamespace
            from tests.census.inv_lane_c_06_D07 import environment

            verified_actor(world)
            provided = SimpleNamespace(API_CLIENT_ENC_KEY=settings.API_CLIENT_ENC_KEY)
            environment(SimpleNamespace(bare_name=name), provided, stack.enter_context(MonkeyPatch.context()))
            stack.enter_context(override_settings(API_CLIENT_ENC_KEY=provided.API_CLIENT_ENC_KEY))
        else:
            bindings, values = protocol_inputs(name, operation.method, world)
        yield bindings, values


def public_return_inputs(world, storage):
    from apps.boxes.models import QrCode
    from apps.evidence.models import EvidencePhoto
    from apps.hardware_requests.self_checkout_workflow import checkout_tool
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_sweep_batch02_rows import stage_evidence
    from tests.census.inv_lane_a_01_D07 import _ensure_member
    from tests.p3_fixbe_helpers import staff_presence
    from tests.return_helpers import make_product

    _ensure_member(world)
    with boundary_tenant_write(world.space.pk):
        staff_presence(world.actor, world.space)
        product = make_product(world.space, public_self_checkout_enabled=True)
        qr = QrCode.objects.create(makerspace=world.space, target_type="product", target_id=product.pk)
        issued = stage_evidence(world, storage, EvidencePhoto.EvidenceType.ISSUE)
        loan = checkout_tool(world.space, world.actor, qr.payload, evidence_id=issued.pk)
        returned = stage_evidence(world, storage, EvidencePhoto.EvidenceType.RETURN)
    world.objects["d09_public_return_loan"] = loan
    return {"payload": qr.payload, "evidence_id": returned.pk, "remark": "Returned in good condition"}


def verified_actor(world):
    from django.utils import timezone

    actor = world.actor
    actor.email = actor.email or f"{world.space.slug}@example.test"
    actor.email_verified_at = actor.email_verified_at or timezone.now()
    actor.phone = actor.phone or "+919876543210"
    stamp = actor.email_verified_at
    actor.save(update_fields=["email", "phone"])
    actor.email_verified_at = stamp  # a new address clears its stamp, so the stamp is saved after it
    actor.save(update_fields=["email_verified_at"])
    return actor


def money_inputs(name, world):
    from django.utils import timezone
    from apps.makerspaces.models import MakerspaceMembership
    from apps.payments.models import Payment
    from apps.payments.services import create_payment
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row

    if name in REFUND_CASES | {"member-issues"}:
        booking = member_booking(world)
        if name == "member-issues":
            # 1290 sweep: report from exactly one owned booking; backend/apps/maintenance/repairs/serializers_actions.py:28-49
            return {}, {"makerspace_id": world.space.pk, "booking_id": booking.pk}
        return {}, {}  # D07's refund builder settles this booking and opens the case.

    # 1290 sweep: charge a subject of the correct local domain before binding the payment;
    # backend/apps/payments/services.py:36-47, backend/apps/admin_api/views_payments.py:31-46,
    # backend/apps/payments/views_reconciliation.py:103-144,186-235
    if name in MACHINE_PAYMENTS:
        from apps.machines.models import MachineServiceRequest

        subject = local_row(MachineServiceRequest, world)
        kind = Payment.SubjectType.MACHINE_SERVICE_REQUEST
        owner = subject.requester
    else:
        from tests.census.inv_lane_a_01_D07 import _ensure_member

        _ensure_member(world)
        subject = MakerspaceMembership.objects.get(makerspace=world.space, user=world.actor, status="active")
        kind, owner = Payment.SubjectType.MAKERSPACE_MEMBERSHIP, world.actor
    with boundary_tenant_write(world.space.pk):
        payment = create_payment(makerspace=world.space, subject_type=kind, subject_id=subject.pk, member=owner,
                                 amount=Decimal("40.00"), currency="usd", created_by=world.actor)
    assert (payment.makerspace_id, payment.subject_type, payment.subject_id, payment.status) == (
        world.space.pk, kind, subject.pk, Payment.Status.PENDING)
    world.objects[Payment._meta.label] = payment
    receipt = {"settlement": {"method": "cash", "reference": "D09-RECEIPT", "received_at": timezone.now().isoformat()}}
    if name in MACHINE_PAYMENTS:
        return {"pk": payment.pk}, receipt if name.endswith("mark-offline") else {}
    if name == "payment-reconciliation-mark-offline":
        return {"payment_id": payment.pk}, receipt
    return {}, {**receipt, "ids": [payment.pk]} if name.endswith("mark-offline") else {"ids": [payment.pk]}


def member_booking(world):
    # 1290 sweep: bind an owned, confirmed booking to the refund or issue selector;
    # backend/apps/bookings/services_bookings.py:84-137, backend/apps/maintenance/repairs/reporting.py:53-64
    from django.utils import timezone
    from apps.bookings.models import Booking, BookableSpace
    from apps.bookings.services_bookings import create_booking
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.inv_lane_a_01_D07 import _ensure_member

    actor = verified_actor(world)
    _ensure_member(world)
    start = (timezone.now() + timedelta(days=5)).replace(hour=12, minute=0, second=0, microsecond=0)
    with boundary_tenant_write(world.space.pk):
        room = BookableSpace.objects.create(makerspace=world.space, name="D09 refund or issue room",
                                            approval_mode=BookableSpace.ApprovalMode.INSTANT)
        booking = create_booking(room, member=actor, actor=actor, starts_at=start, ends_at=start + timedelta(hours=1))
    assert (booking.space.makerspace_id, booking.member_id, booking.status) == (
        world.space.pk, actor.pk, Booking.Status.CONFIRMED)
    world.objects[Booking._meta.label] = booking
    return booking


def admission_inputs(name, world):
    # 1290 sweep: require a verified account and create the own request at the correct join stage;
    # backend/apps/makerspaces/views_admission_form.py:36-72, backend/apps/makerspaces/membership_join_order.py:87-118
    from apps.makerspaces import membership_services
    from apps.makerspaces.membership_admission_settings import update_settings
    from apps.makerspaces.models import MembershipRequest
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.makerspaces.test_join_order_975 import SCHEMA

    actor = verified_actor(world)
    with boundary_tenant_write(world.space.pk):
        settings = {"join_mode": "approval"}
        if name == "member-admission-form":
            settings.update(join_order="request_first", application_schema=SCHEMA)
        update_settings(actor, world.space, settings)
        if name == "membership-request-resubmit":
            return {}
        membership_services.request_membership(actor, world.space)
        row = MembershipRequest.objects.get(makerspace=world.space, user=actor)
        accepted = membership_services.approve_request(actor, row, world.space.roles.get(slug="member"))
    assert accepted.state == "accepted_awaiting_form"
    return {"application_answers": {"why": "Build a workshop project"}}


def quiz_grade_inputs(world):
    # 1290 sweep: submit the open answer from a local active member before constructing its grading input;
    # backend/apps/forms_quiz/services_attempts.py:54-81, backend/apps/forms_quiz/views_results.py:113-128
    from apps.forms_quiz import services_attempts
    from apps.forms_quiz.models import Quiz, QuizAttempt
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    from tests.events.checkin_helpers import make_member

    quiz = local_row(Quiz, world)
    learner = make_member(world.space, username="d09-quiz-learner")
    with boundary_tenant_write(world.space.pk):
        attempt = services_attempts.submit_attempt(learner, quiz, {"c1": {"option_id": "b"}, "o1": "A census answer"})
    assert (attempt.quiz_id, attempt.membership.user_id, attempt.status) == (quiz.pk, learner.pk, QuizAttempt.Status.PENDING_REVIEW)
    world.objects[QuizAttempt._meta.label] = attempt
    return {"pk": attempt.pk}, {"scores": {"o1": 2}}
