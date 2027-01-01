"""Census 26 Dec 2026: no storage, scanner, KMS or payment-provider call while a row lock is held.

Static, so it needs no database: a call counts as locked inside `with transaction.atomic()`, in a function
decorated atomic, or in a helper that only ever runs inside such a block (`HELD`).
"""
import ast
from pathlib import Path

import pytest

APPS = Path(__file__).resolve().parents[1] / "apps"
SLOW = {
    "finalize_upload", "validate_log_document_object", "validate_machine_object", "validate_warranty_object",
    "validate_evidence_object", "object_size", "get_bytes", "put_bytes", "_scan", "_read", "_write", "_probe_image",
    "_image_size", "delete_object", "delete", "cleanup_upload", "create_dek", "deauthorize_account",
    "claim", "copy_object", "take_staging", "store_new_photo", "_write_photo", "_read_upload",
    "photo_upload", "consume_file", "prepare_chunk",
    "photo_size", "_store", "retain_logo",
}
FUNCTIONS = {
    "makerspaces/application_files.py": ("complete",),
    "machines/services.py": ("attach_document",),
    "maintenance/services_documents.py": ("finalize_log_document", "_attach_log_document"),
    "warranty/services.py": ("finalize_document", "_attach_document"),
    "accounts/profile_photo_storage.py": ("finalize", "_attach"),
    "makerspaces/member_card_storage.py": ("delete_photo", "_attach_upload", "_finish_upload"),
    "card_designs/photos.py": ("_admit", "finalize"),
    "card_designs/photo_batch_apply.py": ("apply_chunk", "_apply_locked", "_apply_item", "expire_stalled", "_resume"),
    "card_designs/wallet/prepare.py": ("prepare_pass",),
    "card_designs/photo_cleanup.py": ("discard", "_delete_consumed_candidate", "_ready", "accept"),
    "card_designs/views_holder_photo.py": ("post",),
    "encryption/services.py": ("get_or_create_active_dek", "_provision_dek", "rotate_dek", "_publish_rotation"),
    "payments_rail/views_connect.py": ("get",),
    "admin_api/bulk_import_apply.py": ("apply_import", "_apply_import_row", "_account_for_image"),
    "bookings/services_clone.py": ("clone_space", "_create"),
    "bookings/services_images.py": ("cleanup_unattached_space_image",),
    "card_designs/assets.py": ("finalize", "_attach"),
    "card_designs/templates_files.py": ("import_file", "_import_rows"),
    "makerspaces/membership_admission.py": ("request_membership", "_prepare"),
    "makerspaces/membership_admission_changes.py": ("resubmit",),
    "makerspaces/membership_renewal_conditions.py": ("confirm_renewal",),
}
HELD = {"_attach_log_document", "_attach_document", "_attach", "_apply_import_row", "_account_for_image", "_create",
        "_apply_locked", "_apply_item", "_finish_upload", "_import_rows", "_prepare"}


def _atomic(node):
    return "atomic" in ast.dump(node)


def _locked_calls(node, locked):
    if isinstance(node, ast.Lambda):  # an on_commit callback runs after the commit
        return
    if isinstance(node, ast.With) and any(_atomic(item.context_expr) for item in node.items):
        locked = True
    if isinstance(node, ast.ExceptHandler):  # refusal clean-up after the rolled-back block
        locked = False
    if locked and isinstance(node, ast.Call):
        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
        # `row.delete()` without arguments is a database write, not storage.
        if name in SLOW and not (name == "delete" and not node.args):
            yield name, node.lineno
    for child in ast.iter_child_nodes(node):
        yield from _locked_calls(child, locked)


@pytest.mark.parametrize("path,name", [(p, n) for p, names in FUNCTIONS.items() for n in names])
def test_no_slow_call_under_a_lock(path, name):
    tree = ast.parse((APPS / path).read_text(encoding="utf-8"))
    found = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name]
    assert found, f"{path}::{name} moved; keep it covered"
    for function in found:
        locked = name in HELD or any(_atomic(d) for d in function.decorator_list)
        calls = [c for statement in function.body for c in _locked_calls(statement, locked)]
        assert not calls, f"{path}::{name} calls {calls} while a lock is held"


@pytest.mark.parametrize("path,start,lock", [
    ("admin_api/views_machine_image.py", "def put(", "lock_makerspace("),
    ("payments/donations/views_sponsor_logo.py", "def put(", "require_fundraising_locked("),
])
def test_an_image_is_read_from_storage_before_the_space_is_locked(path, start, lock):
    text = (APPS / path).read_text(encoding="utf-8")
    body = text[text.index(start):]
    body = body[:body.find("\n    def ", 1)]
    assert -1 < body.index("finalize_upload(") < body.index("sniff") < body.index(lock)


