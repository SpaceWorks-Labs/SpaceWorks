"""Decision 2366 against the real rows, services and triggers (PostgreSQL, MinIO)."""

import pytest

from apps.events.contributions.crew_workflow import add as add_crew, end as end_crew
from apps.events.models import Event, EventRegistration
from apps.events.services_registration_state import cancel_registration
from apps.makerspaces.membership_revocation import revoke_membership
from apps.makerspaces.membership_self_service import leave_makerspace
from apps.makerspaces.models import MakerspaceMembership
from tests.backup.space_restore_helpers import make_user, seed_space
from tests.backup.test_space_restore_flow import _backup, _superadmin, restore_keys  # noqa: F401  (fixture)
from tests.backup.test_space_restore_pictures import _join, _restore
from tests.backup.test_space_restore_withdrawals import _count
from tests.encryption.conftest import enabled_encryption

pytestmark = pytest.mark.django_db(transaction=True)


def test_who_left_and_who_gave_up_their_place_stays_out(restore_keys):  # noqa: F811
    from apps.encryption.preparation import prepare_tenants

    with enabled_encryption():
        root = _superadmin()
        space, _request = seed_space("restore-departures", make_user("departures-first"))
        space.enabled_modules = sorted({*(space.enabled_modules or []), "membership", "events"})
        space.enabled_features = sorted({*(space.enabled_features or []), "events.crew"})
        space.save(update_fields=["enabled_modules", "enabled_features"])
        event = Event.objects.get(makerspace=space)
        Event.objects.filter(pk=event.pk).update(status="published", registration_requires_approval=True)
        people = {name: _join(space, name) for name in ("fay-leaves", "gus-removed", "hal-cancels", "ivy-cancelled", "kim-crew")}
        with prepare_tenants((space.pk,)):
            places = {name: EventRegistration.objects.create(
                event=event, member=people[name], name=name, email=f"{name}@example.test", status="registered")
                for name in ("hal-cancels", "ivy-cancelled")}
        crew = add_crew(event, actor=root, member=people["kim-crew"])
        archive = _backup(space, root)

        leave_makerspace(people["fay-leaves"], space.pk, "Moved away")
        revoke_membership(root, MakerspaceMembership.objects.get(makerspace=space, user=people["gus-removed"]))
        cancel_registration(places["hal-cancels"], actor=people["hal-cancels"], member_cancel=True)
        cancel_registration(places["ivy-cancelled"], actor=root)
        end_crew(event, actor=people["kim-crew"], crew_id=crew.pk, own=True)
        done = _restore(root, space, archive)

        rows = MakerspaceMembership.objects.filter(makerspace=space, user__in=people.values())
        assert dict(rows.values_list("user__username", "status")) == {
            "fay-leaves": "revoked", "gus-removed": "active", "hal-cancels": "active", "ivy-cancelled": "active",
            "kim-crew": "active"}
        assert {name: EventRegistration.objects.get(pk=row.pk).status for name, row in places.items()} == {
            "hal-cancels": "cancelled", "ivy-cancelled": "registered"}
        crew.refresh_from_db()
        assert (crew.state, crew.registration.status) == ("withdrawn", "cancelled")
        for label, kept in (("makerspaces.MakerspaceMembership", 1), ("events.EventRegistration", 2)):
            assert (_count(done.preview, label), _count(done.report, label)) == (kept, kept), label
        assert done.preview["no_manager_left"] and done.report["no_manager_left"]  # this space never had one
