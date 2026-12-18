import io
import json

import pytest

from apps.makerspaces import github_contributions


@pytest.mark.parametrize("total, expected", [(0, 0), (42, 42), (True, None), (1.5, None),
                                             (float("inf"), None), (-1, None), (2**31, None)])
def test_contribution_total_must_fit_the_database_integer(monkeypatch, settings, total, expected):
    settings.GITHUB_API_TOKEN = "unused-test-token"
    body = {"data": {"user": {"contributionsCollection": {"contributionCalendar": {
        "totalContributions": total,
    }}}}}
    monkeypatch.setattr(github_contributions.urllib.request, "urlopen",
                        lambda request, timeout: io.BytesIO(json.dumps(body).encode()))

    assert github_contributions.fetch_total("maker") == expected
