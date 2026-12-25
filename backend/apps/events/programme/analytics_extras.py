"""Per-event analytics extras (G8): counts only, never a person, never free text.

* arrivals -- first check-in per registration, in adaptive local windows (15 minutes to 8 hours);
* sign-ups -- registrations per local day, and written-answer counts (see analytics_timeline);
* check-in methods -- the same first check-ins split by source (QR, staff, station, ...);
* answer charts -- feedback choice questions only, counted against the form's declared
  options; short text and paragraphs are never read into a chart;
* waitlist conversion -- people promoted, still waiting, or who left the waitlist;
* series turnout -- registered vs. attended per occurrence of the event's series;
* short-link visits -- L1's PII-free daily counter, while `events.short_links` is on.
"""

import json
from zoneinfo import ZoneInfo

from django.db.models import Count, Exists, OuterRef, Q

from apps.events import event_authority
from apps.events.event_permissions import MANAGE_REGISTRATIONS
from apps.makerspaces.platform import feature_enabled

from .analytics_timeline import arrival_windows, signups_by_day, written_answer_counts

CHOICE_TYPES = frozenset({"single_choice", "dropdown", "multi_choice", "yes_no"})


def arrivals(event):
    from apps.events.models_attendance import EventAttendanceCorrection, EventCheckInEvent

    zone = ZoneInfo(event.timezone_name)
    corrected = EventAttendanceCorrection.objects.filter(event=event, registration_id=OuterRef("registration_id"),
        invalidated_through_checkin_id__gte=OuterRef("pk"))
    rows = EventCheckInEvent.objects.filter(event=event, registration__event=event,
        registration__status="attended", registration__is_crew=False).filter(~Exists(corrected)).order_by("registration_id", "attended_at", "pk").distinct(
            "registration_id").values_list("attended_at", "source")
    methods, instants = {}, []
    for at, source in rows:
        instants.append(at)
        methods[source] = methods.get(source, 0) + 1
    timeline, window = arrival_windows(instants, zone)
    return timeline, [{"method": key, "count": value} for key, value in sorted(methods.items())], window


def _choice_values(answer, options):
    value = answer.get("value")
    if answer.get("type") == "yes_no":
        return ["Yes" if value else "No"] if isinstance(value, bool) else []
    values = value if isinstance(value, list) else [value]
    return [item for item in values if isinstance(item, str) and item in options]


def answer_charts(event):
    from apps.events.models_feedback import EventFeedbackSurvey
    survey = EventFeedbackSurvey.objects.filter(event=event).first()
    if survey is None:
        return []
    questions = {question["id"]: question for question in survey.questions if question.get("type") in CHOICE_TYPES}
    if not questions:
        return []
    counts = {question_id: {} for question_id in questions}
    for snapshot in survey.responses.only("answers_snapshot").iterator():
        try:
            parsed = json.loads(snapshot.answers_snapshot)
        except (TypeError, ValueError):
            continue
        for answer in parsed.get("answers", []) if isinstance(parsed, dict) else []:
            question = questions.get(answer.get("id")) if isinstance(answer, dict) else None
            if question is None:
                continue
            options = ["Yes", "No"] if question["type"] == "yes_no" else list(question.get("options") or [])
            for value in _choice_values(answer, options):
                counts[question["id"]][value] = counts[question["id"]].get(value, 0) + 1
    charts = []
    for question_id, question in questions.items():
        options = ["Yes", "No"] if question["type"] == "yes_no" else list(question.get("options") or [])
        rows = [{"label": option, "count": counts[question_id].get(option, 0)} for option in options]
        charts.append({"question_id": question_id, "label": question.get("label", ""), "type": question["type"],
                       "answers": rows, "total": sum(row["count"] for row in rows)})
    return charts


def waitlist_conversion(event):
    from apps.audit.models import AuditLog
    from django.db.models import CharField
    from django.db.models.functions import Cast

    registrations = event.registrations.filter(is_crew=False).order_by().annotate(target=Cast("pk", CharField()))
    history = AuditLog.objects.filter(makerspace_id=event.makerspace_id, target_type="events.eventregistration",
                                     target_id__in=registrations.values("target")).order_by()
    promotions = history.filter(action="event.registration_promoted")
    waitlisted = history.filter(
        Q(action="event.registration_promoted") |
        Q(action="event.registration_created", meta__status="waitlisted") |
        Q(action__startswith="event.registration_", meta__new_status="waitlisted") |
        Q(action__startswith="event.registration_", meta__old_status="waitlisted"))
    waiting = registrations.filter(status="waitlisted")
    promoted = promotions.values("target_id").distinct().count()
    joined = waitlisted.values_list("target_id").union(waiting.values_list("target")).count()
    return {"ever_waitlisted": joined, "promoted": promoted, "still_waiting": waiting.count(),
            "conversion_percent": round(promoted * 100 / joined, 1) if joined else None}


def series_turnout(event, *, actor=None):
    if not event.series_id:
        return []
    from apps.events.models import Event
    scope = Event.objects.filter(series_id=event.series_id, makerspace_id=event.makerspace_id)
    if actor is not None:
        scope = event_authority.events_for(actor, MANAGE_REGISTRATIONS, scope)
    rows = (scope
            .order_by("starts_at", "pk")[:24]
            .annotate(registered=Count("registrations", filter=Q(registrations__is_crew=False,
                                                             registrations__status__in=("registered", "attended"))),
                      attended=Count("registrations", filter=Q(registrations__is_crew=False,
                                                           registrations__status="attended"))))
    return [{"event_id": row.pk, "title": row.title, "starts_at": row.starts_at,
             "timezone_name": row.timezone_name,
             "registered": row.registered, "attended": row.attended} for row in rows]


def short_link_visits(event):
    if not feature_enabled(event.makerspace, "events.short_links"):
        return None
    try:
        from apps.events.short_links import visits
    except ImportError:  # L1 not installed in this build
        return None
    return visits(event, days=30)


def extras(event, *, actor=None):
    timeline, methods, window = arrivals(event)
    return {"event_id": event.pk, "timezone_name": event.timezone_name, "arrivals": timeline,
            "checkin_methods": methods, "answers": answer_charts(event),
            "waitlist": waitlist_conversion(event), "series": series_turnout(event, actor=actor),
            "short_link_visits": short_link_visits(event),
            "submission_stages": _stage_funnel(event),
            "window_minutes": window, "signups": signups_by_day(event),
            "written_answers": written_answer_counts(event)}


def _stage_funnel(event):
    from apps.events.submissions.stage_analytics import stage_funnel  # #180 S16.
    return stage_funnel(event)
