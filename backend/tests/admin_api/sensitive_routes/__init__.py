"""One row per staff route that returns money, personal details or a stored file; one file per app.

A row is `"route": ("what it returns | checks it reaches", "why that is enough")`. `permission` means only the
role permission. `unit` and `window` mean one of the walk's exact check functions is reached; whether it is
applied to this route's data is not readable statically, so a new claim also wants a behaviour test.

A row may stand without a reason only while its line is in `_baseline.py` (the rows recorded before reasons were
required, read statically and not reviewed one by one). Never add to the baseline: write the reason.
"""
import pkgutil
from importlib import import_module


def rows():
    """{route: (decision, reason or "")} over every file of this package."""
    found = {}
    for info in pkgutil.iter_modules(__path__):
        if info.name.startswith("_"):
            continue
        for key, value in import_module(f"{__name__}.{info.name}").ROWS.items():
            assert key.split(".")[0] == info.name, f"{key} belongs in {key.split('.')[0]}.py"
            found[key] = (value, "") if isinstance(value, str) else value
    return found
