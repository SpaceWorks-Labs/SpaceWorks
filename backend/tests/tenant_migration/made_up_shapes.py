"""What a made-up row needs beyond its field types: the few kinds whose own checks tie columns together.

Each shape answers the columns it sets; `another(label, **columns)` adds a second row of a kind when one
row must name two different ones. A name that starts with an underscore is set on the object, not a column.
Insert guards of PostgreSQL count too: a round must be open for a vote, a receipt must match its payment.
"""
import hashlib
from uuid import uuid4

from django.utils import timezone

SHAPES = {}


def shape(label):
    def keep(function):
        SHAPES[label] = function
        return function
    return keep


def _none(*names):
    return dict.fromkeys(names)


def _one_of(made, type_field, targets):
    """Exactly one target: the first kind that has a row, and None for the others."""
    kind = next(kind for kind, (_field, label) in targets.items() if label in made)
    values = {f"{field}_id": None for field, _label in targets.values()}
    field, label = targets[kind]
    return {**values, type_field: kind, f"{field}_id": made[label].pk}


@shape("events.HackathonConfig")
def _hackathon(_made, _another):
    return _none("storage_budget_bytes")  # the app refuses a limit below what the files already use


@shape("payments.EventPayoutObligationRevision")
def _payout_decision(_made, _another):
    return {"sequence": 1, **_none("previous_revision_id")}  # the first decision follows no other


@shape("makerspaces.PublicHandle")
def _handle(made, _another):
    return {"makerspace_id": made["makerspaces.Makerspace"].pk, "handle": "made-up-space",
            **_none("user_id", "profile_id", "organization_id")}


@shape("card_designs.CardDesign")
def _card_design(made, _another):
    return {"domain": "event_card", "event_id": made["events.Event"].pk, "document": {"version": 1},
            **_none("plan_id", "title_id", "programme_id", "organization_id", "ticket_type_id", "card_role",
                    "published_document", "published_revision")}


@shape("events.EventAnswerDerivation")
def _derivation(made, _another):
    from apps.encryption.models import MakerspaceEncryptionKey
    from apps.encryption.services import unwrap_dek
    from apps.events.answer_derivations.crypto import encrypt_source

    space, pk = made["makerspaces.Makerspace"].pk, 1_000_001  # the sealed text names its own row
    key = MakerspaceEncryptionKey.objects.get(makerspace_id=space, status="active")
    return {"id": pk, "registration_id": made["events.EventRegistration"].pk, "question_id": "birth-date",
            "source_dob_envelope": encrypt_source(
                "2000-01-01", pk=pk, makerspace_id=space, version=key.version, dek=unwrap_dek(key)),
            "event_date_revision": 1, "version": 1, "source_history": [], "_workflow_write": True,
            **_none("application_id", "role_assignment_id")}


@shape("events.EventAttendanceCertificate")
def _certificate(made, _another):
    registration = made["events.EventRegistration"]
    return {"event_id": registration.event_id, "registration_id": registration.pk,
            "recipient_member_id": registration.member_id, "content_type": "application/pdf", "status": "pending",
            **_none("role_assignment_id", "response_id", "award_id", "result_revision_id", "template_revision_id")}


@shape("events.EventHelpAction")
def _help_action(_made, _another):
    return _none("from_assignment_id", "to_assignment_id")  # both must be mentors


@shape("events.EventCertificateTemplateRevision")
def _certificate_design(_made, _another):
    return {"parameters": {"title": "Thank you"}, "certificate_kind": "", "artwork_id": None}


@shape("events.EventCertificateArtwork")
@shape("events.EventCertificateLibraryArtwork")
def _artwork(_made, _another):
    """Its upload is finished: one that is not stays behind, and the app lets no revision name it."""
    key = f"made-up/{uuid4().hex}"  # the walk's stub storage answers the key's own bytes
    return {"object_key": key, "sha256": hashlib.sha256(key.encode()).hexdigest(), "size_bytes": len(key),
            "promoted_at": timezone.now()}


@shape("events.EventFeedbackSurvey")
def _survey(_made, _another):
    return {"questions": [{"id": "rating", "label": "Rating", "type": "number", "options": [], "required": True}],
            "answered_question_ids": [], "anonymous": False}


@shape("events.EventStageForm")
def _stage_form(_made, _another):
    return {"stage": "application", "activation_point": "", "version": 1, "opening_mode": "trigger",
            "due_mode": "after_trigger", "due_after_seconds": 3600,
            **_none("opens_at", "opening_offset_seconds", "due_at", "due_event_offset_seconds")}


@shape("events.EventStationBinding")
def _station(_made, another):
    return {"station_id": another("makerspaces.Station", kind="event_checkin").pk}


@shape("events.FinalistAdvance")
def _finalists(_made, another):
    return {"target_round_id": another("events.JudgingRound").pk, "selection": "manual"}


@shape("events.HackathonParticipantAsset")
def _resume(_made, _another):
    return {"kind": "resume", "purpose": "resume", "extension": "pdf", "state": "reserved",
            "declared_bytes": 1, "effective_cap": 5}


@shape("events.JudgePairwiseComparison")
def _pair(_made, another):
    second = another("events.JudgingRound", state="open", min_reviews=3)
    return {"current_id": another("events.JudgeAssignment", round_id=second.pk).pk}


