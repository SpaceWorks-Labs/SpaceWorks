"""Event-owned purge; unrelated domain outboxes survive."""
from .module_purge_collectors_single_model import _counts, _delete
from .module_purge_operations import previewing


def events_delete(makerspace, cursor):
    from .public_page_lifecycle import enqueue_tenant_pages
    if not previewing():
        enqueue_tenant_pages(makerspace, events_only=True)
        # The provenance cleared below sits on rows of the events' host spaces.
        from apps.events.member_history import reach_hosts
        reach_hosts(makerspace.pk)
    # Reimbursement and stage rows go first: the domain purge detaches core obligations
    # while their claims still exist, and stage history points at registrations.
    from .module_purge_collectors_reimbursements import events_reimbursement_and_stage_delete
    addon = events_reimbursement_and_stage_delete(makerspace, cursor)
    from .purge_events_programme import delete_programme_rows
    programme_count, programme_labels = delete_programme_rows(makerspace)
    from apps.events.models_broadcasts import EventBroadcast
    broadcasts, broadcast_labels = _delete(EventBroadcast.objects.filter(makerspace=makerspace))
    from apps.events.models_website import EventPage
    pages, page_labels = _delete(EventPage.objects.filter(makerspace=makerspace))
    from apps.events.models import (
        Event, EventCategory, EventStaffGrant, EventStaffGrantInvite,
        EventAttendanceCertificate,
        EventCertificateArtwork, EventCertificateTemplateRevision,
        EventCheckInEvent,
        EventCollaborator,
        EventFeedbackResponse,
        EventFeedbackSurvey,
        EventRegistration,
        EventSeries,
        EventSeriesCollaborator,
        EventStationBinding,
        MemberCalendarFeed,
    )
    from apps.makerspaces.models import Station, StationCredential

    grants, grant_labels = _delete(EventStaffGrant.objects.filter(makerspace=makerspace))
    invites, invite_labels = _delete(EventStaffGrantInvite.objects.filter(makerspace=makerspace))
    feeds, feed_labels = _delete(
        MemberCalendarFeed.objects.filter(membership__makerspace=makerspace)
    )
    projected_collaborations, projected_collaboration_labels = _delete(
        EventCollaborator.objects.filter(
            source_series_collaboration__makerspace=makerspace
        ).exclude(event__makerspace=makerspace)
    )
    series_collaborations, series_collaboration_labels = _delete(
        EventSeriesCollaborator.objects.filter(makerspace=makerspace)
    )
    collaborations, collaboration_labels = _delete(
        EventCollaborator.objects.filter(makerspace=makerspace)
    )
    # Clearing activity provenance is the point. Payment routing is left intact in both places
    # holding it (`Payment.via_makerspace`, and the registration's `payment_via_makerspace` for
    # a charge raised later at promotion), so a receipt stays visible and a pending charge payable.
    provenance_cleared = 0
    if not previewing():
        provenance_cleared = EventRegistration.objects.filter(
            registered_via_makerspace=makerspace,
        ).exclude(event__makerspace=makerspace).update(registered_via_makerspace=None)
    station_ids = list(
        (EventStationBinding.objects.all() if previewing() else
         EventStationBinding.objects.select_for_update(of=("self",)))  # the events are locked before the actor
        .filter(event__makerspace=makerspace)
        .values_list("station_id", flat=True)
    )
    station_credentials, station_credential_labels = _delete(
        StationCredential.objects.filter(station_id__in=station_ids)
    )
    station_bindings, station_binding_labels = _delete(
        EventStationBinding.objects.filter(station_id__in=station_ids)
    )
    stations, station_labels = _delete(
        Station.objects.filter(pk__in=station_ids)
    )
    certificates, certificate_labels = _delete(
        EventAttendanceCertificate.objects.filter(
            event__makerspace=makerspace
        )
    )
    revisions, revision_labels = _delete(
        EventCertificateTemplateRevision.objects.filter(event__makerspace=makerspace)
    )
    artwork, artwork_labels = _delete(
        EventCertificateArtwork.objects.filter(event__makerspace=makerspace)
    )
    responses, response_labels = _delete(
        EventFeedbackResponse.objects.filter(survey__event__makerspace=makerspace)
    )
    surveys, survey_labels = _delete(
        EventFeedbackSurvey.objects.filter(event__makerspace=makerspace)
    )
    checkins, checkin_labels = _delete(
        EventCheckInEvent.objects.filter(makerspace=makerspace)
    )
    from apps.events.models_loan_context import EventLoanContext
    contexts, context_labels = _delete(EventLoanContext.objects.filter(makerspace=makerspace))
    from apps.events.models_consumable_plan_context import EventConsumablePlanContext
    plan_contexts, plan_context_labels = _delete(EventConsumablePlanContext.objects.filter(makerspace=makerspace))
    registrations, registration_labels = _delete(
        EventRegistration.objects.filter(event__makerspace=makerspace)
    )
    from .booking_decision_purge import delete_booking_decisions
    decisions = delete_booking_decisions(makerspace)
    events, event_labels = _delete(Event.objects.filter(makerspace=makerspace))
    series, series_labels = _delete(EventSeries.objects.filter(makerspace=makerspace))
    categories, category_labels = _delete(EventCategory.objects.filter(makerspace=makerspace))
    from apps.integrations.models import EmailLog
    from .purge_row_locks import PURGED_MAIL
    # Remove this domain's outboxes after the event graph. The collector clears
    # budget reservation FKs before deleting the corresponding email logs.
    _delete(EmailLog.objects.filter(makerspace=makerspace, source_kind__in=PURGED_MAIL["events"]))
    return _counts(
        model_labels=(
            page_labels | collaboration_labels | certificate_labels | response_labels
            | revision_labels | artwork_labels
            | survey_labels | checkin_labels | registration_labels | event_labels
            | projected_collaboration_labels | series_collaboration_labels | series_labels
            | feed_labels | station_credential_labels | station_binding_labels
            | station_labels | category_labels | grant_labels | invite_labels | broadcast_labels | programme_labels
            | context_labels | plan_context_labels | addon.model_labels | frozenset({"events.EventBookingDecision"})
        ),
        event_series_collaboration_projections=projected_collaborations,
        event_series_collaborations=series_collaborations,
        event_collaborations=collaborations,
        event_certificates=certificates,
        event_certificate_template_revisions=revisions,
        event_certificate_artwork=artwork,
        event_feedback_responses=responses,
        event_feedback_surveys=surveys,
        event_check_in_events=checkins,
        event_check_in_station_credentials=station_credentials,
        event_station_bindings=station_bindings,
        event_stations=stations,
        event_registration_provenance_cleared=provenance_cleared,
        event_registrations=registrations,
        event_consumable_plan_contexts=plan_contexts,
        event_booking_decisions=decisions,
        events=events,
        event_series=series,
        event_categories=categories,
        event_calendar_feeds=feeds,
        event_staff_grants=grants,
        event_staff_grant_invites=invites,
        event_broadcasts=broadcasts,
        event_website_rows=pages,
        event_programme_rows=programme_count,
        **addon,
    )


