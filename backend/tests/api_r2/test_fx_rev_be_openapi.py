"""The reviewed backend contract paths have stable, exact OpenAPI declarations."""

from tests.api_r2.test_openapi_contract import document  # noqa: F401


def test_bodyless_actions_and_membership_cancellation_body(document):  # noqa: F811
    paths = document["paths"]
    for path in (
        "/api/v1/admin/assets/{id}/retire",
        "/api/v1/admin/platform/announcements/{id}/retry-email",
        "/api/v1/admin/spaces/{id}/reactivate/",
    ):
        action = paths[path]["post"]
        assert action["x-request-body"] == "none" and "requestBody" not in action
    cancellation = paths["/api/v1/admin/membership-terms/{id}/cancel"]["post"]
    assert "requestBody" in cancellation and "x-request-body" not in cancellation


def test_event_sponsors_and_module_purge_keep_distinct_schema_components(document):  # noqa: F811
    paths = document["paths"]
    for path, methods in (
        ("/api/v1/admin/events/{id}/sponsors/", ("get", "post")),
        ("/api/v1/admin/events/{id}/sponsors/{sponsor_id}/", ("get", "patch", "delete")),
    ):
        assert all(paths[path][method]["tags"] == ["Admin events"] for method in methods)
    schemas = document["components"]["schemas"]
    assert set(schemas["HardwareRequestError"]["properties"]) == {"code", "detail"}
    assert set(schemas["ModulePurgeRefusal"]["properties"]) == {"code", "detail", "blockers"}


def test_report_export_lists_have_explicit_ids_for_each_mount(document):  # noqa: F811
    for prefix, operation_name in (
        ("/api/v1/admin", "api_v1_admin"),
        ("/api/v1/admin/makerspace/{makerspace_id}", "api_v1_admin_makerspace"),
        ("/api/v1/admin/platform/analytics/makerspaces/{makerspace_id}", "api_v1_admin_platform_analytics_makerspaces"),
    ):
        path = f"{prefix}/reports/{{report_key}}/export/jobs"
        listing = document["paths"][path]["get"]["operationId"]
        detail = document["paths"][f"{path}/{{job_id}}"]["get"]["operationId"]
        assert (listing, detail) == (f"{operation_name}_reports_export_jobs_list",
                                     f"{operation_name}_reports_export_jobs_retrieve")
