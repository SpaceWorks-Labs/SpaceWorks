import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));
vi.mock("./BookingDrawer", () => ({ BookingDrawer: ({ spaceId }: { spaceId: number }) => <p>Space {spaceId} opened</p> }));

import { BookingsPanel } from "./BookingsPanel";
import { renderStaffPanel, unreadGets } from "./staffPanelTestkit";

const space = (id: number, name: string, is_active = true) => ({ id, makerspace_id: 7, name, kind: "meeting", location: "", is_active, is_public: true, approval_mode: "instant" });
const isSpaces = (path: string) => path.startsWith("/admin/makerspaces/7/spaces/");
const page = (results: unknown[], count = results.length) => ({ count, next: count > 24 ? "x" : null, previous: null, results, open_count: 0 });
let spaces: (path: string) => Promise<unknown>;

beforeEach(() => {
  spaces = async (path) => path.includes("q=Laser") ? page([space(40, "Laser room")]) : page([space(1, "Hall"), space(2, "Old hall", false)], 30);
  staffRequest.mockReset();
  staffRequest.mockImplementation((path: string) => isSpaces(path) ? spaces(path) : Promise.resolve(page([])));
});
async function openDialog() {
  fireEvent.click(await screen.findByRole("button", { name: "New booking" }));
  return within(await screen.findByRole("dialog", { name: "New booking" }));
}

it("screens-01a F10: New booking finds a space past the first page by server search", async () => {
  renderStaffPanel(<BookingsPanel makerspaceId={7} />);
  const dialog = await openDialog();
  const box = dialog.getByRole("combobox", { name: "Choose the space to book." });
  fireEvent.focus(box);
  expect(await dialog.findByRole("option", { name: "Hall" })).toBeInTheDocument();
  expect(dialog.queryByRole("option", { name: "Old hall" })).toBeNull();
  // screens-01a-r2 F5: the server leaves inactive spaces out, so 24 retired ones cannot hide the one in use.
  expect(staffRequest).toHaveBeenCalledWith(expect.stringContaining("is_active=true"));
  expect(dialog.getByText(/More spaces match than are listed/)).toBeInTheDocument();
  fireEvent.change(box, { target: { value: "Laser" } });
  fireEvent.mouseDown(await dialog.findByRole("option", { name: "Laser room" }));
  expect(await screen.findByText("Space 40 opened")).toBeInTheDocument();
});

it.each(unreadGets)("screens-01a F10: a %s spaces read never says there are no spaces", async (state, read) => {
  spaces = read;
  renderStaffPanel(<BookingsPanel makerspaceId={7} />);
  const dialog = await openDialog();
  fireEvent.focus(dialog.getByRole("combobox"));
  if (state === "failed") expect(await dialog.findByRole("button", { name: "Retry" })).toBeInTheDocument();
  expect(dialog.queryByText(/Create a space/)).toBeNull();
});

it("screens-01a F10: the Requests queue filters by a space found by search", async () => {
  renderStaffPanel(<BookingsPanel makerspaceId={7} />);
  const box = await screen.findByRole("combobox", { name: "Space" });
  fireEvent.change(box, { target: { value: "Laser" } });
  fireEvent.mouseDown(await screen.findByRole("option", { name: "Laser room" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(expect.stringMatching(/\/bookings\/\?.*space=40/)));
});
