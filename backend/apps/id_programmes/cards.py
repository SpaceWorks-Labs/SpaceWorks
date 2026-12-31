"""Programme cards: add, edit, delete, and the bulk decisions (SPEC §5.2).

Decisions: approve (numbered, expiry set), reject (private reason), revoke (private
reason), reinstate (keeps number and old expiry, Q8), renew (expiry from now). At most
500 cards per decision. Reasons are encrypted on the row, never in audit meta.
"""
from django.utils.translation import gettext, gettext_lazy
import json
from datetime import timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from rest_framework.exceptions import APIException, NotFound, ValidationError

from apps.core.lock_order import lock_makerspaces
from apps.audit import services as audit
from apps.card_designs.lifecycle import on_issue, on_reissue, on_renew, on_revoke

from .holder_notices import mail_request, tell
from .models import IdProgramme, IdProgrammeCard
from .numbering import assign, expiry_for
from .questions import validate_answers

MAX_DECISION = 500
ACTIONS = ("approve", "reject", "revoke", "reinstate", "renew")
ALL_STATUS = {"approve": "pending", "renew": "approved"}
# A renewed card stays approved, so "all" tells it from the ones still waiting by its fresh expiry.
JUST_RENEWED = timedelta(hours=1)


def email_digest(email):
    from apps.encryption.blind_index import canonical_email
    value = canonical_email(email)
    return salted_hmac("id_programmes.email", value).hexdigest() if value else ""


def _store_answers(programme, raw):
    return json.dumps(validate_answers(programme.form_schema, raw), separators=(",", ":"))


def validate_entry(programme, name, email, answers, *, email_required=True):
    name, email = (name or "").strip(), (email or "").strip().lower()
    if not name or len(name) > 120:
        code = "no_name" if not name else "name_too_long"
        raise ValidationError({"name": gettext("Give a name of up to 120 characters.")}, code=code)
    if email or email_required:
        try:
            validate_email(email)
            if len(email) > 254:
                raise DjangoValidationError("invalid")
        except DjangoValidationError:
            raise ValidationError({"email": gettext("Enter a valid email address.")}, code="bad_email") from None
    return name, email, validate_answers(programme.form_schema, answers)


@transaction.atomic
def add(actor, programme, *, name, email, answers=None, source=IdProgrammeCard.Source.MANUAL, user=None):
    lock_makerspaces((programme.makerspace_id,), role="write")
    programme = IdProgramme.objects.select_for_update().get(pk=programme.pk)
    name, email, answers = validate_entry(programme, name, email, answers, email_required=source != IdProgrammeCard.Source.FORM)
    digest = email_digest(email)
    if digest and IdProgrammeCard.objects.filter(programme=programme, email_digest=digest).exists():
        raise ValidationError({"email": gettext("This person is already in the programme.")})
    if user is not None and IdProgrammeCard.objects.filter(programme=programme, user=user).exists():
        raise ValidationError({"detail": gettext("You already asked to join this programme.")})
    try:
        with transaction.atomic():
            card = IdProgrammeCard.objects.create(programme=programme, makerspace=programme.makerspace,
                user=user, name=name, email=email, email_digest=digest, source=source,
                answers=json.dumps(answers, separators=(",", ":")),
                verify_show_name=_show_name_default(programme.makerspace_id))
    except IntegrityError as exc:
        constraint = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)
        if constraint == "uniq_id_programme_card_email":
            raise ValidationError({"email": gettext("This person is already in the programme.")}) from exc
        if constraint == "uniq_id_programme_card_user":
            raise ValidationError({"detail": gettext("You already asked to join this programme.")}) from exc
        raise
    if source == IdProgrammeCard.Source.FORM:
        audit.record(actor, "id_programme.card_requested", makerspace=programme.makerspace, target=card,
                     meta={"programme_id": programme.pk, "card_id": card.pk})
    else:
        audit.record(actor, "id_programme.card_added", makerspace=programme.makerspace, target=card,
                     meta={"programme_id": programme.pk, "card_id": card.pk})
    if not programme.requires_approval and source == IdProgrammeCard.Source.FORM:
        decide(actor, programme, "approve", [card.pk])
        card.refresh_from_db()
    return card


def _lock_card(card):
    lock_makerspaces((card.makerspace_id,), role="write", serialize=True)
    programme = IdProgramme.objects.select_for_update().filter(pk=card.programme_id, makerspace_id=card.makerspace_id).first()
    if programme is None:
        raise NotFound()
    row = IdProgrammeCard.objects.select_for_update().filter(pk=card.pk, programme=programme, makerspace_id=card.makerspace_id).first()
    if row is None:
        raise NotFound()
    row.programme = programme
    return row


@transaction.atomic
def edit(actor, card, values):
    card = _lock_card(card)
    fields = []
    if "name" in values:
        card.name = values["name"].strip()[:120]
        fields.append("name")
    if "answers" in values:
        card.answers = _store_answers(card.programme, values["answers"])
        fields.append("answers")
    if fields:
        card.save(update_fields=[*fields, "updated_at"])
        audit.record(actor, "id_programme.card_updated", makerspace=card.makerspace, target=card,
                     meta={"card_id": card.pk, "fields": fields})
    return card


class RevokeInstead(APIException):
    status_code = 409
    default_code = "revoke_instead"
    default_detail = {"code": "revoke_instead",
                      "detail": gettext_lazy("This card was issued. Revoke it instead; its record is kept.")}


