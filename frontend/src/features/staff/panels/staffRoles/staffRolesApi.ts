import { t } from "@lingui/core/macro";
import { staffRequest } from "../../../../lib/api";
import { placeFieldErrors, StructuredApiError } from "../../../../lib/api/errors";
import type { StaffRole } from "../rolesApi";
import type { ScopeMachine } from "./MachineScopePicker";

/** A staff row is a role set on a person's own account, never a separate account. */
export type StaffRoleRow = {
  id: number; user_id: number; username: string; display_name: string; email: string;
  roles: string[]; machine_type_ids: number[]; status: "active" | "revoked"; mfa_enabled: boolean;
  /** Decision 282: single machines alongside whole types, and both with names for the scope chips. */
  machine_ids?: number[]; machine_types?: { id: number; name: string }[]; machines?: ScopeMachine[];
  granted_at: string; revoked_at: string | null; revocation_reason: string;
  can: { change_roles: boolean; revoke: boolean; restore: boolean; reset_mfa: boolean };
  pii_masked?: boolean;
};
export type GrantableRole = { slug: string; name: string; combinable: boolean };
export type StaffRolesPolicy = {
  grantable_roles: GrantableRole[]; can_manage_space_managers: boolean;
  email_invites_available: boolean; machine_types: { id: number; name: string }[];
  /** Every machine of this space, and the roles a machine scope applies to (machine_manager, technician). */
  machines?: ScopeMachine[]; scoped_role_slugs?: string[];
  /** The units and groupings this viewer is limited to; everyone they add gets the same limit. Empty = the whole space. */
  limited_to?: string[];
};
export type StaffRolesPage = { count: number; next: string | null; previous: string | null; results: StaffRoleRow[]; policy: StaffRolesPolicy };
export type GrantBody = { roles: string[]; machine_type_ids: number[]; machine_ids: number[] } & ({ user_id: number } | { email: string; expires_in_days?: number });
export type GrantResult = { kind: "granted" | "invited"; staff_role: StaffRoleRow | null; invitation_id: number | null; delivery_status: string | null };
export type StaffInvitation = {
  id: number; email: string; role_name: string; roles: string[]; machine_type_ids: number[]; machine_ids?: number[];
  machine_types?: { id: number; name: string }[]; machines?: ScopeMachine[];
  expires_at: string; accepted_at: string | null; revoked_at: string | null; created_at: string; pii_masked?: boolean;
};
export type InvitationsPage = { count: number; next: string | null; previous: string | null; results: StaffInvitation[] };

export const staffRolesKey = (space: number) => ["staff-roles", space] as const;
export const invitationsKey = (space: number) => ["staff", "invitations", space] as const;
export const spaceRolesKey = (space: number) => ["staff", "roles", space] as const;

const base = (space: number) => `/admin/makerspaces/${space}/staff-roles/`;
const invitations = (space: number) => `/admin/makerspaces/${space}/staff-invitations`;
const post = <T>(path: string, body: object = {}) => staffRequest<T>(path, { method: "POST", body: JSON.stringify(body) });

export const listStaffRoles = (space: number, page: number, includeRevoked: boolean, role = "") =>
  staffRequest<StaffRolesPage>(`${base(space)}?page=${page}&include_revoked=${includeRevoked ? 1 : 0}${role ? `&role=${encodeURIComponent(role)}` : ""}`);
export const grantStaffRole = (space: number, body: GrantBody) => post<GrantResult>(base(space), body);
export const changeStaffRole = (space: number, id: number, body: { roles?: string[]; machine_type_ids?: number[]; machine_ids?: number[] }) =>
  staffRequest<StaffRoleRow>(`${base(space)}${id}/`, { method: "PATCH", body: JSON.stringify(body) });
export const revokeStaffRole = (space: number, id: number, reason: string) => post<StaffRoleRow>(`${base(space)}${id}/revoke/`, { reason });
export const restoreStaffRole = (space: number, id: number) => post<StaffRoleRow>(`${base(space)}${id}/restore/`);
export const resetStaffMfa = (space: number, id: number, reason: string) =>
  post<{ reset: true; rule: string }>(`${base(space)}${id}/mfa-reset`, { reason });
