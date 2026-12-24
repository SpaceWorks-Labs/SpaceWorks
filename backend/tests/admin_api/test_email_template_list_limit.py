"""PostgreSQL: the template list answers when it has no time left to check a stored text (B13-r3 F2)."""
import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.accounts.models import User
from apps.admin_api import views_email_templates_common
from apps.integrations.models import EmailTemplate
from tests.return_helpers import authenticated_client, make_space, make_user

pytestmark = pytest.mark.django_db


def test_with_no_time_left_an_unchecked_row_is_listed_as_unknown(monkeypatch):
    cache.clear()
    space = make_space("template-list-limit")
    root = make_user("template-list-root", role=User.Role.SUPERADMIN, access_status=User.AccessStatus.ACTIVE)
    client = authenticated_client(root)
    url = reverse("admin-email-templates", kwargs={"makerspace_id": space.pk})
    listed = client.get(url).data
    first = listed[0]
    EmailTemplate.objects.create(makerspace=space, stream=first["stream"], audience=first["audience"],
                                 key=first["key"], subject="Unchecked {{ name }}", text_body="t", html_body="")
    monkeypatch.setattr(views_email_templates_common, "LIST_CHECK_SECONDS", 0)

    response = client.get(url)

    assert response.status_code == 200
    row = next(row for row in response.data
               if (row["stream"], row["audience"], row["key"]) == (first["stream"], first["audience"], first["key"]))
    assert row["problem"] is None
