"""What an answers form is filled with: the current questions and the stored answers in the shape they take.

Staff never receive a sensitive answer or an age here. `stored` names the questions that hold one, so the form
can say that it stays unless it is replaced (api-contract-r2 F3).
"""
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import NotFound

from apps.forms_schema.questions import form_questions

from .hackathons.api_context import form_descriptor
from .answer_disclosure import withheld_ids
from .programme.answer_merge import carried_answers, stored_ages


def editable_answers(registration, *, for_staff, can_edit=True):
    from .services_registration_own import closed_by_approval
    event = registration.event
    form = event.custom_form or None
    answers = carried_answers(form, registration.custom_answers)
    stored = set(stored_ages(form, registration.custom_answers))
    if for_staff:
        private = withheld_ids(event, registration.custom_answers)
        private |= {question["id"] for question in form_questions(form) if question.get("sensitive")}
        stored |= private & set(answers)
        answers = {key: value for key, value in answers.items() if key not in private}
    return {"registration_id": registration.pk, "form": form_descriptor(event, form), "answers": answers,
            "stored": sorted(stored), "can_edit": can_edit,
            "closed_by_approval": not for_staff and bool(form_questions(form)) and closed_by_approval(registration),
            "organiser_name": event.makerspace.name}


def owner_answers(registration, *, actor):
    """The member's own answers, read inside one fresh admission bound to them (the rule of `member_ticket_read`)."""
    from . import event_authority
    from .answer_derivations.subjects import binding_for
    from .contracts.subjects import SubjectKind
    from .models import EventRegistration
    from .services_preflight import fresh_actor
    from .services_registration_own import may_edit_answers
    from .services_write_boundary import read_boundary
    live = None

    def standing(fresh):
        nonlocal live
        if not event_authority._active(fresh_actor(actor)):
            raise NotFound()
        live = get_object_or_404(EventRegistration, pk=registration.pk, event=fresh, member_id=actor.pk)
        live.event = fresh
    with read_boundary(registration.event, actor=actor, command="registration_answers_read.owner_answers",
                       revalidate=standing, context={"subject": binding_for(registration, SubjectKind.REGISTRATION)}):
        return editable_answers(live, for_staff=False, can_edit=may_edit_answers(live))


class RegistrationAnswersReadSerializer(serializers.Serializer):
    registration_id = serializers.IntegerField(read_only=True)
    form = serializers.JSONField(read_only=True, allow_null=True, help_text="The event's current questions.")
    answers = serializers.DictField(child=serializers.JSONField(allow_null=True), read_only=True,
                                    help_text="Stored answers by question id, in the shape the form takes.")
    stored = serializers.ListField(child=serializers.CharField(), read_only=True,
                                   help_text="Questions whose private answer is stored but not returned.")
    can_edit = serializers.BooleanField(read_only=True)
    closed_by_approval = serializers.BooleanField(
        read_only=True, help_text="The organisers decided on these answers, so only they can still correct them.")
    organiser_name = serializers.CharField(read_only=True, help_text="The space to ask for a correction.")
