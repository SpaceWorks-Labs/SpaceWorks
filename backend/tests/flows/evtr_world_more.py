"""Lazy sub-object builders for ``evtr_world.World`` (certificates, library, website assets, prize money, reviews).

Each builder goes through ``World.once`` so a failure is recorded as the reason a route is UNBUILT, never swallowed.
Not named ``matrix_*`` so the coverage guard does not load it.
"""
from datetime import timedelta
from uuid import uuid4

from django.apps import apps
from django.utils import timezone

from .evtr_unbuilt import UNBUILT


def _m(name):
    return apps.get_model("events", name)


class MoreBuilders:
    def certificate(self):
        def build():
            from tests.events.test_lane_e_retention import design, issued
            return issued(self.event, design(self.event))[1]
        return self.once("certificate", build)

    def cert_artwork(self):
        def build():
            from apps.events.certificate_artwork_storage import MAX_BYTES
            return _m("EventCertificateArtwork").objects.create(
                event=self.event, object_key=f"events/certificate-artwork/{self.a.pk}/{self.event.pk}-evtr.png",
                size_bytes=MAX_BYTES, sha256="", version_id="", promoted_at=None)
        return self.once("cert_artwork", build)

    def library_template(self):
        from apps.events.certificates.library_models import EventCertificateLibraryTemplate
        return self.once("library_template", lambda: EventCertificateLibraryTemplate.objects.create(
            makerspace=self.a, name="Evtr template"))

    def library_artwork(self):
        def build():
            from apps.events.certificates.library_models import EventCertificateLibraryArtwork
            return EventCertificateLibraryArtwork.objects.create(template=self.library_template(), sha256="a" * 64,
                object_key=f"events/library-artwork/{self.a.pk}/evtr.png", size_bytes=123)
        return self.once("library_artwork", build)

    def scan(self):
        return self.once("scan", lambda: _m("EventCheckInListScan").objects.create(
            makerspace=self.a, checkin_list=self.checkin_list(), registration=self.registration(), actor=self.own))

    def page_asset(self, series_route):
        def build():
            from apps.events.models_website import EventPage, EventPageAsset
            page = (EventPage.objects.create(makerspace=self.a, series=self.series()) if series_route
                    else EventPage.objects.create(makerspace=self.a, event=self.event))
            return EventPageAsset.objects.create(page=page, object_key=f"events/page-assets/evtr-{series_route}.png",
                                                 size_bytes=10, alt_text="Evtr")
        return self.once(f"page_asset-{series_route}", build)

    def outcome(self):
        def build():
            if self.award() is UNBUILT:
                raise RuntimeError("no award")
            return _m("HackathonPrizeOutcome").objects.create(makerspace=self.a, event=self.event, award=self.award(),
                share=self.share(), kind="recovery_opened", happened_on=timezone.localdate(), recorded_by=self.own)
        return self.once("outcome", build)

    def stage_review(self):
        def build():
            return _m("AdmissionStageAssignment").objects.create(stage=self.admission_stage(),
                application=self.application(), reviewer=self.own, state="assigned", plan_fingerprint="f" * 64)
        return self.once("stage_review", build)

    def stage_form(self):
        def build():
            from apps.events.programme.form_models import EventFormRevision
            from apps.events.staged_forms.definition_models import EventStageForm
            row = EventStageForm.objects.create(event=self.event, slug="evtr-stage", title="Evtr stage",
                state="published", stage="application", published_at=timezone.now() - timedelta(hours=1),
                due_after_seconds=86400, lock_on_next_stage=False)
            row.current_revision = EventFormRevision.objects.create(event=self.event, form_key="stage",
                selector_kind="stage", selector_id=row.pk, revision=1, schema={"schema_version": 2,
                "form_id": str(row.form_id), "revision": 1, "questions": []})
            row.save(update_fields=["current_revision"])
            return row
        return self.once("stage_form", build)

    def stage_assignment(self):
        def build():
            from apps.events.staged_forms.response_models import StageFormAssignment
            now = timezone.now()
            return StageFormAssignment.objects.create(stage_form=self.stage_form(), event=self.event,
                owner_member=self.borrower(), creation_operation_id=uuid4(), trigger_key="evtr", trigger_revision=1,
                pinned_form_revision=self.stage_form().current_revision, triggered_at=now, opens_at=now,
                base_due_at=now + timedelta(days=1), effective_due_at=now + timedelta(days=1))
        return self.once("stage_assignment", build)

    def admission_stage(self):
        self.config()
        return self.once("admission_stage", lambda: _m("AdmissionStage").objects.create(
            event=self.event, position=1, name="Evtr admission stage"))

    def posting(self):
        return self.once("posting", lambda: _m("EventRolePosting").objects.create(
            event=self.event, makerspace=self.a, role="volunteer", title="Evtr posting",
            opens_at=timezone.now(), closes_at=self.event.ends_at))

    def shift(self):
        return self.once("shift", lambda: _m("EventShift").objects.create(
            event=self.event, makerspace=self.a, posting=self.posting(), starts_at=self.event.starts_at,
            ends_at=self.event.ends_at, signup_deadline=self.event.starts_at, task="Evtr task"))

    def volunteer(self):
        return self.once("volunteer", lambda: _m("EventRoleAssignment").objects.create(
            event=self.event, makerspace=self.a, member=self.borrower(), role="volunteer", posting=self.posting(),
            state="applied"))

    def signup(self):
        return self.once("signup", lambda: _m("EventShiftSignup").objects.create(
            event=self.event, makerspace=self.a, shift=self.shift(), assignment=self.volunteer(),
            member=self.borrower()))

    def stage_response(self):
        def build():
            from apps.events.staged_forms.response_models import StageFormResponse
            assignment = self.stage_assignment()
            return StageFormResponse.objects.create(assignment=assignment, event=self.event,
                owner_member=self.borrower(), form_revision=assignment.pinned_form_revision, state="draft")
        return self.once("stage_response", build)
