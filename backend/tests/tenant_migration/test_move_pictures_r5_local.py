"""backend-B08 r5 F2: a moved picture that no account row names is deleted. No database."""
from types import SimpleNamespace

import pytest

from apps.accounts import account_purge_scrub
from apps.makerspaces import account_profile_purge, profile_images


class _Rows(list):
    def values_list(self, field, flat=False):
        return [getattr(row, field) for row in self]


def _manager(rows=()):
    def filter_(**wanted):
        (lookup, keys), = wanted.items()
        field = lookup.removesuffix("__in")
        return _Rows(row for row in rows if getattr(row, field) in keys)

    return SimpleNamespace(objects=SimpleNamespace(filter=filter_))


@pytest.mark.parametrize("named, journalled", [(False, {"account/17/x.png", "member/3/y.png"}),
                                               (True, {"member/3/y.png"})])
def test_an_account_key_is_deleted_unless_an_account_row_names_it(monkeypatch, named, journalled):
    profile = SimpleNamespace(avatar_key="account/17/x.png", delete=lambda: None,
                              projects=_Rows([SimpleNamespace(image_key="member/3/y.png")]))
    rows = {}
    monkeypatch.setattr(account_purge_scrub, "_rows", lambda *a, **k: [profile])
    monkeypatch.setattr(account_purge_scrub, "without_account_held",
                        lambda keys: [k for k in keys if not named])
    monkeypatch.setattr(account_purge_scrub.public_image_storage, "object_size", lambda key: 50)
    monkeypatch.setattr(account_purge_scrub, "AccountPurgeObject", SimpleNamespace(objects=SimpleNamespace(
        get_or_create=lambda **k: rows.__setitem__(k["object_key"], k["defaults"]["size_bytes"]))))
    account_purge_scrub._profiles(SimpleNamespace(pk=17), 3, SimpleNamespace(pk=17))
    assert set(rows) == journalled
    assert rows.get("account/17/x.png", 0) == 0  # never charged to a space, so no quota comes back


def test_only_a_file_that_no_profile_row_names_is_released(monkeypatch):
    released = []
    monkeypatch.setattr(account_profile_purge, "without_account_held",
                        lambda keys: [k for k in keys if k and k != "account/1/held.png"])
    monkeypatch.setattr(account_profile_purge, "MemberProfile",
                        _manager([SimpleNamespace(avatar_key="account/1/other-space.png")]))
    monkeypatch.setattr(account_profile_purge, "MemberProject", _manager())
    monkeypatch.setattr(profile_images, "_release", released.append)
    account_profile_purge.release_unnamed(
        ["", "account/1/held.png", "account/1/other-space.png", "account/1/nobody.png"])
    assert released == ["account/1/nobody.png"]
