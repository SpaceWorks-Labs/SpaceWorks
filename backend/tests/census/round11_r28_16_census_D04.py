"""Round 28 shard 16 (decisions 627, 760): member ticket PNG and the two private certificate downloads, New York space, real view bodies.

* ``views_ticket.MemberEventTicketPngView.get``                         the ticket prints the event start in the EVENT zone (23:30 local on the scenario day, with its EST / EDT label), never the UTC wall time
* ``views_feedback_admin.EventCertificateDownloadView.get`` / ``views_feedback_member.MemberEventCertificateDownloadView.get``
                                                                        the signed link is stamped to expire exactly ``EVIDENCE_URL_TTL_SECONDS`` ELAPSED seconds after the clock; only the certificate lookup / storage
                                                                        signer are doubles
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from django.conf import settings
from rest_framework.test import APIRequestFactory, force_authenticate

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r23_05_census_D04 import _world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

_E = "events."
LABEL = {"spring": "EDT", "fall": "EST", "month_end": "EST", "leap_end": "EST", "year_end": "EST"}  # the offset in force at 23:30 local on that day


def ticket_png(invoke, case, patch):
    from apps.events.models import Event
    from apps.events.views_ticket import MemberEventTicketPngView
    from tests.events.checkin_helpers import register
    end, space, event, operator, new_member = _world(case, patch)
    Event.objects.filter(pk=event.pk).update(starts_at=end - timedelta(minutes=30), ends_at=end + timedelta(days=1), timezone_name="America/New_York")
    member = new_member()
    registration = register(event, member)
    lines = []
    patch.setattr("apps.events.views_ticket.render_confirmation_png", lambda **kwargs: lines.append(kwargs["lines"]) or b"png")
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        request = APIRequestFactory().get("/")
        force_authenticate(request, user=member)
        response = MemberEventTicketPngView.as_view()(request, makerspace_id=space.pk, pk=registration.pk)
        assert response.status_code == 200, (case.name, at, getattr(response, "data", None))
    expected = f"{case.date:%d %b %Y} 23:30 {LABEL[case.name]}"
    assert [row[1] for row in lines] == [expected] * 3, (case.name, lines)


def _download(view, makerspace_kwargs, user, patch, case):
    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        request = APIRequestFactory().get("/")
        force_authenticate(request, user=user)
        response = view.as_view()(request, **makerspace_kwargs)
        assert response.status_code == 200, (case.name, at, getattr(response, "data", None))
        assert response.data["expires_at"] == at + timedelta(seconds=settings.EVIDENCE_URL_TTL_SECONDS), (case.name, at)


def admin_download(invoke, case, patch):
    from apps.events.views_feedback_admin import EventCertificateDownloadView
    from tests.events.checkin_helpers import make_space, make_staff
    staff = make_staff(make_space("cert-" + case.name))
    patch.setattr("apps.events.views_feedback_admin._manageable_certificate", lambda actor, pk: NS(status="active"))
    patch.setattr("apps.events.views_feedback_admin.download_url", lambda certificate, actor: (certificate, "https://files.example.test/c.pdf"))
    _download(EventCertificateDownloadView, {"pk": 1}, staff, patch, case)


def member_download(invoke, case, patch):
    from apps.events.views_feedback_member import MemberEventCertificateDownloadView
    from tests.events.checkin_helpers import make_member, make_space
    space = make_space("mcert-" + case.name)
    member = make_member(space, "m-" + case.name)
    patch.setattr("apps.events.certificates.owner_queries.owner_certificate", lambda user, makerspace_id, pk: NS(status="active"))
    patch.setattr("apps.events.views_feedback_member.download_url", lambda certificate, actor: (certificate, "https://files.example.test/c.pdf"))
    _download(MemberEventCertificateDownloadView, {"makerspace_id": space.pk, "pk": 1}, member, patch, case)


def _k(module, name):
    return key(_E + module, name)


_ROWS = (("views_ticket", "MemberEventTicketPngView.get", ticket_png), ("views_feedback_admin", "EventCertificateDownloadView.get", admin_download),
         ("views_feedback_member", "MemberEventCertificateDownloadView.get", member_download))
CASES = {_k(m, n): callable_case(_k(m, n), fn) for m, n, fn in _ROWS}
DATABASE_CASES = set(CASES)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/events/views_ticket.py::MemberEventTicketPngView.get",  # views_ticket get.project
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
