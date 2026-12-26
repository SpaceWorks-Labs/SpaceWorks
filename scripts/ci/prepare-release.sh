#!/usr/bin/env bash
set -euo pipefail

base="$(tr -d '[:space:]' < VERSION)"
if ! [[ "$base" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "::error file=VERSION::VERSION must be a semantic version like 1.0.0 (got '$base')"
  exit 1
fi

series="${base%.*}"
short_sha="${GITHUB_SHA:0:12}"
registry_owner="$(printf '%s' "${GITHUB_REPOSITORY_OWNER}" | tr '[:upper:]' '[:lower:]')"
version="${base}-main.${GITHUB_RUN_NUMBER}.${short_sha}"

# A push to main must have changed VERSION (enforced below), so every push cuts a
# release; a manual run (workflow_dispatch) re-runs the current VERSION.
release=false
if [[ "${GITHUB_EVENT_NAME}" == "workflow_dispatch" ]]; then
  release=true
else
  before="$BEFORE"
  previous=""
  if [[ ! "$before" =~ ^0+$ ]]; then
    if ! previous="$(
      gh api "repos/${GITHUB_REPOSITORY}/contents/VERSION?ref=${before}" \
        --jq '.content // empty' 2>/dev/null | base64 -d | tr -d '[:space:]'
    )" || [[ -z "$previous" ]]; then
      echo "::error file=VERSION::Could not read VERSION at ${before}. Retry the workflow once the previous revision is available."
      exit 1
    fi
  fi
  if [[ "$previous" == "$base" ]]; then
    echo "::error file=VERSION::VERSION is still ${base}, the same as the previous main commit. Every push to main must bump VERSION (strictly higher semver) - see docs/project/release-process.md. Use workflow_dispatch to re-run an existing version."
    exit 1
  fi
  release=true
fi

# A release for this VERSION must not already exist (a manual re-run of the
# same version via workflow_dispatch is the one deliberate exception).
if [[ "${GITHUB_EVENT_NAME}" != "workflow_dispatch" ]]; then
  existing="$(gh api --paginate "repos/${GITHUB_REPOSITORY}/git/matching-refs/tags/v${base}" --jq '.[].ref' 2>/dev/null || true)"
  # "Re-run all jobs" of this run finds its own tag; that is not a second release of this VERSION.
  others="$(grep -Fxv -- "refs/tags/v${version}" <<<"$existing" || true)"
  if grep -Eq "^refs/tags/v${base//./\.}(-main\..*)?$" <<<"$others"; then
    echo "::error file=VERSION::A release/tag for ${base} already exists. Bump VERSION to a new version - see docs/project/release-process.md."
    exit 1
  fi
fi

# A published version is never built again: servers already pull its images, and a rebuild takes new OS
# packages. A half-made release is still a draft and may be completed by building again.
if ! published="$(gh release list --repo "$GITHUB_REPOSITORY" --limit 200 --json tagName,isDraft \
    --jq ".[] | select(.tagName == \"v${version}\") | .isDraft")"; then
  echo "::error::Could not read the releases, so it is unknown whether v${version} is already public. Run again."
  exit 1
fi
if [[ "$published" == false ]]; then
  echo "::error::v${version} is already published and its images are not rebuilt. If a later step failed, use \"Re-run failed jobs\"; for new images, start a new run."
  exit 1
fi

echo "release=$release" >> "$GITHUB_OUTPUT"
echo "base=$base" >> "$GITHUB_OUTPUT"
echo "version=$version" >> "$GITHUB_OUTPUT"
echo "tag=v$version" >> "$GITHUB_OUTPUT"
echo "series=$series" >> "$GITHUB_OUTPUT"
echo "short_sha=$short_sha" >> "$GITHUB_OUTPUT"
echo "registry_owner=$registry_owner" >> "$GITHUB_OUTPUT"
echo "Preparing $version"
