"""Every place that can refuse for something personal about a borrower is masked, or named here with why not.

The refusals are `account_deletion_pending` (`lock_obligation_owner`), `requester_blocked`
(`require_active_borrower`) and the membership ones (`admit_borrower`). A new call of one of these fails until it is classified.
"""
import ast
from pathlib import Path

APPS = Path(__file__).resolve().parents[2] / "apps"
CHECKS = {"lock_obligation_owner", "require_active_borrower", "lock_active_borrower", "lock_owner_for",
          "admit_borrower", "admit_handout_borrower"}
MASKS = ("private_refusals", "refusals_about")
# Calls that lead to them; a view or command calling one must mask it.
COMMANDS = {"issue_request", "issue_direct_loan"}

# Not masked at the call: (file, function) -> why that is right.
EXEMPT = {
    ("accounts/account_obligations.py", "lock_owner_for"): "the masking helper itself",
    ("accounts/profile_photo_storage.py", "*"): "the person's own photo, or member management",
    ("hardware_requests/workflow_utils.py", "lock_active_borrower"): "the shared check; its callers are listed",
    ("hardware_requests/issue_blocks.py", "*"): "the issue gates: callers mask (`private_refusals`, `reason_for`)",
    ("hardware_requests/borrower_demands.py", "*"): "part of the issue gates",
    ("hardware_requests/direct_loan_workflow.py", "*"): "`issue_direct_loan`, whose callers are masked below",
    ("hardware_requests/request_workflow.py", "submit_request"): "the requester's own submission",
    ("hardware_requests/self_checkout_issue.py", "*"): "the borrower takes the tool themself",
    ("hardware_requests/public_request_views.py", "*"): "the requester's own submission",
    ("hardware_requests/contextual_equipment_views.py", "*"): "the person asks for themself",
    ("hardware_requests/contextual_equipment_service.py", "create_pending"): "the `self` branch; staff's is below",
    ("inventory/equipment_public_kit_views.py", "*"): "the person asks for themself",
    ("makerspaces/*", "*"): "membership admission, plans and renewals: member managers or the member",
    # Commands that are masked one level up.
    ("hardware_requests/kiosk_online_commands.py", "_reviewed_issue"): "dispatch: `execute` and replay mask",
    ("hardware_requests/kiosk_online_commands.py", "_direct_handout"): "dispatch: `execute` and replay mask",
    ("operations/*", "*"): "seed commands, no person is answered",
}


def _sites():
    """(file, function, name, masked) for every use of a check or command."""
    for path in APPS.rglob("*.py"):
        name = path.relative_to(APPS).as_posix()
        if "/migrations/" in name:
            continue
        yield from _walk(ast.parse(path.read_text(encoding="utf-8")), name, "<module>", False)


def _walk(node, file, function, masked):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        function, masked = node.name, False
    if isinstance(node, ast.With) and any(
            mask in ast.dump(item.context_expr) for item in node.items for mask in MASKS):
        masked = True
    if isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Load):
        # A reference, not only a call, so `(a if x else b)(...)` and a passed function are seen too.
        called = node.id if isinstance(node, ast.Name) else node.attr
        if called in CHECKS | COMMANDS:
            yield file, function, called, masked or called == "lock_owner_for"
    for child in ast.iter_child_nodes(node):
        yield from _walk(child, file, function, masked)


def _exempt(file, function):
    keys = [(file, function), (file, "*"), (file.split("/")[0] + "/*", "*")]
    return next((key for key in keys if key in EXEMPT), None)


def test_every_path_to_a_personal_refusal_is_masked_or_explained():
    unmasked, used = [], set()
    for file, function, called, masked in _sites():
        if masked:
            continue
        key = _exempt(file, function)
        if key is None:
            unmasked.append(f"{file}:{function} calls {called}")
        else:
            used.add(key)
    assert not unmasked, "wrap in private_refusals / use lock_owner_for, or explain:\n" + "\n".join(unmasked)
    assert set(EXEMPT) - used <= {("accounts/account_obligations.py", "lock_owner_for")}, "stale exemptions"


def test_accept_is_masked_where_it_refuses():
    sites = [s for s in _sites() if s[0] == "hardware_requests/request_workflow.py" and s[1] == "accept_request"]
    assert sites and all(masked for *_, masked in sites)


def test_a_proposal_staff_make_for_somebody_is_masked():
    masked = [masked for file, function, _, masked in _sites()
              if (file, function) == ("hardware_requests/contextual_equipment_service.py", "create_pending")]
    assert masked.count(True) == 1 and masked.count(False) == 1  # staff, and the person themself


# Outside lending: what staff do for a person, and the check there that can say something personal.
STAFF_SITES = {
    ("bookings/access.py", "require_member_booked_for"): {"require_active_member"},
    ("bookings/admission.py", "validate_admission"): {"require_booking_account", "_require_machine_person"},
    ("events/registration_access.py", "require_staff_registration_access"): {"require_registration_access"},
    ("events/contributions/admission_adapter.py", "authorize"): {"require_registration_access"},
    ("events/contributions/crew_workflow.py", "place_locked"): {"require_minor_clearance"},
    ("events/hackathons/admission_decisions.py", "release_decision_locked"): {
        "require_member", "require_registration_access"},
}
# Staff views and services that must use the masked helper, never the bare check.
STAFF_FILES = ("bookings/services_bookings.py", "bookings/views_admin_booking_create.py",
               "bookings/views_admin_booking_quote.py", "bookings/views_recurrence.py",
               "events/booking_decision_replacement.py", "events/machine_booking_links.py", "events/venue_step.py")


def test_what_staff_do_for_a_person_outside_lending_is_masked():
    for (file, function), checks in STAFF_SITES.items():
        tree = ast.parse((APPS / file).read_text(encoding="utf-8"))
        node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == function)
        calls = [n for n in ast.walk(node) if isinstance(n, ast.Call) and getattr(n.func, "id", "") in checks]
        under = [n for block in ast.walk(node) if isinstance(block, ast.With)
                 and any("refusals_about" in ast.dump(item.context_expr) for item in block.items)
                 for n in ast.walk(block) if n in calls]
        assert {n.func.id for n in calls} == checks and len(under) == len(calls), (file, function)
    for file in STAFF_FILES:
        source = (APPS / file).read_text(encoding="utf-8")
        assert "require_member_booked_for(" in source and "require_active_member" not in source, file


def test_the_helper_is_neutral_for_somebody_else_and_exact_for_oneself(monkeypatch):
    from types import SimpleNamespace

    import pytest

    from apps.accounts import account_obligations as obligations
    from apps.hardware_requests import lending_privacy

    def refuse(user, **_):
        raise obligations.AccountDeletionPending()

    monkeypatch.setattr(obligations, "lock_obligation_owner", refuse)
    monkeypatch.setattr(lending_privacy, "may_see_rules", lambda *_: False)
    me, other = SimpleNamespace(pk=1), SimpleNamespace(pk=2)
    with pytest.raises(lending_privacy.LendingRulesNotMet):
        obligations.lock_owner_for(other, 1, me)
    for viewer in (me, None):
        with pytest.raises(obligations.AccountDeletionPending):
            obligations.lock_owner_for(viewer, 1, me)
