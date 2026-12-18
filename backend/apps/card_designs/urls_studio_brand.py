"""Card Studio brand-kit routes (lane L4): the space brand kit GET/PUT. Paths are relative to `/api/v1/admin/`."""
from django.urls import path

from .views_brand_kit import SpaceCardBrandKitView

urlpatterns = [
    path("makerspaces/<int:makerspace_id>/card-brand-kit", SpaceCardBrandKitView.as_view(),
         name="admin-makerspace-card-brand-kit"),
]
