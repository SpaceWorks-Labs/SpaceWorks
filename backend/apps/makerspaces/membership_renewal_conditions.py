"""Per-plan renewal conditions (FEAT-RENEWAL, decision 960): hold, re-ask, renew-into, eligibility.

* `renewal_requires_approval` -- the AUTOMATIC next-term opening waits for staff approval;
* `renewal_reask_answers` / `renewal_reask_photo` -- it also waits for the member to re-confirm their
  application answers and/or send a current photo;
* `renew_into` -- the next term opens under another plan chosen server-side at renewal time by the
  member's age or years of membership;
* `renewal_extra_grace_days` -- added to the plan's grace (`MembershipPlan.effective_grace_days`).

A staff member opening a renewal term by hand IS the approval, so `create_term` is never gated: the
conditions guard the automatic path (`membership_renewals._open_next`) and the member's own re-confirmation.
"""
from datetime import date, timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.makerspaces.local_time import to_local

HELD_APPROVAL, HELD_REASK = "approval", "reask"
HELD_DETAILS = "details"  # join package (decision 10): a newly required question is unanswered


def renewal_group_eligible(membership, plan):
    """Whether the plan's optional smart group (FEAT-GROUPINGS) lets this member renew automatically.

    No group on the plan, or `membership.groupings` off for the space = everyone (the rule is dormant, like
    every other groupings feature). A group that is archived, from another space or no longer matches fails
    CLOSED: nobody renews on a rule that cannot be evaluated.
    """
    group_id = plan.renewal_smart_group_id
    if not group_id:
        return True
    from apps.makerspaces.membership_features import membership_feature_on
    if not membership_feature_on(membership.makerspace, "groupings"):
        return True
    from apps.groupings.models import SmartGroup
    from apps.groupings.smart import evaluate
    group = SmartGroup.objects.filter(pk=group_id, makerspace_id=membership.makerspace_id,
                                      archived_at__isnull=True).first()
    return bool(group and evaluate(group, membership))


def _years_between(start, end):
    return end.year - start.year - ((end.month, end.day) < (start.month, start.day))


def _dob(membership):
    """The member's date of birth from the application that admitted them, or None."""
    from apps.makerspaces.membership_admission_forms import answers_for
    from apps.makerspaces.models import MembershipRequest
    row = (MembershipRequest.objects.filter(makerspace_id=membership.makerspace_id, user_id=membership.user_id,
                                            state="active").order_by("-decided_at", "-pk").first())
    for answer in ((answers_for(row) or {}).get("answers", ()) if row else ()):
        if answer.get("type") == "date_of_birth" and isinstance(answer.get("value"), str):
            return answer["value"]
    return None


def target_plan(term, now=None):
    """The plan the NEXT term opens under: the current plan unless a renew-into rule applies."""
    from apps.makerspaces.models import MembershipPlan, MembershipTerm
    plan, rule = term.plan, term.plan.renew_into
    if not isinstance(rule, dict):
        return plan
    target = MembershipPlan.objects.filter(
        pk=rule.get("target_plan_id"), makerspace_id=plan.makerspace_id, is_active=True, archived_at__isnull=True,
    ).first()
    if target is None or target.pk == plan.pk:
        return plan
    now = now or timezone.now()
    membership = term.membership
    today = to_local(membership.makerspace, now).date()
    if rule.get("age_at_least") is not None:
        try:
            born = date.fromisoformat(_dob(membership) or "")
        except ValueError:
            return plan  # a condition that cannot be checked does not hold
        if _years_between(born, today) < rule["age_at_least"]:
            return plan
    if rule.get("after_years") is not None:
        first = (MembershipTerm.objects.filter(membership=membership, plan=plan).exclude(status="cancelled")
                 .order_by("starts_at").values_list("starts_at", flat=True).first())
        if first is None or _years_between(to_local(membership.makerspace, first).date(), today) < rule["after_years"]:
            return plan
    return target


def hold_reason(term):
    """Why the automatic renewal may not open yet: "approval", "reask", or None."""
    plan = term.plan
    if plan.renewal_requires_approval and term.renewal_approved_at is None:
        return HELD_APPROVAL
    if (plan.renewal_reask_answers or plan.renewal_reask_photo) and term.renewal_reasked_at is None:
        return HELD_REASK
    from apps.member_answers.completeness import is_complete  # inert (always complete) while the switch is off
    if not is_complete(term.membership):
        return HELD_DETAILS
    return None


def mark_held(term, reason, now):
    """Stamp the hold once (the sweep re-runs daily) and audit it."""
    if term.renewal_held_at is not None:
        return
    term.renewal_held_at = now
    term.save(update_fields=["renewal_held_at"])
    audit.record(None, "membership.renewal_held", makerspace=term.membership.makerspace, target=term,
                 meta={"membership_id": term.membership_id, "term_id": term.pk, "reason": reason})


