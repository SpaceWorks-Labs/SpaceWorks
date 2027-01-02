"""backend-B22 r5 F2: an account name cannot make somebody else's action fail."""
import pytest

from apps.accounts.models import User
from apps.accounts.serializers_registration import MemberSignUpSerializer
from apps.accounts.serializers_self_service import AccountProfileSerializer
from apps.admin_api.views_walk_in import WalkInMemberCreateSerializer
from apps.encryption.look_alikes import settle_typed
from apps.hardware_requests.models import HardwareRequest

BAD = "pii:gcm:v1:1:hello"
NAMES = ("first_name", "last_name", "phone", "display_name")  # in column order, as from_db reads them


@pytest.mark.parametrize("text", [BAD, f"  {BAD}"])
def test_the_forms_refuse_it_and_say_what_to_change(text):
    signup = {"email": "a@example.test", "password": "x"}
    for form, name, rest in (
        *((AccountProfileSerializer, name, {}) for name in NAMES),
        *((MemberSignUpSerializer, name, signup) for name in ("display_name", "phone")),
        *((WalkInMemberCreateSerializer, name, {}) for name in ("display_name", "phone")),
    ):
        data = form(data={"display_name": "Asha", **rest, name: text}, partial=form is AccountProfileSerializer)
        assert not data.is_valid() and [item.code for item in data.errors[name]] == ["reserved_text"], (form, name)
        assert "hello" not in str(data.errors) and "Text cannot start with" in str(data.errors)


@pytest.mark.parametrize("name", NAMES)
def test_an_old_account_is_read_with_text_every_record_accepts(name):
    account = User.from_db("default", ["id", *NAMES], [7, *(BAD if item == name else "" for item in NAMES)])
    copied = getattr(account, name)
    assert copied == f"'{BAD}"
    for value in (copied, copied.strip(), account.get_full_name()):  # copies often strip
        settle_typed(HardwareRequest(requester_name=value))  # raised ReservedText before
    assert User.from_db("default", ["id", name], [7, "Asha"]).__dict__[name] == "Asha"
    other = next(item for item in NAMES if item != name)
    assert other in User.from_db("default", ["id", name], [7, BAD]).get_deferred_fields()


def test_a_name_from_a_sign_in_provider_is_saved_without_the_beginning(monkeypatch):
    from contextlib import nullcontext

    from django.contrib.auth.models import AbstractUser

    from apps.accounts import models_user

    monkeypatch.setattr(models_user, "guard_account_identity", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(models_user.transaction, "atomic", nullcontext)
    monkeypatch.setattr(AbstractUser, "save", lambda self, **_kwargs: None)
    account = User(username="provider-1", display_name="pii:gcm:v1:" + "x" * 189)
    account.save()
    assert account.display_name.startswith("'pii:") and len(account.display_name) == 200


@pytest.mark.django_db
def test_staff_hand_something_to_a_person_with_an_old_name():
    """The direct handout copies the account name into the request. Needs PostgreSQL."""
    from apps.makerspaces.models import Makerspace

    person = User.objects.create_user(username="old-name")
    User.objects.filter(pk=person.pk).update(display_name=BAD)
    row = HardwareRequest.objects.create(
        makerspace=Makerspace.objects.create(name="Old", slug="old-name"), requester=person,
        requester_username="old-name", requester_name=User.objects.get(pk=person.pk).display_name,
        requester_contact_email="old@example.test", requester_contact_phone="1", requested_for="drill")
    assert HardwareRequest.objects.get(pk=row.pk).requester_name == f"'{BAD}"
