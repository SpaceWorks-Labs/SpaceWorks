"""Card Studio (Canva-class editor) routes: one include point for the lane-owned route files.

`urls_admin.py` includes this module once. Lane L1 fills `urls_studio_preview.urlpatterns`, lane L4
`urls_studio_brand.urlpatterns`; neither touches `urls_admin.py`. Paths are relative to `/api/v1/admin/`, exactly like
`urls_admin.urlpatterns`.
"""
from . import urls_studio_brand, urls_studio_preview

urlpatterns = [*urls_studio_preview.urlpatterns, *urls_studio_brand.urlpatterns]
