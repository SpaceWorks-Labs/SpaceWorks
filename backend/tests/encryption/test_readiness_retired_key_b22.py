"""backend-B22-r2 F1 (decision 2245): a retired space key is normal and never makes the server "not ready"."""

from types import SimpleNamespace

import pytest

from apps.encryption import checks, readiness
from apps.encryption.crypto import PiiKeyUnavailable, PiiUnavailable
from apps.hardware_requests.models import HardwareRequest

Status = readiness.MakerspaceEncryptionKey.Status


class _Rows:
    """Stands in for one encrypted table: ``pairs`` is what the named-version query returns."""

    def __init__(self, pairs, plain=False):
        self.pairs, self.plain = pairs, plain

    def all(self):
        return self

    def filter(self, **kwargs):
        return _Rows(self.pairs, plain="requester_name__isnull" in kwargs)

    def exclude(self, **_kwargs):
        return self

    def order_by(self):
        return self

    def values_list(self, *_args):
        return self

    def distinct(self):
        return self.pairs

    def exists(self):
        return False


def _key(version, status):
    return SimpleNamespace(version=version, status=status, Status=Status)


@pytest.fixture
def ready(monkeypatch, settings):
    """Run ``assert_ready`` over given keys and the versions named by stored values."""
    settings.PII_ENCRYPTION_ENABLED = False
    opened = []

    def unwrap(key):
        if key.status == Status.DISABLED:
            raise PiiKeyUnavailable()
        opened.append(key.version)

    def run(keys, named, *, strict=False, reference=None):
        opened.clear()
        monkeypatch.setattr(checks, "check_pii_wrapping_configuration", lambda _configs: [])
        monkeypatch.setattr(readiness, "all_fields", lambda: (SimpleNamespace(
            model_label="hardware_requests.HardwareRequest", field_name="requester_name",
            encryption_required=True, makerspace_path="makerspace_id", index_kind=None),))
        monkeypatch.setattr(readiness, "apps", SimpleNamespace(
            get_model=lambda _label: SimpleNamespace(objects=_Rows({(5, str(v)) for v in named}))))
        monkeypatch.setattr(readiness.MakerspaceEncryptionKey, "objects",
                            SimpleNamespace(filter=lambda **_kwargs: keys))
        monkeypatch.setattr(readiness, "unwrap_dek", unwrap)
        monkeypatch.setattr(readiness, "reference_to", lambda _space, _version: reference)
        readiness.assert_ready(strict=strict)
        return list(opened)

    return run


@pytest.mark.parametrize("strict", [False, True])
def test_a_retired_version_nothing_names_is_ignored(ready, strict):
    keys = [_key(1, Status.DISABLED), _key(2, Status.ROTATED), _key(3, Status.ACTIVE)]
    assert ready(keys, {2, 3}, strict=strict) == [2, 3]


def test_a_retired_version_a_stored_value_still_names_is_refused(ready):
    with pytest.raises(PiiUnavailable):
        ready([_key(1, Status.DISABLED), _key(2, Status.ACTIVE)], {1, 2})


def test_strict_also_refuses_when_only_the_history_names_it(ready):
    keys = [_key(1, Status.DISABLED), _key(2, Status.ACTIVE)]
    with pytest.raises(PiiUnavailable):
        ready(keys, {2}, strict=True, reference="events.EventAnswerDerivation.source_history")


def test_a_space_still_needs_exactly_one_active_key(ready):
    for keys in ([], [_key(1, Status.DISABLED)], [_key(1, Status.ACTIVE), _key(2, Status.ACTIVE)]):
        with pytest.raises(PiiUnavailable):
            ready(keys, {2})


def test_the_version_is_read_from_the_envelope_by_the_database():
    sql = str(HardwareRequest.objects.order_by()
              .values_list("makerspace_id", readiness._named_version("requester_name")).distinct().query)
    assert 'SPLIT_PART("hardware_requests_hardwarerequest"."requester_name", :, 4)' in sql
