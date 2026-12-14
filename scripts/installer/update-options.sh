#!/usr/bin/env bash
# Parse updater arguments before dispatching an update or a rollback.
while (($# > 0)); do
  case "$1" in
    --force) ;;
    --rollback) RELEASE_ROLLBACK=1 ;;
    --accept-post-update-loss) ACCEPT_POST_UPDATE_LOSS=1 ;;
    --complete-reconciliation)
      shift; (($# > 0)) && [[ -n "$1" ]] || die '--complete-reconciliation requires a resolution JSON file.'
      RECONCILIATION_FILE="$1"
      ;;
    --version)
      [[ -z "$REQUESTED_VERSION" ]] || die "--version may only be specified once."
      shift; (($# > 0)) || die "--version requires an immutable main release version."
      REQUESTED_VERSION="$1"
      [[ "$REQUESTED_VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+-main\.[0-9]+\.[0-9a-f]{12}$ ]] \
        || die "--version requires X.Y.Z-main.<run>.<12 lowercase hex SHA>."
      ;;
    --modules) MODULE_REQUESTED=1; MODULE_MODE=interactive ;;
    --modules-only) MODULE_REQUESTED=1; MODULE_ONLY=1 ;;
    --no-module-changes) NO_MODULE_CHANGES=1 ;;
    --all-modules) MODULE_REQUESTED=1; MODULE_MODE=all ;;
    --areas=*) MODULE_REQUESTED=1; MODULE_MODE=areas; MODULE_AREAS="${1#*=}" ;;
    --without=*)
      MODULE_REQUESTED=1; MODULE_WITHOUT="${1#*=}"
      [[ "$MODULE_MODE" == all || "$MODULE_MODE" == areas ]] || MODULE_MODE=without
      ;;
    --makerspace)
      shift; (($# > 0)) || die "--makerspace requires a slug."
      MODULE_MAKERSPACE="$1"; MODULE_REQUESTED=1
      ;;
    --all-makerspaces) MODULE_ALL_MAKERSPACES=1; MODULE_REQUESTED=1 ;;
    --confirm-removals) MODULE_CONFIRM_REMOVALS=1 ;;
    --override-lock) UPDATE_LOCK_OVERRIDE=1 ;;
    -h|--help)
      cat <<'EOF'
Usage: scripts/update.sh [--force] [--version <version>] [module options]
  --rollback                restore the verified pre-update backup and pin the previous release
  --accept-post-update-loss explicitly acknowledge post-update access and money changes during rollback
  --complete-reconciliation <file>  submit sealed reconciliation references and replay provider outcomes before restart
  --version <version>       deploy this exact published main release of the configured repository
  --modules                 interactively review current areas (on/partial/off)
  --modules-only            change modules without checking for a release
  --all-modules             enable every area and every supported feature in it; existing settings are kept
  --areas=inventory,machines,...  select exactly these areas (empty = core and always-on only)
  --without=key1,key2       keep current state, or all modules, except these keys
  --makerspace <slug>       target one makerspace
  --all-makerspaces         explicitly target every makerspace
  --confirm-removals        acknowledge retained-data module removals non-interactively
  --no-module-changes       update images only
  --override-lock           clear a verified stale/wedged portable update lock
EOF
      exit 0
      ;;
    *) die "Unknown option: $1" ;;
  esac
  shift
done
if [[ "$RELEASE_ROLLBACK" == 1 ]]; then
  if [[ -n "$RECONCILIATION_FILE" ]]; then
    [[ "${#UPDATE_ARGUMENTS[@]}" == 3 && "${UPDATE_ARGUMENTS[0]}" == --rollback &&
       "${UPDATE_ARGUMENTS[1]}" == --complete-reconciliation ]] \
      || die 'Use --rollback --complete-reconciliation <file> by itself.'
  else
    [[ "${UPDATE_ARGUMENTS[*]}" == --rollback || "${UPDATE_ARGUMENTS[*]}" == "--rollback --accept-post-update-loss" ]] \
      || die 'Use --rollback with no other options, or add --accept-post-update-loss.'
  fi
else
  [[ "$ACCEPT_POST_UPDATE_LOSS" == 0 && -z "$RECONCILIATION_FILE" ]] \
    || die 'Loss acceptance and reconciliation options require --rollback.'
fi
[[ "$MODULE_ALL_MAKERSPACES" == 0 || -z "$MODULE_MAKERSPACE" ]] \
  || die "Use either --makerspace or --all-makerspaces, not both."
[[ "$NO_MODULE_CHANGES" == 0 || "$MODULE_REQUESTED" == 0 ]] \
  || die "--no-module-changes cannot be combined with module-selection options."
[[ "$MODULE_ONLY" == 0 || -z "$REQUESTED_VERSION" ]] \
  || die "--version cannot be combined with --modules-only."
if [[ "$RELEASE_ROLLBACK" == 0 && "$MODULE_REQUESTED" == 0 && "$NO_MODULE_CHANGES" == 0 && -t 0 && -t 1 ]]; then
  MODULE_REQUESTED=1
  MODULE_MODE=interactive
fi
if [[ "$MODULE_MODE" == interactive ]]; then
  [[ "$MODULE_REQUESTED" == 0 || ( -t 0 && -t 1 ) ]] \
    || die "Interactive module selection needs a terminal; use --all-modules/--without or --no-module-changes."
  MODULE_INTERACTIVE="$MODULE_REQUESTED"
fi
command -v docker >/dev/null 2>&1 || die "Docker is not installed."
[[ "$RELEASE_ROLLBACK" == 1 ]] || command -v curl >/dev/null 2>&1 || die "curl is required to check GitHub releases."
