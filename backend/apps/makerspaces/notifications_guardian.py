"""Tell a named guardian account that their signed consent is wanted (decision 223 (k), minors).

Sent when staff record a minor whose guardian has an account and no current consent exists, and again ONCE per
newly published terms version to every guardian whose consent is on an older version (`notify_terms_changed`),
once more after a consent has ended, and whenever staff ask again (`guardian_link.resend`, screens-07 r6 F2).
Owner leg only,
to the guardian: it never carries the minor's name, age or any detail (the guardian reads those after signing
in), and the minor is never notified. Staff made the record and the audit row keeps it.
"""
import logging
from functools import partial

from django.db import transaction
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.hardware_requests.notifications_p2 import fanout, revision, safe_adapter
from apps.integrations.fanout_jobs import defer_enabled, enqueue_job
from apps.integrations.notification_links import local_link
from apps.integrations.notification_outbox import emit
from apps.integrations.notification_sources import NotificationSource, register_source
from apps.operations.notifications_p2 import body, fanout as staff_fanout, safe_notification, staff_link

logger = logging.getLogger(__name__)

KIND = "members.guardian_consent"
EVENT = "guardian_consent_requested"
DECLINED = "guardian_declined"
ENDED = "guardian_consent_ended"
FEATURE = "membership.minors"


def _asks(profile):
    """What allows one more notice for the same text: the newest consent, once it has ended, and the newest "ask again"."""
    from apps.audit.models import AuditLog

    from .guardian_link import ASKED
    from .models import GuardianConsent
    consent = GuardianConsent.objects.filter(profile=profile).order_by("-pk").values_list("pk", flat=True).first()
    asked = AuditLog.objects.filter(makerspace=profile.makerspace, action__in=(ASKED,), target_id=str(profile.pk)
                                    ).order_by("-pk").values_list("pk", flat=True).first()
    return [f"{name}{pk}" for name, pk in (("consent", consent), ("asked", asked)) if pk]


def _version(profile):
    """Includes the active terms version, so one publish is one fresh ask and a repeat, or a save that leaves the
    guardian as they are, is a no-op (decision 2313)."""
    from .minors import active_terms
    terms = active_terms(profile.makerspace)
    return revision(profile.pk, profile.guardian_user_id, terms.version if terms else "", *_asks(profile))


def can_be_asked(profile):
    """Would the notice reach the connected guardian now? Answered by the delivery's own rules (screens-07 r8 F1).

    They read a saved envelope, so one is written and taken back at once: nothing is queued. Asked before the notice
    itself, because a deferred fan-out always answers "scheduled". A fault means no: the notice would meet it too.
    """
    from apps.accounts.principal_guards import is_anonymous_requester
    from apps.integrations.notification_resolution import resolve
    guardian = profile.guardian_user
    if is_anonymous_requester(guardian):
        return False
    try:
        with transaction.atomic():
            reached = bool(resolve(emit(
                makerspace=profile.makerspace, recipient=guardian, feature="members", stream="membership", event=EVENT,
                audience="requester", source_kind=KIND, source_id=profile.pk, revision=_version(profile), subject=profile,
                dedup_key=f"{KIND}:{profile.pk}:reach")))
            transaction.set_rollback(True)
    except Exception as exc:
        logger.warning("guardian_reach_check_failed", extra={"failure_type": type(exc).__name__})
        return False
    return reached


@safe_adapter
def notify_requested(profile):
    from .minors import current_consent
    if profile.guardian_user_id is None or profile.cleared_at is not None or current_consent(profile) is not None:
        return None
    space = profile.makerspace
    own = lambda: {  # noqa: E731 - built in the guardian's language by emit()
        "subject": gettext("%(space)s needs your guardian consent") % {"space": space.name},
        "text": gettext("%(space)s has named you as a guardian. Sign in and review the guardian consent on "
                        "your Home page so they can confirm it.") % {"space": space.name},
        "link": local_link(space, "member")}
    return fanout(space=space, feature="members", stream="membership", event=EVENT, kind=KIND,
                  source=profile.pk, version=_version(profile), subject=profile, owner=profile.guardian_user,
                  own=own, staff=None, context={"minor_profile_id": profile.pk})


def notify_terms_changed(makerspace):
    """Inside the publishing transaction: queue one durable ask for every named guardian account; returns how many.

    Gated on `membership.minors`. The jobs commit with the new terms, run after it with none of its locks, and are
    retried one by one, so one failing guardian costs nobody else the ask. A job asks only while no current consent
    exists; its key and the notice's revision carry the terms version, so each version asks once.
    """
    from apps.makerspaces.platform import feature_enabled

    from .models import MinorProfile
    if not feature_enabled(makerspace, FEATURE):
        return 0
    queued = 0
    ask = f"{notify_requested.__module__}.{notify_requested.__qualname__}"
    profiles = MinorProfile.objects.filter(makerspace=makerspace, cleared_at__isnull=True,
                                           guardian_user__isnull=False).select_related("guardian_user", "makerspace")
    for profile in profiles.order_by("pk").iterator(chunk_size=200):
        enqueue_job(makerspace, ask, (profile,), {}, feature="members", event=EVENT,
                    key=f"{profile.pk}:{_version(profile)}", inline=not defer_enabled())
        queued += 1
    return queued


