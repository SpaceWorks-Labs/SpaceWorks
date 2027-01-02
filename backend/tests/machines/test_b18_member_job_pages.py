"""backend-B18 F12: the member's job list is paged, not cut off at 100."""
import pytest
from django.urls import reverse

from tests.machines.eta_helpers import job, owner, world
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def test_member_jobs_page_past_one_hundred_and_stay_a_list_without_page():
    w = world("b18-pages")
    member = owner("b18-pages-m")
    for index in range(26):
        job(w, f"Job {index}", member=member)
    client = authenticated_client(member)
    paged = client.get(reverse("member-machine-jobs"), {"page": 2}).json()
    assert paged["count"] == 26 and len(paged["results"]) == 2
    assert len(client.get(reverse("member-machine-jobs")).json()) == 26
