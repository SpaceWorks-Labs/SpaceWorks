"""The hourly deletion of files a restore left behind, without a database: one bad restore never stops the others."""

import contextlib
from types import SimpleNamespace

from apps.backup import space_restore_leftovers as leftovers


class _Waiting(list):
    exclude = filter = order_by = lambda self, *_args, **_kwargs: self


def test_a_restore_that_fails_goes_last_and_the_next_one_is_done(monkeypatch):
    done, last, logged = [], [], []
    rows = _Waiting(SimpleNamespace(pk=pk, save=lambda update_fields: None) for pk in (1, 2, 3))

    class Manager(_Waiting):
        filter = lambda self, *_args, pk=None, **_kwargs: (  # noqa: E731
            self if pk is None else SimpleNamespace(update=lambda **values: last.append((pk, list(values)))))

    def delete(op, *_rest):
        if op.pk == 1:
            raise RuntimeError("a damaged list")
        done.append(op.pk)
        return {}

    monkeypatch.setattr(leftovers.Op, "objects", Manager(rows))
    monkeypatch.setattr(leftovers.DeploymentRecoveryState, "load",
                        lambda: SimpleNamespace(mode="normal", active_restore_id=None))
    monkeypatch.setattr(leftovers, "delete_files_of_removed_rows", delete)
    monkeypatch.setattr(leftovers, "Exists", lambda _rows: True)  # a stand-in manager is no query
    monkeypatch.setattr(leftovers.transaction, "atomic", contextlib.nullcontext)
    monkeypatch.setattr(leftovers.logger, "exception", lambda name, extra: logged.append((name, extra["restore_id"])))
    leftovers.delete_what_was_left()
    assert done == [2]  # one a tick, and not the one that fails for ever
    assert last == [(1, ["updated_at"])] and logged == [("space_restore_left_files_failed", "1")]
