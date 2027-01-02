import { useMutation } from "@tanstack/react-query";
import { fireEvent, screen, within } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, it, vi } from "vitest";

import { expectPlaced, mount, serveRefusal, UNKNOWN } from "./fieldErrors400.helpers";
import { InviteLinksManager } from "../membershipLifecycle/InviteLinksManager";
import { useOrganizations } from "../organizationsApi";
import { Categories } from "../panels/Categories";
import { ContainerCreateModal } from "../panels/ContainerCreateModal";
import type { Makerspace } from "../panels/shared";
import { CreateMakerspaceModal } from "../panels/usersModals/CreateMakerspaceModal";
import type { MakerspaceForm } from "../panels/usersModals/types";
import { VendorsPanel } from "../panels/VendorsPanel";
import { UnitEditDialog } from "../units/UnitEditDialog";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async (original) => ({ ...await original<object>(), staffRequest }));
vi.mock("../organizationsApi", () => ({ useOrganizations: vi.fn() }));
vi.mock("../SpacePackProfilePicker", () => ({ SpacePackProfilePicker: () => null }));

// UX-B open P2 "400s on one line in multi-field forms" (inventory, units, members and space creation): each
// message on the field it names, the typed value kept, a key the form does not show in the form's alert.
const serve = (body: Record<string, unknown>, reads?: (path: string) => unknown) => serveRefusal(staffRequest, body, reads);
const space = { id: 7, slug: "forge", name: "Forge", enabled_features: [], enabled_modules: [] } as unknown as Makerspace;

beforeEach(() => {
  staffRequest.mockReset();
  vi.mocked(useOrganizations, { partial: true }).mockReturnValue({ data: { count: 0, next: null, previous: null, results: [] }, isLoading: false, error: null });
});

describe("400 field errors on inventory forms", () => {
  it("ContainerCreateModal puts a refused label on the Label field", async () => {
    serve({ label: ["A container with this label already exists."], makerspace_id: [UNKNOWN] });
    mount(<ContainerCreateModal makerspaceId={7} open onClose={vi.fn()} onCreated={vi.fn()} />);
    const label = screen.getByRole("textbox", { name: "Label" });
    fireEvent.change(label, { target: { value: "Bin 4" } });
    fireEvent.click(screen.getByRole("button", { name: "Create container" }));
    await expectPlaced(label, "A container with this label already exists.", "Bin 4");
  });

  it("VendorsPanel puts a refused email on the vendor's Email field", async () => {
    serve({ email: ["Enter a valid email address."], makerspace: [UNKNOWN] });
    mount(<MemoryRouter><VendorsPanel makerspaceId={7} onBack={vi.fn()} /></MemoryRouter>);
    fireEvent.click((await screen.findAllByRole("button", { name: "Add vendor" }))[0]);
    const dialog = screen.getByRole("dialog");
    fireEvent.change(within(dialog).getByRole("textbox", { name: "Company name" }), { target: { value: "Acme" } });
    const email = within(dialog).getByRole("textbox", { name: "Email" });
    fireEvent.change(email, { target: { value: "sales@acme.test" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add vendor" }));
    await expectPlaced(email, "Enter a valid email address.", "sales@acme.test");
  });

  it("Categories puts a refused slug on the Add category Slug field", async () => {
    serve({ slug: ["Category with this slug already exists."], makerspace: [UNKNOWN] }, () => ({ count: 0, results: [] }));
    mount(<MemoryRouter><Categories makerspace={space} /></MemoryRouter>);
    fireEvent.click((await screen.findAllByRole("button", { name: "Add category" }))[0]);
    const dialog = screen.getByRole("dialog");
    fireEvent.change(within(dialog).getByRole("textbox", { name: "Name" }), { target: { value: "Hand tools" } });
    const slug = within(dialog).getByRole("textbox", { name: "Slug" });
    fireEvent.change(slug, { target: { value: "hand-tools" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add category" }));
    await expectPlaced(slug, "Category with this slug already exists.", "hand-tools");
  });
});

describe("400 field errors on unit and member forms", () => {
  it("UnitEditDialog puts a refused name on the Name field", async () => {
    serve({ name: ["Ensure this field has no more than 120 characters."], parent_id: [UNKNOWN] });
    mount(<UnitEditDialog makerspaceId={7} target={{ kind: "create", parent: null }} units={[]} levels={[]} onClose={vi.fn()} onSaved={vi.fn()} />);
    const name = screen.getByRole("textbox", { name: "Name" });
    fireEvent.change(name, { target: { value: "North wing" } });
    fireEvent.click(screen.getByRole("button", { name: "Add unit" }));
    await expectPlaced(name, "Ensure this field has no more than 120 characters.", "North wing");
  });

  it("InviteLinksManager puts a refused label on the new link's Label field", async () => {
    serve({ label: ["Ensure this field has no more than 120 characters."], grouping_values: [UNKNOWN] });
    mount(<InviteLinksManager makerspaceId={7} slug="forge" />);
    const label = screen.getByRole("textbox", { name: "Label" });
    fireEvent.change(label, { target: { value: "Spring intake" } });
    fireEvent.click(screen.getByRole("button", { name: "Create link" }));
    await expectPlaced(label, "Ensure this field has no more than 120 characters.", "Spring intake");
  });

  it("CreateMakerspaceModal returns to the identity step and puts a refused slug on the Slug field", async () => {
    serve({ slug: ["makerspace with this slug already exists."], install_profile_id: [UNKNOWN] });
    function Harness() {
      const [form, setForm] = useState<MakerspaceForm>({ name: "Forge", public_code: "FRGE", slug: "forge", location: "Lab" });
      const create = useMutation({ mutationFn: () => staffRequest("/admin/makerspaces", { method: "POST", body: JSON.stringify(form) }) });
      return <CreateMakerspaceModal open form={form} pending={create.isPending} error={create.error} onChange={setForm} onClose={vi.fn()} onSubmit={() => create.mutate()} />;
    }
    mount(<Harness />);
    fireEvent.change(screen.getByRole("textbox", { name: "Slug" }), { target: { value: "forge-lab" } });
    fireEvent.click(screen.getByLabelText("New organization"));
    for (let step = 0; step < 4; step += 1) fireEvent.click(screen.getByText("Next"));
    fireEvent.click(screen.getByRole("button", { name: "Create makerspace" }));
    await expectPlaced(await screen.findByRole("textbox", { name: "Slug" }), "makerspace with this slug already exists.", "forge-lab");
  });
});