def approve_renewal(actor, term):
    """Staff approve the renewal of `term`'s plan; the next sweep opens the successor."""
    from apps.makerspaces.guards import require_module_locked
    from apps.makerspaces.models import MembershipTerm
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    with transaction.atomic():
        assert_write_allowed(term.membership.makerspace_id)
        space = require_module_locked(term.membership.makerspace_id, "membership")
        locked = (MembershipTerm.objects.select_for_update(of=("self",))
                  .select_related("plan", "membership").get(pk=term.pk))
        if locked.status != MembershipTerm.Status.ACTIVE:
            raise ValidationError({"detail": gettext("This term is not active.")})
        if not locked.plan.renewal_requires_approval:
            raise ValidationError({"detail": gettext("This plan does not need renewal approval.")})
        if locked.renewal_approved_at is None:
            locked.renewal_approved_at = timezone.now()
            locked.save(update_fields=["renewal_approved_at"])
            audit.record(actor, "membership.renewal_approved", makerspace=space, target=locked,
                         meta={"membership_id": locked.membership_id, "term_id": locked.pk})
    return locked


def current_term(membership):
    from apps.makerspaces.models import MembershipTerm
    return (MembershipTerm.objects.filter(membership=membership, status="active").select_related("plan")
            .order_by("-ends_at", "-pk").first())


def reask_pending(membership, now):
    """Is this member's own re-confirmation what an upcoming renewal still waits for?"""
    term = current_term(membership)
    if term is None or term.renewal_reasked_at is not None:
        return False
    plan = term.plan
    return (plan.renewal_reask_answers or plan.renewal_reask_photo) and (
        term.ends_at - now <= timedelta(days=max(plan.renewal_open_days or 0, 14)))


def _admission_row(membership):
    from apps.makerspaces.models import MembershipRequest
    return (MembershipRequest.objects.select_for_update().filter(
        makerspace_id=membership.makerspace_id, user_id=membership.user_id, state="active", admission_managed=True,
    ).order_by("-decided_at", "-pk").first())


def renewal_status(membership):
    """What the member must still do for their renewal (the self-service screen's read)."""
    from apps.makerspaces.membership_admission_settings import application_schema_for, settings_for
    from apps.makerspaces.membership_plan_payment_mode import mode_of
    from apps.makerspaces.membership_plan_policy import plan_policy, public_schema
    term = current_term(membership)
    if term is None:
        return None
    plan, space = term.plan, membership.makerspace
    open_ask = term.renewal_reasked_at is None
    reason = hold_reason(term)
    schema = None
    if plan.renewal_reask_answers and open_ask:
        schema = public_schema(application_schema_for(space, plan_policy(space, plan, settings_for(space))))
    payment = term.renewal_payment
    mode = mode_of(plan)
    return {
        "term_id": term.pk, "plan_name": plan.name, "ends_at": term.ends_at,
        "target_plan_name": target_plan(term).name,
        "waiting_for": {HELD_APPROVAL: "staff_approval", HELD_REASK: "you", HELD_DETAILS: "you"}.get(reason),
        "details_incomplete": reason == HELD_DETAILS,
        "asks_answers": plan.renewal_reask_answers and open_ask,
        "asks_photo": plan.renewal_reask_photo and open_ask,
        "application_schema": schema,
        "payment_mode": mode,
        "payment_instructions": plan.payment_instructions if mode == "hand_only" else "",
        "renewal_payment_id": payment.pk if payment is not None and payment.status == "pending" else None,
    }