@transaction.atomic
def delete(actor, card):
    """Only a card that was never issued (no ID number) is deleted (decision 219(h))."""
    from apps.card_designs.photos import remove
    card = _lock_card(card)
    if card.sequence is not None or card.issued_at is not None or card.id_number:
        raise RevokeInstead()
    if card.photo_object_key:
        remove(actor, "programme_card", card)
    on_revoke("programme_card", card)
    if card.status == "pending" and card.source == IdProgrammeCard.Source.FORM:
        tell(card.makerspace, [card], removed=True)  # the person asked for this card and still waits
    audit.record(actor, "id_programme.card_deleted", makerspace=card.makerspace, target=card,
                 meta={"card_id": card.pk, "programme_id": card.programme_id})
    card.delete()


def _apply(card, action, now, reason):
    if action == "approve" and card.status in ("pending", "rejected"):
        card.status, card.issued_at, card.status_reason = "approved", now, ""
        card.expires_at = expiry_for(card.programme, now)
        return True
    if action == "reject" and card.status == "pending":
        card.status, card.status_reason = "rejected", reason
        return True
    if action == "revoke" and card.status == "approved":
        card.status, card.revoked_at, card.status_reason = "revoked", now, reason
        return True
    if action == "reinstate" and card.status == "revoked":
        card.status, card.revoked_at, card.status_reason = "approved", None, ""
        return True
    if action == "renew" and card.status == "approved":
        card.expires_at = expiry_for(card.programme, now)
        return True
    return False


@transaction.atomic
def decide(actor, programme, action, ids, reason=""):
    if action not in ACTIONS:
        raise ValidationError({"action": gettext("Unknown decision.")})
    if not 1 <= len(ids) <= MAX_DECISION:
        raise ValidationError({"ids": gettext('Choose 1-{MAX_DECISION} cards.').format(MAX_DECISION=MAX_DECISION)})
    if action in ("reject", "revoke") and not (reason or "").strip():
        raise ValidationError({"reason": gettext("Give a reason (it stays private to staff).")})
    lock_makerspaces((programme.makerspace_id,), role="write")
    programme = IdProgramme.objects.select_for_update().get(pk=programme.pk)
    now = timezone.now()
    cards = list(IdProgrammeCard.objects.select_for_update().filter(programme=programme, pk__in=ids).order_by("pk"))
    changed = [card for card in cards if _apply(card, action, now, (reason or "").strip()[:300])]
    if action == "approve":
        assign(programme, changed, now)
    for card in changed:
        card.save()
        if action == "approve":
            on_issue("programme_card", card)
        elif action == "reinstate":
            on_reissue("programme_card", card)
        elif action == "revoke":
            on_revoke("programme_card", card)
        elif action == "renew":
            on_renew("programme_card", card)
    meta = {"programme_id": programme.pk, "count": len(changed), "card_ids": [card.pk for card in changed]}
    if action == "approve":
        meta["assigned_numbers"] = {str(card.pk): card.id_number for card in changed}
        audit.record(actor, "id_programme.cards_approved", makerspace=programme.makerspace, target=programme, meta=meta)
    elif action == "reject":
        audit.record(actor, "id_programme.cards_rejected", makerspace=programme.makerspace, target=programme, meta=meta)
    elif action == "revoke":
        audit.record(actor, "id_programme.cards_revoked", makerspace=programme.makerspace, target=programme, meta=meta)
    elif action == "reinstate":
        audit.record(actor, "id_programme.cards_reinstated", makerspace=programme.makerspace, target=programme, meta=meta)
    else:
        audit.record(actor, "id_programme.cards_renewed", makerspace=programme.makerspace, target=programme, meta=meta)
    if action in ("approve", "reject"):
        from apps.card_designs.notifications import programme_decided
        for card in changed:
            transaction.on_commit(lambda pk=card.pk: programme_decided(pk, now.isoformat()), robust=True)
        mail_request(programme.makerspace, changed)
    elif changed:  # revoked, reinstated or renewed (decision 2418)
        tell(programme.makerspace, changed)
    return changed


def _waiting(programme, action):
    """The cards "all" still has to reach, first in line first."""
    rows = programme.cards.filter(status=ALL_STATUS[action])
    if action == "approve":
        return rows.order_by("created_at", "pk")
    expiry = expiry_for(programme, timezone.now())
    if expiry is None:
        rows = rows.filter(expires_at__isnull=False)
    else:
        rows = rows.exclude(expires_at__range=(expiry - JUST_RENEWED, expiry))
    return rows.order_by("updated_at", "pk")


@transaction.atomic
def decide_all(actor, programme, action):
    """Approve or renew the next cards in line; returns the changed cards and how many still wait.

    The cards are chosen under the programme lock, so two people pressing at once get different ones.
    """
    if action not in ALL_STATUS:
        raise ValidationError({"all": gettext("“All” works for approve and renew only.")})
    lock_makerspaces((programme.makerspace_id,), role="write")
    programme = IdProgramme.objects.select_for_update().get(pk=programme.pk)
    ids = list(_waiting(programme, action).values_list("pk", flat=True)[:MAX_DECISION])
    changed = decide(actor, programme, action, ids) if ids else []
    return changed, _waiting(programme, action).count()


def _show_name_default(makerspace_id):
    """Decision 290: a new card starts with the holder's name on the public check page (space setting); they may hide it."""
    from apps.makerspaces.models import MemberCardSettings
    return bool(MemberCardSettings.objects.filter(makerspace_id=makerspace_id).values_list(
        "verify_show_name", flat=True).first())
