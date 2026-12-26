"""backend-B09-r4 F4: the live stream cap follows the threads the server really starts, in every way it runs."""
import os
from pathlib import Path
from unittest.mock import patch

import yaml
from django.test import SimpleTestCase

from apps.operations import live_slots
from scripts import run_cloud_role

ROOT = Path(__file__).resolve().parents[3]
LIVE = {"SPACEWORKS_DEPLOYMENT_MODE": "managed", "CLOUD_TASK_PROFILE": "redis", "CLOUD_SCHEDULER": "beat",
        "CELERY_BROKER_URL": "redis://r:6379/0", "LIVE_REDIS_URL": "redis://r:6379/1"}


class LiveThreadTests(SimpleTestCase):
    def test_the_cloud_launcher_passes_its_thread_count_to_the_process(self):
        for chosen, expected in ((None, 16), ("8", 8)):
            environ = dict(LIVE, **({"LIVE_THREADS": chosen} if chosen else {}))
            with patch.dict(os.environ, environ, clear=True), patch.object(os, "execvp") as execvp:
                self.assertEqual(run_cloud_role.main(["live"]), None)
                command = execvp.call_args.args[1]
                self.assertEqual(int(command[command.index("--threads") + 1]), expected)
                self.assertEqual(live_slots._process_cap(), expected - live_slots.SPARE_THREADS - live_slots.download_threads())

    def test_a_sync_web_server_admits_no_stream(self):
        """backend-B09-r5 F3: web and live share the environment, but web has one sync thread per worker."""
        for chosen in (None, "32"):
            environ = dict(LIVE, **({"LIVE_THREADS": chosen} if chosen else {}))
            with patch.dict(os.environ, environ, clear=True), patch.object(os, "execvp") as execvp:
                self.assertEqual(run_cloud_role.main(["web"]), None)
                self.assertIn("sync", execvp.call_args.args[1])
                self.assertEqual(live_slots._process_cap(), 0)

    def test_too_few_threads_keep_them_all_for_health_checks(self):
        with patch.dict(os.environ, {"LIVE_THREADS": "2"}):
            self.assertEqual(live_slots._process_cap(), 0)

    def test_the_chart_starts_the_number_it_tells_the_process(self):
        chart = ROOT / "charts" / "spaceworks"
        template = (chart / "templates" / "deployment.yaml").read_text(encoding="utf-8")
        self.assertIn("--threads, {{ $root.Values.liveThreads | quote }}", template)
        self.assertIn("name: LIVE_THREADS, value: {{ $root.Values.liveThreads | quote }}", template)
        self.assertGreater(yaml.safe_load((chart / "values.yaml").read_text(encoding="utf-8"))["liveThreads"],
                           live_slots.SPARE_THREADS)

    def test_each_compose_file_starts_the_number_the_process_reads(self):
        for name in ("docker-compose.yml", "docker-compose.prod.yml", "docker-compose.cloud.yml"):
            live = yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))["services"]["live"]
            threads = live["command"][live["command"].index("--threads") + 1]
            # Unset in the service means the process default (32).
            told = (live.get("environment") or {}).get("LIVE_THREADS", "32")
            default = lambda value: value.removeprefix("${LIVE_THREADS:-").removesuffix("}")
            self.assertEqual(default(str(threads)), default(str(told)), name)
