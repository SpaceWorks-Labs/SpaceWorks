import { fireEvent, screen } from "@testing-library/react";
import { beforeEach, describe, it, vi } from "vitest";

import { expectPlaced, mount, serveRefusal, UNKNOWN } from "./fieldErrors400.helpers";
import type { MachineType } from "../machinesApi";
import { MachineCreateForm } from "../panels/machine/MachineCreateForm";
import { MaintenanceSchedules } from "../panels/machine/MaintenanceSchedules";
import { ConsumablePoolCreateForm } from "../panels/machine/ConsumablePoolCreateForm";
import { WorkOrderCreateDialog } from "../panels/machine/workOrders/WorkOrderCreateDialog";
import { MachineTypesPanel } from "../panels/MachineTypesPanel";
import { TechnicianForm } from "../technicians/TechnicianForm";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async (original) => ({ ...await original<object>(), staffRequest }));
vi.mock("../ImageUploader", () => ({ ImageUploader: () => null }));

// UX-B open P2 "400s on one line in multi-field forms": a DRF 400 puts each message on the field it names
// (aria-invalid, aria-describedby, the message under it), keeps what was typed, and leaves a key the form does
// not show in the form's alert, so nothing is dropped or said twice.
const serve = (body: Record<string, unknown>, reads?: (path: string) => unknown) => serveRefusal(staffRequest, body, reads);
const printerType: MachineType = { id: 7, slug: "3d_printer", name: "3D printer", icon: "", is_builtin: true,
  managing_action: "manage_printing", makerspace: null };

beforeEach(() => { staffRequest.mockReset(); });

describe("400 field errors on machine forms", () => {
  it("MachineCreateForm puts a refused name on the Name field", async () => {
    serve({ name: ["A machine with this name already exists."], machine_type_id: [UNKNOWN] });
    mount(<MachineCreateForm makerspaceId={3} machineType={printerType} onCreated={vi.fn()} />);
    const name = screen.getByLabelText("Name");
    fireEvent.change(name, { target: { value: "Workshop printer" } });
    fireEvent.click(screen.getByRole("button", { name: "Add 3D printer" }));
    await expectPlaced(name, "A machine with this name already exists.", "Workshop printer");
  });

  it("MaintenanceSchedules puts a refused description on the new schedule's field", async () => {
    serve({ description: ["Describe the maintenance."], machine: [UNKNOWN] });
    mount(<MaintenanceSchedules makerspaceId={3} machineId={9} schedules={[]} canEdit retired={false} onComplete={vi.fn()} />);
    const description = screen.getByLabelText("New schedule description");
    fireEvent.change(description, { target: { value: "Belt check" } });
    fireEvent.click(screen.getByRole("button", { name: "Create schedule" }));
    await expectPlaced(description, "Describe the maintenance.", "Belt check");
  });

  it("WorkOrderCreateDialog puts a refused title on its field; the fixed machine's refusal stays in the alert", async () => {
    serve({ title: ["Ensure this field has no more than 200 characters."], subject_id: [UNKNOWN] });
    mount(<WorkOrderCreateDialog makerspaceId={3} machineId={9} onClose={vi.fn()} />);
    const title = screen.getByLabelText("What needs doing");
    fireEvent.change(title, { target: { value: "Replace the nozzle" } });
    fireEvent.click(screen.getByRole("button", { name: "Create work order" }));
    await expectPlaced(title, "Ensure this field has no more than 200 characters.", "Replace the nozzle");
  });

  it("MachineTypesPanel puts a refused slug on the create form's Slug field", async () => {
    serve({ slug: ["A machine type with this slug already exists."], capability_config: { accepted_materials: [UNKNOWN] } },
      (path) => path.endsWith("machine-type-pricing") ? { currency: "INR", results: [] } : []);
    mount(<MachineTypesPanel makerspaceId={7} canConfigureMachineTypes />);
    fireEvent.click(screen.getByText("Machine types and pricing"));
    const slug = screen.getByPlaceholderText("laser-cutter");
    fireEvent.change(slug, { target: { value: "laser-cutter" } });
    fireEvent.change(screen.getByPlaceholderText("Laser cutter"), { target: { value: "Laser cutter" } });
    fireEvent.click(screen.getByRole("button", { name: "Create type" }));
    await expectPlaced(slug, "A machine type with this slug already exists.", "laser-cutter");
  });

  it("ConsumablePoolCreateForm puts a refused quantity on the Initial quantity field", async () => {
    serve({ quantity: ["Ensure this value is greater than or equal to 0."], color_hex: [UNKNOWN] }, () => ({}));
    mount(<ConsumablePoolCreateForm makerspaceId={1} existingPools={[]} />);
    fireEvent.change(screen.getByRole("textbox", { name: "Material" }), { target: { value: "Resin" } });
    const quantity = screen.getByRole("spinbutton", { name: "Initial quantity" });
    fireEvent.change(quantity, { target: { value: "12" } });
    fireEvent.click(screen.getByRole("button", { name: "Add pool" }));
    await expectPlaced(quantity, "Ensure this value is greater than or equal to 0.", 12);
  });
});

describe("400 field errors on the technician form", () => {
  it("TechnicianForm puts a refused email on the Email field; coverage stays in the alert", async () => {
    serve({ email: ["Enter a valid email address."], coverage: [UNKNOWN] });
    mount(<TechnicianForm makerspaceId={3} technician={null} canSetCoverage onClose={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Ravi Repairs" } });
    // A delivery-channel checkbox is also named "Email"; the field under test is the address input.
    const email = screen.getByLabelText("Email", { selector: "input[type=email]" });
    fireEvent.change(email, { target: { value: "ravi@x.test" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await expectPlaced(email, "Enter a valid email address.", "ravi@x.test");
  });
});
