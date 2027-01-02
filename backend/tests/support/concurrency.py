"""Bounded worker cleanup, independent of pytest's conftest module names."""
from concurrent.futures import ThreadPoolExecutor
from time import monotonic

import pytest


class _BoundedThreadPoolExecutor(ThreadPoolExecutor):
    """Test workers must join within one deadline, including on assertion failure.

    Future.result(timeout=...) alone still lets __exit__ wait forever. Python's
    executor has no public timed join; inspect its worker set only in this harness.
    """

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
