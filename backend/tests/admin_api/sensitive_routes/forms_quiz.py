"""Staff routes of `forms_quiz` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "forms_quiz.views_results.AttemptDetailView.get": "person | unit",
    "forms_quiz.views_results.AttemptGradeView.post": "person | unit",
    "forms_quiz.views_results.QuizAttemptExportView.get": "person,file | unit,window",
    "forms_quiz.views_results.QuizAttemptsView.get": "person | unit,window",
    "forms_quiz.views_results.QuizResultsView.get": "person | unit",
}
