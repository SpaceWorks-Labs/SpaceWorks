import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useUnitLimited } from "./unitLimit";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => ({
  ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"), staffRequest,
}));

function Probe() {
  return <p>{useUnitLimited(7) ? "limited" : "whole space"}</p>;
}

describe("useUnitLimited", () => {
  beforeEach(() => { staffRequest.mockReset(); });

  it("takes the server's flag on the space, without the unit list", () => {
    const client = new QueryClient();
    client.setQueryData(["staff", "makerspaces"], [{ id: 7, staff_limited: true }]);
    render(<QueryClientProvider client={client}><Probe /></QueryClientProvider>);
    expect(screen.getByText("limited")).toBeInTheDocument();
    expect(staffRequest).not.toHaveBeenCalled();
  });
});

// backend-B15-r4 F2: these two screens read the server's flag too, not the unit list (which is empty for them here).
it.each(["MakerspaceEmailSettings", "VolunteerQueue"])("%s asks useUnitLimited", async (name) => {
  const sources = import.meta.glob(["../MakerspaceEmailSettings.tsx", "../../community/staff/VolunteerQueue.tsx"], { query: "?raw", import: "default", eager: true });
  const source = Object.entries(sources).find(([path]) => path.endsWith(`${name}.tsx`))![1] as string;
  expect(source).toContain("useUnitLimited(");
  expect(source).not.toContain("data?.scoped");
});
