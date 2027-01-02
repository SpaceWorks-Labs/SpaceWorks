"""The code an applicant shares so a member can vouch (decision 2127): unguessable, unlike an application number."""
import secrets

# No 0/O, 1/I/L: the code is read out loud and typed on a phone.
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
LENGTH = 8


def new_vouch_code():
    return "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))


def normalise_vouch_code(raw):
    """The typed code as stored, or "" when it cannot be one (an application number never is)."""
    code = "".join(ch for ch in str(raw).upper() if ch not in " -")
    return code if len(code) == LENGTH and set(code) <= set(ALPHABET) else ""
