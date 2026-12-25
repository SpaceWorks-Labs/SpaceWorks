"""Read a decisions file and find every mistake in it before the import starts (decision 2340).

Everything is said at once, by entry number and never by address. The rules themselves are the ones of
the console (``ImportIdentityDecisionSerializer``); this module only says them in the operator's words.
"""
import codecs
import hmac
import json

from django.utils.translation import gettext

from apps.backup.digests import sha256_file

from .models_import_job import ImportIdentityDecision
from .selfhost_move_import import SelfHostImportError

LINK = ImportIdentityDecision.IdentityResolution.LINK_EXISTING
SHOWN = 20


def read_decisions(path):
    """The parsed file. Notepad may save it as UTF-8 with BOM or as UTF-16; both are read."""
    data = path.read_bytes()
    encoding = "utf-16" if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else "utf-8-sig"
    try:
        return json.loads(data.decode(encoding))
    except UnicodeError:
        raise SelfHostImportError("decisions_unreadable", gettext(
            "The decisions file is not saved as UTF-8. Save it as UTF-8 and try again.")) from None
    except json.JSONDecodeError as exc:
        raise SelfHostImportError("decisions_unreadable", gettext(
            "The decisions file has a mistake at line %(line)s, often a missing or extra comma there or just before it. "
            "Correct it and try again.") % {"line": exc.lineno}) from None


def checked_decisions(data, archive, sha256):
    """The decisions the import stores, or one refusal that lists every mistake. Creates nothing."""
    from .archive_stream import PortableArchive
    from .import_staging import decrypted_archive

    archive_id, entries = _shape(data)
    if archive_id != sha256 and (archive_id or any(entry.get("identity_resolution") == LINK for entry in entries)):
        raise SelfHostImportError("decisions_other_archive", gettext(
            "This decisions file does not belong to this archive, and the same numbers can be other people. "
            "Make a new one with --decisions-draft. Nothing was imported."))
    if not hmac.compare_digest(sha256_file(archive), sha256):
        raise SelfHostImportError("archive_mismatch", gettext("The file does not match this checksum."))
    with decrypted_archive(archive) as (root, _carried):
        portable = PortableArchive(root)
        people = {str(row["id"]): row for row in portable.rows("accounts.User")}
        signs_in = signs_in_ids(portable)
    clean, problems = _entry_problems(entries)
    problems += _archive_problems(entries, clean, people)
    problems += _account_problems(clean, people, signs_in)
    if problems:
        refuse(problems)
    return list(clean.values())


def refuse(problems):
    more = len(problems) - SHOWN
    lines = "".join(f"\n- {problem}" for problem in problems[:SHOWN]) + (f"\n+{more}" if more > 0 else "")
    raise SelfHostImportError("decisions_refused", gettext(
        "The decisions need these corrections. Nothing was imported.%(lines)s") % {"lines": lines})


def _shape(data):
    archive_id, entries = (data.get("archive"), data.get("people")) if isinstance(data, dict) else (None, data)
    if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
        raise SelfHostImportError("decisions_unreadable", gettext(
            "The decisions file does not have the form that --decisions-draft writes. Make a new one."))
    return archive_id, entries


def _entry_problems(entries):
    """``({number: valid entry}, problems)`` for what the file alone can tell."""
    from .serializers import ImportIdentityDecisionSerializer

    advice = {
        "source_user_id": gettext("source_user_id must be the number the draft wrote"),
        "identity_resolution": gettext("write link_existing or create_walk_in as identity_resolution"),
        "membership_disposition": gettext("write import_membership or no_membership as membership_disposition"),
        "target_user_id": gettext("target_user_id is the number of the account here for link_existing, else null"),
        "grant_staff_roles": gettext("grant_staff_roles is true or false for link_existing, else null"),
        "without_address": gettext("without_address is true or false, and true only for create_walk_in"),
        "other_address": gettext("other_address is true or false, and true only for link_existing"),
    }
    clean, problems, seen = {}, [], set()
    for position, entry in enumerate(entries, start=1):
        number = str(entry.get("source_user_id") or "")
        check = ImportIdentityDecisionSerializer(data={k: v for k, v in entry.items() if v is not None})
        wrong = [] if check.is_valid() else [field for field in advice if field in check.errors]
        # Left out means no; the draft's null is a question nobody has answered yet.
        if entry.get("identity_resolution") == LINK and entry.get("grant_staff_roles", False) is None:
            wrong.append("grant_staff_roles")
        name = gettext("Entry %(number)s") % {"number": number} if number else (
            gettext("The entry at place %(place)s") % {"place": position})
        if wrong:
            problems.append(f"{name}: {'; '.join(advice[field] for field in wrong)}.")
        elif number in seen:
            problems.append(gettext("Entry %(number)s is there more than once: keep one.") % {"number": number})
        else:
            clean[number] = check.validated_data
        seen.add(number)
    accounts = {}
    for number, item in clean.items():
        if item.get("target_user_id"):
            accounts.setdefault(item["target_user_id"], []).append(number)
    problems += [gettext(
        "Entries %(people)s link to the same account %(account)s: link one, choose create_walk_in for the rest.")
        % {"people": ", ".join(numbers), "account": account}
        for account, numbers in accounts.items() if len(numbers) > 1]
    return clean, problems


