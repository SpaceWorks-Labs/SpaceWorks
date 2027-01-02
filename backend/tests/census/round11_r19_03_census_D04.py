"""Round 19 shard 03 (decisions 627, 760): the membership pause, renew-into, and the archive / card-review timestamps.

* ``membership_freeze_services.start_freeze``   a term is current while ``starts_at <= now`` (INCLUSIVE) and ``ends_at > now`` (STRICT); the resume day is a LOCAL date
* ``membership_freeze_services.end_freeze`` / ``_shift_terms``  the paused term moves by the LOCAL calendar days since the pause began (``to_local(now).date() - to_local(starts_at).date()``),
  keeping its local wall time across a DST change (18:00 stays 18:00); the stored ``shifted_seconds`` is the real change
* ``membership_freeze_sweeps.run_freeze_resumes``  a pause is resumed from ``resume_at <= now`` (INCLUSIVE)
* ``membership_renewal_conditions.target_plan``  ``age_at_least`` / ``after_years`` are judged on the space-LOCAL date (the flip is at local midnight, not UTC midnight)
* ``set_archived`` / ``set_dimension_archived`` / ``set_value_archived`` / ``set_smart_group_archived``  ``archived_at`` is a recorded instant (the clock at the call), cleared on restore
* ``member_card_photo_review.decide`` / ``reset_for_removal``  ``photo_reviewed_at`` / ``photo_reprint_marked_at`` are recorded instants, set to the clock at the call
"""
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from types import SimpleNamespace as NS
from unittest import mock

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, freeze_module, stamp
from tests.census.round11_r18_world_census_D04 import NY, AGE, born_on, day_of, oracle_midnight
from tests.census.round11_r19_world_census_D04 import DAY, EDGE, mk_world, stored
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import key

_FS = "makerspaces.membership_freeze_services"


def _both(patch, at):
    from apps.makerspaces import local_time
    freeze(patch, at)
    freeze_module(patch, local_time, at)


def _term_window(starts_before, ends_after):
    def build(tenant, value):
        from apps.makerspaces.models import MembershipTerm
        term = tenant.world.term
        MembershipTerm.objects.filter(pk=term.pk).update(starts_at=value - starts_before, ends_at=value + ends_after)
        term.refresh_from_db()
        return term
    return build


def _paused(invoke, tenant, at, term):
    from rest_framework.exceptions import ValidationError
    from apps.makerspaces.models import MakerspaceMembership
    from apps.makerspaces.models_membership_freeze import MembershipFreeze
    from apps.makerspaces import membership_freeze_services as services
    membership = MakerspaceMembership.objects.get(user=tenant.member, makerspace=tenant.space)
    MembershipFreeze.objects.filter(membership=membership, status="active").update(status="resumed", resumed_at=at, shifted_seconds=0)
    with mock.patch.object(services, "_require", lambda space, feature: None):  # the module / feature switch is not the subject
        try:
            invoke(tenant.actor, tenant.space.pk, membership.pk, resume_on=at.astimezone(NY).date() + 5 * DAY)
        except ValidationError:
            return False
    return MembershipFreeze.objects.filter(membership=membership, status="active").exists()


def _due_freeze(tenant, value):
    from apps.makerspaces.models import MakerspaceMembership
    from apps.makerspaces.models_membership_freeze import MembershipFreeze
    membership = MakerspaceMembership.objects.get(user=tenant.member, makerspace=tenant.space)
    MembershipFreeze.objects.filter(membership=membership, status="active").update(status="resumed", resumed_at=value, shifted_seconds=0)
    return fill(MembershipFreeze, tenant.ctx, makerspace=tenant.space, membership=membership, term=tenant.world.term,
                starts_at=value - 5 * DAY, resume_at=value)


def _sweep(invoke, tenant, at, row):
    from apps.makerspaces.models_membership_freeze import MembershipFreeze
    with mock.patch("apps.makerspaces.scheduled_scope.live_space_ids", lambda feature, *_rest: [tenant.space.pk]):
        invoke(now=at)
    return MembershipFreeze.objects.get(pk=row.pk).status == "resumed"


def _local(day, hour):
    return datetime.combine(day, time(hour, 0), tzinfo=NY).astimezone(dt_timezone.utc)


def _pause_world(case, ends_on, starts_on):
    """A persisted member whose current term ends 18:00 local on ``ends_on``, paused from noon local on ``starts_on``."""
    from apps.makerspaces.models import MakerspaceMembership, MembershipTerm
    from apps.makerspaces.models_membership_freeze import MembershipFreeze
    w = mk_world(case)
    membership = MakerspaceMembership.objects.get(user=w.member, makerspace=w.space)
    MembershipTerm.objects.filter(pk=w.term.pk).update(starts_at=_local(starts_on, 12) - 100 * DAY, ends_at=_local(ends_on, 18), grace_until=None)
    term = MembershipTerm.objects.get(pk=w.term.pk)
    freeze_row = fill(MembershipFreeze, w.ctx, makerspace=w.space, membership=membership, term=term, starts_at=_local(starts_on, 12),
                      resume_at=_local(starts_on, 12) + 30 * DAY)
    return w, membership, term, freeze_row


