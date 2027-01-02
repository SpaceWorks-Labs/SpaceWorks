import type { MakerspaceForm } from "../UsersModals";

export const emptyMakerspaceForm: MakerspaceForm = {
  name: "",
  public_code: "",
  slug: "",
  location: "",
};
export function makerspacePayload(form: MakerspaceForm) {
  return {
    ...(form.organization === "new"
      ? { organization_name: (form.organization_name ?? form.name).trim() }
      : form.organization ? { organization_id: form.organization.id } : {}),
    creation_setup: {
      ...(form.profile ? { profile: form.profile } : {}),
      ...(form.modules ? { modules: form.modules } : {}),
    },
    ...(form.install_profile_id ? { install_profile_id: form.install_profile_id } : {}),
    // Sent only for an organization workspace, so a makerspace creation body is unchanged.
    ...(form.kind === "organization" ? { kind: "organization" as const } : {}),
    name: form.name.trim(),
    public_code: form.public_code.trim(),
    slug: form.slug.trim(),
    location: form.location.trim(),
  };
}
