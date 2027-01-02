"""backend-B24 F1 class: actions that touch a second space bind that space by name, never a wildcard."""
from types import SimpleNamespace

import pytest
from django.db import transaction
from django.urls import reverse

from apps.events.certificates import notifications as certificates
from apps.makerspaces.models import MakerspaceMembership
from apps.organizations import audience
from apps.organizations.models import OrganizationMakerspace
from apps.tenant_rls.context import bind, capability_context, current, tenant_context, widen


def _space(pk):
    return SimpleNamespace(pk=pk, name=f"Space {pk}")


def test_a_certificate_notice_binds_the_host_and_the_home_space(monkeypatch):
    seen = []
    monkeypatch.setattr("apps.notifications.inbox.eligible_owner", lambda *_: seen.append(current().scope) or True)
    monkeypatch.setattr(certificates, "emit", lambda **values: seen.append(current().scope) or values["makerspace"].pk)
    monkeypatch.setattr(certificates, "local_link", lambda *_: "")
    event = SimpleNamespace(pk=5, title="Open day", makerspace=_space(1), makerspace_id=1)
    certificate = SimpleNamespace(
        pk=9, event=event, registration_id=4, registration=SimpleNamespace(registered_via_makerspace=_space(2)),
        recipient_member_id=7, recipient_member=SimpleNamespace(pk=7), revision=1, kind="attendance")
    with tenant_context(1, label="certificate-issue"):
        assert certificates.certificate_envelope.__wrapped__(certificate, "certificate_ready") == 2
        assert current().scope == {1}
    assert seen == [{1, 2}, {1, 2}]


def test_the_home_space_binding_is_exactly_the_pair():
    from apps.events.notice_admission import home_space_binding
    with tenant_context(1), home_space_binding(SimpleNamespace(makerspace_id=1), _space(2)):
        assert (current().scope, current().capability) == ({1, 2}, "")


@pytest.mark.parametrize("owned,expected", [({1, 3}, {1, 3}), ({1}, None), (set(), None)])
def test_organization_audience_adds_only_the_owned_spaces(monkeypatch, owned, expected):
    monkeypatch.setattr(audience, "owned_space_ids", lambda ids: owned)
    assert audience._sibling_scope([8]) is None  # an open context hides nothing
    with tenant_context(1):
        assert audience._sibling_scope([8]) == expected
        with audience.sibling_binding([8]):
            assert current().scope == (expected or {1})
    with capability_context("collaboration"):
        assert audience._sibling_scope([8]) is None


def test_widening_names_spaces_and_ends_with_the_enclosing_binding():
    widen({2})
    assert current() is None
    with tenant_context(1, label="route"):
        widen({2})
        assert (current().scope, current().capability, current().label) == ({1, 2}, "", "route")
        with bind(None):
            widen({3})
            assert current() is None
        assert current().scope == {1, 2}
    assert current() is None
    with capability_context("collaboration"):
        widen({2})
        assert current().scope == frozenset()


@pytest.mark.django_db(transaction=True)
def test_a_partner_member_reaches_the_joint_registration_and_charge_but_no_other_host_row(probe):
    from apps.events.member_history import registrations_for_space
    from apps.events.models import EventRegistration
    from apps.payments.member_scope import member_payment_queryset
    from apps.payments.models import Payment
    from tests.events.checkin_helpers import make_member
    from tests.events.test_event_organizers import make_event, make_space
    host, partner, stranger = make_space("b24-h"), make_space("b24-p"), make_space("b24-s")
    member, other = make_member(partner), make_member(stranger)
    rows = []
    for space, via, person in ((host, partner, member), (stranger, stranger, other)):
        event = make_event(space)
        row = EventRegistration.objects.create(
            event=event, member=person, name="Ada", email=person.email, phone="1234567890",
            registered_via_makerspace=via, status="registered")
        rows.append((row.pk, Payment.objects.create(
            makerspace=space, via_makerspace=via, member=person, subject_type="event_registration",
            subject_id=row.pk, amount="10.00", currency="inr", created_by=person).pk))
    with tenant_context(partner.pk), transaction.atomic():
        assert not EventRegistration.objects.exists()  # the gap: the host owns the row
        assert list(registrations_for_space(partner, member).values_list("pk", flat=True)) == [rows[0][0]]
        assert current().scope == {partner.pk, host.pk}
    with tenant_context(partner.pk), transaction.atomic():
        assert not Payment.objects.exists()
        assert list(member_payment_queryset(member, partner.pk).values_list("pk", flat=True)) == [rows[0][1]]
        assert not Payment.objects.filter(pk=rows[1][1]).exists()


@pytest.mark.django_db(transaction=True)
def test_a_sibling_space_member_is_eligible_under_enforced_rls(probe):
    from tests.events.checkin_helpers import make_member
    from tests.events.test_event_organizers import client_for, link, make_event, make_org, make_space
    host, sibling, stranger = make_space("b24-host"), make_space("b24-sibling"), make_space("b24-stranger")
    host.enabled_modules = sorted({*host.enabled_modules, "events"})
    host.enabled_features = sorted({*(host.enabled_features or []), "events.organization_audience"})
    host.save(update_fields=["enabled_modules", "enabled_features"])
    organization = make_org("b24-org")
    type(organization).objects.filter(pk=organization.pk).update(review_status="approved")
    for owned in (host, sibling):
        link(organization, owned)
    OrganizationMakerspace.objects.filter(organization=organization).update(relationship="owner")
    event = make_event(host)
    type(event).objects.filter(pk=event.pk).update(registration_audience="participating_organizations")
    url = reverse("public-event-organization-eligibility",
                  kwargs={"makerspace_slug": host.slug, "public_token": event.public_token})
    people = [make_member(space) for space in (sibling, stranger)]
    assert [client_for(person).get(url).json()["eligible"] for person in people] == [True, False]
    with tenant_context(host.pk), transaction.atomic():
        assert not MakerspaceMembership.objects.filter(user__in=people).exists()
        eligible = audience.eligible_accounts([organization.pk]).values_list("pk", flat=True)
        assert set(eligible) & {person.pk for person in people} == {people[0].pk}


@pytest.mark.django_db(transaction=True)
def test_a_sibling_space_card_uses_the_organisation_default(probe):
    from apps.card_designs.default_templates import default_document
    from apps.card_designs.models import CardDesign
    from apps.card_designs.resolution import resolve
    from tests.events.test_event_organizers import link, make_org, make_space
    anchor, sibling = make_space("b24-anchor"), make_space("b24-second")
    organization = make_org("b24-cards")
    for owned in (anchor, sibling):
        link(organization, owned)
    OrganizationMakerspace.objects.filter(organization=organization).update(relationship="owner")
    design = CardDesign.objects.create(makerspace=anchor, domain="member_cards", name="Shared",
                                       organization=organization, status="published",
                                       document=default_document("member_cards"),
                                       published_document=default_document("member_cards"), published_revision=1)
    with tenant_context(sibling.pk), transaction.atomic():
        assert not CardDesign.objects.exists()
        assert resolve(sibling.pk, "member_cards")[1].pk == design.pk
        assert current().scope == {anchor.pk, sibling.pk}
