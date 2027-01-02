"""One-way fingerprints of check-in codes for the offline roster (decision 2330).

Staff limited to one unit check in everyone at the door, but their downloaded roster must not be a list of other
people's codes. For guests outside the unit it carries `sha256(salt:code)`; the device hashes what it scans the same
way (`frontend/src/features/staff/offlineScanMatch.ts`) and syncs the code it really scanned. The codes are random
(122 bits or more), so a fingerprint cannot be guessed back; the salt is new for each downloaded roster, so two
rosters cannot be compared.
"""
import hashlib
import secrets


def new_salt():
    return secrets.token_hex(16)


def _as_the_sync_reads_it(code):
    """`services_checkin_sync._registration_for`: a UUID in any case, a `SWEC2.` code only exactly as issued."""
    code = code.strip()
    return code if code.lower().startswith("swec2.") else code.lower()


def fingerprint(salt, code):
    return hashlib.sha256(f"{salt}:{_as_the_sync_reads_it(code)}".encode()).hexdigest()
