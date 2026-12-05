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
