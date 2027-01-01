"""Round 42 shard 10: when a tag-out warning may be cleared, a stale return form, closing a supervised session,
and the 45 days and the passed date of a space deletion that money holds.
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo


from tests.census.round11_r40a_00_census_D04 import STEPS, case_of, freeze, row, table

FRESH = timedelta(minutes=5)
DIFFERENCE = timedelta(seconds=300)


def note_cleared(invoke, case, patch):
    from apps.devices import tagout_hold as module
    done = case.now - timedelta(minutes=20)
    for status, ends in ((module.Status.SUCCEEDED, "completed_at"), (module.Status.LEASED, "expires_at")):
        start = row(1, binding=None, capability="control", command="start", params={}, status=status, attempts=1,
                    result_code="", created_at=done, completed_at=None, expires_at=None)
        setattr(start, ends, done)
        table(patch, module.AdapterCommand, start)
        def seen(**kw):
            start.binding = NS(status=NS(**{"received_at": case.now, "observed_at": case.now, "state": "idle",
                                            "payload": {"power": "off"}, **kw}))
            return start.binding

        for step, fresh in zip(STEPS, (False, True, True)):  # five minutes old is still fresh
            report = seen(received_at=case.now - FRESH + step)
            assert invoke(report, case.now) is fresh, (case.name, status, step)
        for field in ("observed_at", "received_at"):  # either clock, strictly later than the start could be done
            for step, later in zip(STEPS, (False, False, True)):
                at = done + DIFFERENCE + step
                report = seen(**{field: at})
                assert invoke(report, at + timedelta(minutes=1)) is later, (case.name, status, field, step)


def stale_return(invoke, case, patch):
    from apps.hardware_requests import return_stale as module
    from apps.hardware_requests.workflow_errors import ReturnValidationError
    space = NS(timezone="Pacific/Chatham")
    asked = NS(issue_evidence_id=None)
    events = [row(i, request=asked, actor=NS(), makerspace=space, created_at=case.now - age)
              for i, age in ((1, timedelta(0)), (2, timedelta(hours=7)))]
    table(patch, module.HardwareRequestItem, row(1, request=asked))
    table(patch, module.ReturnEvent, *reversed(events))
    patch.setattr(module, "remaining_quantity", lambda item: 1)
    patch.setattr(module, "returner_name", lambda viewer, event: "Sam")
    patch.setattr(module, "date_format", lambda value, *a, **k: value.isoformat())  # the instant, not its wording
    assert invoke(None, asked, None) is None and invoke(None, asked, 1) is None, case.name
    try:
        invoke(None, asked, 3)
    except ReturnValidationError as refused:
        said = str(refused.detail if hasattr(refused, "detail") else refused)
    else:
        raise AssertionError((case.name, "accepted old numbers"))
    local = case.now.astimezone(ZoneInfo("Pacific/Chatham"))  # the latest return, on the space's own clock
    assert local.isoformat() in said, (case.name, said)
    asked.issue_evidence_id = 7  # "declare it lost" after the last return: that returner is not named
    for step, named in zip(STEPS, (True, True, False)):
        table(patch, module.RequesterAccountability,
              row(1, request=asked, evidence_photo_id=7, created_at=case.now + step))
        try:
            invoke(None, asked, 3)
        except ReturnValidationError as refused:
            assert (local.isoformat() in str(getattr(refused, "detail", refused))) is named, (case.name, step)
        else:
            raise AssertionError((case.name, "accepted old numbers"))


def close_supervised(invoke, case, patch):
    from apps.machines import supervised, supervised_close
    from apps.machines import tagout_sessions as module
    freeze(case, patch)
    closed = []
    patch.setattr(supervised_close, "_close", lambda session, at, **kw: closed.append((session.pk, at, kw["cause"])))
    for ended, expected in ((None, [(1, case.now, module.CAUSE)]), (case.now, [])):
        patch.setattr(supervised, "_locked", lambda item, ended=ended: row(1, closed_at=ended))
        closed.clear()
        invoke(NS(), NS())
        assert closed == expected, case.name


def money_held(invoke, case, patch):
    from apps.managed_hosting import purge_hold as module
    freeze(case, patch)
    window = timedelta(days=45)
    late = (case.now - timedelta(days=3)).replace(hour=23, minute=30)
    early = (case.now - timedelta(days=3)).replace(hour=0, minute=30)
    made = [case.now - window + step for step in STEPS] + [late, early]
    items = [{"reference": str(i), "currency": "inr", "amount_minor": 5, "refunded": True, "refunded_at": at}
             for i, at in enumerate(made)]
    table(patch, module.HostingInvoice, row(1, makerspace="S", number="N-1", amount_minor=5))
    patch.setattr(module, "extra_payments_for", lambda invoices: {1: items})
    patch.setattr(module, "_on_open_invoices", lambda invoices, found: {})
    rows = invoke("S")
    assert [r["reference"] for r in rows] == ["1", "2", "3", "4"], case.name  # held for the whole 45th day
    assert [r["certain_on"] for r in rows] == [(at + window).date().isoformat() for at in made[1:]], case.name


def waiting_for(invoke, case, patch):
    from apps.managed_hosting import purge_hold
    freeze(case, patch)
    patch.setattr(purge_hold, "hold_lines", lambda space: ["held"])
    assert invoke("S", NS(purge_due_at=None)) == [], case.name
    for step, said in zip(STEPS, (["held"], ["held"], [])):  # due at this very instant counts as passed
        assert invoke("S", NS(purge_due_at=case.now + step)) == said, (case.name, step)


CASES = dict((
    case_of("devices.tagout_hold", "_note_cleared", note_cleared),
    case_of("hardware_requests.return_stale", "refuse_stale", stale_return),
    case_of("machines.tagout_sessions", "_close_supervised", close_supervised),
    case_of("managed_hosting.purge_hold", "owed", money_held),
    case_of("space_controls.health", "_waiting_for", waiting_for),
))
