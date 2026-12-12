"""Release 1.0.0 contract types for serializer methods and custom fields."""
from drf_spectacular.drainage import GENERATOR_STATS
from drf_spectacular.generators import SchemaGenerator


def _assert_enum(field, schemas, values):
    # Spectacular's enum hook may extract the choices into a shared component.
    if "allOf" in field:
        field, = field["allOf"]
    if "$ref" in field:
        field = schemas[field["$ref"].removeprefix("#/components/schemas/")]
    assert (field["type"], field["enum"]) == ("string", values)


def test_schema_field_types_sg1(capsys):
    GENERATOR_STATS.reset()
    document = SchemaGenerator().get_schema(request=None, public=True)
    field_warnings = [
        line for line in capsys.readouterr().err.splitlines()
        if "unable to resolve type hint for function" in line or "could not resolve serializer field" in line
    ]
    assert field_warnings == []

    schemas = document["components"]["schemas"]
    for component, fields in {
        "EventAdmin": {"currency": "string"},
        "EventAdminWithOffers": {"currency": "string"},
        "CertificationGrant": {"member_name": "string", "is_live": "boolean"},
        "IncidentAction": {"assignee_name": "string"},
        "Incident": {"reporter_name": "string", "involved_name": "string"},
        "NotificationDestination": {"credential_set": "boolean", "signing_secret_set": "boolean"},
        "ClosureApproval": {"identity_count": "integer", "approved_count": "integer"},
        "MigrationExportJob": {"source_retention_notice": "string"},
        "ImportJob": {"identity_count": "integer", "source_retention_notice": "string"},
        "SupervisedSession": {"instructor_name": "string"},
        "SupervisedParticipant": {"name": "string"},
    }.items():
        properties = schemas[component]["properties"]
        for name, expected_type in fields.items():
            field = properties[name]
            assert (field["type"], field.get("nullable", False)) == (expected_type, False), (component, name)

    for component in ("TrackRead", "PrizeRead"):
        actions = schemas[component]["properties"]["allowed_actions"]
        assert actions["type"] == "array"
        _assert_enum(actions["items"], schemas, ["edit"])

    stage_form = schemas["StageDefinitionDetail"]["properties"]["schema"]
    assert (stage_form["type"], stage_form["nullable"]) == ("object", True)
    assert set(stage_form["required"]) == {"schema_version", "form_id", "revision", "questions"}
    properties = stage_form["properties"]
    assert properties["schema_version"] == {"type": "integer", "enum": [2]}
    questions = properties["questions"]
    assert (questions["type"], questions["items"]["type"]) == ("array", "object")
    assert questions["items"]["properties"]["printable"] == {"type": "boolean"}

    destination = schemas["NotificationDestination"]["properties"]
    grace = destination["signing_secret_grace_until"]
    assert (grace["type"], grace["format"], grace["nullable"]) == ("string", "date-time", True)
    scope = destination["scope"]
    scope_keys = {"machine_type_ids", "machine_ids", "category_ids"}
    assert (scope["type"], set(scope["required"])) == ("object", scope_keys)
    assert scope["properties"] == {
        key: {"type": "array", "items": {"type": "integer"}} for key in scope_keys
    }

    for component in ("SpaceNoticeWrite", "PatchedSpaceNoticePatch"):
        for name, nullable in (("starts_local", False), ("ends_local", True)):
            local = schemas[component]["properties"][name]
            assert (local["type"], local["format"], local.get("nullable", False)) == (
                "string", "local-date-time", nullable,
            )
            assert local["example"] == "2026-12-03T09:30"

    for component in ("OrganizationInvitation", "OrganizationInvitationCreated"):
        invitation = schemas[component]["properties"]
        _assert_enum(invitation["state"], schemas, ["active", "expired", "revoked", "redeemed"])
        assert invitation["sent_to_email"]["type"] == "boolean"

    for component, name, type_, minimum, maximum in (
        ("Spool", "remaining_percent", "integer", 0, 100),
        ("StatusSnapshot", "progress_percent", "integer", 0, 100),
        ("StatusSnapshot", "layer_current", "integer", 0, 100000),
        ("StatusSnapshot", "layer_total", "integer", 0, 100000),
        ("Temperatures", "nozzle", "number", -40, 400),
        ("Temperatures", "bed", "number", -40, 200),
        ("Temperatures", "chamber", "number", -40, 120),
    ):
        metric = schemas[component]["properties"][name]
        assert (metric["type"], metric["minimum"], metric["maximum"], metric["nullable"]) == (
            type_, minimum, maximum, True,
        ), (component, name)
