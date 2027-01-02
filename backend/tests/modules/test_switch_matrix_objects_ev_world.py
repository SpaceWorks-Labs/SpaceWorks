"""Small real CX11A world; shared session/evidence helpers stay authoritative."""
from datetime import timedelta
from uuid import uuid4

from django.apps import apps
from django.db import connection
from django.utils import timezone

from apps.events.hackathons.admission_models import HackathonConfig
from apps.events.judging.models_definitions import HackathonPrize, HackathonTrack, JudgingRound
from apps.events.mentoring.models_queue import EventHelpRequest, EventHelpType
from apps.events.mentoring.models_rounds import MentorRound
from apps.events.submissions.models_projects import HackathonSubmission
from apps.makerspaces.models import MakerspaceMembership, MembershipTitle
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_event, make_member
from tests.events.programme.mentoring.helpers import led_team
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for


def world(native):
    from apps.card_designs import staff_card_services
    from apps.id_programmes import cards, services
    from apps.makerspaces.membership_invite_links import create_link
    from apps.makerspaces.membership_records import update_record
    from apps.organizations.models import Organization, OrganizationMakerspace

    space = live_space("cx11a-retained", MODULE_KEYS)
    actor = make_staff(space, username="cx11a-manager", access_status="active")
    client = client_for(actor, space, native)
    # Native and browser clients are authenticated before any command is exercised.
    event = make_event(space)
    config = HackathonConfig.objects.create(event=event, enabled=True, attendance_required=False,
        review_rubric={"revision": 1, "criteria": [{"key": "quality", "label": "Quality",
            "anchors": {str(n): str(n) for n in range(1, 6)}}]})
    apps.get_model("events", "HackathonCocRevision").objects.create(
        event=event, revision=config.coc_revision, body="Retained code of conduct")
    admission_stage = apps.get_model("events", "AdmissionStage").objects.create(
        event=event, position=1, name="Retained admission stage")
    borrower = make_member(space, username="cx11a-borrower")
    membership = MakerspaceMembership.objects.get(makerspace=space, user=borrower)
    team = led_team(event, borrower, "Retained team")
    submission = HackathonSubmission.objects.create(event=event, team=team, title="Retained submission")
    snapshot = apps.get_model("events", "SubmissionSnapshot").objects.create(
        submission=submission, sequence=1, submitted_by=borrower, sealed_member_ids=[borrower.pk],
        project={"title": "Retained snapshot", "description": "Retained description", "public_requested": True},
        content_sha256="a" * 64)
    submission.current_snapshot, submission.state, submission.triage = snapshot, "submitted", "eligible"
    submission.save(update_fields=["current_snapshot", "state", "triage"])
    apps.get_model("events", "GalleryConsent").objects.create(event=event, team=team, snapshot=snapshot,
                                                              metadata_public=True)
    track = HackathonTrack.objects.create(event=event, name="Retained track")
    prize = HackathonPrize.objects.create(event=event, name="Retained prize")
    round_ = JudgingRound.objects.create(event=event, key="retained-round", mode="top3")
    pairwise = JudgingRound.objects.create(event=event, key="retained-pairwise", mode="pairwise")
    help_type = EventHelpType.objects.create(event=event, makerspace=space, key="retained", label="Retained type")
    help_ = EventHelpRequest.objects.create(event=event, makerspace=space, team=team, type=help_type,
        raised_by=borrower, origin="team", summary="Retained help question", exclusive_until=timezone.now())
    mentor_round = MentorRound.objects.create(event=event, makerspace=space, index=1, key="retained",
        label="Retained round", opens_at=event.starts_at, closes_at=event.ends_at)
    role = apps.get_model("events", "EventRoleAssignment").objects.create(
        event=event, makerspace=space, member=actor, role="mentor", state="approved", approved_by=actor)
    profile = apps.get_model("events", "MentorProfile").objects.create(event=event, makerspace=space, assignment=role,
        availability=[{"starts_at": (timezone.now() - timedelta(hours=1)).isoformat(),  # on shift: the help list is for them
                       "ends_at": (timezone.now() + timedelta(hours=1)).isoformat()}])
    posting = apps.get_model("events", "EventRolePosting").objects.create(event=event, makerspace=space,
        role="volunteer", title="Retained posting", opens_at=timezone.now(), closes_at=event.ends_at)
    shift = apps.get_model("events", "EventShift").objects.create(event=event, makerspace=space,
        posting=posting, starts_at=event.starts_at, ends_at=event.ends_at,
        signup_deadline=event.starts_at, task="Retained task")
    volunteer = apps.get_model("events", "EventRoleAssignment").objects.create(
        event=event, makerspace=space, member=borrower, role="volunteer", posting=posting, state="applied")
    signup = apps.get_model("events", "EventShiftSignup").objects.create(
        event=event, makerspace=space, shift=shift, assignment=volunteer, member=borrower)
    mentor_assignment = apps.get_model("events", "MentorTeamAssignment").objects.create(
        event=event, makerspace=space, mentor_assignment=role, team=team, mode="manual",
        state="proposed", active_from=timezone.now(), created_by=actor, run_id=uuid4())
    checkin_list = apps.get_model("events", "EventCheckInList").objects.create(
        event=event, makerspace=space, name="Retained list", created_by=actor)
    registration = apps.get_model("events", "EventRegistration").objects.create(
        event=event, member=borrower, name=borrower.display_name, email=borrower.email, phone="1234567890")
    from apps.events.programme.broadcast_content import pack
    campaign = apps.get_model("events", "EventBroadcast").objects.create(event=event, makerspace=space,
        created_by=actor, subject="Retained subject",
        body=pack("Retained subject", "Retained message", ctas=[], design="classic"), render_schema_version=2,
        statuses=["registered"])
    title = MembershipTitle.objects.create(makerspace=space, name="Retained title")
    plan = apps.get_model("makerspaces", "MembershipPlan").objects.create(
        makerspace=space, name="Retained plan", slug="retained-plan", interval="monthly", amount=0)
    erasure = apps.get_model("makerspaces", "MembershipErasureRequest").objects.create(
        makerspace=space, membership=membership, member_note="Retained request")
    unit = apps.get_model("makerspaces", "MemberUnit").objects.create(
        makerspace=space, name="Retained unit", slug="retained-unit", code="RET", path="/RET/")
    invite, _secret = create_link(actor, space, label="Retained invite")
    org = Organization.objects.create(name="Retained organization", slug="cx11a-owner")
    OrganizationMakerspace.objects.create(organization=org, makerspace=space, relationship="owner")
    programme = services.create(actor, org, space, {"name": "Retained programme"})
    programme_card = cards.add(actor, programme, name="Retained holder", email="cx11a-holder@example.test")
    staff_membership = MakerspaceMembership.staff_tracks.get(makerspace=space, user=actor)
    # Issue through the real audited service, retaining the token/counter/role snapshot too.
    existing = apps.get_model("card_designs", "StaffCard").objects.filter(membership=staff_membership,
                                                                          revoked_at__isnull=True).first()
    staff_card = existing or staff_card_services.issue(actor, staff_membership)
    # These on-state writes are deliberately committed in the test transaction.
    # The baseline includes their encrypted values and audit rows, not just seed counts.
    record = update_record(actor, membership, {"staff_notes": "Retained on-state note"})
    foreign_space = live_space("cx11a-foreign", MODULE_KEYS)
    foreign = make_staff(foreign_space, username="cx11a-foreign-manager", access_status="active")
    foreign_client = client_for(foreign, foreign_space, native)
    return space, client, foreign_client, {
        "space": space, "event": event, "config": config, "membership": membership,
        "team": team, "submission": submission, "track": track, "prize": prize,
        "round": round_, "pairwise_round": pairwise, "help_type": help_type,
        "help": help_, "mentor_round": mentor_round, "title": title, "invite": invite,
        "programme": programme, "programme_card": programme_card, "staff_card": staff_card,
        "record": record, "admission_stage": admission_stage, "snapshot": snapshot,
        "role": role, "profile": profile, "posting": posting, "shift": shift,
        "checkin_list": checkin_list, "registration": registration, "campaign": campaign,
        "plan": plan, "erasure": erasure, "unit": unit,
        "volunteer": volunteer, "signup": signup, "mentor_assignment": mentor_assignment,
    }


def domain_snapshot():
    """Raw row hashes include timestamps, encrypted columns, child rows and audits.

    Authentication/session activity is intentionally outside domain dispatch, as in
    CX2. The tenant switch row itself is the only excluded row in these apps.
    """
    areas = {"events", "makerspaces", "id_programmes", "card_designs", "audit", "payments",
             "notifications", "encryption", "organizations", "integrations", "operations"}
    quote = connection.ops.quote_name
    statements = []
    for model in apps.get_models():
        meta = model._meta
        if not meta.managed or meta.proxy or meta.swapped or meta.app_label not in areas:
            continue
        if meta.label == "makerspaces.Makerspace":
            continue
        statements.append(f"SELECT '{meta.label}', count(*), "
            f"md5(COALESCE(string_agg(to_jsonb(t)::text, '' ORDER BY t.{quote(meta.pk.column)}), '')) "
            f"FROM {quote(meta.db_table)} t")
    result = {}
    with connection.cursor() as cursor:
        for start in range(0, len(statements), 128):
            cursor.execute(" UNION ALL ".join(statements[start:start + 128]))
            result.update({label: (count, digest) for label, count, digest in cursor.fetchall()})
    return result
