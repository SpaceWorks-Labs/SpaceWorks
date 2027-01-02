"""The superadmin's way back in, from a shell on the server only (decision 2289).

On a running server it removes every second factor and prints a one-time sign-in link; the password
stays as it is and is never shown. Right after a disaster restore every password is gone and only
password sign-in is open, so there it makes a new password for the account that lifts the quarantine.
"""
import secrets

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts import superadmin_recovery
from apps.accounts.models import User
from apps.backup.models import DeploymentRecoveryState
from apps.backup.recovery import set_recovery_principal

NO_PASSWORD = (
    "This account has no password, and two-step sign-in cannot be set up without one. Set one first: stop here and run\n"
    "  bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management "
    "python manage.py changepassword %(username)s\n"
    "Then run this command again. A password that is set later ends the link.")


class Command(BaseCommand):
    help = ("Let a superadmin who lost every second factor sign in again. After a disaster restore it also "
            "makes a new password.")

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("--yes", action="store_true", help="Do not ask to type the username again.")
        parser.add_argument("--reset-mfa", action="store_true",
                            help="No longer needed: the second factors are always removed.")
        parser.add_argument("--password", help="Only after a disaster restore: use this password, not a generated one.")

    def handle(self, *args, **options):
        user = User.objects.filter(username=options["username"]).first()
        if user is None:
            raise CommandError("The existing superadmin was not found.")
        mode = DeploymentRecoveryState.objects.filter(pk=1).values_list("mode", flat=True).first()
        if mode == DeploymentRecoveryState.Mode.QUARANTINED:
            return self._after_restore(user, options.get("password") or secrets.token_urlsafe(24))
        if mode != DeploymentRecoveryState.Mode.NORMAL:
            raise CommandError("A restore or a move is running. Wait until it has ended. Nothing was changed.")
        if options.get("password"):
            raise CommandError("--password works only after a disaster restore. To set a new password use "
                               "changepassword. Nothing was changed.")
        try:
            superadmin_recovery.assert_recoverable(user)
            has_password = user.has_usable_password()
            if not has_password:
                self.stdout.write(NO_PASSWORD % {"username": user.username})
            self._confirm(user, options["yes"])
            link = superadmin_recovery.recover(user)
        except superadmin_recovery.RecoveryRefused as exc:
            raise CommandError(f"{exc} Nothing was changed.") from exc
        minutes = int(superadmin_recovery.LINK_TTL.total_seconds() // 60)
        self.stdout.write(f"Recovered superadmin: {user.username}")
        self.stdout.write("The authenticator, passkeys and recovery codes are removed, and every session and "
                          "personal token has ended.")
        self.stdout.write(f"Open this link to sign in. It works once, for {minutes} minutes. Do not share it:")
        self.stdout.write(link)
        self.stdout.write("Then set up two-step sign-in again. Your password has not changed." if has_password else
                          "This account still has no password, so this link is its only way in.")
        self.stdout.write(f"The e-mail address of this account is {user.email}. Password resets go there."
                          if user.email else "This account has no e-mail address, so nobody can reset its password.")
        self.stdout.write("If that is not your address, correct it in /control/ and set a new password at once: "
                          "someone else may have been signed in.")
        told, everyone = superadmin_recovery.tell_superadmins(user)
        if not told:
            self.stderr.write("No e-mail could be sent. Tell the other superadmins yourself.")
        elif told < everyone:
            self.stderr.write("Not every superadmin could be told by e-mail. Tell the others yourself.")

    def _confirm(self, user, yes):
        if yes:
            return
        self.stdout.write(f"This removes every second factor of {user.username} and signs the account out everywhere.")
        try:
            typed = input("Type the username again to go on: ")
        except EOFError:
            typed = ""
        if typed.strip() != user.username:
            raise CommandError("The username does not match. Nothing was changed.")

    def _after_restore(self, user, password):
        from apps.accounts.mfa_recovery import reset_superadmin_mfa
        try:
            with transaction.atomic():
                user = set_recovery_principal(user, password)
                # A second step cannot be answered in quarantine, so a factor would keep the door shut.
                reset_superadmin_mfa(user)
        except Exception as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Recovered superadmin: {user.username}")
        self.stdout.write(f"One-time displayed password: {password}")
