import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

const staffRequest = vi.fn();
const { printNodes } = vi.hoisted(() => ({ printNodes: vi.fn(async () => "printed") }));
vi.mock("../../../components/card-print", async original => ({ ...await original<object>(), printNodes }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest: (...args: unknown[]) => staffRequest(...args), staffRequestBlob: vi.fn() }));
vi.mock("./DeskBadgeFace", () => ({ deskSize: (design: { document: { front: { page_width_mm: number; page_height_mm: number } } }) =>
  ({ widthMm: design.document.front.page_width_mm, heightMm: design.document.front.page_height_mm }),
  DeskBadgeFace: () => <div /> }));

import { BulkBadgesPanel } from "./BulkBadgesPanel";

function mount(canPrint = true) {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><BulkBadgesPanel makerspaceId={3} eventId={9} canPrint={canPrint} /></QueryClientProvider>);
}

it("starts a PDF job with the chosen status set and one badge per page", async () => {
  staffRequest.mockResolvedValue([]);
  mount();
  fireEvent.change(screen.getByLabelText("Who"), { target: { value: "crew" } });
  fireEvent.click(screen.getByRole("button", { name: "Download PDF" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/events/9/card-jobs", expect.objectContaining({ method: "POST",
    body: JSON.stringify({ kind: "bulk_sheet", status_set: "crew", paper: "per_card" }) })));
});

it("warns that everyone prints provisional badges for waitlisted people", () => {
  staffRequest.mockResolvedValue([]);
  mount();
  fireEvent.change(screen.getByLabelText("Who"), { target: { value: "all" } });
  expect(screen.getByText(/provisional badges/)).toBeInTheDocument();
});

it("prints each badge stock size in its own job", async () => {
  const design = (width: number, height: number) => ({ document: { front: { page_width_mm: width, page_height_mm: height } } });
  staffRequest.mockImplementation(async (path: string) => path.includes("/badges/desk?")
    ? { badges: [{ registration_id: 1, role: "attendee" }, { registration_id: 2, role: "crew" }],
      roles: { attendee: "a", crew: "b" }, designs: { a: design(86, 54), b: design(100, 150) }, logos: {} }
    : []);
  mount();
  fireEvent.click(screen.getByRole("button", { name: "Print from this browser" }));
  await waitFor(() => expect(printNodes).toHaveBeenCalledTimes(2));
  expect(printNodes).toHaveBeenNthCalledWith(1, [expect.any(HTMLElement)], { widthMm: 86, heightMm: 54 }, expect.anything());
  expect(printNodes).toHaveBeenNthCalledWith(2, [expect.any(HTMLElement)], { widthMm: 100, heightMm: 150 }, expect.anything());
});

it("shows nothing without check-in permission", () => {
  staffRequest.mockResolvedValue([]);
  expect(mount(false).container).toBeEmptyDOMElement();
});

it("tells a role limited to one unit whose badges this prints (unit-scope-wider-1 F4)", async () => {
  staffRequest.mockImplementation(async (path: string) => path.includes("member-units") || path.includes("units") ? { scoped: true, units: [] } : []);
  mount();
  expect(await screen.findByRole("note")).toHaveTextContent("scan their check-in code at the desk");
});
