import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { draftBody, emptyDraft } from "./IncidentFields";
import { RecordIncidentDialog } from "./RecordIncidentDialog";

// space-clock-r7 F1: with a year such as 20266 this button did nothing and said nothing.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<object>(), staffRequest: request }));

beforeEach(() => {
  request.mockReset().mockImplementation(async () => {
    return { count: 0, next: null, previous: null, results: [] };
  });
});
const show = (tree: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{tree}</MemoryRouter></QueryClientProvider>);

async function refuses(form: HTMLElement, summary: RegExp, when: RegExp, button: string) {
  const inForm = within(form);
  fireEvent.change(inForm.getByLabelText(summary), { target: { value: "New belt" } });
  for (const choice of inForm.queryAllByLabelText("How serious")) fireEvent.change(choice, { target: { value: "low" } });
  fireEvent.change(inForm.getByLabelText(when), { target: { value: "20266-12-20T10:00" } });
  expect(inForm.getByText("Enter a valid date")).toBeVisible();
  fireEvent.click(inForm.getByRole("button", { name: button }));
  await act(() => new Promise(done => setTimeout(done, 30)));
  expect(request.mock.calls.filter(([, init]) => init?.method && init.method !== "GET")).toEqual([]);
}

it("an incident asks for a valid date and sends nothing", async () => {
  show(<RecordIncidentDialog makerspaceId={4} onClose={vi.fn()} onRecorded={vi.fn()} />);
  await refuses(await screen.findByRole("dialog"), /^Short summary/, /^When/, "Record incident");
});

it("a time no helper can read goes to the server as typed, it does not throw", () => {
  expect(draftBody({ ...emptyDraft(), occurredAt: "20266-12-20T10:00" }).occurred_at).toBe("20266-12-20T10:00");
});
