"""Member import, part 1: mapping, normalising and planning rows (G18, #128 C-13).

The file is parsed on the server (CSV, TSV or .xlsx through openpyxl, #123) by the same
`rows_from_upload` the inventory import uses. Columns are mapped to `FIELDS` (a guessed
mapping is offered), every row is normalised, and each gets one planned action:

* `create`  -- a new pending membership (invited, or "record only" when staff chose it);
* `update`  -- refreshes a pending row with the same email that has not been accepted: a column the
  file lacks keeps the stored value, an empty cell clears it and is named in the preview (2357);
* `skip`    -- with a reason: missing/invalid email, duplicate in the file (email, phone or
  member number), an active member here already has this email, or an unknown plan.

De-duplication never looks at accounts: an existing account is NEVER linked (C-13). Only
this space's own members (by their email) and pending rows are compared.
"""
import re
from datetime import date, datetime

from django.core.validators import validate_email
from django.core.exceptions import ValidationError as DjangoValidationError

from apps.payments.tax.gstin import PATTERN as GSTIN_PATTERN, STATE_NAMES, normalize as normalize_gstin

_STATE_CODES = {name.casefold(): code for code, name in STATE_NAMES.items()}

FIELDS = ("name", "email", "phone", "member_number", "plan", "starts_on", "ends_on",
          "state_code", "gstin", "notes", "record_only")
ALIASES = {
    "name": ("name", "full name", "member name"), "email": ("email", "e-mail", "email address"),
    "phone": ("phone", "mobile", "phone number"), "member_number": ("member number", "member no", "membership number", "id"),
    "plan": ("plan", "membership plan", "membership"), "starts_on": ("start", "start date", "starts on", "joined"),
    "ends_on": ("end", "end date", "ends on", "expiry", "valid until"), "state_code": ("state code", "state"),
    "gstin": ("gstin", "gst"), "notes": ("notes", "note", "remarks"), "record_only": ("record only",),
}
_PHONE = re.compile(r"[^\d+]")
PREVIEW_ROWS = 50
OPEN_INVITATION_STATES = ("requested", "invited", "awaiting_vouches", "awaiting_payment", "changes_requested",
                          "accepted_awaiting_form", "held")


def suggest_mapping(headers):
    lowered = {str(header).strip().lower(): header for header in headers}
    mapping = {}
    for field, names in ALIASES.items():
        for name in names:
            if name in lowered and lowered[name] not in mapping.values():
                mapping[field] = lowered[name]
                break
    return mapping


def _text(row, mapping, field):
    column = mapping.get(field)
    value = row.get(column, "") if column else ""
    return "" if value is None else str(value).strip()


def _date(raw):
    from apps.makerspaces.membership_import_accept import usable_date
    if not raw:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%dT%H:%M:%S",
                "%Y-%m-%d %H:%M:%S"):
        try:
            day = datetime.strptime(raw[:19], fmt).date()
        except ValueError:
            continue
        if usable_date(day):
            return day
        break  # "31.12.9999" and the like: term arithmetic cannot use it, so the row is named
    raise ValueError(raw)


# The imported record's attribute behind each column a repeated import can change.
STORED = {"name": "name", "phone": "phone", "member_number": "external_number", "plan": "plan_id",
          "starts_on": "starts_on", "ends_on": "ends_on", "state_code": "state_code", "gstin": "gstin",
          "notes": "staff_notes"}


def present_fields(row, mapping):
    """The fields this file has a column for. A missing column leaves the stored value (decision 2357)."""
    return {field for field, column in mapping.items() if column and column in row}


def _against_stored(record, data, present):
    """What an update of `record` would empty, and the refusal its stored values would cause."""
    stored = {field: getattr(record, attr, None) for field, attr in STORED.items()}
    merged = {field: data[field] if field in present else stored[field] for field in STORED}
    clears = [field for field in STORED if field in present and stored[field] and not data[field]]
    if merged["starts_on"] and merged["ends_on"] and merged["ends_on"] <= merged["starts_on"]:
        return clears, "dates_out_of_order"
    state, gstin = merged["state_code"], merged["gstin"]
    if state and gstin and gstin[:2] != state and present & {"state_code", "gstin"}:
        return clears, "gstin_invalid"
    return clears, ""