def shift_terms(invoke, case, patch):
    """The paused term's end moves by N CALENDAR days in the space zone: 18:00 local stays 18:00 across the DST change; N <= 0 moves nothing."""
    day = day_of(case)
    ends_on = day - DAY  # one day before the scenario day, so +1 crosses the spring / fall change
    w, membership, term, row = _pause_world(case, ends_on, day - 3 * DAY)
    old_end = term.ends_at
    assert invoke(w.actor, membership, row, 0, case.now) == ([], timedelta(0)), case.name
    moved, shifted = invoke(w.actor, membership, row, 1, case.now)
    want = _local(ends_on + DAY, 18)
    term.refresh_from_db()
    assert moved == [term.pk] and term.ends_at == want and shifted == want - old_end, (case.name, term.ends_at, want)
    assert shifted == timedelta(hours={"spring": 23, "fall": 25}.get(case.name, 24)), (case.name, shifted)  # the wall clock held, the elapsed time moved


def end_freeze(invoke, case, patch):
    """``days`` is the difference of LOCAL dates: one microsecond before local midnight is still the old day, midnight is the next."""
    from apps.makerspaces.models import MembershipTerm
    start, end = case.bounds
    day = day_of(case)
    for now, extra in ((end - EDGE, 0), (end, 1)):
        w, membership, term, row = _pause_world(case, day + 2 * DAY, day - 2 * DAY)
        old_end = term.ends_at
        freeze(patch, now)
        done = invoke(w.actor, w.space.pk, row.pk, automatic=True)
        term.refresh_from_db()
        want = _local(day + 2 * DAY + timedelta(days=2 + extra), 18)  # paused from local day-2: 2 local days at 23:59:59.999999, 3 at midnight
        assert done.status == "resumed" and done.resumed_at == now, (case.name, now)
        assert term.ends_at == want and done.shifted_seconds == int((want - old_end).total_seconds()), (case.name, now, term.ends_at, want)
        assert MembershipTerm.objects.get(pk=term.pk).ends_at == want


def target_plan(invoke, case, patch):
    from apps.makerspaces.models import MembershipPlan, MembershipTerm
    day = day_of(case)
    w = mk_world(case)
    target = MembershipPlan.objects.create(makerspace=w.space, name="Census target", interval="monthly", amount=0)
    term = MembershipTerm.objects.get(pk=w.term.pk)
    plan = term.plan
    plan.renew_into = {"target_plan_id": target.pk, "age_at_least": AGE}
    plan.save()
    born_on(w, day, AGE)
    term = MembershipTerm.objects.get(pk=w.term.pk)
    mid = oracle_midnight(day)
    assert invoke(term, mid - EDGE).pk == plan.pk and invoke(term, mid).pk == target.pk, (case.name, "age flips at LOCAL midnight")
    plan.renew_into = {"target_plan_id": target.pk, "after_years": 1}
    plan.save()
    first = date(day.year - 1, day.month, min(day.day, 28))  # the first term began (local 23:30) on this date; one year later is the flip day
    MembershipTerm.objects.filter(pk=w.term.pk).update(starts_at=datetime.combine(first, time(23, 30), tzinfo=NY).astimezone(dt_timezone.utc))
    term = MembershipTerm.objects.get(pk=w.term.pk)
    flip = oracle_midnight(date(first.year + 1, first.month, first.day))
    assert invoke(term, flip - EDGE).pk == plan.pk and invoke(term, flip).pk == target.pk, (case.name, "years flip at LOCAL midnight")


def _archive_gate(patch, *modules):
    from importlib import import_module
    from apps.makerspaces.models import Makerspace
    locked = lambda space, feature="groupings": Makerspace.objects.select_for_update().get(pk=getattr(space, "pk", space))  # noqa: E731
    for module in modules:
        patch.setattr(import_module(module), "require_membership_feature_locked", locked, raising=False)


def _archive_case(operation, build, call, modules):
    def run(invoke, case, patch):
        w = mk_world(case)
        _archive_gate(patch, *modules)
        subject = build(w)
        freeze(patch, case.now)
        assert call(invoke, w, subject, True).archived_at == case.now, (case.name, "archived at the clock")
        assert call(invoke, w, subject, False).archived_at is None, case.name
        stamp(subject, archived_at=case.bounds[1])
        subject.refresh_from_db()
        assert call(invoke, w, subject, True).archived_at == case.bounds[1], case.name  # already archived: the first stamp is kept
    return callable_case(operation, run)


