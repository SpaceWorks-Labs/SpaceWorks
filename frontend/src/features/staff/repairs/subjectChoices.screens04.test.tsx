import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { RecordIncidentDialog } from "../../incidents/RecordIncidentDialog";
import type { Makerspace } from "../panels/shared";
import { TechnicianForm } from "../technicians/TechnicianForm";
import { IssueDetail } from "./IssueDetail";
import { MaintenanceView } from "./MaintenanceView";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
vi.mock("../panels/machine/MaintenanceFeedControl", () => ({ MaintenanceFeedControl: () => null }));

const show = (ui: ReactElement) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
let down = true;
beforeEach(() => {
  down = true;
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (path: string) => {
    if (/\/inventory\?|\/spaces\/\?/.test(path)) {
      if (down) throw new StructuredApiError(500, { detail: "Server error." });
      return { results: [{ id: 3, name: "Main hall" }] };
    }
    if (path.includes("maintenance")) return { machine_schedules: [], schedules: [] };
    return path.includes("machine-types") ? [] : { results: [] };
  });
});

/** screens-04 L4: a list that did not load looked like a space with nothing in it. */
async function failsThenLoads(dialog: ReturnType<typeof within>) {
  expect(await dialog.findByRole("alert")).toBeVisible();
  expect(dialog.queryByText("Main hall")).toBeNull();
  down = false;
  fireEvent.click(dialog.getByRole("button", { name: /retry|try again/i }));
}

it("says the rooms did not load in the technician form, and loads them on retry", async () => {
  show(<TechnicianForm makerspaceId={4} technician={null} canSetCoverage onClose={vi.fn()} />);
  await failsThenLoads(within(await screen.findByRole("dialog")));
  expect(await screen.findByLabelText("Main hall")).toBeVisible();
});

it("says the rooms did not load in the incident form, and loads them on retry", async () => {
  show(<RecordIncidentDialog makerspaceId={4} onClose={vi.fn()} onRecorded={vi.fn()} />);
  await failsThenLoads(within(await screen.findByRole("dialog")));
  expect(await screen.findByText("Main hall")).toBeInTheDocument();
});

it("says the items did not load in a new schedule, and loads them on retry", async () => {
  show(<MaintenanceView makerspace={{ id: 4, enabled_features: ["loans.enabled", "inventory.maintenance"] } as Makerspace} manager />);
  fireEvent.click(await screen.findByRole("button", { name: /item schedule/i }));
  const dialog = within(await screen.findByRole("dialog"));
  fireEvent.change(dialog.getByLabelText("What to do"), { target: { value: "Oil the hinges" } });
  await failsThenLoads(dialog);
  expect(await screen.findByRole("option", { name: "Main hall" })).toBeInTheDocument();
  expect(screen.getByLabelText("What to do")).toHaveValue("Oil the hinges");
});

/** screens-04-r3 F4: machine types and technicians that did not load looked like a space that has none. */
it("says the machine types did not load in the technician form, and loads them on retry", async () => {
  staffRequest.mockImplementation(async (path: string) => {
    if (!path.includes("machine-types")) return { results: [] };
    if (down) throw new StructuredApiError(500, { detail: "Server error." });
    return [{ id: 3, name: "Main hall" }];
  });
  show(<TechnicianForm makerspaceId={4} technician={null} canSetCoverage onClose={vi.fn()} />);
  await failsThenLoads(within(await screen.findByRole("dialog")));
  expect(await screen.findByLabelText("Main hall")).toBeVisible();
});

const issue = { id: 9, area: "machines", subject_type: "machine", subject_id: 2, subject_label: "Laser A", source: "staff",
  title: "Lens cracked", description: "", severity: "minor", state: "in_progress", state_changed_at: "2026-12-01T10:00:00Z", created_at: "2026-12-01T10:00:00Z",
  quote_state: "none", quote_amount: null, reporter_name: "", viewer_role: "manager", default_contact_ids: [3], assignees: [], events: [], photos: [], parts: [], dispatches: [] };

it("says the technicians did not load where one is picked, and ticks the defaults after a retry", async () => {
  staffRequest.mockImplementation(async (path: string) => {
    if (path.endsWith("/technicians")) {
      if (down) throw new StructuredApiError(500, { detail: "Server error." });
      return [{ id: 3, name: "Main hall", kind: "external", channels: [], consent: {}, is_archived: false }];
    }
    return /repairs\/9|issues\/9/.test(path) ? issue : { results: [] };
  });
  show(<IssueDetail id={9} makerspaceId={4} onBack={vi.fn()} />);
  await screen.findByRole("heading", { name: "Lens cracked" });
  const send = screen.queryByRole("button", { name: "Send to technicians" });
  if (send) fireEvent.click(send);
  else {
    fireEvent.click(screen.getByRole("button", { name: /more/i }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Send to technicians" }));
  }
  const dialog = within(await screen.findByRole("dialog"));
  expect(dialog.queryByText(/No technicians yet/)).toBeNull();
  await failsThenLoads(dialog);
  expect(await dialog.findByRole("checkbox", { name: /Main hall/ })).toBeChecked();
});
