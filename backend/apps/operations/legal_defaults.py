"""Shipped default privacy and terms text (parity E-B8, A13). Translated via gettext; one msgid per paragraph.

These describe what Space Works actually does: it stores account details, requests, loans, evidence photos, event
registrations and an audit trail on behalf of the space that runs it, and sends email and notifications for that
space. The operator replaces them from the superadmin console; a space may add its own text on top.
"""

import re

from django.utils.translation import gettext as _


def _plain(text) -> str:
    """A name or address as text: nothing in it may start Markdown formatting."""
    return re.sub(r"([\\\\`*_\[\]<>#|])", r"\\\1", " ".join(str(text or "").split()))


def _contact(space) -> str:
    """Who answers for the information, by name (persona-fx-setup F11): a notice that names nobody helps no visitor."""
    if space is None:
        return _("Ask the space you use, or the operator of this installation, about any of this.")
    email = support_email(space)
    if email:
        return _("{space} is responsible for your information here. Ask about any of this at {email}.").format(
            space=_plain(space.name), email=email)
    return _("{space} is responsible for your information here. Ask its staff, or the operator of this installation, "
             "about any of this.").format(space=_plain(space.name))


def support_email(space) -> str:
    return str((space.branding_config or {}).get("support_email") or "").strip()


def imprint_default(space=None) -> str:
    """No shipped text: what the space itself has entered. Blank when there is no space or it gave no contact."""
    if space is None:
        return ""
    address, email = _plain(space.location), support_email(space)
    if not (address or email):
        return ""
    return "\n\n".join(["# " + _("Imprint"), f"**{_plain(space.name)}**", *filter(None, [address, email])])


def privacy_default(space=None) -> str:
    return "\n\n".join([
        "# " + _("Privacy"),
        _("This site runs Space Works, a system used by makerspaces and community workshops to manage "
          "memberships, equipment loans, bookings and events. The space you use is responsible for the "
          "information you give it; the operator of this installation provides the software."),
        "## " + _("What we keep"),
        _("Your account details (name, email address, optional phone number), the requests, loans, bookings and "
          "event registrations you make, and the payments or charges recorded against you. When equipment is "
          "handed over or returned we keep the scans, remarks and photos taken as evidence, together with the "
          "time and the staff member involved."),
        "## " + _("Why we keep it"),
        _("To run the space: to decide and track requests, to know who holds which equipment, to take part in "
          "events, to keep accurate accounts and to keep an audit trail that protects members and the space "
          "alike. We do not sell your information and do not use it for advertising."),
        "## " + _("Who can see it"),
        _("Staff of the space you deal with, only as far as their role needs. Another space on this installation "
          "cannot see your requests, loans, bookings or payments here. Evidence photos are private and never "
          "shown publicly."),
        _("Your profile (name, picture, headline, skills, projects and the public events you attended) is visible "
          "to signed-in people on this installation unless you turn it off in your account. The operator of this "
          "installation can open your details to investigate a problem; each time is recorded."),
        _("When you check in, your name can appear on the space's own screen and its public page of who is here "
          "now. You can hide yourself from both, and a space can turn names off."),
        "## " + _("Email and notifications"),
        _("We send the messages needed to run your membership, requests and events. Optional messages follow "
          "your notification preferences, and you can change them in your account."),
        "## " + _("Signing in safely"),
        _("To notice unusual sign-ins we remember a fingerprint of the devices and networks you use, never the "
          "network address itself. Networks are forgotten after 90 days and devices after 180 days without use. A "
          "new password may be checked against a public list of leaked passwords; only a short part of its "
          "scrambled form is sent. If the operator turned on a CAPTCHA, its provider sees your address and browser."),
        "## " + _("Statistics and error reports"),
        _("If the operator turned them on, outside services may measure how the site is used, record how pages "
          "behave or receive error reports. Each purpose is off until you agree to it, and you can change your "
          "choice at any time."),
        "## " + _("How long we keep it"),
        _("Account and membership records are kept while you are a member and as long as the space needs them "
          "for its accounts. Evidence photo files expire after the space's retention period; the record that "
          "a handover happened is kept. You can ask to export or delete your account from your account page. After "
          "a deletion, records of money, handovers and signed consents stay without your contact details."),
        "## " + _("Contact"),
        _contact(space),
    ])


def terms_default(space=None) -> str:
    return "\n\n".join([
        "# " + _("Terms of use"),
        _("By using this site you agree to these terms. They are a plain-language summary; the space you use "
          "may add its own rules for its equipment, premises and events."),
        "## " + _("Your account"),
        _("Keep your sign-in details private and tell the space if you think someone else has used them. "
          "You are responsible for what is done with your account."),
        "## " + _("Borrowing equipment and using machines"),
        _("Borrowed equipment must be collected and returned through the space's process, with the scans and "
          "photos it asks for. You are responsible for equipment while it is with you. Lost or damaged items "
          "may be charged to you, and your access may be limited until the matter is settled."),
        "## " + _("Events and bookings"),
        _("Registering for an event or booking a resource is a commitment. Cancel in good time so others can "
          "take your place. The organiser's own rules for the event apply."),
        "## " + _("Payments"),
        _("Fees and charges are set by the space. Payments are recorded against your account, and receipts are "
          "available from it."),
        "## " + _("Acceptable use"),
        _("Do not misuse the site, try to access other people's records or interfere with its operation. The "
          "space may restrict or end access for misuse."),
        "## " + _("Changes"),
        _("These terms may change. Continued use after a change means you accept the new terms."),
    ])


DEFAULTS = {"privacy": privacy_default, "terms": terms_default, "imprint": imprint_default}
