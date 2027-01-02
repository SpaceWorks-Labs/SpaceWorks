"""Staff test routes, mounted under /api/v1/admin/ (JOIN-B2)."""
from django.urls import path

from .views_results import AttemptDetailView, AttemptGradeView, QuizAttemptExportView, QuizAttemptsView, QuizResultsView
from .views_staff import (QuizArchiveView, QuizDetailView, QuizListView, QuizPreviewView, QuizVersionDiffView,
                          QuizVersionsView)

_BASE = "makerspaces/<int:makerspace_id>/quizzes"
urlpatterns = [
    path(_BASE, QuizListView.as_view(), name="admin-quizzes"),
    path(f"{_BASE}/preview", QuizPreviewView.as_view(), name="admin-quiz-preview"),
    path(f"{_BASE}/<int:pk>", QuizDetailView.as_view(), name="admin-quiz"),
    path(f"{_BASE}/<int:pk>/archive", QuizArchiveView.as_view(), name="admin-quiz-archive"),
    path(f"{_BASE}/<int:pk>/versions", QuizVersionsView.as_view(), name="admin-quiz-versions"),
    path(f"{_BASE}/<int:pk>/versions/diff", QuizVersionDiffView.as_view(), name="admin-quiz-version-diff"),
    path(f"{_BASE}/<int:pk>/results", QuizResultsView.as_view(), name="admin-quiz-results"),
    path(f"{_BASE}/<int:pk>/attempts", QuizAttemptsView.as_view(), name="admin-quiz-attempts"),
    path(f"{_BASE}/<int:pk>/attempts/export", QuizAttemptExportView.as_view(), name="admin-quiz-attempts-export"),
    path("makerspaces/<int:makerspace_id>/quiz-attempts/<int:pk>", AttemptDetailView.as_view(),
         name="admin-quiz-attempt"),
    path("makerspaces/<int:makerspace_id>/quiz-attempts/<int:pk>/grade", AttemptGradeView.as_view(),
         name="admin-quiz-attempt-grade"),
]
