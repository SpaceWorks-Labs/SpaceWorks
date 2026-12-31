"""The mails an e-mail change sends besides the security alert.

``send`` writes to the address asked for: a link, or a note that it is in use. Both are platform mail with
the same subject and are sent the same way, so neither the caller nor the time taken tells which one went
out. That mail names nobody: the person who asked chose the address, and a name they also chose would let
them write to strangers.

Every mail is logged under the account that caused it (``recipient_id``), not under the mailbox's owner, so deleting
that account clears the log rows too.

``notice`` tells an address that it was removed from an account or set for one (decision 2307), or that the account
is about to be deleted. It never
carries a link: whoever reads that mailbox gets no way into the account from it.
"""

import logging

from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.translation import gettext, gettext_noop

logger = logging.getLogger(__name__)
EVENT = "security_email_change"
NOTICE_EVENT = "security_email_notice"
RETURNED, UNDONE, CONTROL_OLD, CONTROL_NEW = "returned", "undone", "control_old", "control_new"
DELETION = "deletion"  # to the address of every open undo link
DELETION_OWN = "deletion_own"  # to the address the account has
UNPROVEN = "unproven"  # to an address the account never confirmed: it may be a stranger's, so no undo
NOTICES = {
    UNDONE: gettext_noop("Someone used the security link we sent to the earlier e-mail address of your Space Works "
                         "account. That undid the change of address, so this address no longer belongs to the account."),
    RETURNED: gettext_noop("Your Space Works account uses its earlier e-mail address again, so this address no "
                           "longer belongs to it."),
    UNPROVEN: gettext_noop("This address was entered for a Space Works account but never confirmed. It no longer "
                           "belongs to that account."),
    DELETION: gettext_noop("Someone asked us to delete the Space Works account that used this address until recently. "
                           "If that was not you, open the link in our earlier e-mail about the changed address. It "
                           "brings this address back, and we then mail you a link that restores the account."),
    DELETION_OWN: gettext_noop("Someone asked us to delete your Space Works account. If that was you, there is nothing to "
                               "do. If it was not, open the link in our last security e-mail, if you got one: it removes "
                               "sign-in methods that were added since. Then choose \"Forgot password?\" on the sign-in "
                               "page and enter this address. We mail you a link that restores the account."),
    CONTROL_OLD: gettext_noop("A platform administrator changed the e-mail address of your Space Works account, "
                              "so this address no longer belongs to it."),
    CONTROL_NEW: gettext_noop("A platform administrator set this address for your Space Works account."),
}

CHANGED_TITLE = (gettext_noop("The e-mail address of your Space Works account was changed"),
                 gettext_noop("Your e-mail address was changed"))
DELETION_TITLE = (gettext_noop("Your Space Works account is about to be deleted"),
                  gettext_noop("Your account is about to be deleted"))


def _render(user, subject, template, context):
    """(subject, text, HTML) in the account's language."""
    from config.locale_resolution import override_for

    with override_for(user=user):
        context = context() if callable(context) else context
        return (gettext(subject), render_to_string(f"email/{template}.txt", context),
                render_to_string(f"email/{template}.html", context))


def _dispatch(user, address, subject, template, context, event, **source):
    """True when the mail was accepted. Never raises."""
    from apps.integrations.dispatch import dispatch_email
    from apps.integrations.transient_mail import accepted

    try:
        title, text_body, html_body = _render(user, subject, template, context)
        return accepted(dispatch_email(
            to_email=address, subject=title, text_body=text_body, html_body=html_body, makerspace=None,
            stream="account", event=event, audience="user", connection="platform", persist_body=False, sync=True,
            recipient_id=user.pk, **source))
    except Exception as exc:
        logger.warning("email_change_mail_failed", extra={"event": event, "error_type": type(exc).__name__})
        return False


def send(user, address, link, *, minutes):
    return _dispatch(user, address, gettext_noop("Use this address for a Space Works account"), "security_email_change",
                     {"link": link, "minutes": minutes}, EVENT)


def _notice_parts(what, at):
    subject, heading = DELETION_TITLE if what in (DELETION, DELETION_OWN) else CHANGED_TITLE
    return (subject, "security_email_notice",
            lambda: {"what": gettext(NOTICES[what]), "heading": gettext(heading), "at": at})


def rebuilt_notice(user, what, at):
    """A notice whose send was interrupted, written again from its key and time (decision 2404)."""
    return _render(user, *_notice_parts(what, at))


def notice(user, address, what):
    from .security_alert_delivery import notice_source

    _dispatch(user, address, *_notice_parts(what, timezone.now()), event=NOTICE_EVENT, **notice_source(user.pk, what))
