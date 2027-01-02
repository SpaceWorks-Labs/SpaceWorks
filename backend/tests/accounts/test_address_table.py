"""Decision 2334: one table says what an address on a row means, and nothing that holds one is left out (no database)."""
import re
from pathlib import Path
from types import SimpleNamespace as Row

import pytest
from django.apps import apps

from apps.accounts import account_purge_scrub as purge, address_records as records
from apps.accounts.address_table import ADDRESS_ONLY, ELSEWHERE, NOT_BY_ADDRESS
from apps.accounts.erasure_catalog import ELSEWHERE as ERASED_ELSEWHERE, KEPT, SCRUBBED
from apps.data_export.datasets import DATASET_SPECS
from apps.data_export.subject_selectors import SUBJECT_PATHS

APPS = Path(__file__).resolve().parents[2] / "apps"
ADDRESS = re.compile(r"mail|(^|_)reply_to$|^contact$")
#: Keyed fingerprints, counts, wording and provider settings: no address can be read from them.
NO_ADDRESS = re.compile(r"_(digest|hmac|hash|fingerprint|format|provider|config|cap|count|subject|body|name)$")
TEXT = {"CharField", "TextField", "EmailField", "JSONField"}


def holding_an_address():
    return {model._meta.label for model in apps.get_models(include_auto_created=True)
            if model.__module__.startswith("apps.") and any(
                not field.is_relation and field.get_internal_type() in TEXT and ADDRESS.search(field.name)
                and not NO_ADDRESS.search(field.name) for field in model._meta.concrete_fields)}


def undecided(found):
    return sorted(found - set(ADDRESS_ONLY) - set(ELSEWHERE) - set(NOT_BY_ADDRESS))


def test_every_model_that_holds_an_address_has_a_line():
    assert undecided(holding_an_address()) == [], "add the model to apps/accounts/address_table.py"


def test_the_guard_notices_a_new_model():
    assert undecided(holding_an_address() | {"sample.Waitlist"}) == ["sample.Waitlist"]


def test_no_model_has_two_lines_or_one_for_nothing():
    lists = [set(ADDRESS_ONLY), set(ELSEWHERE), set(NOT_BY_ADDRESS)]
    assert sum(map(len, lists)) == len(set().union(*lists))
    assert set().union(*lists) - holding_an_address() == set()


def test_the_code_named_for_the_rest_exists():
    for where in ELSEWHERE.values():
        path, function = where.split()
        assert f"def {function}(" in (APPS / path).read_text(encoding="utf-8"), where


@pytest.mark.parametrize("label", ADDRESS_ONLY)
def test_a_line_fits_its_model_and_the_same_rows_are_exported_and_erased(label):
    kind, model = ADDRESS_ONLY[label], apps.get_model(label)
    here = model
    for step in kind.account.split("__"):
        here = here._meta.get_field(step).related_model
    assert here._meta.label == "accounts.User"
    for column in (kind.address, "created_at", kind.space.split("__")[0]):
        model._meta.get_field(column)
    assert kind.account in SUBJECT_PATHS[label]
    assert DATASET_SPECS[label][1].any_paths[0] == kind.space
    assert label in (SCRUBBED.keys() | ERASED_ELSEWHERE.keys() if kind.count else KEPT.keys())
    str(records._names_nobody(kind) and model._default_manager.filter(records._names_nobody(kind)).query)


class Rows(list):
    """The part of a queryset the purge uses."""

    def filter(self, *args, **kwargs):
        return self

    order_by = filter


def _row(**values):
    row = Row(**values, saved=None)
    row.save = lambda update_fields: setattr(row, "saved", set(update_fields))
    return row


def _registration(**extra):
    return _row(pk=7, name="Ada", email="ada@x.test", phone="1", custom_answers={"diet": "none"}, **extra)


