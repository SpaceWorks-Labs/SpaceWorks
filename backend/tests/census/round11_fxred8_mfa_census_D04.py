"""Read-only staff admission observes grace without starting or extending it."""
from datetime import timedelta
from types import SimpleNamespace

from tests.census.scenarios_census_D04 import EDGE, key


def read_grace_at_boundary(case, patch):
    from apps.accounts.models_mfa_grace import StaffMfaGrace
    from tests.accounts.account_factories import make_staff
    from tests.modules.switch_matrix_helpers import live_space

    from apps.accounts import mfa_grace
    from apps.audit.models import AuditLog

    space = live_space("d04-read-only-grace", {"member_accounts"})
    actor = make_staff(space, username="d04-grace-inspector")
    rows = StaffMfaGrace.objects.filter(user=actor)
    audits = AuditLog.objects.filter(actor=actor, action="auth.staff_mfa_grace_started")
    # The staff membership callback runs at commit. The test's outer transaction
    # reproduces a staff account entering lazy upgrade with no grace row yet.
    assert rows.count() == audits.count() == 0
    clock = SimpleNamespace(now=lambda: case.now)
    patch.setattr(mfa_grace, "timezone", clock)
    deadline = case.now + timedelta(hours=72)

    with mfa_grace.read_only_grace():
        assert mfa_grace.grace_ends_at(actor, open_if_due=False) is None
        assert mfa_grace.grace_ends_at(actor) == deadline
        assert mfa_grace.is_open(actor) is True
        assert rows.count() == audits.count() == 0

    assert mfa_grace.grace_ends_at(actor) == deadline
    grace = rows.get()
    assert (grace.source, grace.started_at, grace.ends_at) == ("upgrade", case.now, deadline)
    assert audits.get().meta == {"source": "upgrade"}
    before = rows.values().get()

    with mfa_grace.read_only_grace():
        for at, allowed in ((deadline - EDGE, True), (deadline, False), (deadline + EDGE, False)):
            clock.now = lambda at=at: at
            assert mfa_grace.grace_ends_at(actor) == deadline
            assert mfa_grace.is_open(actor) is allowed
            assert rows.values().get() == before and audits.count() == 1


CASES = {key("accounts.mfa_grace", name): read_grace_at_boundary for name in ("read_only_grace", "grace_ends_at")}
DATABASE_CASES = set(CASES)
