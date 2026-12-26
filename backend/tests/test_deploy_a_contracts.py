"""Deployment contracts; strict YAML parsing permits explicit YAML merge overrides."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
from unittest.mock import Mock, patch

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


class StrictComposeLoader(yaml.SafeLoader):
    def compose_mapping_node(self, anchor):
        node = super().compose_mapping_node(anchor)
        # Check the original mapping before SafeLoader expands << merge keys.
        # An inherited key may be overridden; a repeated literal key is an error.
        seen = set()
        for key, _ in node.value:
            if not isinstance(key, yaml.ScalarNode):
                raise yaml.constructor.ConstructorError(
                    None, None, "Compose mapping keys must be scalars", key.start_mark,
                )
            if key.value in seen:
                raise yaml.constructor.ConstructorError(
                    None, None, f"duplicate key: {key.value}", key.start_mark,
                )
            seen.add(key.value)
        return node


def _compose_tag(loader, node):
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node)
    return loader.construct_scalar(node)


for tag in ("!reset", "!override"):
    StrictComposeLoader.add_constructor(tag, _compose_tag)


def load(name):
    return yaml.load((ROOT / name).read_text(encoding="utf-8"), Loader=StrictComposeLoader)


COMPOSE_FILES = sorted({
    *ROOT.glob("docker-compose*.yml"), *ROOT.glob("docker-compose*.yaml"),
    *ROOT.glob("docker/**/compose*.yml"), *ROOT.glob("docker/**/compose*.yaml"),
})


@pytest.mark.parametrize("path", COMPOSE_FILES, ids=lambda path: str(path.relative_to(ROOT)))
def test_every_compose_file_has_unique_mapping_keys(path):
    load(path.relative_to(ROOT))


@pytest.mark.parametrize("source", [
    "services: {}\nservices: {}\n",
    "services:\n  frontend:\n    environment: {}\n    environment: {}\n",
    "x-env: &env {METRICS_TOKEN: first, METRICS_TOKEN: second}\n",
])
def test_strict_loader_rejects_duplicates_at_every_depth(source):
    with pytest.raises(yaml.constructor.ConstructorError, match="duplicate key"):
        yaml.load(source, Loader=StrictComposeLoader)


def test_strict_loader_allows_merge_overrides_and_compose_tags():
    document = yaml.load(
        "x-env: &env {DEBUG: 'False'}\n"
        "services: {backend: {environment: {<<: *env, DEBUG: 'True'}, ports: !reset []}}\n",
        Loader=StrictComposeLoader,
    )
    assert document["services"]["backend"]["environment"]["DEBUG"] == "True"


@pytest.mark.parametrize("manifest", ["docker-compose.yml", "docker-compose.prod.yml", "docker-compose.cloud.yml"])
def test_shared_application_environment_passes_station_identity_and_edition(manifest):
    services = load(manifest)["services"]
    for name in ("backend", "live", "migrate", "worker", "beat", "cron", "candidate-backend"):
        if name not in services:
            continue
        environment = services[name]["environment"]
        assert environment["EVENT_STATION_PIN_PEPPER"] == "${EVENT_STATION_PIN_PEPPER:-}", name
        assert environment["SPACEWORKS_EDITION"] == "${SPACEWORKS_EDITION:-makerspace}", name
        if manifest != "docker-compose.yml":
            assert environment["AUTH_COOKIE_SECURE"] == "${AUTH_COOKIE_SECURE:-True}", name
            assert environment["AUTH_COOKIE_SAMESITE"] == "${AUTH_COOKIE_SAMESITE:-None}", name


def test_cloud_live_is_a_fenced_writer_using_the_publishers_bus():
    document = load("docker-compose.cloud.yml")
    services = document["services"]
    assert set(document["x-spaceworks-host-orchestration"]["writer_services"]) == {"backend", "live", "cron"}
    live = services["live"]
    bus = live["environment"]["LIVE_REDIS_URL"]
    assert bus.startswith("${LIVE_REDIS_URL:?")
    for name in ("backend", "cron"):
        assert services[name]["environment"]["LIVE_REDIS_URL"] == bus
    assert live["environment"]["CELERY_BROKER_URL"] == ""
    assert live["restart"] == "unless-stopped"
    assert live["logging"]["options"] == {"max-size": "10m", "max-file": "3"}
    assert live["depends_on"]["orchestration-ready"]["condition"] == "service_completed_successfully"
    assert any(volume.endswith("/public:/run/spaceworks-host:ro") for volume in live["volumes"])
    command = live["command"]
    assert command[:2] == ["--role", "backend"]
    assert command[command.index("-k") + 1] == "gthread"
    assert command[command.index("--timeout") + 1] == "0"
    assert not any(argument.startswith("--max-requests") for argument in command)
    assert services["frontend"]["depends_on"]["live"]["condition"] == "service_healthy"


def test_tls_edge_restarts_and_bounds_logs():
    edge = load("docker/compose.tls.yml")["services"]["caddy"]
    assert edge["restart"] == "unless-stopped"
    assert edge["logging"] == {"driver": "json-file", "options": {"max-size": "10m", "max-file": "3"}}


def test_frontend_environment_keeps_analytics_and_control_plane_settings():
    environment = load("docker-compose.prod.yml")["services"]["frontend"]["environment"]
    assert {"WEB_ANALYTICS_SCRIPT_URL", "WEB_ANALYTICS_COLLECT_URL", "WEB_ANALYTICS_DOMAIN",
            "WEB_ANALYTICS_EXTRA_CONNECT_ORIGINS", "CONTROL_PLANE_PROXY",
            "CONTROL_PLANE_ALLOW_CIDRS"} <= environment.keys()


def test_api_edge_special_prefixes_cannot_be_overridden_by_general_regex():
    source = (ROOT / "deploy/nginx.api-only.conf").read_text(encoding="utf-8")
    assert "location ^~ /api/v1/internal/ { return 403; }" in source
    start = source.index("location ^~ /api/v1/live/ {")
    live = source[start:source.index("\n    }", start)]
    for directive in ("proxy_pass http://live:8000;", "proxy_buffering off;",
                      "proxy_read_timeout 3600s;", "proxy_http_version 1.1;"):
        assert directive in live


def test_settings_tools_no_longer_select_retired_deployment_layers():
    # Subdomain servers and images built here also apply settings; the retired single-container layer never does.
    for name, layers in (("apply-settings.sh", "^(none|tls|saas|build|build-tls|build-saas)$"),
                         ("control-plane-settings.sh", "none|tls)")):
        source = (ROOT / "scripts" / name).read_text(encoding="utf-8")
        assert layers in source
        assert "|single" not in source and "single)" not in source
        assert "MAKERSPACE_ALLINONE_IMAGE" not in source


def test_django_embed_response_owns_exact_origin_framing_and_private_referrers():
    from apps.makerspaces.website_serving import PublicCard, embed_response

    card = PublicCard(
        title="Workshop", description="", url="https://space.example.org/event",
        image_url=None, date="", location="", availability="", audience_label="", revision="1",
    )
    response = embed_response(card, ["https://host.example.org"])
    assert response.xframe_options_exempt is True
    assert response["Content-Security-Policy"].endswith("frame-ancestors https://host.example.org")
    assert response["Referrer-Policy"] == "no-referrer"
    assert response["Cache-Control"] == "no-store"
    assert "X-Frame-Options" not in response


@pytest.mark.parametrize(("manifest", "names"), [
    ("docker-compose.yml", ("db", "redis", "minio", "backend", "live", "worker", "beat", "frontend")),
    ("docker-compose.prod.yml", ("db", "redis", "minio", "backend", "live", "worker", "beat", "frontend")),
    ("docker-compose.cloud.yml", ("backend", "live", "cron", "frontend")),
    ("docker-compose.free.yml", ("backend",)),
    ("docker-compose.managed.yml", ("backend", "worker", "beat")),
    ("docker-compose.managed-brokerless.yml", ("backend", "worker", "cron")),
    ("docker-compose.scanner.yml", ("clamav",)),
    ("docker/compose.saas.yml", ("caddy",)),
    ("docker/compose.tls.yml", ("caddy",)),
    ("docker/compose.api-only.yml", ("api-edge",)),
])
def test_resident_services_have_bounded_logs_and_role_specific_health(manifest, names):
    services = load(manifest)["services"]
    for name in names:
        service = services[name]
        assert service["restart"] == "unless-stopped"
        assert service["healthcheck"]["test"][0] in {"CMD", "CMD-SHELL"}
        assert service["logging"]["driver"] == "json-file"
        assert service["logging"]["options"]["max-size"] == "10m"
        assert service["logging"]["options"]["max-file"] in {"3", "5"}
        assert service["security_opt"] == ["no-new-privileges:true"]
        if manifest != "docker-compose.yml":
            assert service["mem_limit"]


@pytest.mark.parametrize("path", COMPOSE_FILES, ids=lambda path: str(path.relative_to(ROOT)))
def test_backend_database_and_redis_publications_are_loopback_only(path):
    compose = load(path.relative_to(ROOT))
    for service in {"backend", "candidate-backend", "live", "db", "postgres", "redis"}:
        for mapping in compose.get("services", {}).get(service, {}).get("ports", []) or []:
            if (path.name, service, mapping) == ("docker-compose.dev.yml", "backend", "8000:8000"):
                assert "# Development only: allow reaching the Django dev server" in path.read_text(encoding="utf-8")
                continue
            if isinstance(mapping, dict):
                assert mapping["host_ip"] in ("127.0.0.1", "::1"), (path, service, mapping)
            else:
                assert str(mapping).startswith(("127.0.0.1:", "[::1]:")), (path, service, mapping)


def test_no_redis_healthcheck_allows_a_long_successful_pass_but_still_expires():
    beat = load("docker/compose.no-redis.yml")["services"]["beat"]
    loop = beat["command"][-1]
    assert 'sleep "$$CRON_INTERVAL_SECONDS"' in loop
    interval = int(beat["environment"]["CRON_INTERVAL_SECONDS"])
    budget = 1800 + 2 * interval
    assert beat["healthcheck"]["start_period"] == f"{budget // 60}m"
    probe = beat["healthcheck"]["test"]
    assert probe[:3] == ["CMD", "python", "-c"]
    for age, expected in [(181, False), (budget, False), (budget + 1, True)]:
        with (patch("os.environ", beat["environment"]), patch("time.time", return_value=budget + 1),
              patch("pathlib.Path.stat", return_value=Mock(st_mtime=budget + 1 - age)),
              pytest.raises(SystemExit) as raised):
            exec(probe[3], {})
        assert raised.value.code is expected


def test_local_dev_publishes_infrastructure_only_on_loopback():
    services = load("docker-compose.yml")["services"]
    assert services["db"]["ports"] == ["127.0.0.1:5432:5432"]
    assert services["minio"]["ports"] == ["127.0.0.1:9000:9000", "127.0.0.1:9001:9001"]
    assert "ports" not in services["redis"]


@pytest.mark.parametrize("manifest", ["docker-compose.yml", "docker-compose.prod.yml", "docker-compose.cloud.yml"])
def test_gunicorn_receives_docker_shutdown_signal_after_collectstatic(manifest):
    web = load(manifest)["services"]["backend"]
    assert "collectstatic --noinput && exec gunicorn" in web["command"][-1]
    assert web["stop_grace_period"] == "40s"
    assert web["cap_drop"] == ["ALL"]


def test_bundled_scanner_checks_its_private_service_and_gates_consumers():
    services = load("docker-compose.scanner.yml")["services"]
    scanner = services["clamav"]
    assert scanner["image"] == "clamav/clamav:1.5.5-debian13-slim"
    assert "127.0.0.1 3310" in scanner["healthcheck"]["test"][1]
    assert "ports" not in scanner
    for name in ("backend", "worker"):
        assert services[name]["depends_on"]["clamav"] == {"condition": "service_healthy"}


def test_source_built_frontend_can_configure_the_event_upload_allowlist():
    option = "VITE_EVENT_UPLOAD_ORIGINS"
    for name in ("docker-compose.yml", "docker/compose.build.yml"):
        assert load(name)["services"]["frontend"]["build"]["args"][option] == "${VITE_EVENT_UPLOAD_ORIGINS:-}"
    dockerfile = (ROOT / "frontend/Dockerfile").read_text(encoding="utf-8")
    assert "ARG VITE_EVENT_UPLOAD_ORIGINS=" in dockerfile
    assert "ENV VITE_EVENT_UPLOAD_ORIGINS=$VITE_EVENT_UPLOAD_ORIGINS" in dockerfile


def test_release_image_copies_only_allowed_cloud_recipe_inputs():
    dockerfile = (ROOT / "backend/Dockerfile").read_text(encoding="utf-8")
    dockerfile = dockerfile.replace(' ' + chr(92) + '\n', '')
    inputs = [
        line.split()[2:-1]
        for line in dockerfile.splitlines()
        if line.startswith("COPY --from=cloud_tooling ")
    ]
    assert ["scripts/cloud_setup/*.py"] in inputs
    assert ["scripts/init-cloud-environment.py"] in inputs
    assert ["deploy"] not in inputs
    templates = {path for entry in inputs for path in entry if path.startswith("deploy/")}
    assert "deploy/cloud-run/free/web.yaml" in templates
    assert all((ROOT / path).is_file() for path in templates)



def test_source_stack_gates_storage_and_both_nginx_upstreams():
    services = load("docker-compose.yml")["services"]
    assert services["backend"]["depends_on"]["createbuckets"] == {"condition": "service_completed_successfully"}
    assert services["frontend"]["depends_on"] == {
        "backend": {"condition": "service_healthy"},
        "live": {"condition": "service_healthy"},
    }
    overlay = load("docker-compose.dev.yml")["services"]
    assert overlay["live"]["profiles"] == ["prod-only"]
    assert overlay["frontend"]["depends_on"] == {"live": "null"}


@pytest.mark.parametrize(("manifest", "service", "mode"), [
    ("docker-compose.yml", "beat", "beat"),
    ("docker-compose.prod.yml", "beat", "beat"),
    ("docker-compose.managed.yml", "beat", "beat"),
    ("docker-compose.managed-brokerless.yml", "cron", "loop"),
])
@pytest.mark.parametrize(("mode_matches", "age_seconds", "expected"), [
    (True, 180, 0), (True, 181, 1), (True, -1, 1), (False, 60, 1),
])
def test_scheduler_health_requires_a_fresh_heartbeat(
    monkeypatch, manifest, service, mode, mode_matches, age_seconds, expected,
):
    from django.core.cache import cache
    from django.utils import timezone as django_timezone

    from apps.operations.cloud_jobs.diagnostics import KEY

    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    heartbeat = {
        "mode": mode if mode_matches else "external",
        "at": (now - timedelta(seconds=age_seconds)).isoformat(),
    }
    monkeypatch.setattr(django_timezone, "now", lambda: now)
    monkeypatch.setattr(cache, "get", {f"{KEY}:heartbeat": heartbeat}.get)
    probe = load(manifest)["services"][service]["healthcheck"]["test"]
    assert probe[:4] == ["CMD", "python", "manage.py", "shell"] and probe[4] == "-c"
    with pytest.raises(SystemExit) as result:
        exec(probe[5], {})
    assert result.value.code == expected


def test_host_cloud_cron_validates_its_interval_before_running_one_periodic_pass():
    loop = load("docker-compose.cloud.yml")["services"]["cron"]["command"][-1]
    validation = loop.index('if ! [ "$$CRON_INTERVAL_SECONDS" -gt 0 ]; then')
    scheduler = loop.index("python manage.py run_scheduled_tasks --due-only || status=$$?")
    email = loop.index("python manage.py flush_email_outbox || status=$$?")
    marker = loop.index('if [ "$$status" -eq 0 ]; then touch /tmp/spaceworks-cron-success; fi')
    assert validation < scheduler < email < marker
    assert "--lane worker" not in loop


@pytest.mark.parametrize("manifest", ["docker-compose.yml", "docker-compose.prod.yml"])
def test_persistent_infrastructure_has_shutdown_time_to_flush(manifest):
    services = load(manifest)["services"]
    for name in ("db", "redis", "minio"):
        assert services[name]["stop_grace_period"] == "1m"
    scanner = load("docker-compose.scanner.yml")["services"]["clamav"]
    assert scanner["stop_grace_period"] == "30s"


@pytest.mark.parametrize("name", ["Caddyfile", "Caddyfile.saas", "Caddyfile.saas-install"])
def test_caddy_public_routes_block_operational_endpoints(name):
    source = (ROOT / "deploy" / name).read_text(encoding="utf-8")
    assert (
        "@internal path /api/v1/internal /api/v1/internal/* /api/v1/metrics /api/v1/metrics/*\n"
        "    handle @internal {\n        respond 403\n    }"
    ) in source


def test_every_compose_interpolation_is_documented_by_an_environment_example():
    examples = (
        ROOT / ".env.example", ROOT / ".env.production.example", ROOT / "backend/.env.example",
        ROOT / "frontend/.env.example", *sorted((ROOT / "deploy").rglob("*.env.example")),
    )
    documented = {
        key for example in examples
        for key in re.findall(r"(?m)^\s*#?\s*([A-Z][A-Z0-9_]+)\s*=", example.read_text(encoding="utf-8"))
    }
    used = {
        key for path in COMPOSE_FILES
        for key in re.findall(r"(?<!\$)\$\{([A-Z][A-Z0-9_]+)", path.read_text(encoding="utf-8"))
    }
    assert used - documented == set()


@pytest.mark.parametrize(("name", "block"), [
    ("Caddyfile", None), ("Caddyfile.saas", "(backend_paths) {"), ("Caddyfile.saas-install", "(application) {")])
def test_every_public_proxy_compresses(name, block):
    source = (ROOT / "deploy" / name).read_text(encoding="utf-8")
    # The snippet every public site imports (or, with one site only, the file itself).
    body = source if block is None else source.split(block, 1)[1].split("\n}\n", 1)[0]
    assert "\n    encode zstd gzip\n" in body


def test_the_frontend_server_compresses_scripts_styles_and_json():
    source = (ROOT / "frontend" / "nginx.conf").read_text(encoding="utf-8")
    assert "\n    gzip on;\n" in source and "\n    gzip_proxied any;\n" in source
    types = source.split("gzip_types", 1)[1].split(";", 1)[0].split()
    assert {"text/css", "application/javascript", "application/json", "application/wasm"} <= set(types)
