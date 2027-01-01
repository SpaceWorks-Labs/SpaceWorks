"""backend-B22 F3 (decision 2212): a key stays while any stored value, history included, still needs it."""

from types import SimpleNamespace

import pytest

from apps.encryption import key_references, mandatory_fields, rekey_finish
from apps.encryption.crypto import PiiKeyReferenced, PiiUnavailable


@pytest.fixture(autouse=True)
def was_on(monkeypatch):
    monkeypatch.setattr(key_references, "encryption_was_on", lambda: True)


class _Rows:
    """Answers `exists()` from the filter that was asked for, without a database."""

    def __init__(self, holds, asked=()):
        self.holds, self.asked = holds, asked

    def filter(self, **kwargs):
        return _Rows(self.holds, (*self.asked, kwargs))

    def annotate(self, **_kwargs):
        return self

    def exists(self):
        return any(self.holds(kwargs) for kwargs in self.asked)


def _models(monkeypatch, holds):
    monkeypatch.setattr(key_references.apps, "get_model",
                        lambda _label, *_rest: SimpleNamespace(_base_manager=_Rows(holds)))


def test_history_alone_keeps_the_version(monkeypatch):
    _models(monkeypatch, lambda asked: asked.get("_history__contains") == "pii:gcm:v1:1:")
    assert key_references.reference_to(5, 1) == "events.EventAnswerDerivation.source_history"
    assert key_references.reference_to(5, 2) is None
    assert rekey_finish.version_referenced(5, 1) and not rekey_finish.version_referenced(5, 2)


def test_disabling_is_refused_for_any_mapped_value_and_says_which(monkeypatch):
    _models(monkeypatch, lambda asked: asked.get("requester_name__startswith") == "pii:gcm:v1:1:")
    with pytest.raises(PiiKeyReferenced, match=r"hardware_requests\.HardwareRequest\.requester_name") as refused:
        mandatory_fields.assert_key_unreferenced(5, 1)
    assert isinstance(refused.value, PiiUnavailable)  # callers that retain on PiiUnavailable keep working
    mandatory_fields.assert_key_unreferenced(5, 2)


def test_a_model_that_cannot_be_checked_keeps_the_key(monkeypatch):
    def missing(_label, *_rest):
        raise LookupError

    monkeypatch.setattr(key_references.apps, "get_model", missing)
    assert key_references.reference_to(5, 1) is not None


def test_typed_text_does_not_keep_a_key_where_encryption_was_never_on(monkeypatch):
    """B22-r4: finance keys exist without encryption; a note that names one must not hold it."""
    monkeypatch.setattr(key_references, "encryption_was_on", lambda: False)
    _models(monkeypatch, lambda asked: asked.get("requester_name__startswith") == "pii:gcm:v1:1:")
    assert key_references.reference_to(5, 1) is None
    _models(monkeypatch, lambda asked: asked.get("details__startswith") == "pii:gcm:v1:1:")
    assert key_references.reference_to(5, 1) is not None
