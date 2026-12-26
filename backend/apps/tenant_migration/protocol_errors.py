from django.utils.translation import gettext


class TenantMigrationProtocolError(RuntimeError):
    """Base class for fail-closed cutover protocol errors."""


class PairingError(TenantMigrationProtocolError):
    pass


class ReceiptValidationError(TenantMigrationProtocolError):
    pass


class ReceiptReplayError(TenantMigrationProtocolError):
    pass


class TransitionConflictError(TenantMigrationProtocolError):
    pass


class ReceiptWithdrawnError(TenantMigrationProtocolError):
    code = "receipt_withdrawn"

    def __init__(self):
        super().__init__(gettext(
            "This space was opened again here, so its switch-over receipt is withdrawn. Export the space again to move it."))


class TenantStateAdapterError(TenantMigrationProtocolError):
    pass


class ClosureAdmissionError(TenantMigrationProtocolError):
    code = "closure_admission_failed"

    def __init__(self, detail, *, model="", edge=""):
        self.model = model
        self.edge = edge
        super().__init__(detail)


class ClosureChangedError(ClosureAdmissionError):
    code = "closure_changed"


class ImportStateError(TenantMigrationProtocolError):
    code = "import_state_conflict"


class UploadOffsetMismatchError(ImportStateError):
    code = "offset_mismatch"

    def __init__(self, upload_received_bytes):
        self.upload_received_bytes = upload_received_bytes
        super().__init__("The upload offset does not match the bytes already received.")


class UploadIncompleteError(ImportStateError):
    code = "upload_incomplete"


class MembershipDependencyError(TenantMigrationProtocolError):
    code = "membership_dependency_conflict"


class AddressHeldHere(ValueError):
    """Created people with a sign-in whose address an account here already uses (import-without-address).

    The console shows the message and offers ``without_address`` for exactly ``numbers``, the archived ids.
    """
    code = "address_held_here"

    def __init__(self, numbers):
        self.numbers = list(numbers)
        super().__init__(gettext(
            "An account here already uses the address of %(count)s person(s) below. For each one, link that account, "
            "or add them as a walk-in without address or sign-in.") % {"count": len(self.numbers)})


class AddressDiffers(ValueError):
    """Linked people whose account here has another address, not confirmed with ``other_address`` (backend-B07-r6 F2)."""
    code = "address_differs"

    def __init__(self, numbers):
        self.numbers = list(numbers)
        super().__init__(gettext(
            "The account chosen for %(count)s person(s) below has another address, or one of the two has none. Check each "
            "one, and confirm it if it is really the same person.") % {"count": len(self.numbers)})


class AccountUnlinkable(ValueError):
    """Linked people whose account here is closed, erased or a walk-in given staff roles (backend-B07-r8 F2)."""
    code = "account_unlinkable"

    def __init__(self, numbers):
        self.numbers = list(numbers)
        super().__init__(gettext(
            "The account chosen for %(count)s person(s) below is closed, erased or cannot hold their staff roles. "
            "Choose another account, or add them as a walk-in.") % {"count": len(self.numbers)})
