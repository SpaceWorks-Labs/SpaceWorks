"""unit-scope-wider-4 F3 and F4 (decision 2301): one direct loan and its photo follow the loan's own unit limit.

The cases marked `django_db` need PostgreSQL; the others do not.
"""
from types import SimpleNamespace as NS

import pytest
from django.http import Http404
from django.urls import reverse

from apps.hardware_requests import loan_scope
from apps.hardware_requests.models import PublicToolLoan
from tests.admin_api.unit_scope_3_support import A, ACTOR, limits, three  # noqa: F401

FAR, NEAR = 55, 56


@pytest.fixture
def borrowers(limits, monkeypatch):  # noqa: F811
    """Loan 1 is reviewed; 2 and 3 are direct loans of somebody outside and inside the actor's unit."""
    direct = {2: FAR, 3: NEAR}
    monkeypatch.setattr(loan_scope, "borrowers_of", lambda ids: {direct[pk] for pk in ids if pk in direct})

    def outside(actor, space_id, user_id, action):
        if user_id == FAR:
            raise Http404()
    monkeypatch.setattr(loan_scope, "require_user_in_scope", outside)
    return limits


def _opens(call, *args):
    try:
        call(*args)
    except Http404:
        return False
    return True


@pytest.mark.parametrize("linked,uploader,opens", [
    ({2}, 9, False),      # another unit's direct loan
    ({2}, ACTOR.pk, False),
    ({3}, 9, True),       # the own unit's direct loan
    ({1}, 9, True),       # a reviewed loan is area work (963)
    ({1, 2}, 9, False),
    (set(), 9, False),    # somebody else's upload no loan uses yet
    (set(), ACTOR.pk, True),
])
def test_a_photo_opens_like_the_loan_it_belongs_to(borrowers, monkeypatch, linked, uploader, opens):
    monkeypatch.setattr(loan_scope, "linked_request_ids", lambda photo: linked)
    photo = NS(pk=1, makerspace_id=7, uploaded_by_id=uploader)
    borrowers.narrow = {A.UPLOAD_EVIDENCE}
    assert _opens(loan_scope.require_photo_in_scope, ACTOR, photo) is opens
    borrowers.narrow = set()
    assert _opens(loan_scope.require_photo_in_scope, ACTOR, photo)


@pytest.mark.parametrize("pk,opens", [(1, True), (2, False), (3, True)])
def test_a_timeline_opens_like_the_loan_it_belongs_to(borrowers, pk, opens):
    loan = NS(pk=pk, makerspace_id=7)
    borrowers.narrow = {A.VIEW_AUDIT}
    assert _opens(loan_scope.require_loan_in_scope, ACTOR, loan, A.VIEW_AUDIT) is opens
    borrowers.narrow = set()
    assert _opens(loan_scope.require_loan_in_scope, ACTOR, loan, A.VIEW_AUDIT)


def _loan(world, member, product, *, direct):
    from tests.return_helpers import make_issue_evidence, make_issued_request
    row = make_issued_request(world.space, world.boss, [(product, 1)])
    row.requester, row.issue_evidence = member.user, make_issue_evidence(world.space, world.boss)
    row.save(update_fields=["requester", "issue_evidence"])
    if direct:
        PublicToolLoan.objects.create(
            makerspace=world.space, request=row, requester=member.user, source=PublicToolLoan.Source.ADMIN_DIRECT,
            target_type="product", target_id=product.pk, target_label=product.name)
    return row


@pytest.mark.django_db(transaction=True)
def test_another_units_direct_loan_shows_no_photo_no_timeline_and_no_custody(monkeypatch):
    from apps.audit.models import AuditLog
    from tests.return_helpers import make_product
    # The photos are rows only: storage says they are there and signs a link.
    monkeypatch.setattr("apps.evidence.views.object_exists", lambda *args, **kwargs: True)
    monkeypatch.setattr("apps.evidence.views.presigned_get_url", lambda *args, **kwargs: "https://files.example/photo")
    world, lead, boss, unlimit = three("usw4-loan", modules=("evidence_uploads",))
    product = make_product(world.space)
    theirs, mine, reviewed = (_loan(world, world.far, product, direct=True), _loan(world, world.near, product, direct=True),
                              _loan(world, world.far, product, direct=False))
    photo = lambda row: reverse("evidence_admin:evidence-detail", kwargs={"pk": row.issue_evidence_id})
    timeline = lambda row: reverse("hardware_requests:request-timeline", kwargs={"pk": row.pk})
    for url in (photo, timeline):
        missing = lead.get(url(NS(pk=10 ** 8, issue_evidence_id=10 ** 8)))
        refused = lead.get(url(theirs))
        assert (refused.status_code, refused.json()) == (404, missing.json())
        assert [lead.get(url(row)).status_code for row in (mine, reviewed)] == [200, 200]
    assert not AuditLog.objects.filter(action="evidence.viewed", target_id=str(theirs.issue_evidence_id)).exists()

    custody = reverse("hardware_requests:admin-inventory-chain-of-custody", kwargs={"pk": product.pk})

    def named(client):
        events = client.get(custody).json()["events"]
        return {event["detail"].get("request_id") for event in events}
    # Custody names borrowers, so it follows the lending history (2204): people of the unit only, reviewed or not.
    assert named(lead) == {mine.pk}
    assert named(boss) == {theirs.pk, mine.pk, reviewed.pk}
    unlimit()
    assert named(lead) == named(boss) and lead.get(photo(theirs)).status_code == 200
