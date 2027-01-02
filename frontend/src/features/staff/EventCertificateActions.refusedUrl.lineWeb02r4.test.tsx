/** Line-web-02-r4 F8: a certificate download address off this deployment's storage shows a refusal, never navigates. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { EventCertificateActions } from "./EventCertificateActions";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...await importOriginal<typeof import("../../lib/api")>(), staffRequest }));
afterEach(() => { vi.unstubAllGlobals(); vi.clearAllMocks(); });

it("refuses an off-site download address in the alert", async () => {
  const assign = vi.fn();
  vi.stubGlobal("location", { ...window.location, assign, origin: window.location.origin });
  staffRequest.mockResolvedValue({ url: "https://evil.test/x", expires_at: "2026-12-19T10:00:00Z" });
  render(<QueryClientProvider client={new QueryClient()}>
    <EventCertificateActions certificate={{ id: 9, status: "active", revision: 2 } as never} eventId={1} makerspaceId={2} />
  </QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Download" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("The download address is invalid.");
  expect(assign).not.toHaveBeenCalled();
});
