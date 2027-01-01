"""D04 round 40C shard 03: the other account clocks (retention, guests, walk-in mails, sweeps, message stamps).

Cases that need no rows fake the one collaborator and record the exact instant that reaches it; the others
persist rows at the New York midnight ending the scenario day, with another space or account beside them.
"""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, freeze_module, mk_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.round11_r40c_01_census_D04 import probes
from tests.census.scenarios_census_D04 import EDGE, key


def _k(module, name):
    return key("accounts." + module, name)


class Recorder:
    """A query chain that remembers the filters and updates it was given."""

    def __init__(self):
        self.filters, self.updates = [], []

    def filter(self, *args, **kwargs):
        self.filters.append(kwargs)
        return self

    def update(self, **kwargs):
        self.updates.append(kwargs)
        return 1

    def exists(self):
        return False

    def values_list(self, *args, **kwargs):
        return []


def made_columns(invoke, case, patch):
    from apps.accounts.models_login_risk import SecurityAlert
    assert "sent_at" in invoke(SecurityAlert), case.name  # ``default=timezone.now`` says when the row was made


def notice(invoke, case, patch):
    from apps.accounts import email_change_mail
    sent = []
    patch.setattr(email_change_mail, "_dispatch", lambda user, address, subject, template, context, event, **source: sent.append(context()["at"]))
    for at in probes(case):
        freeze(patch, at)
        invoke(NS(pk=1), "a@example.test", email_change_mail.RETURNED)
        assert sent[-1] == at, (case.name, at)


def browsers_stopped(invoke, case, patch):
    from django.apps import apps

    from apps.accounts import security_not_me_links as links
    rows = Recorder()
    patch.setattr(apps, "get_model", lambda label, *_rest: NS(_base_manager=rows))
    for at in probes(case):
        rows.filters.clear()
        assert invoke(NS(user_id=7, sent_at=at)) is False
        assert rows.filters == [{"user_id": 7, "revoked_at__gt": at - timedelta(minutes=1), "revoked_at__lte": at}] * len(links.BROWSERS)


def review_periods(invoke, case, patch):
    from apps.accounts import security_not_me_left as left
    rows = Recorder()
    patch.setattr(left, "_entries", lambda: NS(filter=lambda **kwargs: rows.filters.append(kwargs) or []))
    for at in probes(case):
        freeze(patch, at)
        assert invoke(NS(pk=9)) == []
        assert rows.filters[-1] == {"actor_id": 9, "meta__has_key": "staff_since",
                                    "created_at__gte": at - timedelta(days=30)}, (case.name, at)


def close_left(invoke, case, patch):
    from apps.accounts import security_not_me_left as left
    from apps.tenant_migration import gate_runtime
    from apps.tenant_migration.models_source_gate import SourceMigrationGate
    rows = Recorder()
    row = type("Row", (), {"_base_manager": rows})()
    row.pk, row.makerspace_id, row.revoked_at, row.accepted_at = 3, 5, None, None
    patch.setattr(left, "_open_row", lambda item: row)
    patch.setattr(left, "transaction", NS(atomic=nullcontext))
    patch.setattr(gate_runtime, "tenant_write", lambda space_id: nullcontext())
    patch.setattr(SourceMigrationGate, "objects", Recorder())
    for at in probes(case):
        freeze(patch, at)
        invoke(["calendar:3"])
        assert rows.updates[-1] == {"revoked_at": at}, (case.name, at)
        assert rows.filters[-1] == {"pk": 3, "revoked_at__isnull": True}


def push_back(invoke, case, patch):
    from apps.accounts.saved_details import tasks
    rows = Recorder()
    patch.setattr(tasks, "MemberSavedAsset", NS(objects=rows))
    for at in probes(case):
        freeze(patch, at)
        invoke(tasks.retire_unreferenced_resumes, 4)
        assert rows.filters[-1] == {"user_id": 4, "next_cleanup_at__lte": at}, (case.name, at)
        assert rows.updates[-1] == {"next_cleanup_at": at + timedelta(hours=6)}, (case.name, at)
        invoke(tasks.validate_resume, 8)
        assert rows.updates[-1] == {"updated_at": at}, (case.name, at)


def photo_sweep(invoke, case, patch):
    from datetime import timedelta
    from apps.accounts.profile_photo_sweep import KEEP_FOR
    assert KEEP_FOR == timedelta(days=1)  # the length itself: a changed number fails
    from apps.accounts import profile_photo_sweep as sweep
    from apps.accounts.profile_photo_sweep import KEEP_FOR
    now = case.bounds[1]
    old = now - KEEP_FOR
    found = [{"Key": f"staging/account/1/profile/{name}", "LastModified": when}
             for name, when in (("before", old - EDGE), ("at", old), ("after", old + EDGE))]
    found.append({"Key": "staging/account/1/resume/old", "LastModified": old - timedelta(days=9)})
    removed = []
    patch.setattr(sweep.storage, "_client", lambda: NS(get_paginator=lambda name: NS(paginate=lambda **k: [{"Contents": found}])))
    patch.setattr(sweep.storage, "delete_object", lambda name: removed.append(name) or True)
    assert invoke(now) == 1
    assert removed == ["staging/account/1/profile/before"], case.name  # exactly a day old is still kept


def nightly_task(invoke, case, patch):
    from apps.accounts import security_not_me_left, tasks_login_security
    done = []
    patch.setattr(security_not_me_left, "close_all", lambda: done.append("closed"))
    patch.setattr(tasks_login_security, "purge_login_security_telemetry", lambda: {"purged": case.name})
    assert invoke() == {"purged": case.name} and done == ["closed"]


