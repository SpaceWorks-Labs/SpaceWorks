"""Invites for imported or staff-added entries, and linking on acceptance (#128 C-13).

An entry links to an account ONLY when the person opens their emailed invite while
signed in with a VERIFIED email equal to the entry's email. There is no silent linking
on sign-in and no account is ever created here. Only the digest of the invite secret is
stored; the mail body is never persisted (it carries the secret), so a retry mails a new secret.
The mail leaves after the claim is committed, so no lock is held while the mail server answers.
"""
from django.utils.translation import gettext
import hashlib
import hmac
import logging
import secrets

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.core.lock_order import enter_pii_fence, lock_audited_rows, lock_makerspaces
from apps.audit import services as audit
from apps.integrations.mail_retry_policy import note_acceptance, only_a_person_may_repeat

from .models import IdProgramme, IdProgrammeCard

logger = logging.getLogger(__name__)
SOURCE_KIND = "id_programmes.invite"


def _digest(token):
    return hashlib.sha256(("id-programme-invite:" + token).encode()).hexdigest()


def queue_invites(actor, programme, card_ids, *, import_id=None):
    if card_ids:
        from apps.card_designs.jobs import enqueue
        from apps.card_designs.models import CardJob
        enqueue(actor, programme.makerspace, CardJob.Kind.PROGRAMME_INVITES, scope="id_programme",
                scope_id=programme.pk, targets=card_ids, params={"import_id": import_id})


def send_invites(makerspace_id, programme_id, card_ids, *, import_id=None):
    from apps.integrations.notification_cutover import CutoverClosed, sending_allowed
    from apps.tenant_migration.gate_errors import SourceMigrationGateError

    if not sending_allowed():
        raise CutoverClosed()
    programme = IdProgramme.objects.select_related("makerspace").filter(
        pk=programme_id, makerspace_id=makerspace_id).first()
    if programme is None:
        return {}
    counts = {"sent": 0, "daily_cap": 0, "failed": 0, "skipped": 0, "unconfirmed": 0}
    for card_id in card_ids:
        try:
            outcome = _send_invite(makerspace_id, programme_id, card_id)
        except SourceMigrationGateError:
            raise  # paused: the job resumes with this card, and each mail row says what already left
        except Exception:
            logger.warning("id_programme_invite_failed", extra={"programme_id": programme_id, "card_id": card_id})
            outcome = "failed"
        counts[outcome] += 1
    audit.record(None, "id_programme.invites_processed", makerspace=programme.makerspace, target=programme,
                 meta={"programme_id": programme_id, "import_id": import_id, "sent": counts["sent"],
                       "daily_cap": counts["daily_cap"], "failed": counts["failed"], "skipped": counts["skipped"],
                       "unconfirmed": counts["unconfirmed"]})
    return counts


def _send_invite(makerspace_id, programme_id, card_id):
    """Claim under the locks and commit; then send with no lock held. The mail row keeps what happened."""
    claimed = _claim_invite(makerspace_id, programme_id, card_id)
    return claimed if isinstance(claimed, str) else _deliver_invite(claimed)


