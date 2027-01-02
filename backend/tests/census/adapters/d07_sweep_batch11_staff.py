"""Tenant-local settings, app registrations and organization controls."""
from uuid import uuid4


UNINSTALL_PRECHECK = ("admin-module-uninstall", "GET")
MODULES = {("admin-module-install", "POST"), ("admin-module-uninstall", "POST"), UNINSTALL_PRECHECK}
SETTINGS = {("admin-settings-authority-grants", "PUT"),
            ("admin-settings-authority-locks", "GET"), ("admin-settings-authority-locks", "PUT")}
OAUTH = {("admin-oauth-apps", "GET"), ("admin-oauth-apps", "POST"), ("admin-oauth-app", "PATCH")}
NOTIFICATIONS = {("admin-notification-destinations", "GET"), ("admin-notification-rules", "PATCH")}
PROGRAMMES = {("admin-organization-id-programmes", method) for method in ("GET", "POST")}
ORG_CARD = {("admin-organization-member-card-design", method) for method in ("GET", "POST")}
CASES = MODULES | SETTINGS | OAUTH | NOTIFICATIONS | PROGRAMMES | ORG_CARD


def module_command(case, world):
    # 1290 sweep: exercise an actual install or removal of an optional leaf; backend/apps/makerspaces/module_install.py:70-100,120-151
    from apps.makerspaces.module_install import install_module, uninstall_module

    key = "webhook"
    install = case[0] == "admin-module-install"
    change = uninstall_module if install else install_module
    change(type(world.space).objects.get(pk=world.space.pk), key, actor=world.actor)
    if case == UNINSTALL_PRECHECK:
        return {}, None, key
    return {}, {"key": key}, ("installed" if install else "uninstalled", key)


def settings_command(case, world, actors):
    # 1290 sweep: grant a local module manager and lock a registered key; backend/apps/makerspaces/settings_authority_writes.py:61-102
    from apps.makerspaces.settings_authority_writes import set_lock

    if case[0] == "admin-settings-authority-grants":
        grantee = actors["booking_manager"].pk
        return {}, {"module": "bookings", "grantee_ids": [grantee]}, grantee
    key = "pricing.bookings"
    if case[1] == "GET":
        row = set_lock(world.actor, world.space, key, True, note="D07 booking pricing lock")
        return {}, None, (key, row.pk)
    return {}, {"setting_key": key, "locked": True, "note": "D07 booking pricing lock"}, (key, None)


def oauth_command(case, world):
    # 1290 sweep: address the application id and use the real HTTPS redirect and scope vocabulary; backend/apps/apiclients/views_oauth_apps.py:61-90,108-127,142-175
    from oauth2_provider.models import get_application_model
    from apps.apiclients.models_tokens import OAuthAppRegistration

    uri = "https://oauth.example.test/callback"
    body = {"name": "D07 public app", "client_type": "public", "redirect_uris": [uri],
            "allowed_scopes": ["openid"]}
    if case == ("admin-oauth-apps", "POST"):
        return {}, body, (None, body["name"])
    application = get_application_model()
    app = application.objects.create(name=body["name"], client_type="public",
        authorization_grant_type=application.GRANT_AUTHORIZATION_CODE, redirect_uris=uri,
        skip_authorization=False)
    OAuthAppRegistration.objects.create(application=app, makerspace=world.space,
                                        allowed_scopes=["openid"], created_by=world.actor)
    if case[1] == "GET":
        return {}, None, (app.pk, app.name)
    return {"pk": app.pk}, {"name": "D07 updated app", "allowed_scopes": ["openid"]}, (app.pk, "D07 updated app")


def notifications_command(case, world):
    # 1290 sweep: list a real destination and change a supported email preference cell; backend/apps/admin_api/views_notification_destinations.py:46-49,84-89 and views_notification_rules.py:167-181,214-224
    from apps.integrations.models_destinations import NotificationDestination

    if case[1] == "GET":
        row = NotificationDestination.objects.create(makerspace=world.space, channel="telegram",
            label="D07 room alerts", telegram_chat_id="-1001234567890")
        return {}, None, row
    from apps.integrations.models import NotificationFeature

    feature = NotificationFeature.HARDWARE_REQUESTS.value
    return {}, {"preferences": [{"feature": feature, "channel": "email", "enabled": False}]}, feature


def organization_command(case, world):
    # 1290 sweep: create in a local owner organization; seed an existing design only for reads; backend/apps/id_programmes/views.py:30-66 and backend/apps/card_designs/views_org_default.py:23-40
    from apps.card_designs import org_default
    from apps.id_programmes import services
    from apps.organizations.models import Organization, OrganizationMakerspace

    org = Organization.objects.create(name="D07 host organization", slug=f"d07-host-{uuid4().hex[:12]}")
    OrganizationMakerspace.objects.create(organization=org, makerspace=world.space,
                                          relationship="owner", created_by=world.actor)
    bindings = {"organization_id": org.pk}
    if case in ORG_CARD:
        world.objects["d07_card_org"] = org  # shared builder must reuse the same owner without pre-creating the POST target
        if case[1] == "POST":
            return bindings, {"theme": "light"}, (org.pk, None)
        design, created = org_default.create(world.actor, org)
        assert created
        return bindings, None, (org.pk, design.pk)
    name = "D07 host programme"
    if case[1] == "POST":
        return bindings, {"makerspace_id": world.space.pk, "name": name}, (org.pk, world.space.pk, name, None)
    programme = services.create(world.actor, org, world.space, {"name": name})
    return bindings, None, (org.pk, world.space.pk, name, programme.pk)


def command(case, world, actors):
    if case in MODULES:
        return module_command(case, world)
    if case in SETTINGS:
        return settings_command(case, world, actors)
    if case in OAUTH:
        return oauth_command(case, world)
    if case in NOTIFICATIONS:
        return notifications_command(case, world)
    return organization_command(case, world)


def assert_control(case, response, witness):
    # 1290 sweep: tie each response to the fixture row or requested state change; backend/apps/admin_api/views_modules.py:195,226 and backend/apps/makerspaces/settings_authority_views.py:134-148,167-199
    data = response.data
    if case == UNINSTALL_PRECHECK:
        assert data == {"installed": True, "features_removed": []}
    elif case in MODULES:
        field, key = witness
        assert data[field] == [key]
    elif case in SETTINGS:
        if case[0] == "admin-settings-authority-grants":
            assert ("bookings", witness) in {(row["module"], row["grantee"]) for row in data["grants"]}
        else:
            key, row_id = witness
            assert any(row["setting_key"] == key and (row_id is None or row["id"] == row_id) for row in data)
    elif case in OAUTH:
        app_id, name = witness
        row = next(row for row in data if row["id"] == app_id) if case[1] == "GET" else data
        assert row["name"] == name and row["allowed_scopes"] == ["openid"]
        assert app_id is None or row["id"] == app_id
    elif case == ("admin-notification-destinations", "GET"):
        assert (witness.pk, witness.label) in {(row["id"], row["label"]) for row in data}
    elif case in NOTIFICATIONS:
        assert {"feature": witness, "channel": "email", "enabled": False, "source": "override"} in data["preferences"]
    elif case in ORG_CARD:
        org_id, design_id = witness
        assert (data["organization_id"], data["domain"]) == (org_id, "member_cards")
        assert design_id is None or data["id"] == design_id
    else:
        org_id, space_id, name, programme_id = witness
        row = next(row for row in data if row["id"] == programme_id) if case[1] == "GET" else data
        assert (row["organization"], row["makerspace"], row["name"]) == (org_id, space_id, name)
