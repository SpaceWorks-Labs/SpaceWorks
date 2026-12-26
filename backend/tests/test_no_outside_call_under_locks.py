"""No mail, chat, SMS, push, webhook, web or payment-provider call inside an atomic block (27 Dec 2026).

Static, so it needs no database. It follows calls by name through ``apps`` from every atomic block down to a
call that leaves the server. Work in a lambda, ``on_commit`` or a task runs later and does not count; a call
through a stored callback or an unknown object is not seen. Storage has its own test (no_storage_under_locks).
``KNOWN`` names each place that still does it, with the reason: a new one fails, and so does a line no longer needed.
"""
import ast
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = {"requests", "httpx"}
OUTSIDE = {
    "urlopen", "send_sms", "send_sms_now", "send_device_push", "send_fcm", "send_apns", "send_webhook",
    "send_signed_webhook", "create_checkout", "expire_checkout", "create_refund", "create_order", "fetch_order",
    "fetch_orders_by_receipt", "create_checkout_session", "create_payment_intent", "retrieve_payment_intent",
    "cancel_payment_intent", "expire_checkout_session", "checkout_session_is_closed", "send_mail", "send_messages",
}
LOCKED = {"atomic", "tenant_write", "donation_write", "write_boundary", "makerspace_write_boundary"}
LATER = {"on_commit", "delay", "apply_async"}
AFTER_COMMIT = {("apps.integrations.dispatch_outbox", "dispatch_email"),  # both wait for the commit: tested below
                ("apps.integrations.dispatch_channels", "dispatch_channel")}
CHECKOUT = "the row is held so one charge gets one page or intent; the provider call has a deadline and a fixed key"
KEYS = "the settings row is held so no checkout opens on the old key while the old pages are checked"
KNOWN = {
    "accounts.apple_revocation::revoke_one": "background job of an account deletion; holds that one person, 10 s",
    "card_designs.job_runner::_process_direct_chunk": "not reached: photo clean-up and pass jobs make no web call",
    "payments.admin::MakerspacePaymentSettingsAdmin.save_model": KEYS,
    "payments.checkout_coordination::_create_checkout_url_atomic": CHECKOUT,
    "payments.credential_validation::update_payment_settings": KEYS,
    "payments.credential_validation::update_platform_payment_settings": KEYS,
    "payments.donations.services::checkout_url": CHECKOUT,
    "payments.donations.views_guest::GuestGiftCheckoutView.post": CHECKOUT,
    "payments.donations.views_public::_gift_response": CHECKOUT,
    "payments.services_mobile::create_mobile_intent": CHECKOUT,
    "payments_rail.views_pay_link_checkout::PublicPayLinkCheckoutView.post": CHECKOUT,
}


def _name(node):
    return getattr(node, "attr", getattr(node, "id", ""))


def _imports(tree, module, package):
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = module.split(".") if package else module.split(".")[:-1]
                parts = parts[:len(parts) - node.level + 1]
                base = ".".join([*parts, *([node.module] if node.module else [])])
            found |= {alias.asname or alias.name: (base, alias.name) for alias in node.names}
        elif isinstance(node, ast.Import):
            found |= {alias.asname or alias.name.split(".")[0]:
                      (alias.name if alias.asname else alias.name.split(".")[0], None) for alias in node.names}
    return found


def _calls(node, locked):
    if isinstance(node, (ast.Lambda, ast.FunctionDef, ast.ClassDef)):
        return
    if isinstance(node, ast.Call):
        if _name(node.func) in LATER:
            return
        yield node, locked
    if isinstance(node, ast.With):
        inside = locked or any(_opens_lock(item.context_expr) for item in node.items)
        for item in node.items:
            yield from _calls(item.context_expr, locked)
        for child in node.body:
            yield from _calls(child, inside)
        return
    for child in ast.iter_child_nodes(node):
        yield from _calls(child, locked)


def _opens_lock(node):
    return _name(node.func if isinstance(node, ast.Call) else node) in LOCKED


def _modules():
    for path in (ROOT / "apps").rglob("*.py"):
        if "migrations" not in path.parts:
            module = ".".join(path.relative_to(ROOT).with_suffix("").parts).removesuffix(".__init__")
            yield module, path.name == "__init__.py", ast.parse(path.read_text(encoding="utf-8-sig"))


