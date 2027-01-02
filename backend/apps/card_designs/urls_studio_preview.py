"""Card Studio live-preview routes (lane L1): one holder's printable `values`. Paths are relative to `/api/v1/admin/`."""
from django.urls import path

from .views_history import CardDesignHolderValuesView

urlpatterns = [
    path("card-designs/<int:pk>/holders/<int:holder_id>", CardDesignHolderValuesView.as_view(),
         name="admin-card-design-holder-values"),
]
