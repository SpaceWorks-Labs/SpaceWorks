/** line-web-04a-r2 F5: a featured event's date chip and time use the event's own zone, as the events page does. */
process.env.TZ = "America/Los_Angeles";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { FeaturedActivities } from "./FeaturedActivities";

const api = vi.hoisted(() => ({ tenantPublicRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), ...api }));
vi.mock("../../lib/charges", () => ({ useChargesOn: () => false }));

it("shows the event's day in the chip and the text, on the event's clock, with its zone named", async () => {
  // 18:30Z is midnight on the 18th in India; the space (London) and the reader (Los Angeles) are still on the 17th.
  api.tenantPublicRequest.mockResolvedValue([{ public_token: "fair", title: "Maker Fair", starts_at: "2099-10-17T18:30:00Z",
    ends_at: "2099-10-17T20:00:00Z", timezone_name: "Asia/Kolkata", registration_open: true, tags: [], ticket_types: [] }]);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <FeaturedActivities slug="lab" path={(part = "") => `/m/lab/${part}`} timeZone="Europe/London" /></QueryClientProvider>);
  const card = await screen.findByRole("article", { name: "Maker Fair" });
  const [chip, when] = within(card).getAllByText((_, node) => node?.tagName === "TIME");
  expect(chip.getAttribute("aria-label")).toMatch(/18/);
  expect(when.textContent).toMatch(/18/);
  expect(when.textContent).toMatch(/12:00\s?AM/);
  expect(when.textContent).toMatch(/GMT\+5:30/);
});
