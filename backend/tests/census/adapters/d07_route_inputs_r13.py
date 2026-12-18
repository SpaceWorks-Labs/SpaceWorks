"""Valid input facts and writer-built rows for operations whose sampled input/row is rejected (D07-HARNESS, item 6).

`route_inputs(operation, world)` returns body FACTS for `d07_factory.prepare(values=...)` (the complete input serializer
still validates them); `quiz_row` / `attempt_row` build the Quiz / QuizAttempt rows through the production writers
(`services_quiz.create_quiz`, `services_attempts.submit_attempt`), because an ORM insert of a blank `schema` is what made
every quiz route fail with `{'schema': ['This field cannot be blank.']}`. A fact the sampler cannot derive is added HERE with the
reason, never by relaxing the expectation.
"""
OPTIONS = [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]
QUIZ_SCHEMA = {
    "schema_version": 2, "form_id": "d07-quiz", "revision": 1,
    "questions": [
        {"id": "c1", "type": "single_choice", "label": "Pick B", "required": False, "options": OPTIONS,
         "quiz": {"points": 2, "correct": {"option_id": "b"}, "feedback_correct": "Right", "feedback_incorrect": "No"}},
        {"id": "o1", "type": "long_text", "label": "Why", "required": False, "quiz": {"points": 2}},
    ],
    "quiz": {"pass_mark_percent": 50, "max_attempts": None, "show_results": "full"},
}
# url name -> facts. Quiz create/preview: the sampler cannot invent a valid form schema v2 with a quiz block.
ROUTE_FACTS = {
    "admin-quizzes": {"title": "D07 census test", "schema": QUIZ_SCHEMA},  # POST (a GET has no input)
    "admin-quiz-preview": {"schema": QUIZ_SCHEMA},
    # 1290 sweep: grade the open answer on the submitted attempt; backend/apps/forms_quiz/views_results.py:120-125
    "admin-quiz-attempt-grade": {"scores": {"o1": 2}},
    # SecuritySettingsUpdateSerializer.values is a free dict; the sampler sends {} ("Send at least one setting"). The key is the
    # documented example (an int setting inside its bounds).
    "admin-eligibility-area": {"rule": {"audience": "signed_in"}},  # eligibility_schema: a closed rule language
    "admin-makerspace-security-settings": {"values": {"security.staff_session_max_hours": 24}},
    "admin-presence-my-screen-privacy": {"hidden_from_screens": True},
}


def route_inputs(operation, world):
    facts = dict(ROUTE_FACTS.get(operation.bare_name, {}))
    if (operation.bare_name, operation.method) == ("admin-machine-required-quiz", "PATCH"):
        from apps.forms_quiz.models import Quiz
        from tests.census.adapters.d07_models import local_row

        facts["quiz_id"] = local_row(Quiz, world).pk
    if operation.bare_name == "admin-makerspace-card-brand-kit" and operation.method == "PUT":
        from apps.card_designs.models import CardBrandKit
        row = CardBrandKit.objects.filter(makerspace=world.space).first()
        facts["expected_revision"] = row.revision if row else 0  # optimistic-concurrency token of the CURRENT kit
    from tests.census.adapters.d07_card_builders_r14e import route_facts  # round 14 lane E
    facts.update(route_facts(operation, world))
    from tests.census.adapters.d07_subject_builders_r14b import route_facts as route_facts_b  # round 14 lane B
    facts.update(route_facts_b(operation, world))
    from tests.census.adapters.d07_builders_r14a import facts_for as facts_a  # round 14 lane A
    facts.update(facts_a(operation, world))
    return facts


def quiz_row(world):
    from apps.forms_quiz import services_quiz
    return services_quiz.create_quiz(world.actor, world.space, title="D07 census test", schema=QUIZ_SCHEMA)


def attempt_row(world):
    """A pending-review attempt (the open question awaits grading), taken by the world's actor (an active member)."""
    from apps.forms_quiz import services_attempts
    from apps.forms_quiz.models import Quiz
    from apps.makerspaces.models import MakerspaceMembership
    from tests.census.inv_lane_a_01_D07 import _ensure_member
    from tests.census.adapters.d07_models import local_row
    # 1290 sweep: submit as an active community member, including when the fixture actor also holds staff authority; backend/apps/forms_quiz/services_attempts.py:54-61
    if not MakerspaceMembership.objects.filter(makerspace=world.space, user=world.actor, status="active").exists():
        _ensure_member(world)
    quiz = local_row(Quiz, world)
    return services_attempts.submit_attempt(world.actor, quiz, {
        "c1": {"option_id": "b"}, "o1": "because"})
