import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { memberRequest, StructuredApiError } from "../../../lib/api";
import { MyCertificates } from "./MyCertificates";

vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), memberRequest: vi.fn(),
}));

it("renders a certificate's event date as the stored calendar day", async () => {
  vi.mocked(memberRequest).mockResolvedValueOnce([{ id: 1, status: "active", kind_title: "Participant",
    event_title: "Open Day", event_date: "2026-12-01", issuer_name: "Workshop", verifiable: false }]);
  const languages = vi.spyOn(navigator, "languages", "get").mockReturnValue(["en-GB"]);
  const format = Date.prototype.toLocaleDateString;
  const date = vi.spyOn(Date.prototype, "toLocaleDateString").mockImplementation(function (this: Date, locales, options) {
    return format.call(this, locales, { timeZone: "America/Los_Angeles", ...options });
  });
  try {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><MyCertificates makerspaceId={7} /></QueryClientProvider>);
    expect(await screen.findByText("Open Day · 1 Dec 2026 · Workshop")).toBeVisible();
  } finally {
    date.mockRestore();
    languages.mockRestore();
  }
});

it("shows a newcomer to the space the empty list, not a failure", async () => {
  vi.mocked(memberRequest).mockRejectedValueOnce(new StructuredApiError(404, { code: "not_found", detail: "Not found." }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MyCertificates makerspaceId={7} /></QueryClientProvider>);
  expect(await screen.findByText(/No certificates yet/)).toBeVisible();
  expect(screen.queryByRole("alert")).toBeNull();
});

it("pages past the first fifty certificates", async () => {
  vi.mocked(memberRequest).mockImplementation(async (url) => ({ count: 51, results: [{ id: String(url).endsWith("page=2") ? 2 : 1,
    status: "active", kind_title: String(url).endsWith("page=2") ? "Oldest one" : "Newest one",
    event_title: "Open Day", event_date: "2026-12-01", issuer_name: "Workshop", verifiable: false }] }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MyCertificates makerspaceId={7} /></QueryClientProvider>);
  expect(await screen.findByText("Newest one")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: /next/i }));
  expect(await screen.findByText("Oldest one")).toBeVisible();
});

it("offers a retry, and keeps the page, when the answer is not a list of certificates", async () => {
  vi.mocked(memberRequest).mockImplementation(async () => ({ status: "cancelled" }));
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><MyCertificates makerspaceId={7} /></QueryClientProvider>);
  expect(await screen.findByRole("alert")).toHaveTextContent("Your certificates could not be loaded.");
  expect(screen.getByRole("button", { name: "Try again" })).toBeVisible();
});
