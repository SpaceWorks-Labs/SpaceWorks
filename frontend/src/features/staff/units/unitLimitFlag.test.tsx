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
