"""Round 22, lane B (`r25b`): switch operands that sit behind an operand the platform forces off first, reviewed N/A.

Two shapes, each re-derived from source by `premise_holds()` on every run (a changed line or registry turns the lane N/A
test red, which re-opens the obligation):

1. `membership` requires `member_accounts` (module registry), and the three reads below evaluate `membership` BEFORE
   `member_accounts` in one short-circuit chain (`and` / `all(...)` over a tuple that lists membership first). With
   `member_accounts` off the platform has already switched `membership` off, so the `member_accounts` operand is never
   evaluated; there is no state in which it is the operand that decides. The behaviour of the same lines when `membership`
   is off is proved under the `membership` key by the lane cases.
2. `request_workflow` and `stocktake` are inventory-only modules: `module_enabled` answers `loans.enabled` for them
   (`inventory_master_allows`) and `request_workflow` is core (cannot be uninstalled on its own). In
   `feature_enabled(loans.enabled) and module_enabled(request_workflow)` the module operand is therefore equal to the first
   operand, and in `module_enabled(stocktake) and feature_enabled(loans.enabled)` the feature operand is implied by the first.
   The switch's behaviour on these lines is proved through the operand that is read in the off phase.
"""
from tests.census.reader_keys_census_D13 import BACKEND

EVENTS = 'apps/events/'
MEMBER_ACCOUNTS = (
    # (path, function, line, text that must be on the line(s), text that must precede it)
    (EVENTS + 'registration_access.py', 'require_registration_access', 71, 'and module_enabled(event.makerspace, MEMBER_ACCOUNTS_MODULE)',
     'module_enabled(event.makerspace, "membership")'),
    (EVENTS + 'services_preflight.py', 'preflight', 94, 'for key in ("membership", "member_accounts")', 'not all('),
    (EVENTS + 'transfers.py', 'accept', 170, 'for key in ("membership", "member_accounts")', 'not all('),
)
MASTER = (
    ('apps/operations/requests_hub/sources_lending.py', '_loans_on', 23, 'request_workflow',
     'return feature_enabled(space, "loans.enabled") and module_enabled(space, "request_workflow")'),
    (EVENTS + 'views_event_loans_passes.py', 'EventLoansView.get', 85, 'request_workflow',
     'if not (feature_enabled(space, "loans.enabled") and module_enabled(space, "request_workflow")):'),
)
FEATURE_AFTER_MODULE = (
    'apps/operations/requests_hub/sources_work.py', '', 142, 'feature:loans.enabled',
    'available=lambda actor, space: (module_enabled(space, "stocktake") and feature_enabled(space, "loans.enabled")')
BUDGET = ('apps/payments/views_finance.py', 'EventBudgetView.put', 165, 'feature:finance.ledger')
REASON_LOCKED = ('NA: the line is the under-lock re-check (fix839) of the same capability `space_finance(request, id)` already '
                 'required one statement earlier with its default feature, so off is refused before this line (checked by premise_holds)')
REASON_ACCOUNTS = ('NA: `membership` requires `member_accounts` and is read first in the same short-circuit chain, so with '
                   'member_accounts off the operand is never evaluated (checked by premise_holds)')
REASON_MASTER = ('NA: an inventory-only module answers the `loans.enabled` master and sits behind or in front of that same '
                 'switch in one and-chain, so its operand has no independent off state (checked by premise_holds)')


def _lines(path):
    return (BACKEND / path).read_text(encoding='utf-8').splitlines()


def premise_holds():
    from apps.makerspaces.loan_visibility import INVENTORY_ONLY_MODULES
    from apps.makerspaces.module_registry import BY_KEY, core_module_keys
    if 'member_accounts' not in BY_KEY['membership'].requires_modules:
        return False
    for path, _, line, tail, head in MEMBER_ACCOUNTS:
        lines = _lines(path)
        if tail not in lines[line - 1] or head not in ' '.join(lines[line - 3:line]):
            return False
    if not {'request_workflow', 'stocktake'} <= INVENTORY_ONLY_MODULES or 'request_workflow' not in core_module_keys():
        return False
    for path, _, line, _key, text in (*MASTER, FEATURE_AFTER_MODULE):
        if text not in _lines(path)[line - 1]:
            return False
    view, gates = '\n'.join(_lines(BUDGET[0])), '\n'.join(_lines('apps/payments/l5_gates.py'))
    # The view goes through `space_finance`, which hands its default feature on to `finance_space`.
    if ('def space_finance(request, makerspace_id, feature="finance.ledger"):' not in gates
            or 'space, view = finance_space(request, makerspace_id, feature)\n' not in gates):
        return False
    need = ('        space, view = space_finance(request, makerspace_id)',
            'require_capability_locked(space, "finance.ledger")')
    if any(text not in view for text in need):
        return False
    if 'def finance_space(request, makerspace_id, feature="finance.ledger"):' not in gates:
        return False
    if '    if feature:\n        require_capability(space, feature)' not in gates:
        return False
    return True


def na_proofs():
    proofs = {(path, function, 'member_accounts'): REASON_ACCOUNTS for path, function, *_ in MEMBER_ACCOUNTS}
    proofs.update({(path, function, key): REASON_MASTER for path, function, _, key, _ in MASTER})
    proofs[BUDGET[:2] + (BUDGET[3],)] = REASON_LOCKED
    path, function, _, key, _ = FEATURE_AFTER_MODULE
    proofs[(path, function, key)] = REASON_MASTER
    return proofs