def scan(modules):
    """``{function: names of the outside calls it can reach while it holds a transaction}``."""
    imports, functions = {}, {}
    for module, package, tree in modules:
        imports[module] = _imports(tree, module, package)
        for node in tree.body:
            members = node.body if isinstance(node, ast.ClassDef) else [node]
            prefix = f"{node.name}." if isinstance(node, ast.ClassDef) else ""
            functions |= {(module, prefix + item.name): item for item in members if isinstance(item, ast.FunctionDef)}

    def resolve(module, name, depth=0):
        if (module, name) in functions:
            return module, name
        base, target = imports.get(module, {}).get(name, (None, None))
        return resolve(base, target, depth + 1) if target and depth < 7 else None

    def leaves(call, module):
        root = call.func
        while isinstance(root, ast.Attribute):
            root = root.value
        if imports[module].get(getattr(root, "id", ""), ("",))[0] in WEB:
            return f"{root.id}.{_name(call.func)}"
        name = _name(call.func)
        # The shop has a ``create_order`` of its own; the provider's is always a method.
        return name if name in OUTSIDE and (name != "create_order" or isinstance(call.func, ast.Attribute)) else ""

    def target(call, module, owner):
        func = call.func
        if isinstance(func, ast.Name):
            return resolve(module, func.id)
        if not (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name)):
            return None
        if func.value.id == "self":
            return resolve(module, f"{owner}.{func.attr}")
        base, name = imports[module].get(func.value.id, (None, None))
        return resolve(f"{base}.{name}" if name else base, func.attr) if base else None

    edges = {}
    for key, function in functions.items():
        held = any(_opens_lock(item) for item in function.decorator_list)
        edges[key] = [] if key in AFTER_COMMIT else [
            (locked, leaves(call, key[0]), target(call, key[0], key[1].split(".")[0]))
            for statement in function.body for call, locked in _calls(statement, held)]
    reach = {key: {leaf for _, leaf, _ in found if leaf} for key, found in edges.items()}
    changed = True
    while changed:
        changed = False
        for key, found in edges.items():
            more = set().union(*(reach.get(to, set()) for _, _, to in found)) - reach[key]
            if more:
                reach[key] |= more
                changed = True
    hits = {}
    for key, found in edges.items():
        names = {name for locked, leaf, to in found if locked for name in ({leaf} if leaf else reach.get(to, set()))}
        if names:
            hits[f"{key[0].removeprefix('apps.')}::{key[1]}"] = names
    return hits


@lru_cache(maxsize=1)
def _found():
    return scan(_modules())


def test_no_new_outside_call_runs_inside_a_transaction():
    found = _found()
    new = {name: sorted(calls) for name, calls in found.items() if name not in KNOWN}
    assert not new, f"send after the commit instead: {new}"
    assert not set(KNOWN) - set(found), "fixed: remove these lines from KNOWN"


def test_the_scan_sees_a_call_behind_a_helper_and_ignores_one_after_the_commit():
    source = """
from django.db import transaction
import requests
def helper():
    requests.post("https://example.test")
@transaction.atomic
def bad():
    helper()
def good():
    with transaction.atomic():
        transaction.on_commit(lambda: helper())
    helper()
"""
    assert scan([("apps.sample", False, ast.parse(source))]) == {"sample::bad": {"requests.post"}}


@pytest.mark.parametrize("held,outcome", [(True, "pending"), (False, "sent")])
def test_an_inline_mail_waits_for_the_commit_of_its_caller(monkeypatch, held, outcome):
    from apps.integrations import dispatch, dispatch_outbox, document_email_dispatch, notification_builtin, transient_mail

    log, later = SimpleNamespace(pk=1, status="pending"), []
    monkeypatch.setattr(dispatch_outbox, "email_skip_reason", lambda *args, **kwargs: "")
    monkeypatch.setattr(dispatch_outbox, "_reserve_email", lambda values: log)
    monkeypatch.setattr(notification_builtin, "reserve_email_log", lambda values, reason: (False, None))
    monkeypatch.setattr(document_email_dispatch, "reserve_document_log", lambda values, reason: (False, None))
    monkeypatch.setattr(transient_mail, "queue_email", lambda *args, **kwargs: False)
    monkeypatch.setattr(dispatch, "_deliver", lambda row: setattr(row, "status", "sent") or row)
    monkeypatch.setattr(dispatch_outbox, "in_domain_transaction", lambda: held)
    monkeypatch.setattr(dispatch_outbox.transaction, "on_commit", lambda send, robust: later.append(send))

    answer = dispatch_outbox.dispatch_email(to_email="a@example.test", subject="Code", text_body="123", sync=True,
                                            persist_body=False, makerspace=SimpleNamespace(pk=1))
    assert (answer.status, len(later)) == (outcome, int(held))
    for send in later:
        send()
    assert log.status == "sent"


def test_an_inline_chat_or_push_message_waits_for_the_commit_of_its_caller():
    source = (ROOT / "apps/integrations/dispatch_channels.py").read_text(encoding="utf-8")
    branches = [node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.If)
                and "in_domain_transaction()" in ast.unparse(node.test)]
    assert len(branches) == 1
    held, free = branches[0].body, branches[0].orelse[0]
    assert ast.unparse(held[0]).startswith("transaction.on_commit(lambda row=log: _deliver_notification(row)")
    assert ast.unparse(free.test) == "sync" and "_deliver_notification(log)" in ast.unparse(free.body[0])
