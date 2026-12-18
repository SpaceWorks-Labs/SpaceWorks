"""Request/response shapes of the test routes (JOIN-B2). Plain serializers: the schema itself is validated by the form
engine (`validate_form_schema(context="quiz")`), so the API only checks the envelope here."""
from rest_framework import serializers

from apps.forms_schema.quiz import member_view, strip_for_member
from .models import Quiz, QuizAttempt
from .services_attempts import attempt_schema, attempts_left


def person(user) -> str:
    return user.get_full_name() or user.email


class QuizInputSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200, trim_whitespace=True)
    description = serializers.CharField(max_length=2000, allow_blank=True, required=False)
    schema = serializers.JSONField(help_text="A form-schema-v2 object with question `quiz` rules and a form `quiz` block.")


class QuizPatchSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200, trim_whitespace=True, required=False)
    description = serializers.CharField(max_length=2000, allow_blank=True, required=False)
    schema = serializers.JSONField(required=False)


class QuizPreviewInputSerializer(serializers.Serializer):
    schema = serializers.JSONField()


class QuizGradeInputSerializer(serializers.Serializer):
    scores = serializers.DictField(child=serializers.IntegerField(min_value=0, max_value=1000),
                                   help_text="Points per open question id awaiting review.")


class QuizAttemptSubmitSerializer(serializers.Serializer):
    answers = serializers.JSONField(help_text="The form-v2 answer list for the test.")
    revision = serializers.IntegerField(
        required=False, min_value=1, max_value=2147483647,
        help_text="The test revision the member was shown. When it is no longer current the submit is refused "
                  "with 409 `quiz_changed` and no attempt is used.")


class QuizListItemSerializer(serializers.ModelSerializer):
    attempts = serializers.SerializerMethodField()
    question_count = serializers.SerializerMethodField()

    class Meta:
        model = Quiz
        fields = ("id", "title", "description", "revision", "archived_at", "created_at", "updated_at",
                  "question_count", "attempts")
        read_only_fields = fields

    def get_attempts(self, obj) -> int:
        return self.context.get("attempt_counts", {}).get(obj.pk, 0)

    def get_question_count(self, obj) -> int:
        return len(obj.schema.get("questions", []))


class QuizStaffSerializer(QuizListItemSerializer):
    class Meta(QuizListItemSerializer.Meta):
        fields = QuizListItemSerializer.Meta.fields + ("schema",)
        read_only_fields = fields


class QuizMemberListItemSerializer(serializers.ModelSerializer):
    attempts_left = serializers.SerializerMethodField()
    archived = serializers.SerializerMethodField()

    class Meta:
        model = Quiz
        fields = ("id", "title", "description", "revision", "attempts_left", "archived")
        read_only_fields = fields

    def get_attempts_left(self, obj) -> int | None:
        if obj.archived_at is not None:
            return 0
        membership = self.context.get("membership")
        return attempts_left(obj, membership, used=getattr(obj, "member_attempt_count", None)) if membership else None

    def get_archived(self, obj) -> bool:
        return obj.archived_at is not None


class QuizMemberSerializer(QuizMemberListItemSerializer):
    """Never carries the answer key or per-question feedback: `strip_for_member`."""
    schema = serializers.SerializerMethodField()

    class Meta(QuizMemberListItemSerializer.Meta):
        fields = QuizMemberListItemSerializer.Meta.fields + ("schema",)
        read_only_fields = fields

    def get_schema(self, obj) -> dict:
        return strip_for_member(obj.schema)


class QuizAttemptStaffSerializer(serializers.ModelSerializer):
    member_name = serializers.SerializerMethodField()

    class Meta:
        model = QuizAttempt
        fields = ("id", "quiz", "membership", "member_name", "number", "quiz_revision", "status", "result",
                  "submitted_at", "graded_at")
        read_only_fields = fields

    def get_member_name(self, obj) -> str:
        return person(obj.membership.user)