def test_a_failing_logo_store_is_asked_once_a_minute_and_a_good_one_once(monkeypatch):
    from types import SimpleNamespace

    from django.core.cache import cache

    from apps.payments import document_pdf_assets as assets

    cache.clear()
    asked, answers = [], [("", ""), ("billing-branding/7/a.png", "a"), ("billing-branding/7/b.png", "b")]
    monkeypatch.setattr(assets, "retain_logo", lambda space: asked.append(space.logo_key) or answers[len(asked) - 1])
    first, second = SimpleNamespace(pk=7, logo_key="one"), SimpleNamespace(pk=7, logo_key="two")
    assert [assets.retained_logo(first) for _ in range(3)] == [("", "")] * 3
    assert [assets.retained_logo(second) for _ in range(3)] == [("billing-branding/7/a.png", "a")] * 3
    assert asked == ["one", "two"]
    assert assets.retained_logo(SimpleNamespace(pk=7, logo_key="")) == ("", "")
    text = (APPS / "payments/documents.py").read_text(encoding="utf-8")
    assert "retained_logo(space)" in text and "retain_logo(" not in text


def test_the_calls_that_stay_under_a_lock_keep_their_time_limit():
    """The named exceptions for 1.0.0: checkout and mobile intent (8 s for all calls, no retry),
    Apple revocation (10 s) and the pictures of an organisation's default card (20 s, between pictures)."""
    from apps.card_designs.org_default_home import MOVE_SECONDS
    from apps.payments.provider_time import LOCKED_SECONDS

    assert LOCKED_SECONDS <= 8
    for path in ("payments/checkout_coordination.py", "payments/services_mobile.py"):
        assert "with locked_provider_time(), transaction.atomic():" in (APPS / path).read_text(encoding="utf-8")
    assert MOVE_SECONDS <= 20
    assert "timeout=10" in (APPS / "accounts/apple_credentials.py").read_text(encoding="utf-8")


def test_storage_clients_always_have_a_deadline():
    from apps.storage_clients import TRANSPORT

    assert TRANSPORT["connect_timeout"] <= 10 and TRANSPORT["read_timeout"] <= 30
    assert TRANSPORT["retries"]["total_max_attempts"] <= 3


def test_the_gate_reads_the_time_after_it_holds_the_locks():
    text = (APPS / "tenant_migration/source_gate.py").read_text(encoding="utf-8")
    body = text[text.index("def claim("):]
    assert body.index("requested_now or timezone.now()") > body.index("acquire_exclusive(")


def test_a_failed_revoke_of_the_old_stripe_account_never_fails_the_onboarding(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace

    from apps.payments_rail import views_connect

    def fail(*_args, **_kw):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(views_connect, "deauthorize_account", lambda _account: None)
    monkeypatch.setattr(views_connect.transaction, "atomic", lambda: nullcontext())
    monkeypatch.setattr(views_connect, "lock_makerspace", lambda *_args, **_kw: None)
    monkeypatch.setattr(views_connect.audit, "record", fail)
    monkeypatch.setattr(views_connect, "log_provider_failure", lambda *_args, **_kw: None)
    views_connect._revoke_previous(SimpleNamespace(pk=1), None, None, "acct_old")
    text = (APPS / "payments_rail/views_connect.py").read_text(encoding="utf-8")
    assert text.index("_revoke_previous(makerspace, actor, merchant, previous_mapping") > text.index("restrict_oauth_mapping(\n")


def test_large_archive_clients_keep_a_minute_per_read():
    assert '"read_timeout": 60' in (APPS / "backup/storage.py").read_text(encoding="utf-8")
    assert "read_timeout=60" in (APPS / "data_export/storage.py").read_text(encoding="utf-8")


def test_a_replaced_card_photo_gives_its_quota_back_with_the_row():
    text = (APPS / "makerspaces/member_card_storage.py").read_text(encoding="utf-8")
    release = text[text.index("def _release("):text.index("def delete_photo(")]
    assert release.index("free_storage(") < release.index("on_commit(")


def test_the_claim_of_a_kept_profile_photo_is_retired():
    text = (APPS / "accounts/profile_photo_storage.py").read_text(encoding="utf-8")
    assert "update(next_reconcile_at=DONE)" in text[text.index("def _attach("):]


def test_every_pass_attempt_gets_a_key_of_its_own():
    from types import SimpleNamespace

    from apps.card_designs.wallet.prepare import pass_key

    job = SimpleNamespace(makerspace_id=1, pk=2)
    first, second = pass_key(job), pass_key(job)
    assert first != second and first.startswith("card-jobs/1/2/") and second.endswith(".pkpass")


def test_a_batch_chunk_stores_its_photos_before_any_lock():
    text = (APPS / "card_designs/photo_batch_apply.py").read_text(encoding="utf-8")
    body = text[text.index("def apply_chunk("):text.index("def _apply_locked(")]
    assert body.index("prepare_chunk(") < body.index("transaction.atomic()")
