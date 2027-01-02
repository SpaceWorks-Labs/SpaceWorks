"""Private gallery receipts prove publication/withdrawal without inferring consent."""


def recipients(notice):
    from apps.accounts import rbac
    from apps.events.judging.ports import runtime
    from apps.events.submissions.gallery_models import GalleryConsent, GalleryEntry, GalleryPublication
    from apps.events.submissions.gallery_projection import live_entry
    from django.http import Http404
    from rest_framework.exceptions import APIException
    def scoped(model, field="event__makerspace_id"):
        return rbac.scope_notification_policy(model.objects.all(), makerspace_id=notice.event.makerspace_id, field=field)
    runtime().require_programme(notice.event, gallery=True)
    if notice.kind == "gallery_withdrawn":
        consent = scoped(GalleryConsent).filter(pk=notice.source_id, event_id=notice.event_id,
            version=notice.revision, history__revision=notice.revision, history__action="withdrawn").first()
        if not consent:
            return ()
        from apps.events.submissions.models_projects import SubmissionSnapshot
        authors = scoped(SubmissionSnapshot, "submission__event__makerspace_id").filter(pk=consent.snapshot_id, submission__event_id=notice.event_id,
            submission__team_id=consent.team_id).values_list("sealed_member_ids", flat=True).first() or []
        live = consent.team.memberships.filter(state="active").values_list("member_id", flat=True)
        return tuple(sorted(set(authors).intersection(live)))
    publication = scoped(GalleryPublication).filter(pk=notice.source_id, event_id=notice.event_id,
        version=notice.revision, active=True).first()
    if not publication or not notice.event.is_public:
        return ()
    ids = set()
    for entry in scoped(GalleryEntry).select_related("publication").filter(publication=publication):
        try:
            snapshot, consent = live_entry(entry)
        except (Http404, APIException):
            continue
        live = consent.team.memberships.filter(state="active").values_list("member_id", flat=True)
        ids.update(set(snapshot.member_ids).intersection(live))
    return tuple(sorted(ids))
