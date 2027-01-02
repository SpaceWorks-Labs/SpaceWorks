#!/usr/bin/env bash
# A failed update at the image pull, at a migration and at the health check, then a successful retry.
# Sourced by install-rehearsal.sh. REHEARSAL_SCENARIOS=failure
#
# What a failed update does (scripts/update-rollback.sh):
#   - a failed download changes nothing and the running release keeps serving;
#   - a failure before any migration ran brings the running release back by itself;
#   - a failure after a migration ran keeps the site closed and prints the one command that goes on.
# 0.9.3 already has the host layout of this release, so it takes the same path as later releases.

install_old() {  # label dir: the 0.9.3 installation exactly as its own installer finished
  local label="$1" dir="$2" key
  mkdir -m 700 "$dir"
  tar -C "$dir" -xzf /rehearsal/old.tar.gz
  # The 0.9.3 installer copied its release, ran setup.sh on confirmed answers, then wrote the marker.
  (umask 077; for key in HOSTING_MODEL=1 RUN_FRONTEND=1 SITE_ORIGINS= PLATFORM_DOMAIN= PUBLIC_DOMAIN= TLS_EMAIL= \
      HTTPS_MODE=1 SHAPE=1 STORAGE=1 WEBHOST=localhost MSNAME=Rehearsal\ Space MS_SUBDOMAIN=rehearsal-space \
      SPACEWORKS_EDITION=makerspace MSPROFILE=recommended REQUEST_ACCESS=accounts ADMINUSER=admin \
      ADMINEMAIL=owner@example.org ADMINPASS=Rehearsal-Pass-1234 GEN_PASS=0 GOOGLE_WEB_CLIENT_ID= \
      STRIPE_SECRET_KEY= STRIPE_WEBHOOK_SECRET= STRIPE_DEFAULT_CURRENCY=usd SPACEWORKS_REPOSITORY="$REPO" \
      INSTALL_RUNNER=N S3_ENDPOINT= S3_REGION=us-east-1 PRIVATE_BUCKET=evidence IMAGE_BUCKET=public-images \
      S3_ACCESS_KEY= S3_SECRET_KEY= IMAGE_BASE_URL= PRESIGN_METHOD=post ANSWERS_CONFIRMED=yes; do
    printf '%s=%q\n' "${key%%=*}" "${key#*=}"; done > "$dir/.spaceworks-answers")
  check "$label: $OLD_VERSION installed" logged install-old env SPACEWORKS_OPS_HOST_DIR="/var/lib/sw-$(basename "$dir")/ops" \
    SPACEWORKS_HOST_STATE_DIR="/var/lib/sw-$(basename "$dir")/host" SPACEWORKS_INSTALL_REPOSITORY_PINNED=1 \
    SPACEWORKS_REPOSITORY="$REPO" MAKERSPACE_IMAGE_TAG="$OLD_VERSION" bash -c "cd '$dir' && bash setup.sh" < /dev/null
  rm -f -- "$dir/.spaceworks-answers"; printf '%s\n' "$OLD_VERSION" > "$dir/.spaceworks-version"
}

failed_with() {  # log-name pattern command...: the command fails and its log says why
  local log="$1" pattern="$2"; shift 2
  ! "$@" && grep -Eq -- "$pattern" "$LOGS/$log.log"
}

registry() {  # stop|start
  docker "$1" rehearsal-registry >/dev/null
  [[ "$1" != start ]] || wait_http "http://$REG/v2/"
}

publish_backend() {  # version good|migration|health: what the registry serves under that tag
  local image="$REG/spaceworks-backend" version="$1" broken="$2" step
  case "$broken" in
    good) docker tag "$image:good" "$image:$version" ;;
    migration) step='import pathlib
d = pathlib.Path("/app/apps/audit/migrations")
leaf = sorted(d.glob("0*.py"))[-1].stem
(d / "9999_rehearsal_break.py").write_text("from django.db import migrations\nclass Migration(migrations.Migration):\n    dependencies = [(\"audit\", %r)]\n    operations = [migrations.RunSQL(\"SELECT 1/0\")]\n" % leaf)' ;;
    health) step='import pathlib
for name in ("wsgi.py", "asgi.py"):
    path = pathlib.Path("/app/config", name)
    path.write_text(path.read_text() + "\nraise SystemExit(\"rehearsal: broken web process\")\n")' ;;
  esac
  if [[ "$broken" != good ]]; then
    printf 'FROM %s\nUSER root\nRUN python -c "$(echo %s | base64 -d)"\nUSER app\n' \
      "$image:good" "$(base64 -w0 <<< "$step")" \
      | logged "build-broken-$broken" docker build -t "$image:$version" -
  fi
  logged "push-$broken-$version" docker push "$image:$version"
  docker image rm "$image:$version" >/dev/null  # the update has to pull it
}

old_release_serves() {  # label dir
  check "$1: $OLD_VERSION is still the installed release" version_is "$2" "$OLD_VERSION"
  check "$1: the old containers are untouched" old_image_is_pinned "$2"
  check "$1: the old API still answers" wait_http http://127.0.0.1/api/v1/health/
}

