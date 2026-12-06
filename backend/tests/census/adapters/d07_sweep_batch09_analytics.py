"""Analytics controls with configured credentials and local provider responses."""
import json
from contextlib import contextmanager
from unittest.mock import patch


REVOKE_LOGIN = ("admin-makerspace-analytics-login", "DELETE")
ROTATE_LOGIN = ("admin-makerspace-analytics-login-rotate", "POST")
GRAFANA_TEST = ("admin-makerspace-grafana-test", "POST")
GRAFANA_REVOKE = ("admin-makerspace-grafana-token", "DELETE")
GRAFANA_SET = ("admin-makerspace-grafana-token", "POST")
METABASE = {REVOKE_LOGIN, ROTATE_LOGIN}
CASES = METABASE | {GRAFANA_TEST, GRAFANA_REVOKE, GRAFANA_SET}
GRAFANA_URL = "https://d07-grafana.example.test"
GRAFANA_TOKEN = "d07-fixture-grafana-token"


def command(case, world):
    from apps.analytics import grafana_services, services
    from apps.analytics.access import Scope

    scope = Scope(world.space)
    if case in METABASE:
        # 1290 sweep: create the login through the lifecycle writer before rotating or revoking it; backend/apps/analytics/services.py:140-185
        credentials = services.create_login(scope, world.actor)
        return {}, None, credentials
    if case == GRAFANA_SET:
        return {}, {"token": GRAFANA_TOKEN}, world.space.pk
    # 1290 sweep: use the encrypted saved token and configured URL on the real test and revoke paths; backend/apps/analytics/grafana_services.py:60-123 and grafana_live.py:48-75
    if case == GRAFANA_TEST:
        grafana_services.update(scope, world.actor, {"provider": "grafana", "grafana_url": GRAFANA_URL})
    grafana_services.set_token(scope, world.actor, GRAFANA_TOKEN)
    return {}, None, world.space.pk


@contextmanager
def provider_io(case):
    from apps.analytics import grafana_client, provisioning

    if case in METABASE:
        # 1290 sweep: replace the privileged SQL transport while preserving lifecycle writes and SCRAM handling; backend/apps/analytics/provisioning.py:73-101
        def ddl(statement, params, using):
            if statement.endswith(".ensure_login(%s, %s, %s)"):
                role, verifier, space_id = params
                assert role and verifier.startswith("SCRAM-SHA-256$") and space_id > 0
            else:
                assert statement.endswith(".drop_login(%s)") and len(params) == 1 and params[0]
            assert using == "default"

        with patch.object(provisioning, "_call", side_effect=ddl):
            yield
    elif case == GRAFANA_TEST:
        # 1290 sweep: answer both health and token-authenticated search at the network seam; backend/apps/analytics/grafana_live.py:38-76
        def fetch(base_url, path, **kwargs):
            assert base_url == GRAFANA_URL
            if path == "/api/health":
                payload = {"database": "ok", "version": "11.0.0"}
            else:
                assert path == "/api/search" and kwargs["token"] == GRAFANA_TOKEN
                payload = [{"uid": "d07-dashboard"}]
            return 200, "application/json", json.dumps(payload).encode()

        with patch.object(grafana_client, "fetch", side_effect=fetch):
            yield
    else:
        yield


def assert_control(case, response, witness):
    # 1290 sweep: check rotated credentials, token secrecy and the exact Grafana probe result; backend/apps/analytics/api.py:109-132 and grafana_api.py:61-94
    data = response.data
    if case == ROTATE_LOGIN:
        assert data["role"] == witness["role"] and data["password"] and data["password"] != witness["password"]
        assert response["Cache-Control"] == "no-store"
    elif case == GRAFANA_SET:
        assert data["token_set"] is True and data["token_updated_at"] and "token" not in data
    elif case == GRAFANA_TEST:
        assert (data["ok"], data["version"], data["dashboards_found"]) == (True, "11.0.0", 1)
        assert [(check["name"], check["ok"]) for check in data["checks"]] == [("health", True), ("search", True)]
    else:
        assert data is None
