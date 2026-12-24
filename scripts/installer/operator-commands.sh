#!/usr/bin/env bash
# The commands an operator needs later, each ready to copy (decision 2012).
print_operator_commands() {
  local dir="$1" ops="${2:-/var/lib/spaceworks/ops}" quoted
  printf -v quoted '%q' "$dir"
  echo "  Update:       bash $quoted/scripts/update.sh"
  echo "  Roll back:    bash $quoted/scripts/update.sh --rollback"
  echo "  Back up now:  bash $quoted/scripts/backup-now.sh"
  echo "  Locked out:   bash $quoted/scripts/recover-superadmin.sh <username>   (superadmin who lost the authenticator and codes)"
  echo "  Remove:       bash $quoted/scripts/uninstall.sh   (keeps your data unless you purge it)"
  echo "  Settings:     $dir/.env   (apply edits with: bash $quoted/scripts/apply-settings.sh)"
  echo "  Server state: $ops   (update backups are in $dir/backups)"
}
