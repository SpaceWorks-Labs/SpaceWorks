#!/usr/bin/env bash
# Pull the frontend image for every platform and start it far enough to see nginx and the built site.
set -euo pipefail
: "${IMAGE:?}"
# VERIFY_LOCAL_PLATFORM checks an image that was only built (the pull request rehearsal): no registry.
for platform in ${VERIFY_LOCAL_PLATFORM:-linux/amd64 linux/arm64}; do
  [[ -n "${VERIFY_LOCAL_PLATFORM:-}" ]] || docker pull --platform "$platform" "$IMAGE"
  docker run --rm --platform "$platform" --entrypoint sh "$IMAGE" \
    -c 'nginx -v && test -s /usr/share/nginx/html/index.html'
done
