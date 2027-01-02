"""Which held gate locks a census request forgives: only the ones an earlier request of the test took. No database."""
from tests.census.gate_guard_census_D13 import request_only, unexplained


def test_only_a_lock_taken_inside_a_request_is_taken_and_noted():
    taken, held, inside = [], set(), []
    acquire = request_only(taken.append, lambda: bool(inside), held)
    acquire(7)  # world building and direct service calls
    assert (taken, held) == ([], set())
    inside.append(True)
    acquire("8")
    assert (taken, held) == (["8"], {8})


def test_every_other_held_lock_still_fails():
    locks = [(7, "ShareLock"), (8, "ShareLock"), (8, "ExclusiveLock"), (0, "ShareLock")]
    assert unexplained(locks, {8}) == [(7, "ShareLock"), (8, "ExclusiveLock"), (0, "ShareLock")]
    assert unexplained(locks, frozenset()) == locks
