"""Routes of the projects and skills showcase (decisions 978-982)."""
from django.urls import path

from .showcase_views import (
    MyProjectDetailView, MyProjectsView, ProjectBannerView, ProjectGalleryImageDetailView, ProjectGalleryImagesView,
    ProjectTeammateDetailView, ProjectTeammatesView, TeammateSearchView,
)
from .showcase_views_consent import (
    PendingProjectInviteView, PendingProjectInvitesView, ProjectInviteView, ProjectNoticesView, TeammateBlockView,
)
from .showcase_views_space import (
    AdminHideDetailView, AdminHideListView, AdminProjectListView, AdminSkillListView, SkillDirectoryView,
    SkillSuggestionsView, SpaceProjectGalleryView,
)

_MEMBER = "member/makerspaces/<int:makerspace_id>"
_ADMIN = "makerspaces/<int:makerspace_id>/showcase"

# Mounted under `/api/v1/`.
member_patterns = [
    path("member/projects", MyProjectsView.as_view(), name="member-projects"),
    path("member/projects/teammate-search", TeammateSearchView.as_view(), name="member-project-teammate-search"),
    path("member/project-notices", ProjectNoticesView.as_view(), name="member-project-notices"),
    path("member/project-notices/invites/<int:pk>", ProjectInviteView.as_view(), name="member-project-invite"),
    path("member/project-notices/blocks/<int:owner_id>", TeammateBlockView.as_view(), name="member-project-block"),
    path("member/projects/<int:pk>", MyProjectDetailView.as_view(), name="member-project"),
    path("member/projects/<int:pk>/teammates", ProjectTeammatesView.as_view(), name="member-project-teammates"),
    path("member/projects/<int:pk>/invitations", PendingProjectInvitesView.as_view(), name="member-project-pending-invites"),
    path("member/projects/<int:pk>/invitations/<int:invite_id>", PendingProjectInviteView.as_view(),
         name="member-project-pending-invite"),
    path("member/projects/<int:pk>/teammates/<int:user_id>", ProjectTeammateDetailView.as_view(),
         name="member-project-teammate"),
    path("member/projects/<int:pk>/banner", ProjectBannerView.as_view(), name="member-project-banner"),
    path("member/projects/<int:pk>/gallery", ProjectGalleryImagesView.as_view(), name="member-project-gallery"),
    path("member/projects/<int:pk>/gallery/<int:image_id>", ProjectGalleryImageDetailView.as_view(),
         name="member-project-gallery-image"),
    path(f"{_MEMBER}/skills", SkillDirectoryView.as_view(), name="member-skills-directory"),
    path(f"{_MEMBER}/skills/suggestions", SkillSuggestionsView.as_view(), name="member-skills-suggestions"),
    path(f"{_MEMBER}/projects", SpaceProjectGalleryView.as_view(), name="member-space-projects"),
]

# Mounted under `/api/v1/admin/`.
admin_patterns = [
    path(f"{_ADMIN}/skills", AdminSkillListView.as_view(), name="admin-showcase-skills"),
    path(f"{_ADMIN}/projects", AdminProjectListView.as_view(), name="admin-showcase-projects"),
    path(f"{_ADMIN}/hides", AdminHideListView.as_view(), name="admin-showcase-hides"),
    path(f"{_ADMIN}/hides/<int:pk>", AdminHideDetailView.as_view(), name="admin-showcase-hide"),
]
