"""REVIEW-960 F7-F10 (and the F1/F2 sweep): each test fails against the code before REVIEWFIX-960."""
import json
import threading
from contextlib import nullcontext
from datetime import timedelta
from unittest.mock import Mock

import pytest
import stripe
from django.core.cache import cache
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.makerspaces import member_card_services, member_card_storage
from apps.makerspaces import membership_answer_audit as answer_audit
from apps.makerspaces import membership_join_fields as join_fields
from apps.makerspaces import membership_renewal_conditions as conditions
from apps.makerspaces import public_page_live_counts as live
from apps.makerspaces.membership_plan_services import create_term
from apps.makerspaces.models import MemberCard, MembershipRequest
from tests.makerspaces.test_renewal_conditions_960 import END, admitted
from tests.groupings.test_groupings_scope import World
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


# --- F7 ---------------------------------------------------------------------------------------------------------

def sdk_session(values):
    """A real SDK object: it has no dict methods."""
    return stripe.checkout.Session.construct_from(values, "sk_test_unused")


def test_renewal_photo_is_refused_when_the_plan_does_not_ask_for_one():
    space, _, applicant, plan, membership, _ = admitted("rev960-nophoto", renewal_reask_answers=True, auto_renew=True)
    create_term(None, membership, plan, starts_at=END - timedelta(days=10))
    with pytest.raises(ValidationError) as caught:
        conditions.confirm_renewal(applicant, membership, answers={"why": "x"},
                                   photo={"object_key": "k", "content_type": "image/png", "consent": True})
    assert "photo" in caught.value.detail


def test_renewal_photo_replaces_the_card_photo_and_is_marked_applied(monkeypatch):
    space, manager, applicant, plan, membership, _ = admitted("rev960-photo", renewal_reask_photo=True, auto_renew=True)
    create_term(None, membership, plan, starts_at=END - timedelta(days=10))
    card = member_card_services.issue_card(manager, membership)
    key = f"member-cards/{space.pk}/rev960photo"
    monkeypatch.setattr(join_fields, "_photo", lambda s, raw, size=None: {"object_key": key, "content_type": "image/png"})
    monkeypatch.setattr(join_fields, "photo_size", lambda space_id, raw: 3)  # read from storage before any lock
    finalized = []
    # The storage work runs first and on its own, outside every row lock; finalize takes what it prepared.
    monkeypatch.setattr(member_card_storage, "photo_upload", lambda card, **kw: nullcontext(b"png"))
    monkeypatch.setattr(member_card_storage, "finalize_photo", lambda actor, card, **kw: finalized.append((card.pk, kw)))
    conditions.confirm_renewal(applicant, membership, photo={"object_key": key})
    assert finalized and finalized[0][0] == card.pk and finalized[0][1]["object_key"] == key
    assert finalized[0][1]["prepared"] == b"png"
    row = MembershipRequest.objects.filter(user=applicant, state="active").latest("pk")
    assert join_fields.stored(row)["photo"]["applied"] is True
    assert MemberCard.objects.get(pk=card.pk)  # untouched row (finalize is faked)


# --- F8 ---------------------------------------------------------------------------------------------------------

def test_answer_audit_notices_a_changed_value_on_an_entry_without_an_id():
    old = json.dumps({"answers": [{"value": "A"}]})
    new = json.dumps({"answers": [{"value": "B"}]})
    assert answer_audit.changed_keys(old, new) == ["#0"]


def test_account_purge_audits_the_erasure_of_application_answers():
    from apps.accounts.account_purge_scrub import scrub_tenant
    space, _, applicant, _, _, _ = admitted("rev960-purge")
    with transaction.atomic():  # every caller scrubs inside its own transaction
        scrub_tenant(applicant, space.pk, username="gone")
    entry = AuditLog.objects.get(action="membership.answers_changed", meta__via="account_purge")
    assert entry.meta["changed_keys"] == ["why"] and "Build a robot" not in json.dumps(entry.meta)


def test_join_fields_save_records_the_acting_member():
    space, _, applicant, _, membership, _ = admitted("rev960-actor")
    row = MembershipRequest.objects.filter(user=applicant, state="active").latest("pk")
    join_fields._save(row, {"phone": "+911"}, actor=applicant)
    entry = AuditLog.objects.filter(action="membership.answers_changed", meta__via="join_fields").latest("pk")
    assert entry.actor_id == applicant.pk


# --- F9 ---------------------------------------------------------------------------------------------------------