@shape("events.JudgeRankingChoice")
def _ranking(made, another):
    assignment = made["events.JudgeAssignment"]
    ballot = another("events.JudgeRankingBallot", round_id=assignment.round_id,
                     judge_id=assignment.judge_role_assignment_id, batch=assignment.batch)
    return {"ballot_id": ballot.pk, "assignment_id": assignment.pk, "rank": 1}


@shape("events.JudgeScore")
def _score(_made, _another):
    return {"criterion_values": {}, "submitted_at": None}


@shape("events.JudgingCriterion")
def _criterion(_made, another):
    return {"round_id": another("events.JudgingRound", state="draft", min_reviews=3).pk}


@shape("events.JudgingRound")
def _round(_made, _another):
    return {"mode": "pairwise", "state": "open", "min_reviews": 3, **_none("opens_at", "closes_at")}


@shape("events.ParticipantSponsorResumeConsent")
def _resume_consent(made, _another):
    asset = made["events.HackathonParticipantAsset"]
    return {"participant_asset_id": asset.pk, "member_id": asset.member_id, "asset_sha256": asset.sha256,
            "purpose": "recruiting", "state": "granted", "revoked_at": None}


@shape("events.SubmissionAsset")
def _project_file(_made, _another):
    key = f"made-up/{uuid4().hex}"  # the walk's stub storage answers the key's own bytes
    return {"object_key": key, "state": "ready", "scan_status": "clean", "ready_at": timezone.now(),
            "sha256": hashlib.sha256(key.encode()).hexdigest(), "actual_bytes": len(key),
            "declared_bytes": len(key), "effective_cap": 100, **_none("expires_at", "expired_at", "deleted_at")}


_THINGS = {"machine": ("machine", "machines.Machine"), "inventory_product": ("product", "inventory.InventoryProduct"),
           "inventory_asset": ("asset", "inventory.InventoryAsset")}


@shape("maintenance.IssueReport")
def _issue(made, _another):
    return _one_of(made, "subject_type", {**_THINGS, "bookable_space": ("room", "bookings.BookableSpace")})


@shape("maintenance.TechnicianCoverage")
def _coverage(made, _another):
    return {"kind": "machine_type", "machine_type_id": made["machines.MachineType"].pk, "room_id": None}


@shape("maintenance.WorkOrder")
def _work_order(made, _another):
    return _one_of(made, "subject_type", {**_THINGS, "bookable_space": ("space", "bookings.BookableSpace")})


@shape("operations.ReportMetricRollup")
def _rollup(_made, _another):
    return {"dimensions": {"status": "open"}}


@shape("payments.EventPayoutEntry")
def _payout(_made, _another):
    return {"amount_minor": 1, "is_void": False, "amends_id": None, "currency": "inr"}


@shape("payments.EventPayoutObligation")
def _obligation(_made, _another):
    return {"approved_minor": 5, "state": "open", "currency": "inr"}


@shape("payments.FinanceAttachment")
def _payout_file(made, _another):
    debt = made["payments.EventPayoutObligation"]
    return {"obligation_id": debt.pk, "event_id": debt.event_id, "owner_member_id": debt.owner_member_id}


@shape("payments.LedgerEntry")
def _ledger(_made, _another):
    return {"kind": "expense", "domain": "general", "category": "rent", "source_kind": "manual", "source_id": "",
            "currency": "inr", "amount": 5, "void_reason": "", **_none("machine_type_id", "voided_at", "voided_by_id")}


@shape("payments.ManualSettlement")
def _settlement(_made, _another):
    return {"amount": 5, "currency": "inr", "amends_id": None}


@shape("payments.Payment")
def _payment(made, _another):
    registration = made["events.EventRegistration"]
    return {"subject_type": "event_registration", "subject_id": registration.pk, "member_id": registration.member_id,
            "currency": "inr", "amount": 5, "programme_generation": 0, "status": "paid_offline",
            **_none("online_rail", "stripe_checkout_session_id", "stripe_payment_intent_id")}


@shape("payments.PaymentDocument")
def _receipt(made, _another):
    return {"kind": "receipt", "settlement_id": made["payments.ManualSettlement"].pk, "sequence": 1, "amount": 5,
            "currency": "inr", "issuer": {"name": "Made-up space"}, "branding_logo_key": "",
            "branding_logo_sha256": "", "tax_breakdown": None, "number_series": "",
            "lines": [{"label": "Ticket", "quantity": "1", "unit_amount": "5", "total": "5"}],
            **_none("refund_id", "reverses_id", "fy_start")}


@shape("payments.PriceOverride")
def _price(made, _another):
    return {"mode": "free", **_none("amount", "cap"), **_one_of(made, "target_type", {
        "inventory_product": ("product", "inventory.InventoryProduct"), "machine": ("machine", "machines.Machine"),
        "consumable_pool": ("pool", "machines.MachineConsumablePool"),
        "bookable_space": ("room", "bookings.BookableSpace")})}


@shape("tenant_migration.ExternalTenantReference")
def _external_reference(_made, _another):
    return {"source_model_label": "warranty.Warranty", "field_name": "asset", "source_object_id": "70",
            "target_model_label": "", "target_object_id": "",
            "snapshot": {"source_id": 7, "target_model_label": "inventory.InventoryAsset", "state": "deleted",
                         "label": "Drill"}}


@shape("payments.Refund")
def _refund(_made, _another):
    return {"provider": "manual", "status": "succeeded", "method": "cash", "amount": 1, "currency": "inr",
            "refunded_at": timezone.now(), "settled_at": timezone.now(), "external_refund_id": None, "amends_id": None}
