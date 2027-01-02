"""A purge of one module or one capability names the file of every row it deletes, and what that file cost the space.

The rows go first and the files after them, so a column that no list reads leaves a file that nothing names any more.
"""
import pytest
from django.db import OperationalError, connection
from django.db.models import CASCADE, QuerySet

from apps.makerspaces import capability_purge_plans, module_purge_plans
from apps.makerspaces.module_purge_storage import _free_private_storage
from tests.makerspaces.test_every_file_column_is_handled import (  # noqa: F401 - fixture
    _OBLIGATION, _OWN_LOCATORS, FILE_COLUMNS, NOT_COUNTED, NOT_PURGED, _read, space,
)

pytestmark = pytest.mark.django_db
OWN_LOCATORS = {pair for pair, reason in NOT_PURGED.items() if reason == _OWN_LOCATORS}
# The bytes of these files come back another way; giving them back here too would count them twice.
GIVEN_BACK_ELSEWHERE = {
    **{pair: reason for pair, reason in NOT_COUNTED.items() if reason == _OBLIGATION},
    ("procurement.ToBuyReceipt", "object_key"): "Its own delete signal removes the file and gives the bytes back.",
    ("warranty.WarrantyDocument", "object_key"): "Its own delete signal removes the file and gives the bytes back."}
PLANS = (*module_purge_plans.PLANS, *capability_purge_plans.PLANS)


def _deleted(plan, space, monkeypatch):
    """The models whose rows the plan deletes: what it asks for on an empty space, and all that cascades from it."""
    asked = []
    for name in ("delete", "_raw_delete"):
        real = getattr(QuerySet, name)

        def delete(self, *args, _real=real, **kwargs):
            asked.append(self.model)
            return _real(self, *args, **kwargs)

        delete.alters_data, delete.queryset_only = True, True
        monkeypatch.setattr(QuerySet, name, delete)
    try:
        with connection.cursor() as cursor:
            plan.delete(space, cursor)
    except OperationalError:  # one plan speaks PostgreSQL; elsewhere what it asked for until then is checked
        assert connection.vendor != "postgresql"
    monkeypatch.undo()
    found = set()
    while asked:
        model = asked.pop()
        if model not in found:
            found.add(model)
            asked += [relation.related_model for relation in model._meta.related_objects if relation.on_delete is CASCADE]
    return {model._meta.label for model in found}


def _keys(plan, space):
    if plan.private_keys is not None:
        plan.private_keys(space, lambda key: None)
    if plan.public_image_keys is not None:
        plan.public_image_keys(space)


@pytest.mark.parametrize("plan", PLANS, ids=lambda plan: plan.key)
def test_a_purge_names_every_file_of_the_rows_it_deletes(plan, space, monkeypatch):  # noqa: F811
    gone = _deleted(plan, space, monkeypatch)
    files = {pair for pair in FILE_COLUMNS if pair[0] in gone}
    assert files - _read(lambda: _keys(plan, space)) <= OWN_LOCATORS


@pytest.mark.parametrize("plan", PLANS, ids=lambda plan: plan.key)
def test_a_purge_gives_back_the_bytes_of_every_private_file(plan, space, monkeypatch):  # noqa: F811
    if plan.private_keys is None:
        return
    private = _read(lambda: plan.private_keys(space, lambda key: None))
    sized = _read(lambda: plan.private_key_sizes(space)) if plan.private_key_sizes else set()
    assert private - sized <= set(GIVEN_BACK_ELSEWHERE)


def test_events_and_bookings_take_the_photos_of_their_cards_and_rooms(space, django_user_model):  # noqa: F811
    from django.utils import timezone

    from apps.bookings.models import BookableSpace
    from apps.events.models import Event, EventIdCard, EventRegistration
    from apps.maintenance.models import IssuePhoto, IssueReport

    now = timezone.now()
    event = Event.objects.create(makerspace=space, title="Fair", starts_at=now, ends_at=now + timezone.timedelta(hours=1))
    EventIdCard.objects.create(
        event=event, makerspace=space, registration=EventRegistration.objects.create(event=event, name="Asha"),
        valid_until=now, photo_object_key="card-photos/1/a.png", photo_content_type="image/png", photo_size_bytes=7,
        photo_consent_at=now, photo_consent_version="v1")
    room = BookableSpace.objects.create(makerspace=space, name="Studio")
    issue = IssueReport.objects.create(makerspace=space, area="rooms", subject_type="bookable_space", room=room,
                                       title="Broken lamp")
    IssuePhoto.objects.create(issue=issue, stage="reported", object_key="repairs/1/a.png", content_type="image/png",
                              size_bytes=9)
    for key, file, size in (("events", "card-photos/1/a.png", 7), ("bookings", "repairs/1/a.png", 9)):
        keys, plan = [], module_purge_plans.BY_KEY[key]
        plan.private_keys(space, keys.append)
        assert {file, f"staging/{file}"} <= set(keys)
        assert plan.private_key_sizes(space)[file] == size
        space.storage_bytes_used = 100
        space.save(update_fields=("storage_bytes_used",))
        _free_private_storage(space, plan.private_key_sizes(space), set(keys))
        space.refresh_from_db()
        assert space.storage_bytes_used == 100 - size  # once, although the upload copy is on the list as well
