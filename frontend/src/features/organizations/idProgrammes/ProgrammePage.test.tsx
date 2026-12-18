import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ProgrammePage } from "./ProgrammePage";

const state = vi.hoisted(() => ({ open: false }));
vi.mock("./api", () => ({ useProgramme: () => ({
  data: { id: 1, name: "Volunteer IDs", organization_slug: "guild", slug: "ids", id_prefix: "VOL", status: "active",
    registration_open: state.open, can_manage: false, counts: { all: 0 } },
}), programmeJobsPath: () => "/jobs" }));
vi.mock("./ProgrammeMembers", () => ({ ProgrammeMembers: () => null }));
vi.mock("./ProgrammeLifecycle", () => ({ ProgrammeArchivedBanner: () => null }));
vi.mock("../../cards/cardJobs", () => ({ CardJobList: () => null }));
vi.mock("../../help/HelpLink", () => ({ ScreenHelp: () => null }));

it("gives readers the closed status without instructions for inaccessible settings", () => {
  render(<ProgrammePage programmeId={1} onBack={vi.fn()} />);
  expect(screen.getByText("Joining is closed.")).toBeVisible();
  expect(screen.queryByText(/Open it in Settings/)).toBeNull();
  expect(screen.queryByRole("tab", { name: "Settings" })).toBeNull();
});

it("provides a selectable link when copying is refused", async () => {
  state.open = true;
  const previous = Object.getOwnPropertyDescriptor(navigator, "clipboard");
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: vi.fn().mockRejectedValue(new Error("Denied")) } });
  try {
    render(<ProgrammePage programmeId={1} onBack={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Copy link" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Could not copy the join link. Select and copy it manually.");
    expect(screen.getByRole("textbox", { name: "Join link" })).toHaveValue(`${window.location.origin}/o/guild/ids/ids`);
  } finally {
    state.open = false;
    if (previous) Object.defineProperty(navigator, "clipboard", previous);
    else Reflect.deleteProperty(navigator, "clipboard");
  }
});
