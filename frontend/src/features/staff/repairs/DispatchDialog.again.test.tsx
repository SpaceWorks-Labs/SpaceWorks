import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import type { Technician } from "../technicians/techniciansApi";
import { DispatchDialog } from "./DispatchDialog";
import type { IssueDetail } from "./repairsApi";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: api.staffRequest }));

const technician = { id: 4, name: "Mina", kind: "contractor", channels: ["email"], consent: { email: true }, is_archived: false } as unknown as Technician;
const issue = (dispatches: object[]) => ({ id: 9, default_contact_ids: [4], dispatches }) as unknown as IssueDetail;
const row = (id: number, status: string) => ({ id, contact_id: 4, channel: "email", status, failure_code: "" });

function show(dispatches: object[]) {
  render(<QueryClientProvider client={new QueryClient()}>
    <DispatchDialog issue={issue(dispatches)} technicians={[technician]} onClose={vi.fn()} /></QueryClientProvider>);
}
const body = () => JSON.parse(api.staffRequest.mock.calls.at(-1)![1].body);
const submit = () => screen.getByRole("button", { name: "Send to 1 technician" });

beforeEach(() => { api.staffRequest.mockReset(); api.staffRequest.mockResolvedValue({}); });

it("asks before it sends again while the last message may have arrived (backend-B21 r2 F3)", async () => {
  show([row(2, "sending"), row(1, "delivered")]);
  expect(submit()).toBeDisabled();
  fireEvent.click(screen.getByRole("checkbox", { name: /Send it again anyway/ }));
  fireEvent.click(submit());
  await waitFor(() => expect(body()).toMatchObject({ contact_ids: [4], send_again: true }));
});

it("does not ask once a later message was answered", async () => {
  show([row(2, "delivered"), row(1, "sending")]);
  fireEvent.click(submit());
  await waitFor(() => expect(body()).not.toHaveProperty("send_again"));
});

it("asks when the server knows of a newer message", async () => {
  api.staffRequest.mockRejectedValueOnce(new StructuredApiError(409, { detail: "May have arrived.", code: "send_may_repeat" }));
  show([]);
  fireEvent.click(submit());
  fireEvent.click(await screen.findByRole("checkbox", { name: /Send it again anyway/ }));
  fireEvent.click(submit());
  await waitFor(() => expect(body()).toMatchObject({ send_again: true }));
});
