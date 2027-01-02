import builtins
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from django.test import override_settings

from apps import private_uploads
from apps.backup import space_restore_preview
from apps.data_export import guards, runner_users, space_pack_configuration, views
from apps.evidence.storage import StorageUnavailable
from config import sentry_privacy, settings_delivery, urls


def test_readable_export_guard_covers_portable_models():
    portable_pii = "event_reimbursements.EventPayoutPayee"
    field = SimpleNamespace(model_label=portable_pii, field_name="private_email", encryption_required=True)
    from unittest.mock import patch
    with patch.object(guards, "all_pii_fields", return_value=[field]):
        with pytest.raises(guards.RegistryError, match="REDACTED must omit encryption-required PII"):
            guards.validate_readable_pii({portable_pii}, {})


def test_pack_classification_still_refuses_with_assert_statements_disabled(monkeypatch):
    from django.utils.module_loading import import_string
    from pathlib import Path

    path = Path(space_pack_configuration.__file__)
    namespace = {"__name__": space_pack_configuration.__name__}
    exec(compile(path.read_bytes(), str(path), "exec", optimize=1), namespace)
    monkeypatch.setitem(namespace["SECTIONS"], "private", namespace["section"]("accounts.User", "email"))
    with pytest.raises(AssertionError, match="cannot include accounts.User"):
        namespace["assert_pack_classification"]()


def test_private_promotion_retries_cleanup_after_final_write(monkeypatch):
    storage = Mock()
    storage._client.return_value.head_object.return_value = {"ContentLength": 17, "ETag": '"version"'}
    storage.object_size.side_effect = [None, 17]
    storage.staging_key.return_value = "staging/private"
    promote = Mock(return_value={"size": 17})
    delete = Mock(side_effect=[OSError("temporary delete failure"), None])
    monkeypatch.setattr(private_uploads, "promote", promote)
    monkeypatch.setattr(private_uploads, "delete_all_versions", delete)
    with pytest.raises(StorageUnavailable):
        private_uploads.finalize(storage, "final/private", 20)
    assert private_uploads.finalize(storage, "final/private", 20) == 17
    assert promote.call_count == 1
    assert [call.kwargs["key"] for call in delete.call_args_list] == ["staging/private"] * 2


def test_inactive_payment_rail_never_imports_webhook_views(monkeypatch):
    imports = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name in {"apps.payments_rail.views_connect", "apps.payments.views"}:
            pytest.fail(f"Unexpected import of {name}")
        return imports(name, *args, **kwargs)

    monkeypatch.setattr(urls, "runtime_active", lambda app: False)
    monkeypatch.setattr(builtins, "__import__", guarded_import)
    assert urls.payment_rail_paths() == []


def test_a_nonredis_broker_uses_shared_database_cache():
    assert settings_delivery.cache_url_for("", "amqp://rabbit") == ""
    assert settings_delivery.cache_config("")["LOCATION"] == "spaceworks_cache"
    assert settings_delivery.cache_url_for("", "rediss://redis") == "rediss://redis"
    assert settings_delivery.cache_url_for("redis://explicit", "amqp://rabbit") == "redis://explicit"


def test_unknown_exception_type_is_scrubbed_in_sentry():
    event = {"exception": {"values": [{"type": "private_identifier", "value": "private_message"}]}}
    assert sentry_privacy.before_send(event, {})["exception"] == {"values": [{"type": "Exception"}]}


@override_settings(DATA_EXPORT_CONCEAL_FORBIDDEN=True)
def test_export_lookup_conceals_unauthorized_tenant_before_fetch(monkeypatch):
    from rest_framework.exceptions import NotFound

    lookup = Mock()
    monkeypatch.setattr(views, "get_object_or_404", lookup)
    monkeypatch.setattr(views.rbac, "can", lambda *_: False)
    with pytest.raises(NotFound) as error:
        views._authorized_makerspace(object(), 42)
    assert (error.value.status_code, error.value.get_codes()) == (404, "not_found")
    lookup.assert_not_called()


def test_portable_user_lookup_bounds_in_filters_and_keeps_order(monkeypatch):
    base = MagicMock()
    queryset = base.filter.return_value
    queryset.filter.side_effect = lambda pk__in: SimpleNamespace(
        order_by=lambda order: [SimpleNamespace(pk=pk) for pk in pk__in],
    )
    monkeypatch.setattr(runner_users, "every_row", lambda _: base)
    monkeypatch.setattr(runner_users, "scrub_shell_identities", lambda rows: rows)
    dataset = SimpleNamespace(path="global/users.csv", keyset=("id",))
    users, count = runner_users._read_users(dataset, {9, 3, 6, 2, 10}, 2, 100, lambda: 0)
    assert [user.pk for user in users] == [2, 3, 6, 9, 10]
    assert count == 5
    assert [call.kwargs["pk__in"] for call in queryset.filter.call_args_list] == [(2, 3), (6, 9), (10,)]


def test_strict_restore_preview_detects_an_in_place_edit(monkeypatch, settings):
    queryset = MagicMock()
    queryset.values_list.return_value = [11]
    values = queryset.order_by.return_value.values_list.return_value
    values.iterator.side_effect = [iter([(11, "old")]), iter([(11, "new")])]
    monkeypatch.setattr(space_restore_preview, "restorable_labels", lambda: ["example.Model"])
    monkeypatch.setattr(space_restore_preview, "KEPT_LIVE", ())
    monkeypatch.setattr(space_restore_preview, "live_queryset", lambda *_: queryset)
    space = SimpleNamespace(pk=3)
    settings.SPACE_RESTORE_VERIFY_ROW_CONTENT = False
    original = space_restore_preview.live_fingerprint(space)
    assert space_restore_preview.live_fingerprint(space) == original
    settings.SPACE_RESTORE_VERIFY_ROW_CONTENT = True
    assert space_restore_preview.live_fingerprint(space) != space_restore_preview.live_fingerprint(space)
