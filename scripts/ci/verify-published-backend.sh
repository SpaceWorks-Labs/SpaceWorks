#!/usr/bin/env bash
set -euo pipefail
docker buildx imagetools inspect "$IMAGE" --raw > image-index.json
python3 - <<'PY'
import json
index = json.load(open('image-index.json'))
platforms = {(item['platform']['os'], item['platform']['architecture'])
             for item in index.get('manifests', []) if 'platform' in item}
assert {('linux', 'amd64'), ('linux', 'arm64')} <= platforms
PY
for platform in linux/amd64 linux/arm64; do
docker pull --platform "$platform" "$IMAGE"
docker run --rm --platform "$platform" --entrypoint python "$IMAGE" -c '
import json, os, shutil
from pathlib import Path
import django, rest_framework, anymail, psycopg2, celery, reportlab, PIL
assert Path("/app/SPACEWORKS_IMAGE_PROFILE").read_text().strip() == "full"
assert json.loads(Path("/app/BUILD_INFO.json").read_text())["image_profile"] == "full"
assert Path("/app/staticfiles/staticfiles.json").is_file()
assert os.getuid() == 10001
assert shutil.which("ffprobe") and shutil.which("pg_dump")
for major in (16, 17):
    assert Path(f"/usr/lib/postgresql/{major}/bin/pg_dump").is_file()
# Managed full/free run from this same image, so its cloud tooling must be present.
assert Path("/app/scripts/cloud_setup/secret_files.py").is_file()
assert Path("/app/scripts/init-cloud-environment.py").is_file()
assert Path("/app/deploy/cloud").is_dir()
'
done
