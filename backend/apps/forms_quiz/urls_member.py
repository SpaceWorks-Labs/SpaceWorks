"""Member test routes, mounted under /api/v1/member/ (JOIN-B2)."""
from django.urls import path

from .views_member import MemberAttemptsView, MemberQuizListView, MemberQuizView

_BASE = "makerspaces/<int:makerspace_id>/quizzes"
urlpatterns = [
    path(_BASE, MemberQuizListView.as_view(), name="member-quizzes"),
    path(f"{_BASE}/<int:pk>", MemberQuizView.as_view(), name="member-quiz"),
    path(f"{_BASE}/<int:pk>/attempts", MemberAttemptsView.as_view(), name="member-quiz-attempts"),
]
