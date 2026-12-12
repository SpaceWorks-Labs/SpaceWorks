"""Lane C body facts the sampler cannot derive (decision 1066): the complete input serializer still validates every one.

A fact is never a way to relax an expectation: it only makes the Space Manager control succeed, so the row's own gate decides
the verdict for every other role.
"""


def _entry(stream, audience, key):
    from apps.integrations.email_templates_registry import REGISTRY
    return REGISTRY[(stream, audience, key)]


def _template_body(stream, audience, key):
    entry = _entry(stream, audience, key)
    return {"subject": entry.default_subject or "", "text_body": entry.default_text or "", "html_body": entry.default_html or ""}


def facts_for(operation, world):
    name, method = operation.bare_name, operation.method
    # 1290 sweep: edit the valid material's actual colour list; backend/apps/machines/views_materials.py:57-59,217-230
    if (name, method) == ("machine-material-detail", "PATCH"):
        return {"colours": ["Census Blue"]}
    # 1290 sweep: provide structural machine settings, including both required keys; backend/apps/machines/metering.py:41-57
    if name == "admin-machine-types" and method == "POST":
        return {"capability_config": {"metering_unit": "minutes", "requires_booking": False}}
    # 1290 sweep: use the supported disabled-provider configuration; backend/apps/makerspaces/telemetry_schema.py:39-58,121-143
    if name == "admin-makerspace-telemetry" and method == "PATCH":
        from apps.makerspaces.telemetry_defaults import defaults
        config = defaults()
        config["diagnostics"]["firebase_performance"]["sample_rate"] = 0.25
        return {"config": config}
    # 1290 sweep: create a Telegram destination with a chat ID and no webhook credential; backend/apps/admin_api/serializers_notification_destinations.py:127-137
    if name == "admin-notification-destinations" and method == "POST":
        return {"channel": "telegram", "label": "D07 workshop alerts", "telegram_chat_id": "-1001234567890"}
    # 1290 sweep: use a registered staff chat projection; backend/apps/integrations/chat_templates.py:44-62
    if name == "admin-chat-templates" and method == "POST":
        return {"feature": "hardware_requests", "event": "overdue_escalated", "text_body": "A loan is overdue."}
    # 1290 sweep: reach the retired writer with a valid, reviewed template binding; backend/apps/integrations/messaging/projections.py:39-42 and views_templates.py:40-48
    if name == "whatsapp-template-list" and method == "POST":
        return {"feature": "hardware_requests", "event": "deposit_raised", "audience": "staff",
                "template_name": "d07_deposit_raised", "language": "en", "parameters": ["request.id"]}
    # 1290 sweep: hide a real skill on a visible local community membership; backend/apps/makerspaces/showcase_views_space.py:178-191
    if name == "admin-showcase-hides" and method == "POST":
        from apps.makerspaces.models_account_profile import AccountProfile
        from apps.makerspaces.models import MakerspaceMembership
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        from tests.events.checkin_helpers import make_member
        with boundary_tenant_write(world.space.pk):
            member = make_member(world.space, username="d07-showcase-skill")
            membership = MakerspaceMembership.objects.get(makerspace=world.space, user=member)
            AccountProfile.objects.update_or_create(user=member, defaults={"skills": [{"name": "Woodworking", "level": 1}]})
        return {"kind": "skill", "membership_id": membership.pk, "skill_key": "woodworking"}
    # 1290 sweep: give pause, setup, intake and upload commands the values their writers require; backend/apps/makerspaces/membership_freeze_views.py:73-78 and backend/apps/machines/views_type_setup.py:83-143
    if name == "admin-membership-pause" and method == "POST":
        from tests.census.adapters.d07_subject_builders_r14c import resume_day
        return {"resume_on": resume_day(world).isoformat()}
    if name == "machine-type-setup" and method == "PATCH":
        return {"training_notes": "Check the emergency stop before starting."}
    if name == "machine-type-intake" and method == "PUT":
        from tests.census.adapters.d07_subject_builders_r14c import INTAKE
        return {"intake_schema": INTAKE}
    if name == "machine-type-document-presign":
        from tests.census.adapters.d07_subject_builders_r14c import MACHINE_PDF
        return {"filename": "d07.pdf", "content_type": "application/pdf", "size": len(MACHINE_PDF)}
    if name == "machine-type-documents" and method == "POST":
        from tests.census.adapters.d07_subject_builders_r14c import machine_document_upload
        return machine_document_upload(world)
    from tests.census.adapters.d07_subject_builders_r14c import email_coordinates
    coordinates = email_coordinates(operation)
    if coordinates is not None and method in {"PATCH", "POST"} and name != "admin-email-template-reset" \
            and name != "admin-machine-type-email-template-reset":
        stream, audience, key = coordinates
        body = _template_body(stream, audience, key)
        if name == "admin-email-template-preview":
            return {"stream": stream, "audience": audience, "key": key, **body}
        return {**body, "is_active": True}
    if name == "admin-makerspace-domain-settings" and method == "PATCH":
        return {"features": {}, "settings": {}}  # a change would ask the per-key settings authority; the gate is the row
    if name == "admin-return-policy" and method == "PATCH":
        from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
        policy = MakerspaceLoanPolicy.for_makerspace(world.space)
        return {"default_loan_days": (policy.default_loan_days or 14) + 1}  # a CHANGED value, so the key is authorised
    if name == "admin-api-key-requests" and method == "POST":
        return {"makerspace": world.space.pk, "label": "D07 census", "reason": "census",
                "allowed_origins": ["https://d07-census.example.com"]}
    if name == "admin-membership-list-create" and method == "POST":
        from apps.makerspaces.models import MakerspaceRole
        role = MakerspaceRole.objects.get(makerspace=world.space, slug="member")
        return {"role_id": role.pk, "username": "d07c_new_member"}
    if name == "admin-notification-recipient-rules" and method == "PUT":
        from apps.integrations import notification_catalog
        events = sorted(notification_catalog.FEATURE_EVENTS.get("maintenance", ()))
        # `maintenance` is the one feature a machine-only delegate may write (`views_recipient_rules.put`); an empty rule list
        # is the smallest valid replacement, so the delegate's reach never decides the body.
        return {"feature": "maintenance", "event": events[0], "rules": []}
    from tests.census.adapters.d07_subject_builders_r14c import BULK_MODEL, bulk_row
    if name in BULK_MODEL and method == "POST":
        return {"ids": [bulk_row(world, name).pk], "reason": "D07 census"}  # a REAL pending row; the sampled id 1 is not_found
    if name == "admin-staff-roles" and method == "POST":
        return {"email": "d07c-invitee@example.test", "roles": ["inventory_manager"]}  # an invitation: no existing account is needed
    if name == "admin-staff-roles-mfa-reset" and method == "POST":
        return {"reason": "D07 census reset"}
    return {}


# GET lists that a NATIVE session refuses unless `?makerspace=` names its pinned space (`origin_scope`: "This listing requires its
# makerspace query parameter to match the selection"). The browser accepts the same query, so one control serves both.
SPACE_QUERY = {"admin-audit-logs", "admin-api-key-requests"}


def query_for(operation, world):
    if operation.method == "GET" and operation.bare_name in SPACE_QUERY:
        return {"makerspace": world.space.pk}
    return None
