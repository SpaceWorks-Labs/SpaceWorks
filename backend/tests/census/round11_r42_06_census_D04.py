"""Round 42 shard 06: the stamp "this payment page takes no more money" (``stripe_checkout_session_expired_at``):
cleared when the page is opened again, written when a closing call sets it, and only this call's own answer counts as
the provider's confirmation. No clock is read; a stamp of any age is the same fact.
"""
from types import SimpleNamespace as NS

from tests.census.round11_r40a_00_census_D04 import Rows, STEPS, case_of, no_db, row, table


def opened(invoke, case, patch):
    from apps.payments import app_open as module
    audits = []
    patch.setattr(module.audit, "record", lambda actor, action, **kw: audits.append(action))
    for stamp in [None, *(case.now + step for step in STEPS)]:
        payment = row(1, stripe_checkout_session_expired_at=stamp, makerspace=NS())
        invoke(payment, actor=None)
        assert payment.stripe_checkout_session_expired_at is None, (case.name, stamp)
        wanted = [] if stamp is None else [["stripe_checkout_session_expired_at", "updated_at"]]
        assert payment.saved == wanted, (case.name, payment.saved)
    assert audits == ["payment.mobile_checkout_opened"] * 4, case.name
    invoke(row(2, stripe_checkout_session_expired_at=None, makerspace=NS()), actor=None, audited=False)
    assert len(audits) == 4, case.name


class _Writes(Rows):
    written = None

    def update(self, **changes):
        self.written.append(changes)
        return 1


def closed_after_commit(invoke, case, patch):
    from apps.payments import reconciliation as module, terminal_rail_poll
    no_db(patch)
    confirmed = []
    patch.setattr(terminal_rail_poll, "record_confirmed_closure", confirmed.append)
    for before in [None, case.now - STEPS[2]]:
        for after in [before, case.now]:
            payment = row(7, stripe_checkout_session_expired_at=before, provider="stripe", online_rail="",
                          external_order_id="order", stripe_checkout_session_id="", stripe_payment_intent_id="")
            writes = []
            rows = table(patch, module.Payment, payment, kind=_Writes)
            patch.setattr(_Writes, "written", writes)
            patch.setattr(module, "_expire_checkout_best_effort",
                          lambda found: setattr(found, "stripe_checkout_session_expired_at", after) or True)
            confirmed.clear()
            invoke(7)
            wanted = [] if after == before else [{"stripe_checkout_session_expired_at": after}]
            assert writes == wanted and rows.store, (case.name, before, after, writes)
            assert confirmed == ([7] if before is None else []), (case.name, before, confirmed)


def confirmed_now(invoke, case, patch):
    payment = NS(provider="stripe", online_rail="", external_order_id="order", stripe_checkout_session_id="",
                 stripe_payment_intent_id="")
    assert invoke(payment, None, True) is True and invoke(payment, None, None) is False, case.name
    for step in STEPS:  # a stamp left by an earlier try proves nothing
        assert invoke(payment, case.now + step, True) is False, (case.name, step)


CASES = dict((
    case_of("payments.app_open", "record_app_open", opened),
    case_of("payments.reconciliation", "_close_rail_after_commit", closed_after_commit),
    case_of("payments.reconciliation_rail", "provider_confirmed", confirmed_now),
))
