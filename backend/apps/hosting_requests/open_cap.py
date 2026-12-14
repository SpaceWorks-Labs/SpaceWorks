"""Decision 975: the open-request cap per person (mailbox), and the capped public create (SECURITY-REVIEW-JOIN F-9)."""
from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone

from apps.hosting_requests.models import HostingRequest

S = HostingRequest.Status
#: Decision 975: how many requests one person (mailbox) may have open at once.
MAX_OPEN_PER_PERSON = 3
OPEN_STATUSES = (S.INVITED, S.PENDING_VERIFICATION, S.SUBMITTED, S.CHANGES_REQUESTED)
_GMAIL = ("gmail.com", "googlemail.com")


def cap_key(email):
    """The mailbox an address delivers to, for the cap only: lower-cased, `+tag` dropped, Gmail dots ignored."""
    email = str(email or "").strip().lower()
    local, _, domain = email.rpartition("@")
    local = local.split("+", 1)[0]
    if domain in _GMAIL:
        local, domain = local.replace(".", ""), "gmail.com"
    return f"{local}@{domain}"


def under_open_cap(email):
    """True while this mailbox has fewer than `MAX_OPEN_PER_PERSON` open requests (a decided request is not open)."""
    key = cap_key(email)
    domain = key.rpartition("@")[2]
    query = Q()
    for item in (_GMAIL if domain == "gmail.com" else (domain,)):
        query |= Q(applicant_email__iendswith="@" + item)
    now = timezone.now()
    emails = HostingRequest.objects.filter(query, status__in=OPEN_STATUSES).exclude(
        Q(status=S.INVITED, invite_expires_at__lte=now)
        | Q(status=S.PENDING_VERIFICATION, source=HostingRequest.Source.INVITED, verification_expires_at__lte=now),
    ).values_list("applicant_email", flat=True)
    return sum(1 for address in emails if cap_key(address) == key) < MAX_OPEN_PER_PERSON


def lock_invitation_scope(actor, makerspace_id, organization_id):
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",
                       [f"hosting-invite:{actor.pk}:{makerspace_id}:{organization_id}"])


def find_open_invitation(actor, kind, makerspace_id, organization_id, email):
    now = timezone.now()
    rows = HostingRequest.objects.filter(
        invited_by=actor, inviter_kind=kind, applicant_email__iexact=email.strip(),
        inviter_makerspace_id=makerspace_id, invite_expires_at__gt=now,
    )
    if organization_id is not None:
        rows = rows.filter(inviter_organization_id=organization_id)
    return rows.filter(Q(status=S.INVITED) | Q(status=S.PENDING_VERIFICATION,
                       verification_expires_at__gt=now)).order_by("pk").first()


@transaction.atomic
def create_public_capped(data):
    """`create_public` unless the mailbox is at its cap; the count and the insert share one advisory lock, so
    concurrent submits cannot slip past it. Returns None when capped."""
    from apps.hosting_requests.workflow import create_public
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ["hosting-cap:" + cap_key(data.get("applicant_email"))])
    if not under_open_cap(data.get("applicant_email")):
        return None
    return create_public(data)