def normalise(row, mapping):
    email = _text(row, mapping, "email").lower()
    state = _text(row, mapping, "state_code")
    state_code = _STATE_CODES.get(state.casefold(), state.zfill(2) if state else "")
    gstin = normalize_gstin(_text(row, mapping, "gstin"))
    out = {"name": _text(row, mapping, "name")[:200], "email": email,
           "phone": _PHONE.sub("", _text(row, mapping, "phone"))[:32],
           "member_number": _text(row, mapping, "member_number")[:40], "plan": _text(row, mapping, "plan"),
           "state_code": state_code, "gstin": gstin,
           "notes": _text(row, mapping, "notes")[:4000],
           "record_only": _text(row, mapping, "record_only").lower() in ("yes", "y", "true", "1")}
    errors = []
    if any(isinstance(value, str) and "\x00" in value for value in out.values()):  # no column stores a NUL
        errors.append("text_invalid")
        out = {key: value.replace("\x00", "") if isinstance(value, str) else value for key, value in out.items()}
    if state_code and state_code not in STATE_NAMES:
        errors.append("state_code_invalid")
    if gstin and (not GSTIN_PATTERN.fullmatch(gstin) or gstin[:2] not in STATE_NAMES
                  or (state_code and gstin[:2] != state_code)):  # the record form refuses the pair
        errors.append("gstin_invalid")
    try:
        validate_email(email)
        if len(email) > 254:
            raise DjangoValidationError("")
    except DjangoValidationError:
        errors.append("email_invalid")
    for field in ("starts_on", "ends_on"):
        try:
            out[field] = _date(_text(row, mapping, field))
        except ValueError:
            out[field], errors = None, [*errors, f"{field}_invalid"]
    if out["starts_on"] and out["ends_on"] and out["ends_on"] <= out["starts_on"]:
        errors.append("dates_out_of_order")
    return out, errors


def plan_rows(makerspace, raw_rows, mapping, *, existing):
    """Normalise and decide every row. `existing` comes from `existing_state(makerspace)`."""
    plans = existing["plans"]
    seen = {"email": set(), "phone": set(), "member_number": set()}
    planned = []
    for index, raw in enumerate(raw_rows, start=2):  # row 1 is the header
        row, errors = normalise(raw, mapping)
        number_owner = ""
        reason = errors[0] if errors else ""
        if not reason and row["plan"] and row["plan"].lower() not in plans:
            reason = "plan_unknown"
        for key in ("email", "phone", "member_number"):
            if not reason and row[key] and row[key] in seen[key]:
                reason = f"duplicate_{key}"
        if not reason and row["email"] in existing["member_emails"]:
            reason = "already_member"
        if not reason:  # they joined from this address and changed it on their account since
            reason = existing.get("joined", {}).get(row["email"], "")
        if not reason and row["email"] in existing.get("blocked", ()):
            reason = "open_request_exists"
        owner = existing["numbers"].get(row["member_number"]) if row["member_number"] else None
        if not reason and owner is not None and owner != row["email"]:
            reason = "duplicate_member_number"
            number_owner = existing.get("holders", {}).get(row["member_number"], "")
        # The holder already joined and is still a member, whatever the address on their account is now.
        if not reason and owner is not None:
            reason = existing.get("held", {}).get(row["member_number"], "")
        for key in seen:
            if row[key]:
                seen[key].add(row[key])
        clears, pending = [], existing["pending"].get(row["email"])
        if not reason and pending is not None:
            clears, reason = _against_stored(pending, row, present_fields(raw, mapping))
        action = "skip" if reason else ("update" if row["email"] in existing["pending"] else "create")
        planned.append({"row": index, "action": action, "reason": reason, "data": row,
                        **({"clears": clears} if clears and action == "update" else {}),
                        **({"number_owner": number_owner} if number_owner else {})})
    return planned


