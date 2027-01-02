import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { staffRequest } from "../../lib/api";
import { MakerspaceEmailSettings } from "./MakerspaceEmailSettings";
import type { Makerspace } from "./StaffPanels";

vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest: vi.fn() }));
vi.mock("./SpaceEmailSender", () => ({ SpaceEmailSender: () => null }));

type Row = { id: number; username: string; email: string; role: string; receives_notifications: boolean };

it("keeps a box ticked while the recipients are being saved, and through a reload (screens-04 L3)", async () => {
  let rows: Row[] = ["asha", "ravi"].map((username, index) => ({ id: index + 1, username, email: `${username}@example.test`, role: "space_manager", receives_notifications: true }));
  let finish!: () => void;
  const sent: { recipients: { id: number; receives_notifications: boolean }[] }[] = [];
  vi.mocked(staffRequest).mockImplementation(((path: string, init?: RequestInit) => {
    if (!path.includes("notification-recipients")) return Promise.resolve({ units: [] });
    if (init?.method !== "PATCH") return Promise.resolve(rows);
    const body = JSON.parse(String(init.body));
    sent.push(body);
    return new Promise(resolve => { finish = () => { rows = rows.map((row, index) => ({ ...row, ...body.recipients[index] })); resolve(rows); }; });
  }) as never);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter>
    <MakerspaceEmailSettings makerspace={{ id: 7, enabled_modules: ["email"], enabled_features: [] } as unknown as Makerspace} /></MemoryRouter></QueryClientProvider>);
  const box = (name: string) => screen.getByRole("checkbox", { name: new RegExp(name) });
  fireEvent.click(await screen.findByRole("checkbox", { name: /asha/ }));
  await act(() => client.invalidateQueries({ queryKey: ["notification-recipients", 7] }));
  expect(box("asha")).not.toBeChecked();
  fireEvent.click(screen.getAllByRole("button", { name: /^Save/ }).at(-1)!);
  await waitFor(() => expect(sent).toHaveLength(1));
  fireEvent.click(box("ravi"));
  await act(async () => { finish(); });
  await waitFor(() => expect(screen.getAllByRole("button", { name: /^Save/ }).at(-1)!).toBeEnabled());
  expect(box("asha")).not.toBeChecked();
  expect(box("ravi")).not.toBeChecked();
  fireEvent.click(screen.getAllByRole("button", { name: /^Save/ }).at(-1)!);
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(sent[1].recipients.map(row => row.receives_notifications)).toEqual([false, false]);
});
