#!/usr/bin/env bash
# Publish the GitHub Release of one build, only when every installer asset is attached to it.
# The release stays a draft (invisible to installers and updaters) until then, and is never marked
# "latest" here; promotion does that after the images are verified. Safe to run again after any failure.
# Env: GH_TOKEN, GH_REPO, TAG (v<version>), SHA, TITLE, NOTES, ASSET_DIR.
set -euo pipefail
: "${TAG:?}" "${SHA:?}" "${TITLE:?}" "${NOTES:?}" "${ASSET_DIR:?}"
export TAG
expected=(install.sh "spaceworks-${TAG#v}.tar.gz" release.json SHA256SUMS SHA256SUMS.sig SHA256SUMS.pem)
files=()
for name in "${expected[@]}"; do
  [[ -s "$ASSET_DIR/$name" ]] || { echo "::error::Installer asset $name is missing; nothing was published."; exit 1; }
  files+=("$ASSET_DIR/$name")
done
(cd "$ASSET_DIR" && sha256sum -c SHA256SUMS) || { echo '::error::Installer checksums differ; nothing was published.'; exit 1; }

uploaded() { gh release view "$TAG" --json assets --jq '.assets[] | select(.state == "uploaded") | .name'; }
complete() {
  local names name
  names="$(uploaded)" || return 1
  for name in "${expected[@]}"; do
    grep -Fxq -- "$name" <<< "$names" || return 1
  done
}

# A list that cannot be read stops here: guessing "no release" would create a second draft.
listing="$(gh release list --limit 200 --json tagName,isDraft --jq '.[] | select(.tagName == env.TAG) | .isDraft')"
draft="${listing%%$'\n'*}"
if [[ "$draft" == false ]] && complete; then
  # Replacing the assets of a visible release could leave checksums and files of two builds side by side.
  echo "$TAG is already published with every asset."
  exit 0
fi
if [[ -z "$draft" ]]; then
  gh release create "$TAG" --draft --target "$SHA" --title "$TITLE" --generate-notes --notes "$NOTES"
  draft=true
fi
gh release upload "$TAG" "${files[@]}" --clobber
complete || { echo "::error::$TAG does not hold every installer asset; it was not published."; exit 1; }
if [[ "$draft" == true ]]; then
  gh release edit "$TAG" --draft=false --latest=false
fi
echo "Published $TAG."
