#!/usr/bin/env bash
# Sourced after readiness succeeds. Never discard running or failed jobs.
cleanup_run_once_jobs() {
  local service cid state
  source "${UPDATE_SCRIPT_DIR:-${RESTORE_SCRIPT_DIR:-$ROOT/scripts}}/compose-deployment.sh"
  deployment_services || return $?
  for service in "${RUN_ONCE_SERVICES[@]}"; do
    cid="$("${COMPOSE[@]}" ps -a -q "$service")" || return 1
    [[ -n "$cid" ]] || continue
    state="$(docker inspect --format '{{.State.Status}} {{.State.ExitCode}}' "$cid")" || return 1
    [[ "$state" == 'exited 0' ]] || {
      printf 'Keeping %s for inspection (state: %s).\n' "$service" "$state" >&2
      return 1
    }
    if [[ "$service" == migrate && "${1:-}" == report-migration-repairs ]]; then
      (set -o pipefail; "${COMPOSE[@]}" logs --no-color --no-log-prefix migrate 2>&1 \
        | awk 'match($0, /SpaceWorks pre-1\.0 repair: .*/) { print substr($0, RSTART) }') || return 1
    fi
  done
  "${COMPOSE[@]}" rm -f -s "${RUN_ONCE_SERVICES[@]}"
}

# Called after a failed start. Docker stops a container that needs more memory than it may use with code 137;
# by itself Compose only shows that number.
explain_migration_memory() {
  local container state limit
  container="$("${COMPOSE[@]}" ps -a -q migrate 2>/dev/null)" && [[ -n "$container" ]] || return 0
  state="$(docker inspect --format '{{.State.ExitCode}} {{.State.OOMKilled}}' "$container" 2>/dev/null)" || return 0
  [[ "$state" == '137 '* || "$state" == *' true' ]] || return 0
  limit="$(deployment_value SPACEWORKS_MIGRATION_MEM_LIMIT)" || limit=''
  cat >&2 <<EOF

The database setup was stopped, most likely because it ran out of memory (exit code ${state%% *}).
It may use ${limit:-2048m}. To give it more, set a higher value in $ROOT/.env, for example:
  SPACEWORKS_MIGRATION_MEM_LIMIT=3072m
On a server with less than 4 GB of memory, also add 2 GB of swap space.
Then run the same command again.
EOF
}
