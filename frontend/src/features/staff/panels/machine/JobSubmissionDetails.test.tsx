import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { StaffListContext } from "../../StaffListContext";
import { JobBoardCard } from "./JobBoardCard";
import { JobFacts } from "./LinkedJob";
import type { StaffJob } from "./machineJobsApi";

const job = {
  id: 5, status: "pending", title: "Mounting bracket",
  capability_payload: {
    project_brief: "The bracket must fit a 20 mm rail.",
    preferred_settings: { infill: "25%", supports: true },
    requested_material: "PETG", requested_color: "Blue", quantity: 3, estimated_grams: "42.5",
  },
} as StaffJob;

it.each(["details", "board"])("shows the member's printer submission on the %s", surface => {
  const handlers = { onDialog: vi.fn(), onDirect: vi.fn(), onUncollected: vi.fn(), onFiles: vi.fn() };
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>
    <StaffListContext.Provider value={{ ownerName: "", canShare: false, actions: ["manage_machines"] }}>
      {surface === "details" ? <JobFacts job={{ ...job, status: "pending" }} />
        : <ul><JobBoardCard job={job} makerspaceId={1} {...handlers} /></ul>}
    </StaffListContext.Provider>
  </MemoryRouter></QueryClientProvider>);

  for (const text of ["The bracket must fit a 20 mm rail.", "Slicer settings", "infill", "25%", "PETG", "Blue", "42.5 g"]) {
    expect(screen.getByText(text)).toBeVisible();
  }
});
