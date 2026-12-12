from django.urls import path
from drf_spectacular.generators import SchemaGenerator

from apps.card_designs.views_approval import CardApprovalLevelsView
from apps.card_designs.wallet.views_apple import ApplePassLatestView
from apps.id_programmes.views_cards import ProgrammeCardDownloadView


def test_card_route_schema_documents_refusals_and_render_content_types():
    schema = SchemaGenerator(patterns=[
        path("api/v1/admin/makerspaces/<int:makerspace_id>/card-approval-levels", CardApprovalLevelsView.as_view()),
        path("api/v1/admin/id-programme-cards/<int:pk>/download", ProgrammeCardDownloadView.as_view()),
        path("api/v1/wallet/apple/v1/passes/<str:pass_type>/<str:serial>", ApplePassLatestView.as_view()),
    ]).get_schema(request=None, public=True)
    paths = schema["paths"]
    approval = paths["/api/v1/admin/makerspaces/{makerspace_id}/card-approval-levels"]["get"]["responses"]
    download = paths["/api/v1/admin/id-programme-cards/{id}/download"]["get"]["responses"]
    apple = paths["/api/v1/wallet/apple/v1/passes/{pass_type}/{serial}"]["get"]["responses"]
    assert {"401", "403", "404"} <= approval.keys()
    assert set(download["200"]["content"]) == {"application/pdf", "image/png"}
    assert {"400", "401", "403", "404", "429"} <= download.keys()
    assert "503" in apple
