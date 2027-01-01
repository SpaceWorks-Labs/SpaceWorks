"""Decision 2434: a return form says how many units it showed as still out; one that shows old numbers is refused."""
from zoneinfo import ZoneInfo

from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext, ngettext

from apps.accounts import rbac
from apps.accounts.pii_presentation import MASK, pii_visible
from apps.hardware_requests.display import requester_label
from apps.hardware_requests.models import HardwareRequestItem, ReturnEvent
from apps.hardware_requests.return_helpers import remaining_quantity
from apps.hardware_requests.workflow_errors import ReturnValidationError
from apps.makerspaces.colleague_names import staff_name


def returner_name(viewer, event):
    """Who recorded `event`, as `viewer` may read it: a borrower like the borrower, a colleague by the colleague rule."""
    space_id = event.makerspace_id
    if event.actor_id == event.request.requester_id and viewer.pk != event.actor_id:
        return requester_label(event.request) if pii_visible(viewer, space_id) else MASK
    name = (event.actor.display_name or event.actor.username)[:150]
    return staff_name({"actor": viewer}, space_id, (rbac.Action.RETURN_REQUEST,), event.actor, name)


def refuse_stale(actor, request, seen_outstanding):
    """Call under the request's row lock. A client that sends nothing is not checked."""
    if seen_outstanding is None:
        return
    current = sum(remaining_quantity(item) for item in HardwareRequestItem.objects.filter(request=request))
    if current == seen_outstanding:
        return
    detail = gettext("The numbers changed since you opened this. Check them and enter the return again.")
    event = (ReturnEvent.objects.filter(request=request).select_related("actor", "request", "makerspace")
             .order_by("-created_at", "-pk").first())
    count = seen_outstanding - current
    if event is not None and count > 0:
        when = timezone.localtime(event.created_at, ZoneInfo(event.makerspace.timezone))
        detail = ngettext(
            "Since you opened this, {count} item was returned, last recorded by {who} at {when}. "
            "Check the numbers and enter the return again.",
            "Since you opened this, {count} items were returned, last recorded by {who} at {when}. "
            "Check the numbers and enter the return again.", count,
        ).format(count=count, who=returner_name(actor, event), when=date_format(when, "SHORT_DATETIME_FORMAT"))
    raise ReturnValidationError(detail, "return_numbers_changed", replay_code="return_recorded_meanwhile")
