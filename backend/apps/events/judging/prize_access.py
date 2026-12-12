"""Hack-money read gates shared by the prize views."""

from django.http import Http404


def finance_event(actor, event_id):
    """An event whose prize money this actor may read: RECORD_PAYMENT or the Event Manager (C-38)."""
    from apps.events.models import Event
    from .feature import PRIZE_PAYOUTS, require_capability
    from .payouts import may_record
    from .ports import runtime
    event = Event.objects.select_related("makerspace").filter(pk=event_id).first()
    if event is None:
        raise Http404
    if not may_record(actor, event.makerspace_id):
        from apps.admin_api.permissions import deny_local  # 593(1): 403 with standing, after the switches (673)
        deny_local(actor, event.makerspace_id, before=lambda _id: (
            runtime().require_programme(event), require_capability(event, PRIZE_PAYOUTS)))
    runtime().require_programme(event)
    require_capability(event, PRIZE_PAYOUTS)
    return event


def event_for_money(actor, event_id):
    """An event in a space where this actor records money (no capability check: the caller has its own)."""
    from apps.events.models import Event
    from .payouts import may_record
    event = Event.objects.select_related("makerspace").filter(pk=event_id).first()
    if event is None:
        raise Http404
    if not may_record(actor, event.makerspace_id):
        from apps.admin_api.permissions import deny_local  # 593(1): 403 with standing, 404 without
        deny_local(actor, event.makerspace_id)
    return event


def recorder_owner(event, actor, *, award_id=None, payout_id=None, outcome_id=None,
                   standing_id=None, deposit=False, share_id=None):
    """Finance standing and addressed metadata precede custody and receipt replay."""
    from .payouts import require_recorder, _published_award
    if deposit:
        from .deposits import require_settler
        from .models_options import HackathonProgrammeOptions
        require_settler(actor, event)
        if not HackathonProgrammeOptions.objects.filter(event=event, deposit_amount__gt=0).exists():
            raise Http404
        return
    require_recorder(actor, event)
    if award_id is not None:
        award = _published_award(event, award_id)
        if share_id is not None:
            from .models_prize_money import HackathonPrizeShare
            if not HackathonPrizeShare.objects.filter(event=event, award=award, pk=share_id).exists():
                raise Http404
    if payout_id is not None:
        from .models_payouts import HackathonPrizePayout
        if not HackathonPrizePayout.objects.filter(event=event, pk=payout_id, kind="payout").exists():
            raise Http404
    if outcome_id is not None:
        from .models_prize_money import HackathonPrizeOutcome
        if not HackathonPrizeOutcome.objects.filter(event=event, pk=outcome_id, kind="recovery_opened").exists():
            raise Http404
    if standing_id is not None:
        from .models_peoples_choice import PeoplesChoiceStanding
        if not PeoplesChoiceStanding.objects.filter(result__event=event, pk=standing_id, winner=True).exists():
            raise Http404


def admit_finance_read(event, actor, standing):
    """Staff finance reads show decrypted payee fields: admit them like the other staff list reads (R26-3).

    ``standing`` re-checks the page's own gate on the freshly locked event; the grant belongs to this request.
    """
    from apps.events.runtime_admission import publish_authority_read
    publish_authority_read(actor, event, None, {}, standing=standing)


def read_key(makerspace_id):
    """Best-effort decryption context for masked reads; a missing key only hides the masks."""
    from contextlib import nullcontext
    from .prize_claims import claim_key
    from apps.encryption.events_admission import EventsAdmissionRequired
    try:
        context = claim_key(makerspace_id, create=False)
        context.__enter__()
    except EventsAdmissionRequired:
        raise
    except Exception:
        return nullcontext()
    return _Opened(context)


class _Opened:
    def __init__(self, context):
        self.context = context

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return self.context.__exit__(*exc)
