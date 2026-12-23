# auth

Everything around signing in: password, passkey and provider sign-in, two-step sign-in, account restore, known devices
and staff invitations.

## Screens

Main components: `AccountRestorePage`, `ConsolePasswordResetPage`, `HostedIdpCallbackPage`, `MfaAccountPage`,
`NotMePage`, `StaffInvitationAcceptPage`, `GithubAppCallbackPage`, `AccountRestorePhone`, `AccountRestoreSocial`,
`AuthShowcase`, `AuthStepCard`, `EnrolPasskeyInPlace`, `HostedIdpButtons`, `KnownDevicesList`. 22 smaller components
sit beside them.

## Routes

- `/account/restore`: `AccountRestorePage`
- `/admin/reset-password`: `ConsolePasswordResetPage`
- `/auth/supabase/callback`: `HostedIdpCallbackPage`
- `/mfa`: `MfaAccountPage`
- `/security/not-me`: `NotMePage`
- `/staff-invitations/accept`: `StaffInvitationAcceptPage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `knownDevicesApi.ts`, `mfaApi.ts`, `notMeApi.ts`, `passkeys/passkeyApi.ts`, `phoneAuthApi.ts`,
`reauthenticationApi.ts`.
- Shared helpers: `staffRequest`, `publicV1Request`, `setAccessToken`, `refreshAccessToken`, `clearAccessToken`,
`memberRequest`.
- `queryKey` roots: `knownDevices`, `passkeys`, `public-sign-in-config`, `reauthentication-status`, `staff`.
- Invalidates: `staff`.

## Who can see it

Anyone who is signing in; the account screens need a signed-in person.
