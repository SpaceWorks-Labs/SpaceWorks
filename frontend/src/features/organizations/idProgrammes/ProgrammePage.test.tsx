import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ProgrammePage } from "./ProgrammePage";

vi.mock("./api", () => ({ useProgramme: () => ({
  data: { id: 1, name: "Volunteer IDs", organization_slug: "guild", slug: "ids", id_prefix: "VOL", status: "active",
    registration_open: false, can_manage: false, counts: { all: 0 } },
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
