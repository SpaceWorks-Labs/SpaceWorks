# Verify a certificate

## Route(s)

- `/certificates/verify/:verificationId`

**Audience** Anonymous with verification link. The verification ID must resolve. Revoked certificates conceal holder information.

## What the page does

Check the certificate’s status. The page can compare a selected file with the published fingerprint and shows loading, unavailable and revoked results.

## What changed for 1.0.0 and why

- Public verification gained a file fingerprint check and holder-name controls so recipients can validate an export and revoked certificates protect the holder. `9e09d1588`, `a01362e89`

## Backend it talks to

GET `/public/event-certificates/:verificationId/verify/`. Key `['certificate-verification', verificationId]`.

## Source

- [frontend/src/features/events/eventPresentation/CertificateVerificationPage.tsx](../../frontend/src/features/events/eventPresentation/CertificateVerificationPage.tsx)
