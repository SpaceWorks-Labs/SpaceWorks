# Edit your profile

## Route(s)

- `/member/profile`

**Audience** Signed-in person. Uses the person session. Publication is controlled by the account owner.

## What the page does

Edit profile information, photo and public visibility and open your published profile. Loading and errors are distinct from a profile with no photo or published sections.

## What changed for 1.0.0 and why

- Profile editing and saved details were polished together with audited downloads (FP2-D). `15b32e2c2`
- Username prefill stops repeating so the user can continue editing. `6e2b35ee4`

## Backend it talks to

Profile and photo endpoints through the profile API modules. Photo and publication reads are scoped to the signed-in account.

## Source

- [frontend/src/features/profile/MemberProfilePage.tsx](../../frontend/src/features/profile/MemberProfilePage.tsx)
