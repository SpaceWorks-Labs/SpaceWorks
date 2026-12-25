import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../lib/api/errors";
import { ContainerQrLabel } from "./ContainerQrLabel";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(), staffRequest: request }));

function show(qrId: number | null) {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><ContainerQrLabel makerspaceId={7} container={{ id: 5, label: "Red bin", qr_code_id: qrId }} /></QueryClientProvider>);
  return invalidate;
}
// Braces: vitest runs a returned function (the mock) as a cleanup.
beforeEach(() => { request.mockReset(); });

it("gives a container whose code was revoked a new one and reloads it (journeys-leads-2 L1)", async () => {
  request.mockResolvedValue({ id: 81 });
  const invalidate = show(null);
  expect(screen.queryByRole("button", { name: "Show label" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Give it a new code" }));
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["containers", 7] }));
  expect(request).toHaveBeenCalledWith("/admin/qr/tools", { method: "POST", body: JSON.stringify({ makerspace_id: 7, box_id: 5 }) });
});

it("says why no new code was given", async () => {
  request.mockRejectedValue(new StructuredApiError(403, { detail: "You may not manage labels.", code: "permission_denied" }));
  show(null);
  fireEvent.click(screen.getByRole("button", { name: "Give it a new code" }));
  expect(await screen.findByText("You may not manage labels.")).toBeVisible();
});

it("offers no new code while the label works", () => {
  show(44);
  expect(screen.getByRole("button", { name: "Show label" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Give it a new code" })).toBeNull();
});
