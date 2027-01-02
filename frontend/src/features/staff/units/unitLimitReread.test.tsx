import { QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { createQueryClient, rereadUnitLimit } from "../../../lib/queryClient";
import { useUnitLimited } from "./unitLimit";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => ({
  ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"), staffRequest,
}));

const KEY = ["staff", "makerspaces"];
const refusal = new StructuredApiError(403, { code: "unit_scope_forbids", detail: "Limited." });
function Probe() {
  return <p>{useUnitLimited(7) ? "limited" : "whole space"}</p>;
}
const show = (client: ReturnType<typeof createQueryClient>) => render(<QueryClientProvider client={client}><Probe /></QueryClientProvider>);

// backend-B15-r5 F2: the flag follows the server without a page reload.
describe("the unit limit flag", () => {
  beforeEach(() => { staffRequest.mockReset(); });

  it("unlocks an open screen when a new answer lifts the limit", async () => {
    const client = createQueryClient();
    client.setQueryData(KEY, [{ id: 7, staff_limited: true }]);
    show(client);
    await act(async () => { client.setQueryData(KEY, [{ id: 7, staff_limited: false }]); await new Promise(done => setTimeout(done)); });
    expect(screen.getByText("whole space")).toBeInTheDocument();
  });

  it("asks again when a locked screen opens on an old answer", async () => {
    const client = createQueryClient();
    client.setQueryData(KEY, [{ id: 7, staff_limited: true }], { updatedAt: Date.now() - 60_000 });
    staffRequest.mockResolvedValue([{ id: 7, staff_limited: false }]);
    show(client);
    expect(await screen.findByText("whole space")).toBeInTheDocument();
  });

  it("reads the list again once on a refusal, and not once it says limited", () => {
    const client = createQueryClient();
    const invalidate = vi.spyOn(client, "invalidateQueries");
    client.setQueryData(KEY, [{ id: 7, staff_limited: false }]);
    rereadUnitLimit(client)(refusal);
    expect(invalidate).toHaveBeenCalledTimes(1);
    client.setQueryData(KEY, [{ id: 7, staff_limited: true }]);
    rereadUnitLimit(client)(refusal);
    rereadUnitLimit(client)(new Error("other"));
    expect(invalidate).toHaveBeenCalledTimes(1);
  });

  it("is told of a refused save by the client itself", async () => {
    const client = createQueryClient();
    const invalidate = vi.spyOn(client, "invalidateQueries");
    client.setQueryData(KEY, [{ id: 7, staff_limited: false }]);
    await client.getMutationCache().build(client, { mutationFn: () => Promise.reject(refusal) }).execute(undefined).catch(() => undefined);
    expect(invalidate).toHaveBeenCalledWith({ queryKey: KEY });
  });
});
