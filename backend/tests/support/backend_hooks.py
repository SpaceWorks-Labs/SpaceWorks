"""The backend root conftest as the running pytest session registered it.

A bare `import conftest` returns whichever conftest pytest first put under that module name, so on a CI shard it
can resolve to another directory's conftest (tests/census/conftest.py was seen). Take the registered plugin by path.
"""
from pathlib import Path

ROOT_CONFTEST = Path(__file__).resolve().parents[2] / "conftest.py"


def backend_hooks(config):
    return next(plugin for plugin in config.pluginmanager.get_plugins()
                if getattr(plugin, "__file__", None) and Path(plugin.__file__).resolve() == ROOT_CONFTEST)
