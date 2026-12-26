"""Notices written after an events command committed take their own admission (decision 583)."""
from django.db import transaction

from apps.encryption.events_admission import effective_grant, strict_active


def on_commit_admitted(send, admitted=None):
    """Run ``send`` after commit; inside events work, under a fresh read admission for the same event.

    A write boundary clears its admission before ``on_commit`` hooks run, so a hook that touches an
    encrypted row would otherwise be refused and the notice lost. The event is read now, while the
    command's grant is still live. ``admitted`` is a caller's own wrapper and replaces this one.
    """
    if admitted is not None:
        transaction.on_commit(lambda: admitted(send), robust=True)
        return
    grant = effective_grant() if strict_active() else None
    if grant is None or not grant.events:
        transaction.on_commit(send, robust=True)
        return
    from apps.events.models import Event
    from apps.events.notice_admission import run_admitted

    event = Event.objects.filter(pk=min(grant.events)).first()
    if event is None:  # the command removed it: the send still runs and logs its own refusal
        transaction.on_commit(send, robust=True)
        return
    transaction.on_commit(lambda: run_admitted(event, send), robust=True)
