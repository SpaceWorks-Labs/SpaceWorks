#!/usr/bin/env bash
# Retire former automatic-update triggers on upgraded hosts, preserving other jobs:
# the weekly polling cron (<= 0.9.0) and the 0.9.1 deploy-webhook trigger (a systemd
# path/service pair, or a one-minute cron on hosts without systemd). Deploys now come
# only from the self-hosted runner's release job or a manual update.sh run.
retire_installer_cron() (
  umask 077
  local backup filtered='' line command tagged=0 keep=0 removed=()
  local fields='^[[:blank:]]*([0-9*/,\-]+[[:blank:]]+){5}'
  backup="$(mktemp "$ROOT/.spaceworks-crontab.XXXXXX")" || return
  trap 'rm -f -- "$filtered"; if [[ "$keep" == 0 ]]; then rm -f -- "$backup"; fi' EXIT
  if ! crontab -l > "$backup" 2>/dev/null; then return 0; fi
  filtered="$(mktemp "$ROOT/.spaceworks-crontab-filtered.XXXXXX")" || return
  while IFS= read -r line || [[ -n "$line" ]]; do
    if [[ "$line" == '# Space Works automatic production update' ]]; then
      removed+=("$line")
      tagged=1
      continue
    fi
    if [[ "$tagged" == 1 ]]; then
      tagged=0
      command=
      if [[ "$line" =~ $fields ]]; then read -r _ _ _ _ _ command <<<"$line"; fi
      case "$command" in
        "$ROOT/scripts/update.sh"|"bash $ROOT/scripts/update.sh"|"$ROOT/scripts/deploy-from-request.sh"|"bash $ROOT/scripts/deploy-from-request.sh")
          removed+=("$line")
          continue ;;
      esac
    fi
    printf '%s\n' "$line" >> "$filtered" || return
  done < "$backup"
  if ((${#removed[@]})); then
    keep=1
    say "Saved the previous crontab at $backup."
    crontab - < "$filtered" || return
    for line in "${removed[@]}"; do say "Removed retired crontab line: $line"; done
  fi
)

retire_update_polling() {
  local unit_dir privileged=()
  if command -v crontab >/dev/null 2>&1; then retire_installer_cron || return; fi
  unit_dir="${SPACEWORKS_SYSTEMD_DIR:-/etc/systemd/system}"
  [[ -e "$unit_dir/spaceworks-deploy.path" || -e "$unit_dir/spaceworks-deploy.service" ]] || return 0
  command -v systemctl >/dev/null 2>&1 || return 0
  [[ "$(id -u)" == 0 ]] || privileged=(sudo -n)
  if ((${#privileged[@]})) && ! sudo -n true 2>/dev/null; then
    warn "The retired deploy-webhook units are still installed. Remove them with: sudo systemctl disable --now spaceworks-deploy.path spaceworks-deploy.service && sudo rm $unit_dir/spaceworks-deploy.path $unit_dir/spaceworks-deploy.service && sudo systemctl daemon-reload"
    return 0
  fi
  ${privileged[@]+"${privileged[@]}"} systemctl disable --now spaceworks-deploy.path spaceworks-deploy.service >/dev/null 2>&1 || true
  ${privileged[@]+"${privileged[@]}"} rm -f "$unit_dir/spaceworks-deploy.path" "$unit_dir/spaceworks-deploy.service"
  ${privileged[@]+"${privileged[@]}"} systemctl daemon-reload >/dev/null 2>&1 || true
  say "Retired the former deploy-webhook trigger; deploys now come from the GitHub Actions runner."
}