@transaction.atomic
def _claim_invite(makerspace_id, programme_id, card_id):
    """The mail row to deliver, or the outcome when nothing is to be sent.

    A resumed job meets the row of its first run: one still waiting never left and goes now, any other
    already has its answer. So a crash neither sends an invite twice nor loses it."""
    from apps.card_designs.switches import programmes_on
    from apps.integrations.dispatch_outbox import dispatch_email
    from apps.integrations.models import EmailLog
    from apps.makerspaces.local_time import local_day_bounds, to_local
    from apps.makerspaces.servability import is_servable
    from apps.tenant_migration.gate_runtime import assert_write_allowed

    assert_write_allowed(makerspace_id)

    # Serialize quota admission for one programme.
    # The mail's quota needs the space at full strength, and a weaker lock cannot be upgraded afterwards.
    enter_pii_fence((makerspace_id,))
    lock_makerspaces((makerspace_id,), role="write", serialize=True, for_pii=True)
    programme = IdProgramme.objects.select_for_update(of=("self",), no_key=True).select_related(
        "makerspace", "organization").filter(pk=programme_id, makerspace_id=makerspace_id).first()
    if programme is None or not is_servable(programme.makerspace) or not programmes_on(programme.makerspace):
        return "skipped"
    mails = EmailLog.objects.filter(makerspace_id=makerspace_id, source_kind=SOURCE_KIND, source_id=programme_id)
    earlier = mails.select_for_update(of=("self",)).filter(source_metadata__card_id=card_id).exclude(
        status=EmailLog.Status.SKIPPED).order_by("-pk").first()
    if earlier is not None:
        _settle_broken_off(earlier)
        return earlier if earlier.status == EmailLog.Status.PENDING else _outcome(earlier)
    card = IdProgrammeCard.objects.select_for_update().filter(
        pk=card_id, programme=programme, makerspace_id=makerspace_id, user__isnull=True, invite_digest="").first()
    if card is None or not card.email or card.status in ("revoked", "rejected"):
        return "skipped"
    space = programme.makerspace
    start, end = local_day_bounds(space, to_local(space, timezone.now()).date())
    if mails.filter(created_at__gte=start, created_at__lt=end).count() >= programme.email_daily_cap:
        return "daily_cap"
    # The text holds the secret, so it is written by ``_may_send`` at delivery and never stored.
    log = dispatch_email(to_email=card.email, subject=_invite_subject(programme), text_body="", makerspace=space,
                         stream="membership", event="programme_invite", audience="requester",
                         persist_body=False, sync=True, reserve_only=True, source_kind=SOURCE_KIND,
                         source_id=programme.pk, source_metadata={"card_id": card.pk})
    if log is None:
        return "failed"
    return log if log.status == EmailLog.Status.PENDING else _outcome(log)


def _settle_broken_off(log):
    """Its worker stopped while the mail server was answering: show "not confirmed" instead of "sending" for ever."""
    from apps.integrations.delivery_lease import new_token
    from apps.integrations.services import sending_claim_is_stale

    if log.status == "sending" and sending_claim_is_stale(log):
        log.status, log.lease_token = "failed", new_token()  # the new token shuts out a worker that wakes up late
        note_acceptance(log, refused=False)
        log.save(update_fields=["status", "error", "lease_token", "source_metadata", "updated_at"])


def _deliver_invite(log):
    """One attempt with no lock held. ``_may_send`` checks the card and the space again just before it."""
    from apps.integrations.dispatch import _deliver
    from apps.integrations.tasks import _claim_log

    claimed = _claim_log(log.pk)
    if claimed is not None:
        claimed._timing_ineligible = True  # an invite does not wait for quiet hours
        try:
            _deliver(claimed)
        except Exception:
            logger.warning("id_programme_invite_interrupted", extra={"email_log_id": log.pk})
    log.refresh_from_db()
    return _outcome(log)


def _outcome(log):
    """What the mail row proves. An attempt with no answer may have arrived, so it is never called failed."""
    if log.status in ("sent", "pending"):  # pending: put off by the mail allowance, which sends it later
        return "sent"
    if log.status == "skipped":
        return "skipped"
    return "unconfirmed" if only_a_person_may_repeat(log) else "failed"


def _invite_subject(programme):
    from config.locale_resolution import override_for

    with override_for(makerspace=programme.makerspace):
        return gettext('Your {name} card from {name2}').format(name=programme.name, name2=programme.organization.name)


def _invite_message(programme, card):
    """The mail with a new secret; only the digest of that secret is ever stored."""
    from config.locale_resolution import override_for

    base = (getattr(settings, "PUBLIC_APP_BASE_URL", "") or "").rstrip("/")

    token = secrets.token_urlsafe(32)
    space = programme.makerspace
    link = f"{base}/member/cards/accept?invite={token}&card={card.pk}"
    with override_for(makerspace=space):
        body = gettext(
                "Hello %(name)s,\n\n%(org)s added you to “%(programme)s”.\n"
                "Sign in (or create your account) with this email address and open:\n%(link)s\n\n"
                "Your card appears under My cards once you accept."
            ) % {"name": card.name, "org": programme.organization.name, "programme": programme.name, "link": link}
    return _invite_subject(programme), body, token


