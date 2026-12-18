# Technician invitation

## Route(s)

- `/technician-opt-in/:token`
- `/m/:slug/technician-opt-in/:token`

**Audience** Invited recipient. The page checks the invitation token before allowing opt-in.

## What the page does

Review the invitation and choose whether to opt in. Shows loading and failed or expired invitations separately from confirmation.

## What changed for 1.0.0 and why

- Technician opt-in was added with the directory and Repairs workflow so people can choose to be available for repair work (L16). `88fbdf77e`

## Backend it talks to

Read and submit `/public/technician-opt-in/:token`. Key `['technician-opt-in', token]`.

## Source

- [frontend/src/features/repairs/TechnicianOptInPage.tsx](../../frontend/src/features/repairs/TechnicianOptInPage.tsx)