def email_request(invoke, case, patch):
    from apps.accounts import audit_events, email_change
    from apps.integrations import email
    asked, stated = [], []
    patch.setattr(email, "email_enabled", lambda: True)
    patch.setattr(email_change, "_require_own_account", lambda user: None)
    patch.setattr(email_change, "_holder", lambda user, address: None)
    patch.setattr(email_change, "_blocks", lambda holder, now: asked.append(now) or True)
    patch.setattr(audit_events, "record_auth_event", lambda *a, **k: None)
    patch.setattr(email_change, "reserve_platform_otp_quota", lambda: True)
    patch.setattr(email_change.email_change_mail, "send", lambda *a, **k: stated.append(k["minutes"]) or True)
    for at in probes(case):
        freeze(patch, at)
        invoke(NS(pk=1, email="old@example.test"), "new@example.test")
        assert asked[-1] == at, (case.name, at)
        assert stated[-1] == 60, (case.name, stated)  # the mail states the link's one hour


def settle_due(invoke, case, patch):
    from apps.accounts import guest_record
    from apps.accounts.models import User
    asked = []
    patch.setattr(guest_record, "_next_kept", lambda rows: [])
    patch.setattr(guest_record, "keep_if_known", lambda person: asked.append(person.pk))
    end = case.bounds[1]
    for at, due in zip(probes(case), (False, True, True), strict=True):
        name = "r40c-" + uuid4().hex[:10]
        guest = User.objects.create_user(username=name, email=f"{name}@example.test", account_kind="member")
        User.objects.filter(pk=guest.pk).update(deletion_username=guest_record.GUEST_MARK + name, deletion_purge_after=end)
        freeze(patch, at)
        asked.clear()
        assert not invoke({"failed": 0})
        assert (guest.pk in asked) is due, (case.name, at)
        User.objects.filter(pk=guest.pk).update(deletion_purge_after=None)


def contact_offer(invoke, case, patch):
    from apps.accounts import walk_in_contact
    from apps.accounts.models import User
    from apps.audit import services as audit
    from apps.makerspaces import platform
    patch.setattr(platform, "module_enabled", lambda space, module: True)
    end = case.bounds[1]
    life = timedelta(seconds=walk_in_contact.MAX_AGE)
    for at, again in zip(probes(case), (False, True, True), strict=True):
        world = mk_world(case)
        name = "r40c-" + uuid4().hex[:10]
        walk_in = User.objects.create_user(username=name, email=f"{name}@example.test", is_walk_in=True)
        freeze_module(patch, audit, end - life)  # the sending's audit row is stamped by the audit module's clock
        freeze(patch, end - life)
        assert invoke(world.actor, world.space, walk_in) is True
        freeze(patch, at)
        assert invoke(world.actor, world.space, walk_in) is again, (case.name, at)


def account_link_limit(invoke, case, patch):
    import pytest

    from apps.accounts import walk_in_account_link as link
    from apps.accounts.models import User
    from apps.audit import services as audit
    patch.setattr(link, "password_login_enabled", lambda: True)
    patch.setattr(link, "_mail", lambda space, user: True)
    end = case.bounds[1]
    for at, refused in zip(probes(case), (True, False, False), strict=True):
        world = mk_world(case)
        name = "r40c-" + uuid4().hex[:10]
        walk_in = User.objects.create_user(username=name, email=f"{name}@example.test", is_walk_in=True)
        patch.setattr(link, "_walk_in_of", lambda space, user_id, actor, action, pk=walk_in.pk: pk)
        freeze_module(patch, audit, end - timedelta(days=1))
        freeze(patch, end - timedelta(days=1))
        for _ in range(link.SENDS_PER_DAY):
            invoke(world.actor, world.space, walk_in.pk, None)
        freeze(patch, at)
        if refused:
            with pytest.raises(link.AccountLinkError):
                invoke(world.actor, world.space, walk_in.pk, None)
        else:
            assert invoke(world.actor, world.space, walk_in.pk, None)[1] is True, (case.name, at)


def anonymous_purge(invoke, case, patch):
    from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

    from apps.accounts.models_social import SocialLoginNonce
    end = case.bounds[1]
    for at, gone in zip(probes(case), (False, False, True), strict=True):
        world = mk_world(case)
        token = OutstandingToken.objects.create(user=world.member, jti=uuid4().hex, token="t", expires_at=end)
        nonce = fill(SocialLoginNonce, {}, expires_at=end)
        invoke(at, at)
        assert OutstandingToken.objects.filter(pk=token.pk).exists() is not gone, (case.name, at)
        assert SocialLoginNonce.objects.filter(pk=nonce.pk).exists() is not gone, (case.name, at)


_PURE = (
    ("guest_rows", "_made", made_columns), ("email_change_mail", "notice", notice),
    ("security_not_me_links", "browsers_stopped", browsers_stopped),
    ("security_not_me_review", "_periods", review_periods), ("security_not_me_left", "close", close_left),
    ("saved_details.tasks", "_push_back", push_back),
    ("profile_photo_sweep", "sweep_staged_profile_uploads", photo_sweep),
    ("email_change", "request_change", email_request),
)
_ROWS = (
    # The task gate reads the recovery mode before the body runs.
    ("tasks_login_security", "purge_login_security_task", nightly_task),
    ("guest_record", "settle_guests", settle_due), ("walk_in_contact", "offer", contact_offer),
    ("walk_in_account_link", "send", account_link_limit),
    ("anonymous_auth_retention", "purge_anonymous_auth_rows", anonymous_purge),
)
CASES = {_k(module, name): callable_case(_k(module, name), run) for module, name, run in _PURE + _ROWS}
DATABASE_CASES = {_k(module, name) for module, name, _run in _ROWS}
