"""The public read of the space notice board, mounted under /api/v1/."""
from django.urls import path

from apps.notifications.views_notices import PublicNoticeImageView, PublicNoticeListView

urlpatterns = [
    path("public/<slug:makerspace_slug>/notices/", PublicNoticeListView.as_view(), name="public-space-notices"),
    path("public/<slug:makerspace_slug>/notices/<int:pk>/image/", PublicNoticeImageView.as_view(),
         name="public-space-notice-image"),
]