def _archive_problems(entries, clean, people):
    from apps.makerspaces.serializers_guest_passes import masked_email

    given = {str(entry.get("source_user_id") or ""): entry for entry in entries}
    problems = [gettext("Entry %(number)s is nobody in this archive: remove it.") % {"number": number}
                for number in given if number and number not in people]
    missing = [number for number in people if number not in given]
    if missing:
        problems.append(gettext("There is no entry for %(people)s: copy them from a new draft.")
                        % {"people": _some(missing)})
    for number, entry in given.items():
        if number not in people:
            continue
        row, linked = people[number], number in clean and clean[number]["identity_resolution"] == LINK
        if ("masked_email" in entry or linked) and entry.get("masked_email") != masked_email(row.get("email")):
            problems.append(gettext(
                "Entry %(number)s: masked_email is not the address of this person. Entries were mixed up, or the "
                "file is from another archive: make a new draft.") % {"number": number})
        if linked and (row.get("account_kind", "member") != "member" or row.get("deletion_requested_at")
                       or row.get("account_purged_at")):
            problems.append(gettext("Entry %(number)s is a closed or technical account: choose create_walk_in.")
                            % {"number": number})
    return problems


def _account_problems(clean, people, signs_in):
    linked = {number: item["target_user_id"] for number, item in clean.items() if item.get("target_user_id")}
    usable = usable_accounts(linked.values())
    problems = [gettext("Entry %(number)s: account %(account)s is not a person's account here.")
                % {"number": number, "account": account}
                for number, account in linked.items() if account not in usable]
    problems += [gettext(
        "Entry %(number)s: account %(account)s here has another address, or one of the two has none. Check the number. If "
        "it is really the same person, set other_address to true.") % {"number": number, "account": linked[number]}
        for number in address_differences(clean.values(), people) if linked[number] in usable]
    created = [people[number] for number, item in clean.items()
               if number in people and number in signs_in and number not in linked and not item.get("without_address")]
    return problems + address_problems(created)


def address_differences(decisions, people):
    """Archived ids of the people linked to an account here with another address, unless the entry confirms it with
    ``other_address``: a mistyped or swapped account number would join two strangers for good (backend-B07-r6 F2)."""
    from apps.accounts.models import User

    linked = {str(item["source_user_id"]): item["target_user_id"] for item in decisions
              if item["identity_resolution"] == LINK and not item.get("other_address") and str(item["source_user_id"]) in people}
    here = {pk: _plain(email) for pk, email in User._base_manager.filter(
        pk__in=list(linked.values())).values_list("pk", "email")} if linked else {}
    return sorted((number for number, account in linked.items()
                   if not here.get(account) or here[account] != _plain(people[number].get("email"))),
                  key=lambda number: (len(number), number))


def _plain(address):
    return (address or "").strip().lower()


def address_refusals(decisions, people, signs_in):
    """Archived ids of the people this import would create with a sign-in although an account here already uses
    their address: ``portable_people.create_signing_person`` refuses each one, so the console asks first and
    offers ``without_address`` for exactly these (import-without-address)."""
    created = []
    for item in decisions:
        number = str(item["source_user_id"])
        if item["identity_resolution"] != LINK and not item.get("without_address") and number in people and number in signs_in:
            created.append(people[number])
    return sorted(address_holders(created), key=lambda number: (len(number), number))


def usable_accounts(ids):
    from apps.accounts.models import User
    from apps.accounts.staff_identity import person_q

    return set(User._base_manager.filter(
        person_q(), pk__in=list(ids), retired_at__isnull=True, merged_into__isnull=True).values_list("pk", flat=True))


def address_holders(rows):
    """``{archived number: (account here, address confirmed)}``, by the rule the import itself uses."""
    from django.db.models.functions import Lower

    from apps.accounts.models import User
    from apps.accounts.staff_identity import account_q

    wanted = {str(row["id"]): _plain(row.get("email")) for row in rows}
    held = {address: (pk, confirmed is not None) for address, pk, confirmed in User._base_manager.annotate(
        address=Lower("email")).filter(account_q(), address__in=[value for value in wanted.values() if value])
        .values_list("address", "pk", "email_verified_at")}
    return {number: held[address] for number, address in wanted.items() if address in held}


def address_problems(rows):
    return [holder_text(number, account, confirmed)
            for number, (account, confirmed) in address_holders(rows).items()]


def holder_text(number, account, confirmed):
    state = gettext("confirmed") if confirmed else gettext("never confirmed")
    return gettext(
        "Entry %(number)s: account %(account)s here has the same address (%(state)s). The same person: choose "
        "link_existing and target_user_id %(account)s. Somebody else: choose create_walk_in and set "
        "without_address to true.") % {"number": number, "account": account, "state": state}


def signs_in_ids(portable):
    """Numbers of the people whose sign-in travels. A walk-in never has one (credential_block.credentials_of)."""
    from .credential_block import BLOCK_PATH

    if not (portable.root / BLOCK_PATH).is_file():
        return set()
    return {str(entry["source_user_id"]) for entry in portable.json(BLOCK_PATH)["entries"]}


def _some(numbers):
    more = len(numbers) - SHOWN
    return ", ".join(numbers[:SHOWN]) + (f" +{more}" if more > 0 else "")