class QuizAttemptMemberSerializer(serializers.ModelSerializer):
    """What a member may read about their own attempt, per the test's `show_results` setting."""
    result = serializers.SerializerMethodField(
        help_text="Full results include question labels from the revision the attempt was graded on.")

    class Meta:
        model = QuizAttempt
        fields = ("id", "number", "status", "submitted_at", "result")
        read_only_fields = fields

    def get_result(self, obj) -> dict:
        schema = attempt_schema(obj)
        result = member_view(schema, obj.result)
        if "questions" in result:
            labels = {question["id"]: question["label"] for question in schema["questions"]}
            for question in result["questions"]:
                question["label"] = labels[question["id"]]
        return result


class QuizAttemptDetailSerializer(QuizAttemptStaffSerializer):
    """A staff review of one attempt: the member's answers and the schema (with its key) they were graded against."""
    answers = serializers.ListField(child=serializers.DictField())
    schema = serializers.JSONField()

    class Meta(QuizAttemptStaffSerializer.Meta):
        fields = QuizAttemptStaffSerializer.Meta.fields + ("answers", "schema")
        read_only_fields = fields


class CountedQuizListSerializer(serializers.Serializer):
    count = serializers.IntegerField(help_text="Total matching records before the list cap.")
    truncated = serializers.BooleanField(help_text="True when more matching records exist than were returned.")


class QuizListSerializer(CountedQuizListSerializer):
    results = QuizListItemSerializer(many=True)


class QuizAttemptFilterSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=QuizAttempt.Status.values, required=False, allow_blank=True)
    search = serializers.CharField(required=False, allow_blank=True, max_length=200)


class QuizAttemptListSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    truncated = serializers.BooleanField(help_text="True when more results follow this page.")
    results = QuizAttemptStaffSerializer(many=True)


class MemberQuizListSerializer(CountedQuizListSerializer):
    results = QuizMemberListItemSerializer(many=True)


class MemberQuizAttemptListSerializer(serializers.Serializer):
    archived = serializers.BooleanField()
    attempts_left = serializers.IntegerField(allow_null=True)
    results = QuizAttemptMemberSerializer(many=True)


class QuizPreviewOutputSerializer(serializers.Serializer):
    schema = serializers.JSONField(help_text="The normalised schema, answer key included.")
    member_schema = serializers.JSONField(help_text="What a member would receive: no key, no feedback.")


class QuizQuestionSummarySerializer(serializers.Serializer):
    id = serializers.CharField()
    label = serializers.CharField()
    type = serializers.CharField()
    answered = serializers.IntegerField()
    correct = serializers.IntegerField()
    incorrect = serializers.IntegerField()
    pending = serializers.IntegerField()
    points = serializers.IntegerField()
    max_points = serializers.IntegerField()
    choices = serializers.DictField(child=serializers.IntegerField(), help_text="Answers per option id (choice questions).")
    option_labels = serializers.DictField(child=serializers.CharField(), help_text="Option labels from this test revision.")


class QuizResultsSerializer(serializers.Serializer):
    quiz_id = serializers.IntegerField()
    revision = serializers.IntegerField()
    attempts = serializers.IntegerField()
    passed = serializers.IntegerField()
    failed = serializers.IntegerField()
    pending_review = serializers.IntegerField()
    average_percent = serializers.FloatField(allow_null=True)
    questions = QuizQuestionSummarySerializer(many=True)


class QuizVersionRowSerializer(serializers.Serializer):
    revision = serializers.IntegerField()
    created_at = serializers.DateTimeField()
    created_by = serializers.IntegerField(allow_null=True)


class QuizVersionListSerializer(serializers.Serializer):
    current = serializers.IntegerField()
    results = QuizVersionRowSerializer(many=True)


class QuizVersionDiffSerializer(serializers.Serializer):
    from_revision = serializers.IntegerField()
    to_revision = serializers.IntegerField()
    added = serializers.ListField(child=serializers.DictField())
    removed = serializers.ListField(child=serializers.DictField())
    moved = serializers.ListField(child=serializers.DictField())
    changed = serializers.ListField(child=serializers.DictField())
    sections = serializers.ListField(child=serializers.DictField())
    settings = serializers.ListField(child=serializers.DictField())
    summary = serializers.DictField(child=serializers.IntegerField())
    identical = serializers.BooleanField()