def existing_state(makerspace, actor=None):
    """What de-duplication compares against: this space's members and pending rows."""
    from apps.makerspaces.models import ImportedMember, MakerspaceMembership, MembershipPlan
    from apps.makerspaces.member_unit_scope import narrow_memberships
    # Staff limited to a unit are not told that an address belongs to a member outside it (decision 2252).
    members = narrow_memberships(MakerspaceMembership.objects.filter(makerspace=makerspace, status="active"),
                                 actor, makerspace.pk, "manage_members")
    member_emails = {(email or "").strip().lower() for email in members.values_list("user__email", flat=True)}
    pending, numbers, blocked, visible, stale = {}, {}, set(), None, []
    holders, held, released = {}, {}, []
    named = True
    if actor is not None:  # a platform admin without a personal-data window is not told whose a number is
        from apps.accounts.pii_presentation import pii_visible
        named = pii_visible(actor, makerspace.pk)
    joined = {}  # the import address of everybody who accepted and is still a member
    if actor is not None:
        from apps.admin_api.bulk_import_members_units import in_scope_imports
        visible = set(in_scope_imports(actor, makerspace, ImportedMember.objects.filter(makerspace=makerspace))
                      .values_list("pk", flat=True))
    rows = ImportedMember.objects.filter(makerspace=makerspace).exclude(status=ImportedMember.Status.CANCELLED)
    for row in rows.select_related("invitation", "membership", "plan"):
        # `invited` only while the invitation is open: a withdrawn or lapsed one is imported afresh.
        if row.status == ImportedMember.Status.INVITED and not (
                row.invitation and row.invitation.state in OPEN_INVITATION_STATES):
            stale.append(row)
            continue
        if row.status in (ImportedMember.Status.INVITED, ImportedMember.Status.RECORD_ONLY) and row.email:
            pending[row.email.lower()] = row
            if visible is not None and row.pk not in visible:  # another unit's row is never overwritten
                blocked.add(row.email.lower())
        if (row.status == ImportedMember.Status.ACCEPTED and row.email and row.membership is not None
                and row.membership.status != "revoked"):
            shown_member = visible is None or row.pk in visible
            joined[row.email.lower()] = "already_member" if shown_member else "open_request_exists"
        if row.external_number:
            numbers[row.external_number] = (row.email or "").lower()
            shown = visible is None or row.pk in visible
            if shown and named:
                holders[row.external_number] = row.name or row.email
            if row.status == ImportedMember.Status.ACCEPTED:
                if row.membership is not None and row.membership.status != "revoked":
                    # Another unit's member is answered like any row outside the unit (decision 2252).
                    held[row.external_number] = "already_member" if shown else "open_request_exists"
                else:
                    released.append(row)  # they left: their record stays, the number can be given again
    plans = {}
    for plan in MembershipPlan.objects.filter(makerspace=makerspace, is_active=True, archived_at__isnull=True):
        plans[plan.name.lower()] = plan
        if plan.slug:
            plans[plan.slug.lower()] = plan
    return {"member_emails": member_emails, "pending": pending, "numbers": numbers, "plans": plans,
            "blocked": blocked, "stale": stale, "holders": holders, "held": held, "released": released,
            "joined": joined}


def counts(planned):
    totals = {"create": 0, "update": 0, "skip": 0}
    for item in planned:
        totals[item["action"]] += 1
    return totals


def preview_payload(headers, mapping, planned):
    def visible(item):
        data = dict(item["data"])
        for key in ("starts_on", "ends_on"):
            data[key] = data[key].isoformat() if isinstance(data[key], date) else None
        return {**item, "data": data}

    return {"headers": list(headers), "mapping": mapping, "suggested_mapping": suggest_mapping(headers),
            "counts": counts(planned), "rows": [visible(item) for item in planned[:PREVIEW_ROWS]],
            # Every person who would lose a stored value, also past the rows shown (decision 2357).
            "clears": [{"row": item["row"], "email": item["data"]["email"], "fields": item["clears"]}
                       for item in planned if item.get("clears")],
            "total_rows": len(planned)}
