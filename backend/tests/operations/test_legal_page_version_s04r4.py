"""screens-04-r4 F5: a legal page is saved only over the text its editor was given."""
from unittest.mock import create_autospec
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from urllib.parse import urlencode

import pytest

from apps.operations import legal_pages
from apps.operations.views_legal import LegalPageWriteSerializer

OLD, NEW = datetime(2026, 12, 1, 10, tzinfo=UTC), datetime(2026, 12, 2, 10, tzinfo=UTC)


def _read_at(**body):
    data = LegalPageWriteSerializer(data={"markdown": "# Text", **body})
    data.is_valid(raise_exception=True)
    return data.read_at()


def test_the_version_is_optional_and_null_means_no_own_text_yet():
    assert _read_at() is legal_pages.NOT_CHECKED
    assert _read_at(expected_updated_at=None) is None
    assert _read_at(expected_updated_at=OLD.isoformat()) == OLD


@pytest.mark.parametrize("read_at, stored, saved", [
    (OLD, NEW, False), (None, NEW, False), (OLD, None, False), (NEW, NEW, True), (None, None, True), (legal_pages.NOT_CHECKED, NEW, True)])
def test_a_space_text_is_saved_only_over_the_one_that_was_read(monkeypatch, read_at, stored, saved):
    pages = {"terms": {"markdown": "# Theirs", "updated_at": stored.isoformat()}} if stored else {}
    monkeypatch.setattr(legal_pages, "lock_makerspace",
                        create_autospec(legal_pages.lock_makerspace, side_effect=lambda *_args, **_kwargs: SimpleNamespace(branding_config={legal_pages.BRANDING_KEY: pages})))
    space = SimpleNamespace(pk=1, branding_config=None, save=MagicMock())
    write = legal_pages.set_space_override.__wrapped__
    if saved:
        assert write(space, "terms", "# Mine", read_at) == "# Mine"
        assert space.branding_config[legal_pages.BRANDING_KEY]["terms"]["markdown"] == "# Mine"
        return
    with pytest.raises(legal_pages.LegalPageStale) as refused:
        write(space, "terms", "# Mine", read_at)
    assert (refused.value.status_code, refused.value.detail["code"]) == (409, "stale_version")
    space.save.assert_not_called()


@pytest.mark.django_db
def test_an_old_platform_save_gets_409_and_changes_nothing():
    from django.urls import reverse

    from apps.accounts.models import User
    from apps.integrations.models_legal import PlatformLegalPage
    from tests.return_helpers import authenticated_client, make_user

    client = authenticated_client(make_user("legal-version-root", role=User.Role.SUPERADMIN, access_status="active"))
    url = reverse("admin-platform-legal-page", kwargs={"slug": "terms"})

    def put(text, read_at):
        return client.put(url, {"markdown": text, "expected_updated_at": read_at}, format="json")

    first = put("# First", None)
    assert first.status_code == 200, first.data
    second = put("# Second", first.json()["updated_at"])
    assert second.status_code == 200, second.data
    for read_at in (first.json()["updated_at"], None):
        refused = put("# Late", read_at)
        assert (refused.status_code, refused.json()["code"]) == (409, "stale_version")
    assert PlatformLegalPage.objects.get(slug="terms").markdown == "# Second"
    # The way back to the shipped text removes only the text that was read (screens-04-r5 F2).
    late = client.delete(f"{url}?{urlencode({'expected_updated_at': first.json()['updated_at']})}")
    assert (late.status_code, late.json()["code"]) == (409, "stale_version")
    assert PlatformLegalPage.objects.get(slug="terms").markdown == "# Second"
    now = client.delete(f"{url}?{urlencode({'expected_updated_at': second.json()['updated_at']})}")
    assert now.status_code == 204 and not PlatformLegalPage.objects.filter(slug="terms").exists()


@pytest.mark.parametrize("language, read_at, removed", [
    ("de", NEW, True), ("de", OLD, False), ("", NEW, False), ("de", legal_pages.NOT_CHECKED, True)])
def test_a_platform_text_is_removed_only_as_it_was_read(monkeypatch, language, read_at, removed):
    from apps.integrations.models_legal import PlatformLegalPage

    rows = MagicMock()
    rows.select_for_update.return_value.filter.return_value = [SimpleNamespace(language="de", updated_at=NEW)]
    rows.filter.return_value.delete.return_value = (1, {})
    monkeypatch.setattr(PlatformLegalPage, "objects", rows)
    reset = legal_pages.reset_platform_page.__wrapped__
    if removed:
        assert reset("terms", language, read_at) is True
        rows.filter.assert_called_once_with(slug="terms", language=language)
        return
    with pytest.raises(legal_pages.LegalPageStale):
        reset("terms", language, read_at)
    rows.filter.assert_not_called()