def test_cold_live_counts_compute_once_for_concurrent_requests(monkeypatch):
    from tests.return_helpers import make_space
    space = make_space("rev960-counts")
    cache.clear()
    started, release, calls = threading.Event(), threading.Event(), []

    def slow(owner):
        calls.append(1)
        started.set()
        release.wait(5)
        return 7

    monkeypatch.setitem(live._COUNTERS, "members", slow)
    monkeypatch.setattr(live, "WAIT_SLEEP", 0.01)
    results = []
    first = threading.Thread(target=lambda: results.append(live._raw(space, ["members"])))
    first.start()
    assert started.wait(5)
    second = threading.Thread(target=lambda: results.append(live._raw(space, ["members"])))
    second.start()
    release.set()
    first.join(10)
    second.join(10)
    from django.db import connections
    connections.close_all()
    assert len(calls) == 1 and results == [{"members": 7}, {"members": 7}]


# --- F10 --------------------------------------------------------------------------------------------------------

def test_provider_switch_refuses_a_second_checkout_while_the_old_one_is_paid_unsettled(settings, monkeypatch):
    from apps.managed_hosting import online
    from apps.space_controls.errors import SpaceControlConflict
    from apps.managed_hosting.models import HostingInvoice, PlatformHostingBillingSettings
    from tests.managed_hosting.test_fix955_provider_switch_and_notice import _invoice
    settings.MANAGED_PLANS_ENABLED, settings.MANAGED_BILLING_ONLINE_ENABLED = True, True
    settings.PUBLIC_APP_BASE_URL = "https://space.invalid"
    cfg = PlatformHostingBillingSettings.load()
    cfg.provider, cfg.razorpay_key_id = "razorpay", "rzp_960"
    cfg.set_secret("razorpay_key_secret", "secret")
    cfg.set_secret("razorpay_webhook_secret", "whsec_test")
    cfg.set_secret("stripe_secret_key", "sk_960")
    cfg.set_secret("stripe_webhook_secret", "whsec_test")
    cfg.save()
    space, invoice = _invoice("switch-960", provider="stripe", provider_session_id="cs_paid")
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", Mock(return_value=sdk_session({"status": "complete"})))
    post = Mock()
    monkeypatch.setattr(online.requests, "post", post)
    with pytest.raises(SpaceControlConflict) as caught:
        online.start_checkout(space.pk, invoice.pk)
    assert "checkout_completing" in repr(caught.value.args) or getattr(caught.value, "code", "") == "checkout_completing"
    post.assert_not_called()
    invoice.refresh_from_db()
    assert (invoice.provider, invoice.provider_session_id) == ("stripe", "cs_paid")  # the paid session is kept


# --- F2 sweep: term list/create also honour the member scope ----------------------------------------------------

def test_scoped_lead_cannot_list_the_terms_of_an_out_of_scope_member():
    world = World()
    world.scope_lead(world.north)
    membership = world.members["kochi_novice"]
    response = authenticated_client(world.lead).get(reverse("admin-membership-terms", args=[membership.pk]))
    assert response.status_code == 404, response.content


def test_provider_switch_refuses_when_the_old_session_cannot_be_verified(settings, monkeypatch):
    from apps.managed_hosting import online
    from apps.managed_hosting.models import PlatformHostingBillingSettings
    from tests.managed_hosting.test_fix955_provider_switch_and_notice import _invoice
    settings.MANAGED_PLANS_ENABLED, settings.MANAGED_BILLING_ONLINE_ENABLED = True, True
    settings.PUBLIC_APP_BASE_URL = "https://space.invalid"
    cfg = PlatformHostingBillingSettings.load()
    cfg.provider, cfg.razorpay_key_id = "razorpay", "rzp_966"
    cfg.set_secret("razorpay_key_secret", "secret")
    cfg.set_secret("razorpay_webhook_secret", "whsec_test")
    cfg.set_secret("stripe_secret_key", "sk_966")
    cfg.set_secret("stripe_webhook_secret", "whsec_test")
    cfg.save()
    space, invoice = _invoice("switch-966", provider="stripe", provider_session_id="cs_unknown")
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", Mock(side_effect=RuntimeError("provider down")))
    post = Mock()
    monkeypatch.setattr(online.requests, "post", post)
    with pytest.raises(online.ProviderUnavailable):
        online.start_checkout(space.pk, invoice.pk)
    post.assert_not_called()  # no second provider session
    invoice.refresh_from_db()
    assert (invoice.provider, invoice.provider_session_id) == ("stripe", "cs_unknown")