export const listStaffInvitations = (space: number, page: number) => staffRequest<InvitationsPage>(`${invitations(space)}?page=${page}`);
export const resendStaffInvitation = (space: number, id: number) =>
  post<StaffInvitation & { delivery_status: string }>(`${invitations(space)}/${id}/resend`);
export const revokeStaffInvitation = (space: number, id: number) => post<StaffInvitation>(`${invitations(space)}/${id}/revoke`);
export const listSpaceRoles = (space: number) => staffRequest<StaffRole[]>(`/admin/makerspaces/${space}/roles`);

// Built when the error is shown (never at import), so the copy follows the active language.
const errorCopy = (): Record<string, string> => ({
  last_manager: t`Someone must stay who can change the settings of the whole space, and a manager with a limit cannot. First make someone else Space Manager, or remove another manager's limit.`,
  self_change: t`You can't change your own staff roles. Ask another Space Manager or the platform administrator.`,
  not_community_member: t`Only community members of this space can be granted a role here. Invite them by email instead.`,
  already_staff: t`This person already has a staff row here. Change or restore it.`,
  quota_exceeded: t`This makerspace has reached its staff limit.`,
  tenant_gated: t`This makerspace is temporarily read-only.`,
  space_manager_superadmin_only: t`Only the platform administrator manages Space Managers.`,
  mfa_reset_not_allowed: t`You can't reset this person's authenticator. Ask the platform administrator.`,
  invite_email_mismatch: t`This invitation was sent to a different email address. Sign in with that address, or ask for a new invitation.`,
  unit_scope_forbids: t`Your access is limited to part of this space. Ask a Space Manager of the whole space.`,
  recent_reauth_required: t`Confirm it's you, then try again. Changing staff access needs a recent sign-in.`,
});

/** Friendly copy for the refusal codes the staff-roles API returns; the server message otherwise. */
export function staffRoleErrorText(error: unknown) {
  const copy = errorCopy();
  if (error instanceof StructuredApiError && error.code && copy[error.code]) return copy[error.code];
  return error instanceof Error ? error.message : t`Something went wrong. Try again.`;
}

/** The role-form fields a 400 can name; their messages sit under the picker, everything else in the alert. */
export const STAFF_ROLE_FIELDS = ["roles", "machine_type_ids", "machine_ids", "email", "user_id"] as const;
export function staffRoleFormErrors(error: unknown) {
  return placeFieldErrors(error, STAFF_ROLE_FIELDS, error ? staffRoleErrorText(error) : "");
}

/** Why a row offers no controls, so an absent button is never a silent dead end (decision 1122). */
export function noControlsReason(row: StaffRoleRow, policy: StaffRolesPolicy | undefined, currentUserId?: number) {
  if (row.can.change_roles || row.can.revoke || row.can.restore || row.can.reset_mfa) return "";
  if (currentUserId !== undefined && row.user_id === currentUserId) return t`This is you. Another Space Manager or the platform administrator changes your roles.`;
  if (row.roles.includes("space_manager") && !policy?.can_manage_space_managers) return t`Only the platform administrator changes a Space Manager's roles.`;
  return "";
}

export function deliveryText(status: string | null | undefined) {
  if (status === "already_created") return t`This invitation is already open.`;
  if (status === "sent") return t`Invitation email sent.`;
  if (status === "pending" || status === "sending") return t`Invitation email queued. It is being sent now.`;
  if (status === "unavailable") return t`The invitation could not be sent because email isn't working for this space. Ask your platform administrator to check it, then resend from Invitations.`;
  return t`The email could not be sent; ask them to check the address and resend.`;
}

/** Roles whose reach a machine scope narrows; the policy names them, these two are the fallback. */
export const scopedRoles = (policy: StaffRolesPolicy | undefined) => policy?.scoped_role_slugs ?? ["machine_manager", "technician"];
export const needsMachineScope = (policy: StaffRolesPolicy | undefined, roles: string[]) => roles.some(role => scopedRoles(policy).includes(role));

const humanize = (slug: string) => slug.split("_").map(word => word.charAt(0).toUpperCase() + word.slice(1)).join(" ");
export const roleNames = (policy: StaffRolesPolicy | undefined, slugs: string[]) =>
  slugs.map(slug => policy?.grantable_roles.find(role => role.slug === slug)?.name ?? humanize(slug)).join(" + ");
