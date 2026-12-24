"""Decision 960 (item 4): staff routes for groupings. Mounted by `apps.admin_api.urls` next to the member-unit routes."""
from django.urls import path

from apps.groupings.views_assign import MembershipGroupingsView, StaffGroupingScopeView
from apps.groupings.eligibility_views import EligibilityAreaView, EligibilitySettingsView
from apps.groupings.views_smart import (
    SmartGroupArchiveView, SmartGroupDetailView, SmartGroupListView, SmartGroupPreviewView, SmartGroupRestoreView,
    SmartQuestionListView,
)
from apps.groupings.views_structure import (
    GroupingDimensionArchiveView, GroupingDimensionDetailView, GroupingDimensionListView,
    GroupingDimensionRestoreView, GroupingValueArchiveView, GroupingValueCreateView, GroupingValueDetailView,
    GroupingValueRestoreView,
)

_SPACE = "makerspaces/<int:makerspace_id>"

urlpatterns = [
    path(f"{_SPACE}/eligibility", EligibilitySettingsView.as_view(), name="admin-eligibility"),
    path(f"{_SPACE}/eligibility/<str:area>", EligibilityAreaView.as_view(), name="admin-eligibility-area"),
    path(f"{_SPACE}/grouping-dimensions", GroupingDimensionListView.as_view(), name="admin-grouping-dimensions"),
    path(f"{_SPACE}/grouping-dimensions/<int:pk>", GroupingDimensionDetailView.as_view(),
         name="admin-grouping-dimension"),
    path(f"{_SPACE}/grouping-dimensions/<int:pk>/archive", GroupingDimensionArchiveView.as_view(),
         name="admin-grouping-dimension-archive"),
    path(f"{_SPACE}/grouping-dimensions/<int:pk>/restore", GroupingDimensionRestoreView.as_view(),
         name="admin-grouping-dimension-restore"),
    path(f"{_SPACE}/grouping-dimensions/<int:pk>/values", GroupingValueCreateView.as_view(),
         name="admin-grouping-value-create"),
    path(f"{_SPACE}/grouping-values/<int:pk>", GroupingValueDetailView.as_view(), name="admin-grouping-value"),
    path(f"{_SPACE}/grouping-values/<int:pk>/archive", GroupingValueArchiveView.as_view(),
         name="admin-grouping-value-archive"),
    path(f"{_SPACE}/grouping-values/<int:pk>/restore", GroupingValueRestoreView.as_view(),
         name="admin-grouping-value-restore"),
    path(f"{_SPACE}/memberships/<int:membership_id>/groupings", MembershipGroupingsView.as_view(),
         name="admin-membership-groupings"),
    path(f"{_SPACE}/staff/<int:membership_id>/grouping-scope", StaffGroupingScopeView.as_view(),
         name="admin-staff-grouping-scope"),
    path(f"{_SPACE}/smart-groups", SmartGroupListView.as_view(), name="admin-smart-groups"),
    path(f"{_SPACE}/smart-groups/questions", SmartQuestionListView.as_view(), name="admin-smart-questions"),
    path(f"{_SPACE}/smart-groups/<int:pk>", SmartGroupDetailView.as_view(), name="admin-smart-group"),
    path(f"{_SPACE}/smart-groups/<int:pk>/archive", SmartGroupArchiveView.as_view(), name="admin-smart-group-archive"),
    path(f"{_SPACE}/smart-groups/<int:pk>/restore", SmartGroupRestoreView.as_view(),
         name="admin-smart-group-restore"),
    path(f"{_SPACE}/smart-groups/<int:pk>/preview", SmartGroupPreviewView.as_view(),
         name="admin-smart-group-preview"),
]