def test_the_purge_blanks_places_bookings_jobs_and_loans_made_without_signing_in(monkeypatch):
    rows = {
        "events.EventRegistration": _registration(),
        "bookings.Booking": _registration(note="Private"),
        "machines.MachineServiceRequest": _row(pk=7, requester_name="Ada", contact_email="ada@x.test", contact_phone="1",
                                              collected_by_name="Ada"),
        "hardware_requests.HardwareRequest": _row(pk=7, requester_id=99, requester_username="ada", requester_name="Ada",
                                                  requester_contact_email="ada@x.test", requester_contact_phone="1",
                                                  anonymous_payload_fingerprint="made-of-the-address"),
    }
    asked = {}

    def owned(label, owner, typed, makerspace_id, space="makerspace"):
        asked[label] = typed.get(label)
        return Rows([rows[label]] if typed.get(label) else [])

    monkeypatch.setattr(purge, "_owned", owned)
    monkeypatch.setattr(records, "pks_to_erase", lambda own, space: {label: {7} for label in rows})
    monkeypatch.setattr("apps.integrations.messaging.purge.purge_user", lambda *a: None)
    for step in ("_profiles", "_import_jobs"):
        monkeypatch.setattr(purge, step, lambda *a: None)

    class Done(Exception):
        pass

    def stop(label, **filters):
        raise Done  # everything this test is about has run

    monkeypatch.setattr(purge, "_rows", stop)
    with pytest.raises(Done):
        purge.scrub_tenant(Row(pk=1), 1, username="deleted-1", own="ada@x.test")
    assert asked == {label: {7} for label in rows}
    for label in ("events.EventRegistration", "bookings.Booking"):
        row = rows[label]
        assert (row.name, row.email, row.custom_answers) == ("Deleted member", "deleted+7@invalid.invalid", None)
    assert rows["bookings.Booking"].note == ""
    job, loan = rows["machines.MachineServiceRequest"], rows["hardware_requests.HardwareRequest"]
    assert (job.requester_name, job.contact_email, job.contact_phone) == ("", "", "")
    assert (loan.requester_contact_email, loan.requester_contact_phone, loan.anonymous_payload_fingerprint) == ("", "", "")
    assert (loan.requester_username, loan.requester_name) == ("", "Deleted member")  # never tied to the account now


def test_a_loan_still_out_blocks_and_is_left_alone_by_the_purge(monkeypatch):
    loans = [Row(pk=pk, makerspace_id=5, requester_contact_verified=True) for pk in (1, 2)]
    monkeypatch.setattr(records, "OwnAddresses", lambda user: "ada@x.test")
    monkeypatch.setattr(records, "address_rows", lambda label, own, space=None, *, erasing=False:
                        loans[1:] if erasing else loans)
    assert records.unfinished_loans(Row(pk=1)) == {5: 1}
    assert records.address_pks("hardware_requests.HardwareRequest", "ada@x.test", 5, erasing=True) == {2}


def test_what_hangs_off_a_record_goes_with_it():
    assert set(records._hangs_off("events.EventCheckInEvent")) == {("events.EventRegistration", "registration")}
    assert set(records._hangs_off("events.EventIdCard")) == {("events.EventRegistration", "registration")}
    assert ("hardware_requests.HardwareRequest", "request_item__request") in set(
        records._hangs_off("hardware_requests.HardwareRequestItemAsset"))
    assert set(records._hangs_off("shop.ShopOrderLine")) == {("shop.ShopOrder", "order")}
    assert set(records._hangs_off("makerspaces.GuestPass")) == set()


def test_the_export_asks_with_the_addresses_it_was_given(monkeypatch):
    """The archive reads one person's addresses once and hands them to every kind."""
    from types import SimpleNamespace

    from apps.data_export import subject_selectors as selectors
    from apps.payments.models import Donation
    asked, person, addresses = [], SimpleNamespace(pk=1), object()
    monkeypatch.setattr(selectors, "actor_ids_for", lambda user: [1])
    monkeypatch.setattr(selectors, "address_pks", lambda label, own, space: asked.append((label, own, space)) or {7})
    monkeypatch.setattr(selectors.rbac, "scope_by_makerspace", lambda queryset, *_rest, **kwargs: queryset)
    query = selectors.subject_query(Donation, person, 5, addresses=addresses)
    assert asked == [("payments.Donation", addresses, 5)] and "IN (7)" in str(query.query)
    selectors.subject_query(Donation, person, 5)
    assert isinstance(asked[1][1], selectors.OwnAddresses)