def events_public_images(makerspace):
    from apps.events.models import Event, EventSeries

    return [
        *Event.objects.filter(makerspace=makerspace).values_list("image_key", flat=True),
        *EventSeries.objects.filter(makerspace=makerspace).values_list("image_key", flat=True),
    ]


def events_private_keys(makerspace, add):
    from .storage_keys_events_programme import collect_programme_keys
    collect_programme_keys(makerspace, add)
    from .capability_purge_plans_l3 import event_card_photo_keys
    event_card_photo_keys(makerspace, add)  # the cards go with their event
    from apps.events.models import EventAttendanceCertificate, EventCertificateArtwork
    from apps.events.models_website import EventPageAsset
    for key in EventPageAsset.objects.filter(page__makerspace=makerspace).values_list("object_key", flat=True):
        add(key)

    for key in EventAttendanceCertificate.objects.filter(
        event__makerspace=makerspace
    ).values_list("object_key", flat=True):
        add(key)
    for key in EventCertificateArtwork.objects.filter(
        event__makerspace=makerspace
    ).values_list("object_key", flat=True):
        add(key)
        add(f"staging/{key}")


def events_private_key_sizes(makerspace):
    from apps.events.models import EventAttendanceCertificate, EventCertificateArtwork

    from apps.events.models_website import EventPageAsset

    sizes = {
        key: size
        for key, size in EventAttendanceCertificate.objects.filter(
            event__makerspace=makerspace
        ).values_list("object_key", "size_bytes")
        if key
    }
    sizes.update({
        key: size for key, size in EventCertificateArtwork.objects.filter(
            event__makerspace=makerspace,
        ).values_list("object_key", "size_bytes") if key
    })
    sizes.update({
        key: size for key, size in EventPageAsset.objects.filter(
            page__makerspace=makerspace,
        ).values_list("object_key", "size_bytes") if key
    })
    from apps.events.certificates.library_models import EventCertificateLibraryArtwork
    sizes.update(EventCertificateLibraryArtwork.objects.filter(template__makerspace=makerspace)
                 .values_list("object_key", "size_bytes"))
    from .capability_purge_plans_l3 import event_card_photo_sizes
    return {**sizes, **event_card_photo_sizes(makerspace)}
