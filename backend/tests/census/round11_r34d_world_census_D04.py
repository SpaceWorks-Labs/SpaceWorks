"""Round 34 lane D: the pieces of a pytest ``settings`` fixture and fixture-body access the census adapters need (no pytest request object exists inside an adapter)."""
from django.test.utils import override_settings


class SettingsShim:
    """``settings.NAME = value`` as ``override_settings``, undone by ``finalize`` (pytest-django's wrapper is not importable here)."""

    def __init__(self):
        object.__setattr__(self, "_active", [])

    def __setattr__(self, name, value):
        override = override_settings(**{name: value})
        override.enable()
        self._active.append(override)

    def finalize(self):
        while self._active:
            self._active.pop().disable()


def raw_fixture(fixture):
    """The undecorated body of a pytest fixture (pytest 8 definition object or the older wrapped function)."""
    getter = getattr(fixture, "_get_wrapped_function", None)
    return getter() if getter else fixture.__pytest_wrapped__.obj
