import logging

from django.template import Context, Template
from django.utils import timezone
from django.utils.translation import gettext

from config.locale_resolution import override_for

from apps.makerspaces.local_time import space_clock
from apps.integrations.email_templates_registry import bag, get_entry
from apps.integrations.event_labels import with_event_label
from apps.integrations.models import EmailTemplate, MachineTypeEmailTemplate
from apps.integrations.sandbox_templates import render_tenant

logger = logging.getLogger(__name__)


def _makerspace_bag(makerspace):
    return bag(
        name=makerspace.name,
        location=makerspace.location,
        map_url=makerspace.map_url,
    )


def hardware_context(request, *, staff):
    makerspace = _makerspace_bag(request.makerspace)
    request_items = None
    if "items" in getattr(request, "_prefetched_objects_cache", {}):
        prefetched_items = list(request.items.all())
        if all("product" in item._state.fields_cache for item in prefetched_items):
            request_items = prefetched_items
    if request_items is None:
        request_items = list(request.items.select_related("product"))
    items = [
        bag(
            product=bag(name=item.product.name),
            requested_quantity=item.requested_quantity,
            issued_quantity=item.issued_quantity,
        )
        for item in request_items
    ]
    assigned_box = None
    if request.assigned_box_id:
        assigned_box = bag(code=request.assigned_box.code)
    request_bag = bag(
        id=request.id,
        status=request.status,
        return_due_at=request.return_due_at,
        rejection_reason=request.rejection_reason,
        requester_name=request.requester_name,
        requester_username=request.requester_username,
        requester_contact_email=request.requester_contact_email,
        requester_contact_phone=request.requester_contact_phone,
        requested_for=request.requested_for,
        assigned_box=assigned_box,
        items=items,
        makerspace=makerspace,
    )
    context = {
        "request": request_bag,
        "items": items,
        "makerspace": makerspace,
        "now": timezone.now(),
    }
    if staff:
        from apps.hardware_requests.staff_notifications import _staff_summary

        context["staff_summary"] = _staff_summary(request)
    return context


def printing_context(print_request, status_url, public_token):
    makerspace = _makerspace_bag(print_request.bucket.makerspace)
    print_request_bag = bag(
        id=print_request.id,
        status=print_request.status,
        title=print_request.title,
        reason=print_request.reason,
        material=print_request.material,
        color=print_request.color,
        quantity=print_request.quantity,
        requester_name=print_request.requester_name,
        contact_email=print_request.contact_email,
        contact_phone=print_request.contact_phone,
        reprint_of_id=print_request.reprint_of_id,
        requester=bag(
            username=print_request.requester.username,
            email=print_request.requester.email,
        ),
        bucket=bag(name=print_request.bucket.name, makerspace=makerspace),
    )
    return {
        "print_request": print_request_bag,
        "makerspace": makerspace,
        "status_url": status_url,
        "public_token": str(public_token),
        "now": timezone.now(),
    }


def render(makerspace, stream, audience, key, context, **options):
    with space_clock(makerspace):
        return _render(makerspace, stream, audience, key, context, **options)


def _render(makerspace, stream, audience, key, context, *, machine_type=None, use_tz=None, recipient=None):
    # use_tz=False is for contexts already localized to a resolved UTC offset;
    # a second template conversion would lose that offset during a DST fold.
    # is_active=False means "use the built-in default for this event" (the original
    # HardwareEmailTemplate semantic), NOT "suppress the email" — lifecycle notifications
    # always send, so a toggled-off custom row falls through to the registry default below.
    if machine_type is not None:
        override = MachineTypeEmailTemplate.objects.filter(
            makerspace=makerspace,
            machine_type=machine_type,
            stream=stream,
            audience=audience,
            key=key,
            is_active=True,
        ).first()
        if override is not None:
            try:
                return _render_strings(
                    override.subject,
                    override.text_body,
                    override.html_body,
                    context, use_tz=use_tz,
                )
            except Exception:
                logger.warning(
                    "email_template_render_failed",
                    extra={
                        "makerspace_id": makerspace.pk,
                        "machine_type_id": machine_type.pk,
                        "stream": stream,
                        "audience": audience,
                        "key": key,
                    },
                    exc_info=True,
                )

    row = EmailTemplate.objects.filter(
        makerspace=makerspace,
        stream=stream,
        audience=audience,
        key=key,
        is_active=True,
    ).first()
    entry = get_entry(stream, audience, key)
    if entry is None:
        raise KeyError(f"Unknown email template: {stream}/{audience}/{key}")

    if row is not None:
        try:
            return _render_strings(row.subject, row.text_body, row.html_body, context, use_tz=use_tz)
        except Exception:
            logger.warning(
                "email_template_render_failed",
                extra={
                    "makerspace_id": makerspace.pk,
                    "stream": stream,
                    "audience": audience,
                    "key": key,
                },
                exc_info=True,
            )

    # Phase 8 i18n: only the registry default is translated, in the recipient's language
    # (account preference, then the makerspace default, then en); an edited tenant row
    # above is rendered byte-for-byte as stored.
    with override_for(user=recipient, makerspace=makerspace):
        return _render_strings(
            _translated(entry.default_subject),
            _translated(entry.default_text),
            _translated(entry.default_html),
            context, use_tz=use_tz, trusted=True,
        )


def _translated(value):
    # gettext("") would return the catalogue header, so empty defaults stay empty.
    return gettext(value) if value else value


def render_preview(stream, audience, key, subject, text_body, html_body, *, makerspace=None):
    entry = get_entry(stream, audience, key)
    if entry is None:
        raise KeyError(f"Unknown email template: {stream}/{audience}/{key}")
    with space_clock(makerspace):  # the clock the real mail uses
        return _render_strings(subject, text_body, html_body, entry.sample_context)


def _render_strings(subject, text_body, html_body, context, *, use_tz=None, trusted=False):
    # ``trusted`` is for the shipped defaults only; everything a space typed is sandboxed (2192).
    context = with_event_label(context)
    render_one = _render_trusted if trusted else render_tenant
    return {
        "subject": render_one(subject, context, use_tz=use_tz).strip(),
        "text_body": render_one(text_body, context, use_tz=use_tz),
        "html_body": render_one(html_body, context, autoescape=True, use_tz=use_tz) if html_body else "",
    }


def _render_trusted(value, context, *, autoescape=False, use_tz=None):
    return Template(value or "").render(Context(context, autoescape=autoescape, use_tz=use_tz))
