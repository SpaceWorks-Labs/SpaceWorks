"""Independent UTC oracles for New York local calendar boundary days."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from types import SimpleNamespace


def instant(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@dataclass(frozen=True)
class Scenario:
    name: str
    day: str
    start: str
    end: str
    at: str
    next_month: str
    rolling_month: str
    rolling_year: str

    @property
    def date(self):
        return date.fromisoformat(self.day)

    @property
    def now(self):
        return instant(self.at)

    @property
    def bounds(self):
        return instant(self.start), instant(self.end)

    def space(self, *, hours=False):
        return SimpleNamespace(pk=123, timezone="America/New_York",
                               financial_year_start_month=4,
                               opening_hours={"exceptions": {self.day: [{"start": "00:00", "end": "24:00"}]}}
                               if hours else {})


SCENARIOS = (
    Scenario("spring", "2024-03-10", "2024-03-10T05:00Z", "2024-03-11T04:00Z",
             "2024-03-11T03:30Z", "2024-04-01T12:00Z", "2024-04-10T04:00Z", "2025-03-10T04:00Z"),
    Scenario("fall", "2024-11-03", "2024-11-03T04:00Z", "2024-11-04T05:00Z",
             "2024-11-04T04:30Z", "2024-12-01T13:00Z", "2024-12-03T05:00Z", "2025-11-03T05:00Z"),
    Scenario("month_end", "2024-01-31", "2024-01-31T05:00Z", "2024-02-01T05:00Z",
             "2024-02-01T04:30Z", "2024-02-01T13:00Z", "2024-02-29T05:00Z", "2025-01-31T05:00Z"),
    Scenario("leap_end", "2024-02-29", "2024-02-29T05:00Z", "2024-03-01T05:00Z",
             "2024-03-01T04:30Z", "2024-03-01T13:00Z", "2024-03-29T04:00Z", "2025-02-28T05:00Z"),
    Scenario("year_end", "2024-12-31", "2024-12-31T05:00Z", "2025-01-01T05:00Z",
             "2025-01-01T04:30Z", "2025-01-01T13:00Z", "2025-01-31T05:00Z", "2025-12-31T05:00Z"),
)
EDGE = timedelta(microseconds=1)


def key(module, name):
    return "apps/" + module.replace(".", "/") + ".py::" + name
