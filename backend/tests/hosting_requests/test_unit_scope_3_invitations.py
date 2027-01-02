"""unit-scope-3 r3 F2 (decision 2252): a hosting invitation speaks for the whole space.

The case marked `django_db` needs PostgreSQL; the other does not.
"""
from unittest.mock import create_autospec
import pytest

from tests.admin_api.unit_scope_3_support import A, ACTOR, SPACE, forbids, limits, refused, three  # noqa: F401


def test_sending_and_withdrawing_ask_for_the_whole_space_and_reading_does_not(limits, monkeypatch):
    from types import SimpleNamespace as NS
    from apps.hosting_requests import authority, workflow

    monkeypatch.setattr(authority, "servable_queryset", lambda: NS(filter=lambda **_: NS(first=lambda: SPACE)))
    monkeypatch.setattr(workflow, "_locked", lambda **_: pytest.fail("a row was locked before the check"))
    monkeypatch.setattr(workflow, "lock_makerspaces", create_autospec(workflow.lock_makerspaces, side_effect=lambda *_a, **_k: pytest.fail("the space was locked first")))
    monkeypatch.setattr(workflow, "lock_invitation_scope", create_autospec(workflow.lock_invitation_scope, return_value=None))
    monkeypatch.setattr(workflow.transaction, "atomic", _no_transaction)
    assert authority.resolve_makerspace_sender(ACTOR, 7) is SPACE
    limits.narrow = {A.MANAGE_MAKERSPACE}
    assert authority.resolve_makerspace_inviter(ACTOR, 7) is SPACE  # the list
    assert refused(workflow.create_invitation, ACTOR, makerspace_id=7, invitee_email="mira@example.test")
    assert refused(workflow.cancel_invitation.__wrapped__, ACTOR, pk=1, makerspace_id=7)


def _no_transaction(*_args, **_kwargs):
    from contextlib import nullcontext
    return nullcontext()


@pytest.mark.django_db(transaction=True)
def test_a_limited_lead_reads_the_invitations_and_sends_or_withdraws_none(managed, monkeypatch):
    from apps.hosting_requests import notifications
    from apps.hosting_requests.models import HostingRequest

    mails = []
    monkeypatch.setattr(notifications, "send_invitation",
                        lambda row, raw, name: mails.append(row.pk) or ("https://app.example.test/i", "sent"))
    world, lead, boss, unlimit = three("us3-hosting")
    for client in (lead, boss):
        client.defaults["HTTP_HOST"] = "testserver"  # a managed server refuses a request that names no host
    listing = world.url("admin-makerspace-hosting-invitations")
    made = boss.post(listing, {"invitee_email": "mira@example.test"}, format="json")
    assert made.status_code == 201, made.content
    row = HostingRequest.objects.get(pk=made.json()["id"])
    cancel = world.url("admin-makerspace-hosting-invitation-cancel", pk=row.pk)

    assert lead.get(listing).status_code == 200
    assert forbids(lead.post(listing, {"invitee_email": "noor@example.test"}, format="json"))
    assert forbids(lead.post(cancel))
    row.refresh_from_db()
    assert row.status == HostingRequest.Status.INVITED and mails == [row.pk]
    assert HostingRequest.objects.count() == 1

    unlimit()
    assert lead.post(cancel).status_code == 200
