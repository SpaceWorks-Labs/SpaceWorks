import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useState } from "react";
import { OperationalNoticeSettings } from "./OperationalNoticeSettings";
import type { OperationalNotices } from "../deployment/emailSettings";

const h = vi.hoisted(() => ({ request: vi.fn(), roles: vi.fn(), changed: vi.fn() }));
vi.mock("../../lib/api", () => ({ staffRequest: h.request }));
vi.mock("./panels/staffRoles/staffRolesApi", () => ({ listStaffRoles: h.roles }));
const row = (user_id: number, roles = ["space_manager"], status = "active") => ({ user_id,
  username: `person-${user_id}`, display_name: `Person ${user_id}`, status, roles });

function Editor({ initial = {}, disabled = false }: { initial?: OperationalNotices; disabled?: boolean }) {
  const [value, setValue] = useState(initial);
  return <OperationalNoticeSettings value={value} disabled={disabled} onChange={next => { h.changed(next); setValue(next); }} />;
}
function mount(initial?: OperationalNotices, disabled = false) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(<QueryClientProvider client={client}><Editor initial={initial} disabled={disabled} /></QueryClientProvider>);
}
async function chooseSpace() {
  fireEvent.click(screen.getByRole("button", { name: "Choose summary recipients" }));
  await screen.findByRole("option", { name: "Workshop" });
  fireEvent.change(screen.getByLabelText("Space"), { target: { value: "7" } });
  await waitFor(() => expect(h.roles).toHaveBeenCalledWith(7, 1, false));
  await waitFor(() => expect(screen.queryByText("Loading managers…")).not.toBeInTheDocument());
}
beforeEach(() => {
  h.request.mockReset(); h.roles.mockReset(); h.changed.mockReset();
  h.request.mockResolvedValue([{ id: 7, name: "Workshop" }, { id: 9, name: "Other space" }]);
  h.roles.mockResolvedValue({ results: [row(11), row(12), row(13, ["inventory_manager"]), row(14, ["space_manager"], "revoked")], next: null });
});

describe("operator summary recipient narrowing", () => {
  it("loads only when opened and preserves absent/all, empty/none and explicit selections", async () => {
    mount({ templates: { quota_warning: { subject: "Keep this" } }, space_summaries: { "9": [91] } });
    expect(h.request).not.toHaveBeenCalled();
    await chooseSpace();
    expect(screen.getByLabelText("All current space managers")).toBeChecked();
    expect(h.changed).not.toHaveBeenCalled();
    fireEvent.click(screen.getByLabelText("All current space managers"));
    expect(h.changed).toHaveBeenLastCalledWith({ templates: { quota_warning: { subject: "Keep this" } }, space_summaries: { "9": [91], "7": [] } });
    expect(screen.queryByLabelText("Person 13")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Person 14")).not.toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Person 11"));
    expect(h.changed).toHaveBeenLastCalledWith(expect.objectContaining({ space_summaries: { "9": [91], "7": [11] } }));
    fireEvent.click(screen.getByLabelText("All current space managers"));
    expect(h.changed).toHaveBeenLastCalledWith(expect.objectContaining({ space_summaries: { "9": [91] } }));
  });

  it("reads every staff page and only selects managers from the chosen space", async () => {
    h.roles.mockImplementation((_space, page) => Promise.resolve({ results: [row(page === 1 ? 11 : 12)], next: page === 1 ? "next" : null }));
    mount({ space_summaries: { "7": [] } }); await chooseSpace();
    expect(h.roles.mock.calls).toEqual([[7, 1, false], [7, 2, false]]);
    expect(screen.getByLabelText("Person 12")).not.toBeChecked();
    fireEvent.click(screen.getByLabelText("Person 12"));
    expect(h.changed).toHaveBeenLastCalledWith({ space_summaries: { "7": [12] } });
  });

  it("keeps unavailable saved ids until explicitly removed", async () => {
    mount({ space_summaries: { "7": [99] } }); await chooseSpace();
    expect(h.changed).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Remove unavailable account 99" }));
    expect(h.changed).toHaveBeenLastCalledWith({ space_summaries: { "7": [] } });
  });

  it("refuses a 51st explicit contact without removing saved contacts", async () => {
    h.roles.mockResolvedValue({ results: Array.from({ length: 51 }, (_, id) => row(id + 1)), next: null });
    mount({ space_summaries: { "7": Array.from({ length: 50 }, (_, id) => id + 1) } });
    await chooseSpace();
    expect(screen.getByLabelText("Person 50")).toBeEnabled();
    expect(screen.getByLabelText("Person 51")).toBeDisabled();
    expect(h.changed).not.toHaveBeenCalled();
  });

  it("shows read failures and never converts an unavailable list into an empty saved list", async () => {
    h.roles.mockRejectedValue(new Error("Access changed"));
    mount({ space_summaries: { "7": [11] } }); await chooseSpace();
    expect(screen.getByRole("alert")).toHaveTextContent("Access changed");
    expect(h.changed).not.toHaveBeenCalled();
  });

  it("prevents edits when the parent cannot save", () => {
    mount({ space_summaries: { "7": [11] } }, true);
    expect(screen.getByRole("button", { name: "Choose summary recipients" })).toBeDisabled();
    expect(h.changed).not.toHaveBeenCalled();
  });
});
