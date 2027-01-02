"""Two real worker sessions, bounded waits and observable PostgreSQL contention."""
from contextlib import nullcontext
from concurrent.futures import ThreadPoolExecutor as BaseExecutor
from dataclasses import dataclass
from queue import Queue
from threading import Barrier
from time import monotonic, sleep

import pytest
from django.db import close_old_connections, connection, connections, transaction

from apps.hardware_requests.exceptions import workflow_exception_handler


class ThreadPoolExecutor(BaseExecutor):
    """Keep the harness's bounded join without importing an ambiguous conftest."""

    def __exit__(self, exc_type, _exc, _traceback):
        self.shutdown(wait=False, cancel_futures=exc_type is not None)
        deadline = monotonic() + 30
        for worker in self._threads:
            worker.join(timeout=max(0, deadline - monotonic()))
        alive = sorted(worker.name for worker in self._threads if worker.is_alive())
        if alive:
            pytest.fail(f"Connection hygiene failure: test workers did not join within 30s: {alive}",
                        pytrace=False)
        return False


@dataclass(frozen=True)
class Refusal:
    status: int
    code: str


def wait_for_blocked_workers(pids, futures):
    deadline = monotonic() + 3
    while monotonic() < deadline:
        for future in futures:
            if future.done():
                future.result()  # Preserve an unexpected service exception.
                pytest.fail("D03 contender finished before the arbiter lock was released.")
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_stat_clear_snapshot()")
            cursor.execute("SELECT pid FROM pg_stat_activity WHERE pid IN (%s, %s) "
                           "AND wait_event_type = 'Lock'", pids)
            blocked = {row[0] for row in cursor.fetchall()}
        if blocked == set(pids):
            return
        sleep(0.01)
    pytest.fail(f"D03 did not observe both sessions waiting on PostgreSQL locks: {pids}")


def race(command, errors=(), *, contended_row=None):
    if connection.vendor != "postgresql":
        pytest.fail("D03 requires real PostgreSQL; SQLite is not a concurrency proof.")
    gate, ready = Barrier(2), Queue()

    def worker(index):
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")
                cursor.execute("SET statement_timeout = '15s'")
                cursor.execute("SELECT pg_backend_pid()")
                pid = cursor.fetchone()[0]
            ready.put(pid)
            gate.wait(timeout=10)
            try:
                result = command(index)
            except errors as exc:
                response = workflow_exception_handler(exc, {})
                assert response is not None
                result = Refusal(response.status_code, str(response.data["code"]))
            return pid, result
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        # The setup connection holds only an arbiter fence. The two contenders
        # run the unmodified services; both must actually block before release.
        with transaction.atomic() if contended_row else nullcontext():
            if contended_row:
                model, pk = contended_row
                model.objects.select_for_update().get(pk=pk)
            futures = [pool.submit(worker, index) for index in range(2)]
            pids = [ready.get(timeout=10) for _ in range(2)]
            assert len(set(pids)) == 2
            if contended_row:
                wait_for_blocked_workers(pids, futures)
        outcomes = [future.result(timeout=35) for future in futures]
    assert {pid for pid, _ in outcomes} == set(pids)
    return [result for _, result in outcomes]
