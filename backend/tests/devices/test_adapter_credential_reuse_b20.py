"""Audit backend-B20 F2 and F8: a disabled credential value is free again; no live credential falls off."""
import pytest
from django.urls import reverse

from apps.devices.models import AdapterCredential
from tests.parity_0120.adapter_api.adapter_case import adapter_case, plain_member

pytestmark = pytest.mark.django_db(transaction=True)


def _set(case, user, secret="04A1B2C3D4"):
    return case["client"].post(reverse("devices:admin-adapter-credentials", args=[case["space"].pk]),
                               {"user_id": user.pk, "kind": "nfc", "secret": secret}, format="json")


def test_a_disabled_tag_can_be_given_to_someone_else_but_never_to_two_people_at_once():
    case = adapter_case("cred-reuse")
    first, second = (plain_member(name, case["space"]) for name in ("reuse-a", "reuse-b"))
    created = _set(case, first)
    assert created.status_code == 201, created.content
    taken = _set(case, second)
    assert taken.status_code == 409 and taken.json()["code"] == "credential_in_use"
    case["client"].delete(reverse("devices:admin-adapter-credential-detail", args=[created.json()["id"]]))
    assert _set(case, second).status_code == 201
    live = AdapterCredential.objects.filter(makerspace=case["space"], kind="nfc", disabled_at__isnull=True)
    assert [row.user_id for row in live] == [second.pk]


def test_the_oldest_live_credential_stays_reachable_past_200_rows():
    case = adapter_case("cred-pages")
    member = plain_member("pages-a", case["space"])
    oldest = _set(case, member).json()["id"]
    now = AdapterCredential.objects.get(pk=oldest).created_at
    AdapterCredential.objects.bulk_create([
        AdapterCredential(makerspace=case["space"], user=member, kind="nfc", digest=f"{n:064d}", disabled_at=now)
        for n in range(200)])
    url = reverse("devices:admin-adapter-credentials", args=[case["space"].pk])
    assert case["client"].get(url).json()[0]["id"] == oldest
    paged = case["client"].get(url, {"page": 1}).json()
    assert paged["count"] == 201 and paged["results"][0]["id"] == oldest and paged["next"]