def tell_ended(profile, former, ended, address=""):
    """Call inside the change, after the save. ``former``: the account that was connected before it; ``ended``: how
    many consents it ended. ``address``: the guardian e-mail stored before it, used when there was no account.
    The former guardian hears that they were disconnected, the member that a consent ended."""
    left = former if former is not None and former.pk != profile.guardian_user_id else None
    if left is not None:
        notify_ended(profile, left, "guardian", profile.updated_at.isoformat())
    if ended:
        notify_ended(profile, None, "member", profile.updated_at.isoformat())
    if ended and former is None and address:  # signed at the desk: the e-mail is the only way to reach them
        transaction.on_commit(partial(mail_ended, profile, address), robust=True)


def mail_ended(profile, address):
    """One neutral mail, saying no more about the minor than the consent mail did; none to a "not me" address."""
    from apps.integrations.dispatch_outbox import dispatch_email
    from apps.makerspaces.platform import feature_enabled
    from apps.makerspaces.servability import is_servable
    from config.locale_resolution import override_for

    from .guardian_link import refuses

    space = profile.makerspace
    if not is_servable(space) or not feature_enabled(space, FEATURE) or refuses(profile, address):
        return
    with override_for(None, space):
        subject = gettext("A guardian consent at %(space)s has ended") % {"space": space.name}
        text = gettext("The guardian consent for a young person at %(space)s has ended. If you have questions, ask "
                       "the staff there.") % {"space": space.name}
    dispatch_email(to_email=address, subject=subject, text_body=text, makerspace=space, stream="membership",
                   event=ENDED, audience="requester", feature="members")


@safe_notification
def notify_ended(profile, recipient, role, marker):
    """Neither text names the other person or gives a reason: either side may not know the other's."""
    recipient = recipient or profile.user
    space = profile.makerspace
    guardian = role == "guardian"
    own = lambda: {  # noqa: E731 - built in the reader's language by emit()
        "subject": (gettext("You are no longer a guardian contact at %(space)s") if guardian
                    else gettext("A guardian consent at %(space)s has ended")) % {"space": space.name},
        "text": (gettext("Your account is no longer connected as a guardian at %(space)s. Ask the staff there if you "
                         "have questions.") if guardian
                 else gettext("A guardian consent for your account at %(space)s has ended, so some activities may not "
                              "be open to you for now. Ask the staff there if you have questions."))
        % {"space": space.name},
        "link": local_link(space, "member")}
    return fanout(space=space, feature="members", stream="membership", event=ENDED, kind=KIND, source=profile.pk,
                  version=revision(profile.pk, role, marker), subject=profile, owner=recipient, own=own, staff=None,
                  context={"minor_profile_id": profile.pk, "role": role})


def _cannot_see(profile):
    """Staff limited to another unit or grouping are not told about a minor outside it (decision 2188)."""
    from apps.accounts.models import User
    from apps.integrations.destinations import NotificationScope
    from apps.integrations.staff_notifications import staff_user_ids_for_feature

    from .member_unit_scope import narrow_user_queryset
    ids = staff_user_ids_for_feature(profile.makerspace, "members", DECLINED, NotificationScope())
    child = User.objects.filter(pk=profile.user_id)
    return [user.pk for user in User.objects.filter(pk__in=ids)
            if not narrow_user_queryset(child, user, profile.makerspace_id, "pk", rbac.Action.MANAGE_MEMBERS).exists()]


@safe_notification
def notify_declined(profile):
    """Decision 2291: tell the staff who manage this minor that the connected account said "not me".

    The notice names no one, because it also travels by e-mail; its link opens the record.
    """
    from .minors import current_consent
    space = profile.makerspace
    # The consents of the account have ended, so one still standing was signed at the desk (screens-07 r4 F5).
    desk = current_consent(profile) is not None
    return staff_fanout(
        row=profile, space=space, feature="members", stream="membership", event=DECLINED, source_kind=KIND,
        revision=_declined_version(profile), rooms=False, exclude_staff_ids=_cannot_see(profile),
        staff_body=lambda: body(
            gettext("A person says they are not the guardian"),
            gettext("The account connected as a minor's guardian at %(space)s said it is not the guardian. It is "
                    "disconnected and the consents it signed have ended. Open the record and check the guardian's "
                    "e-mail address.") % {"space": space.name}
            + (" " + gettext("A signature taken at the desk still counts. Check who gave it.") if desk else ""),
            staff_link(space, f"members?section=minors&minor={profile.pk}")))


def _declined_version(profile):
    return revision("declined", profile.pk, profile.updated_at)


def eligible(envelope):
    from apps.makerspaces.platform import feature_enabled
    from apps.makerspaces.servability import is_servable

    from .guardian_link import refuses_account
    from .minors import current_consent
    from .models import MinorProfile
    profile = rbac.scope_notification_policy(MinorProfile.objects.all(),
        makerspace_id=envelope.makerspace_id).select_related("makerspace").filter(pk=envelope.source_id).first()
    if envelope.event == ENDED:  # out of date for a guardian who has been connected again
        return bool(profile and is_servable(profile.makerspace) and feature_enabled(profile.makerspace, FEATURE) and (
            profile.user_id == envelope.recipient_id if envelope.context.get("role") == "member"
            else profile.guardian_user_id != envelope.recipient_id))
    if envelope.event == DECLINED:  # out of date once a guardian is connected again
        return bool(profile and envelope.audience == "staff" and profile.guardian_user_id is None
                    and profile.cleared_at is None and is_servable(profile.makerspace)
                    and feature_enabled(profile.makerspace, FEATURE))
    return bool(profile and envelope.audience == "requester" and profile.guardian_user_id == envelope.recipient_id
                and profile.cleared_at is None and _version(profile) == envelope.revision
                and current_consent(profile) is None and is_servable(profile.makerspace)
                and feature_enabled(profile.makerspace, FEATURE)
                and not refuses_account(profile))


def register():
    register_source(KIND, NotificationSource(eligible))
