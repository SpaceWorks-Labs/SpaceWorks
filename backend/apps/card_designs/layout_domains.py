"""Which sides a design may carry, by domain (EVENT-DESIGNS, decision 999).

An event ticket or pass is one sheet: it has a front and no back, whatever the shared document keys say. An
event badge hangs on a lanyard and turns over, so a badge (`event_card`) keeps the full front-and-back
document like every ID card. `front_only` is the one place that rule lives; `designs.validated` calls it on
every save and publish, and the preview route calls it so a proof matches what a save would store.

The back of an older two-sided ticket is switched off, not deleted: its layers stay in the stored document
(and in the version history) and are simply no longer drawn, so nothing is lost and the front is unchanged.
"""

FRONT_ONLY_DOMAINS = frozenset({"event_ticket"})


def is_front_only(domain):
    return domain in FRONT_ONLY_DOMAINS


def front_only(document, domain):
    """The document with its back switched off when the domain has no back; anything else comes back as it is."""
    if is_front_only(domain) and isinstance(document, dict) and document.get("back_enabled"):
        return {**document, "back_enabled": False}
    return document