def register():
    from apps.integrations.delivery_sources import DeliverySource, register as register_source

    register_source(SOURCE_KIND, DeliverySource(
        _may_send, digestible=False, retry=_refuse_superseded, ask_before_repeat=True))


def _superseded(log):
    """A later invite for this card that was not set aside: a new link for this one would break that one."""
    from apps.integrations.models import EmailLog

    return EmailLog.objects.filter(
        makerspace_id=log.makerspace_id, source_kind=SOURCE_KIND, source_id=log.source_id,
        source_metadata__card_id=log.source_metadata.get("card_id"), pk__gt=log.pk,
    ).exclude(status=EmailLog.Status.SKIPPED).exists()


def _refuse_superseded(log, actor):
    if _superseded(log):
        raise ValidationError({"detail": gettext("A newer invite was sent. Only the newest one can be retried.")})


def _over(card):
    """Past its expiry, or still waiting for approval after the programme's last day on the SPACE's clock."""
    from apps.makerspaces.local_time import to_local

    if card.expires_at:
        return card.expires_at <= timezone.now()
    programme = card.programme
    if card.status != "pending" or programme.validity_mode != "fixed_date" or not programme.valid_until:
        return False
    return to_local(programme.makerspace, timezone.now()).date() > programme.valid_until


def _may_send(log):
    """Send only while the card still waits for a holder. A retry has no stored body, so it writes a new one."""
    from apps.card_designs.switches import programmes_on
    from apps.integrations.delivery_content import render
    from apps.makerspaces.servability import is_servable

    card = IdProgrammeCard.objects.select_related("programme__makerspace", "programme__organization").filter(
        pk=log.source_metadata.get("card_id"), programme_id=log.source_id, makerspace_id=log.makerspace_id,
        user__isnull=True, status__in=("pending", "approved")).first()
    if card is None or not is_servable(card.programme.makerspace) or not programmes_on(card.programme.makerspace):
        return False
    if _over(card):
        return False  # an invite that waited must not offer a card that is over
    if log.text_body:  # a copy that is still in memory or came from its sealed task
        return True
    if _superseded(log) or (card.email or "").strip().lower() != (log.to_email or "").strip().lower():
        return False
    subject, body, token = _invite_message(card.programme, card)
    with transaction.atomic():
        waiting = lock_audited_rows(IdProgrammeCard.objects.filter(
            pk=card.pk, user__isnull=True, status__in=("pending", "approved")), role="write").first()
        if waiting is None:
            return False
        waiting.invite_digest = _digest(token)
        waiting.save(update_fields=["invite_digest", "updated_at"])
    render(log, subject=subject, text_body=body)
    return True


@transaction.atomic
def accept(user, card_id, token):
    from apps.card_designs.switches import programmes_on
    cards = IdProgrammeCard.objects.filter(pk=card_id, user__isnull=True, status__in=("pending", "approved"))
    card = lock_audited_rows(cards, role="write").first()
    if (card is None or not card.invite_digest or not isinstance(token, str)
            or not hmac.compare_digest(card.invite_digest, _digest(token)) or not programmes_on(card.makerspace)):
        raise NotFound()
    if not user.email_verified_at:
        raise ValidationError({"detail": gettext("Verify your email address first, then open the invite again.")})
    if (user.email or "").strip().lower() != (card.email or "").strip().lower():
        raise ValidationError({"detail": gettext("Sign in with the email address the invite was sent to.")})
    if IdProgrammeCard.objects.filter(programme=card.programme, user=user).exists():
        raise ValidationError({"detail": gettext("You already hold a card in this programme.")})
    card.user, card.invite_digest = user, ""
    card.save(update_fields=["user", "invite_digest", "updated_at"])
    audit.record(user, "id_programme.card_linked", makerspace=card.makerspace, target=card,
                 meta={"card_id": card.pk, "programme_id": card.programme_id})
    return card