closed_and_names_the_command() {  # label log: after a migration the old release is not started
  check "$1: says the site stays closed" grep -q 'The site stays closed' "$LOGS/$2.log"
  check "$1: the old release is not started" eval "! curl -fsS -o /dev/null http://127.0.0.1/api/v1/health/"
}

printed_command() { sed -n 's/^  \(curl .*sh -s -- --non-interactive\)$/\1/p' "$LOGS/$1.log" | tail -n 1; }

old_release_failures() {  # dir: 0.9.3 -> this release
  local dir="$1" before next
  install_old failure "$dir"
  check 'failure: old API health' eval "old_dirs compose_in '$dir' restart frontend >/dev/null 2>&1; wait_http http://127.0.0.1/api/v1/health/"
  check 'failure: seed a staff grant' old_dirs seed_staff "$dir"
  before="$(old_dirs snapshot "$dir")"

  registry stop
  check '0.9.3 pull: refused and nothing changed' failed_with fail-pull 'Nothing was changed' \
    pipe_install fail-pull "$dir" --non-interactive
  old_release_serves '0.9.3 pull' "$dir"
  registry start

  publish_backend "$NEW_VERSION" migration
  check '0.9.3 migration: fails and names the command' failed_with fail-migration 'continue the update with this one command' \
    pipe_install fail-migration "$dir" --non-interactive
  check '0.9.3 migration: the cause is in the log' grep -q 'division by zero' "$LOGS/fail-migration.log"
  closed_and_names_the_command '0.9.3 migration' fail-migration
  next="$(printed_command fail-migration)"

  publish_backend "$NEW_VERSION" health
  check '0.9.3 health: fails and names the command' failed_with fail-health 'continue the update with this one command' \
    logged fail-health bash -c "$next"
  closed_and_names_the_command '0.9.3 health' fail-health

  publish_backend "$NEW_VERSION" good
  check '0.9.3 retry: the printed command finishes the update' logged retry-old bash -c "$next"
  check "0.9.3 retry: now $NEW_VERSION" version_is "$dir" "$NEW_VERSION"
  check '0.9.3 retry: API health' wait_http http://127.0.0.1/api/v1/health/
  check '0.9.3 retry: data survived' same_data "${before:-null}" "$(snapshot "$dir")"
  check '0.9.3 retry: staff authority survived' staff_kept "$dir"
}

next_release_failures() {  # dir: this release -> the next one
  local dir="$1" rows next spec broken pattern
  spec="/fixture/local:$((NEW_RUN + 1))::/rehearsal/local.modes"
  next="$(python3 "$FIXTURE" version "$spec")"
  kill "$FIXTURE_PID" 2>/dev/null || true; wait "$FIXTURE_PID" 2>/dev/null || true
  start_release_fixture --release "$spec"
  docker pull "$REG/spaceworks-frontend:$NEW_VERSION" >/dev/null
  docker tag "$REG/spaceworks-frontend:$NEW_VERSION" "$REG/spaceworks-frontend:$next"
  logged "push-frontend-$next" docker push "$REG/spaceworks-frontend:$next"
  rows="$(rollback_rows "$dir")"

  publish_backend "$next" good
  registry stop
  check 'next pull: the update stops and says nothing changed' failed_with next-pull 'Nothing was changed' \
    pipe_install next-pull "$dir" --non-interactive
  registry start
  check "next pull: $NEW_VERSION still installed" version_is "$dir" "$NEW_VERSION"
  check 'next pull: API still answers' wait_http http://127.0.0.1/api/v1/health/

  # The next release adds no migration of its own, so neither failure changes the database.
  for broken in migration health; do
    publish_backend "$next" "$broken"
    pattern="Rollback complete: ${NEW_VERSION//./\\.} is healthy"
    check "next $broken: brings the old release back and says so" failed_with "next-$broken" "$pattern" \
      pipe_install "next-$broken" "$dir" --non-interactive
    check "next $broken: $NEW_VERSION still installed" version_is "$dir" "$NEW_VERSION"
    check "next $broken: API answers again" wait_http http://127.0.0.1/api/v1/health/
    check "next $broken: users and grants intact" test "$rows" = "$(rollback_rows "$dir")"
  done

  publish_backend "$next" good
  check 'next retry: the same command updates' pipe_install next-retry "$dir" --non-interactive
  check "next retry: now $next" version_is "$dir" "$next"
  check 'next retry: API health' wait_http http://127.0.0.1/api/v1/health/
  check 'next retry: users and grants intact' test "$rows" = "$(rollback_rows "$dir")"
}

failure_scenario() {
  local dir=/opt/sw-upgrade  # old_dirs reads this installation's host directories
  docker pull "$REG/spaceworks-backend:$NEW_VERSION" >/dev/null
  docker tag "$REG/spaceworks-backend:$NEW_VERSION" "$REG/spaceworks-backend:good"
  docker image rm "$REG/spaceworks-backend:$NEW_VERSION" "$REG/spaceworks-frontend:$NEW_VERSION" >/dev/null
  old_release_failures "$dir"
  next_release_failures "$dir"
  publish_backend "$NEW_VERSION" good  # the registry volume survives the run
  clear_stacks
  rm -rf -- "$dir" /var/lib/sw-sw-upgrade
}
