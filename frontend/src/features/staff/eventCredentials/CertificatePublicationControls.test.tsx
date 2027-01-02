import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { CertificatePublicationControls } from "./CertificatePublicationControls";

const request = vi.hoisted(() => vi.fn());
vi.mock("../../../lib/api", () => ({ staffRequest: request }));
beforeEach(() => { request.mockReset(); request.mockImplementation(async (path: string) => path.includes("/issued/")
  ? { count: 1, next: null, previous: null, results: [{ id: 10, recipient_name: "Asha Rao", kind_title: "Certificate of attendance", award: "" }] } : { enabled: false, event_version: 4 }); });

it("finds historical certificates by name, asks, and submits event-only publication consent", async () => {
  render(<QueryClientProvider client={new QueryClient()}><CertificatePublicationControls eventId={42} /></QueryClientProvider>);
  const button = screen.getByRole("button", { name: "Apply verification policy" });
  await waitFor(() => expect(button).toBeEnabled());
  fireEvent.change(screen.getByLabelText(/Certificates already issued/), { target: { value: "Asha" } });
  fireEvent.mouseDown(await screen.findByRole("option", { name: /Asha Rao/ }));
  fireEvent.click(screen.getByRole("checkbox")); fireEvent.click(button);
  expect(request.mock.calls.some((row) => row[1]?.method === "POST")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Allow checking" }));
  await waitFor(() => expect(request.mock.calls.some((row) => row[1]?.method === "POST")).toBe(true));
  const call = request.mock.calls.find((row) => row[1]?.method === "POST")!;
  expect(JSON.parse(call[1].body)).toMatchObject({ enabled: true, certificate_ids: [10], expected_version: 4 });
});
