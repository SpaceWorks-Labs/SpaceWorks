import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: request }));
import EventCheckInScanner from "../EventCheckInScanner";
import { DeskListSwitch } from "./DeskListSwitcher";

const list = { id: 7, name: "Lunch", archived: false, position: 0 };
const wrap = (node: React.ReactNode, address = "/desk?list=7") => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter initialEntries={[address]}>{node}</MemoryRouter></QueryClientProvider>);
beforeEach(() => { request.mockReset(); });

it("turns scanning off while a bookmarked list loads or cannot load, instead of recording entry (F12)", async () => {
  request.mockRejectedValue(new Error("Lists are unavailable."));
  wrap(<EventCheckInScanner makerspaceId={3} eventId={8} onClose={vi.fn()} />);
  expect(screen.queryByLabelText("Find a guest by check-in code")).toBeNull();
  expect(await screen.findByText(/scanning is off/)).toBeVisible();
  expect(screen.queryByLabelText("Find a guest by check-in code")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Use this desk for entry check-in" }));
  expect(await screen.findByLabelText("Find a guest by check-in code")).toBeVisible();
});

it("says so when the bookmarked list was archived, and never reports entry (F12)", async () => {
  request.mockResolvedValue([{ ...list, archived: true }]);
  const onActive = vi.fn();
  wrap(<DeskListSwitch eventId={8} onActive={onActive} />);
  expect(await screen.findByRole("alert")).toHaveTextContent(/not available/);
  expect(onActive).toHaveBeenCalled();
  expect(onActive.mock.calls.every(([active, blocked]) => active === null && blocked === true)).toBe(true);
});

it("collects from the list once it resolves, and records entry without one", async () => {
  request.mockResolvedValue([list]);
  const onActive = vi.fn();
  wrap(<DeskListSwitch eventId={8} onActive={onActive} />);
  await waitFor(() => expect(onActive).toHaveBeenLastCalledWith(expect.objectContaining({ id: 7 }), false));
  const entry = vi.fn();
  wrap(<DeskListSwitch eventId={8} onActive={entry} />, "/desk");
  await waitFor(() => expect(entry).toHaveBeenLastCalledWith(null, false));
});
