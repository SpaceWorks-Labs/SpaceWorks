import { t } from "@lingui/core/macro";
export type SetupState = {
  profile_set: boolean; logo_set?: boolean; hours_set: boolean; first_item_added: boolean; staff_invited: boolean; modules_chosen: boolean;
  /** Left out by older servers; `null` where Membership is off. */
  contact_email_set?: boolean; public_page_published?: boolean; plan_created?: boolean | null; waiver_published?: boolean | null;
};
export function setupSteps(state: SetupState, modules: readonly string[]) {
  return [
    // `section` deep-links a Settings subpage (/admin/settings/<section>).
    { key: "profile_set", label: t`Add your address`, tab: "settings", section: "general" },
    // Older servers do not send logo_set; the step is then left out rather than shown as never done.
    ...(state.logo_set === undefined ? [] : [{ key: "logo_set", label: t`Add your logo`, tab: "settings", section: "branding" }]),
    { key: "hours_set", label: t`Set opening hours`, tab: "settings", section: "general" },
    ...(modules.includes("public_inventory") ? [{ key: "first_item_added", label: t`Add your first item`, tab: "inventory" }] : []),
    { key: "staff_invited", label: t`Invite staff`, tab: "users" },
    { key: "modules_chosen", label: t`Choose what your space runs`, tab: "modules" },
    ...(state.contact_email_set === undefined ? [] : [{ key: "contact_email_set", label: t`Add a contact email`, tab: "settings", section: "general" }]),
    ...(typeof state.plan_created !== "boolean" ? [] : [{ key: "plan_created", label: t`Create a membership plan`, tab: "members", query: "section=plans" }]),
    ...(typeof state.waiver_published !== "boolean" ? [] : [{ key: "waiver_published", label: t`Publish your waiver`, tab: "members", query: "section=waivers" }]),
    ...(state.public_page_published === undefined ? [] : [{ key: "public_page_published", label: t`Publish your public page`, tab: "settings", section: "branding" }]),
  ].map(step => ({ ...step, complete: state[step.key as keyof SetupState] === true }));
}
