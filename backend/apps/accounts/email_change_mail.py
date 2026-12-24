"""The one mail an e-mail change sends to the address asked for: a link, or a note that it is in use.

Both are platform mail with the same subject and are sent the same way, so neither the caller nor the
time taken tells which one went out. The mail names nobody: the person who asked chose the address, and
a name they also chose would let them write to strangers.
"""

import logging

from django.template.loader import render_to_string
from django.utils.translation import gettext

logger = logging.getLogger(__name__)
EVENT = "security_email_change"


def send(user, address, link, *, minutes):
    from apps.integrations.dispatch import dispatch_email
    from config.locale_resolution import override_for

    context = {"link": link, "minutes": minutes}
    try:
        with override_for(user=user):
            subject = gettext("Use this address for a Space Works account")
            text_body = render_to_string("email/security_email_change.txt", context)
            html_body = render_to_string("email/security_email_change.html", context)
        dispatch_email(
            to_email=address, subject=subject, text_body=text_body, html_body=html_body, makerspace=None,
            stream="account", event=EVENT, audience="user", connection="platform", persist_body=False, sync=True)
    except Exception as exc:
        logger.warning("email_change_mail_failed", extra={"error_type": type(exc).__name__})