def confirm_renewal(user, membership, *, answers=None, photo=None):
    """The member re-confirms their answers and/or sends a photo; writes through the audited answer path."""
    import json
    from apps.makerspaces import membership_answer_audit, membership_join_fields as join_fields
    from apps.makerspaces.membership_admission_settings import application_schema_for, settings_for
    from apps.makerspaces.membership_plan_policy import plan_policy
    from apps.makerspaces.models import MakerspaceMembership, MembershipTerm
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    with transaction.atomic():
        assert_write_allowed(membership.makerspace_id)
        lock_makerspaces((membership.makerspace_id,), role="write", for_pii=True)
        locked = MakerspaceMembership.objects.select_for_update(of=("self",)).select_related("makerspace").get(
            pk=membership.pk, user=user, status="active", makerspace_id=membership.makerspace_id)
        term = MembershipTerm.objects.select_for_update(of=("self",)).select_related("plan").filter(
            membership=locked, status="active").order_by("-ends_at", "-pk").first()
        if term is None or not (term.plan.renewal_reask_answers or term.plan.renewal_reask_photo):
            raise ValidationError({"detail": gettext("Your plan does not ask you to confirm anything for renewal.")})
        if term.renewal_reasked_at is not None:
            raise ValidationError({"detail": gettext("You have already confirmed your details for this renewal.")})
        plan, space = term.plan, locked.makerspace
        wants_answers = plan.renewal_reask_answers
        if wants_answers and answers is None:
            raise ValidationError({"answers": gettext("Check your details to renew.")})
        if plan.renewal_reask_photo and not photo:
            raise ValidationError({"photo": gettext("Add a current photo to renew.")})
        if photo and not plan.renewal_reask_photo:  # REVIEW-960 F7: never a back door round `join_photo` off
            raise ValidationError({"photo": gettext("Your plan does not ask for a photo.")})
        row = _admission_row(locked)
        if row is None:
            raise ValidationError({"detail": gettext("There is no application on file to update.")})
        previous = row.application_answers
        extras = dict(join_fields.stored(row))
        if photo:
            extras["photo"] = join_fields._photo(space, photo)
        if wants_answers:
            schema = application_schema_for(space, plan_policy(space, plan, settings_for(space)))
            if schema is None:
                raise ValidationError({"answers": gettext("This plan has no application form to confirm.")})
            row.application_schema = schema
            row.application_answers = join_fields.encode(schema, answers, extras)
        else:
            snapshot = json.loads(previous) if previous else {"answers": []}
            snapshot["join_fields"] = extras
            row.application_answers = json.dumps(snapshot, ensure_ascii=False)
        row.save(update_fields=["application_answers", "application_schema", "updated_at"])
        membership_answer_audit.record_change(user, row, previous, row.application_answers, via="renewal")
        if wants_answers:  # join package: the renewal re-ask refreshes the durable answers too
            from apps.member_answers.hooks import copy_request_answers
            copy_request_answers(locked, row, source="renewal", actor=user)
        if photo:
            member_pk = locked.pk
            transaction.on_commit(lambda: apply_renewal_photo(member_pk, user), robust=True)
        term.renewal_reasked_at = timezone.now()
        term.save(update_fields=["renewal_reasked_at"])
        audit.record(user, "membership.renewal_reconfirmed", makerspace=space, target=term,
                     meta={"membership_id": locked.pk, "term_id": term.pk,
                           "answers": bool(wants_answers), "photo": bool(photo)})
    return term


def apply_renewal_photo(membership_id, user):
    """REVIEW-960 F7: the re-asked photo becomes the member's card photo (replacing the old one, consent was
    given with the upload). With no card yet it stays staged and `apply_join_photo` uses it at card issue. A
    storage failure is logged and leaves the staged reference for a retry; it never undoes the renewal."""
    import logging
    from apps.core.lock_order import lock_makerspace
    from apps.makerspaces import member_card_storage, membership_join_fields as join_fields
    from apps.makerspaces.models import MakerspaceMembership, MemberCard
    membership = MakerspaceMembership.objects.filter(pk=membership_id, user=user).first()
    card = MemberCard.objects.filter(membership=membership, revoked_at__isnull=True).select_related(
        "membership", "makerspace").first() if membership else None
    if card is None:
        return False
    try:
        with transaction.atomic():
            lock_makerspace(membership.makerspace_id, role="write", no_key=True)
            row = _admission_row(membership)
            photo = join_fields.stored(row).get("photo") if row is not None else None
            if not photo or photo.get("applied"):
                return False
            member_card_storage.finalize_photo(
                user, card, object_key=photo["object_key"], content_type=photo["content_type"], consent=True,
                consent_version=photo.get("consent_version", member_card_storage.PHOTO_CONSENT_VERSION),
                consent_locale=photo.get("consent_locale", ""))
            values = join_fields.stored(row)
            values["photo"] = {**photo, "applied": True}
            join_fields._save(row, values, actor=user)
    except Exception:  # noqa: BLE001 -- a card photo must never undo a renewal
        logging.getLogger(__name__).warning("membership_renewal_photo_failed", extra={"membership_id": membership_id},
                                            exc_info=True)
        return False
    return True


def presign_photo(space, content_type, size=None):
    """A staging-only upload URL for the renewal photo (same bucket, MIME and size bounds as card photos)."""
    from django.conf import settings
    from apps.evidence import storage
    from apps.makerspaces import member_card_storage
    from apps.maker_formats import normalise_declared_mime
    content_type = normalise_declared_mime(content_type)
    if content_type not in settings.EVIDENCE_ALLOWED_MIME:
        raise ValidationError({"content_type": gettext("Unsupported image type.")})
    from apps.makerspaces.limits import check_upload_headroom
    check_upload_headroom(space)
    final_key = member_card_storage._final_key(space.pk)
    return {"object_key": final_key, "content_type": content_type,
            **storage.presigned_upload(final_key, content_type, max_bytes=member_card_storage.photo_max_bytes(),
                                       **({"exact_bytes": size} if size is not None else {}))}