def _quiz(w):
    from apps.forms_quiz.models import Quiz
    return fill(Quiz, w.ctx, makerspace=w.space, title="Census", schema={"questions": []})


def _dimension(w):
    from apps.groupings.models import GroupingDimension
    return fill(GroupingDimension, w.ctx, makerspace=w.space, name="Census", slug="census")


def _value(w):
    from apps.groupings.models import GroupingValue
    dimension = _dimension(w)
    return fill(GroupingValue, {**w.ctx, type(dimension): dimension}, makerspace=w.space, name="Census", slug="census", path="/census/")


def _smart(w):
    from apps.groupings.models import SmartGroup
    return fill(SmartGroup, w.ctx, makerspace=w.space, name="Census group", definition={})


def _card(w, **values):
    from apps.makerspaces.models import MakerspaceMembership, MemberCard
    membership = MakerspaceMembership.objects.get(user=w.member, makerspace=w.space)
    return fill(MemberCard, w.ctx, makerspace=w.space, membership=membership, **{"card_number": 1, **values})


_PHOTO = dict(photo_object_key="k", photo_content_type="image/jpeg", photo_size_bytes=1, photo_consent_version="v1", photo_review_state="pending",
              photo_consent_at=datetime(2024, 1, 1, tzinfo=dt_timezone.utc))


def reset_for_removal(invoke, case, patch):
    freeze(patch, case.now)
    for prints, stamped in ((0, None), (2, case.now)):
        card = NS(print_count=prints, photo_review_state="pending", photo_review_note="n", photo_reviewed_at=case.now, photo_reprint_needed=False,
                  photo_reprint_marked_at=None)
        invoke(card)
        assert (card.photo_review_state, card.photo_reviewed_at, card.photo_reprint_needed, card.photo_reprint_marked_at) == (
            "none", None, bool(prints), stamped), (case.name, prints)


def decide(invoke, case, patch):
    from apps.makerspaces import member_card_storage
    w = mk_world(case)
    freeze(patch, case.now)
    patch.setattr(member_card_storage, "delete_photo", lambda card: None)
    approved = invoke(w.actor, _card(w, **_PHOTO), "approve")
    assert approved.photo_review_state == "approved" and approved.photo_reviewed_at == case.now, case.name
    type(approved).objects.filter(pk=approved.pk).delete()  # one live card per membership
    rejected = invoke(w.actor, _card(w, print_count=1, card_number=2, **_PHOTO), "reject", "blurry photo")
    assert (rejected.photo_review_state, rejected.photo_reviewed_at, rejected.photo_reprint_marked_at) == ("rejected", case.now, case.now), case.name


def _case(name, exercise, module=_FS):
    operation = key(module, name)
    return operation, callable_case(operation, exercise)


_START = key(_FS, "start_freeze")
_SWEEP = key("makerspaces.membership_freeze_sweeps", "run_freeze_resumes")
CASES = dict((
    _case("end_freeze", end_freeze), _case("_shift_terms", shift_terms),
    _case("target_plan", target_plan, "makerspaces.membership_renewal_conditions"),
    _case("reset_for_removal", reset_for_removal, "makerspaces.member_card_photo_review"),
    _case("decide", decide, "makerspaces.member_card_photo_review"),
))
CASES[_START] = stored(_START, ((_term_window(100 * DAY, timedelta()), "live_gt", timedelta()), (_term_window(timedelta(), 60 * DAY), "due_lte", timedelta())),
                       _paused, scoped=False, flag=True, per_probe=False, clock=_both)
CASES[_SWEEP] = stored(_SWEEP, ((_due_freeze, "due_lte", timedelta()),), _sweep, scoped=False, per_probe=True, flag=True)
for _name, _build, _call, _modules in (
        ("services_quiz.set_archived", _quiz, lambda invoke, w, subject, flag: invoke(w.actor, subject, flag), ("apps.forms_quiz.services_quiz",)),
        ("services.set_dimension_archived", _dimension, lambda invoke, w, subject, flag: invoke(w.actor, subject, flag), ("apps.groupings.services",)),
        ("services.set_value_archived", _value, lambda invoke, w, subject, flag: invoke(w.actor, subject, flag), ("apps.groupings.services",)),
        ("smart_services.set_smart_group_archived", _smart, lambda invoke, w, subject, flag: invoke(w.actor, subject, flag),
         ("apps.groupings.smart_services", "apps.groupings.services"))):
    _module, _function = _name.split(".")
    _package = "forms_quiz" if _module == "services_quiz" else "groupings"
    _operation = key(f"{_package}.{_module}", _function)
    CASES[_operation] = _archive_case(_operation, _build, _call, _modules)
DATABASE_CASES = {name for name in CASES if "reset_for_removal" not in name}
