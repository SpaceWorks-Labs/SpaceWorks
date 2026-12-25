import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import type { Makerspace } from "../panels/shared";
import { setupSteps, type SetupState } from "../setupChecklistState";
import { PlaceStep } from "./PlaceStep";

vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
const profile = { timezone: "UTC", country: "", default_currency: "usd", support_email: "", opening_hours: {}, timezone_choices: ["Asia/Kolkata", "UTC"], country_choices: [] };
const saved = vi.fn();

beforeEach(() => {
  request.mockReset(); saved.mockReset();
  request.mockResolvedValue(profile as never);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <PlaceStep makerspace={{ id: 7, name: "Lab", location: "" } as Makerspace} onSaved={saved} /><button type="submit" form="first-run-step">Save and continue</button></QueryClientProvider>);
});

it("saves time zone, currency, address and contact email (persona-fx-setup F2)", async () => {
  fireEvent.change(await screen.findByRole("combobox", { name: /Time zone/ }), { target: { value: "Asia/Kolkata" } });
  fireEvent.change(screen.getByRole("textbox", { name: /Currency/ }), { target: { value: "INR" } });
  fireEvent.change(screen.getByRole("textbox", { name: /Address/ }), { target: { value: "1 Main Road" } });
  fireEvent.change(screen.getByRole("textbox", { name: /Contact email/ }), { target: { value: "help@lab.test" } });
  fireEvent.click(screen.getByRole("button", { name: "Save and continue" }));
  await waitFor(() => expect(saved).toHaveBeenCalled());
  const writes = request.mock.calls.filter(([, options]) => options?.method === "PATCH").map(([path, options]) => [path, JSON.parse(String(options?.body))]);
  expect(writes).toEqual([["/admin/makerspaces/7", { location: "1 Main Road" }],
    ["/admin/makerspace/7/profile", { timezone: "Asia/Kolkata", default_currency: "inr", support_email: "help@lab.test" }]]);
});

it("moves on without a request when nothing changed", async () => {
  await screen.findByRole("combobox", { name: /Time zone/ });
  fireEvent.click(screen.getByRole("button", { name: "Save and continue" }));
  await waitFor(() => expect(saved).toHaveBeenCalled());
  expect(request.mock.calls.some(([, options]) => options?.method === "PATCH")).toBe(false);
});

it("lists the plan, waiver, public page and contact email until they are done", () => {
  const state: SetupState = { profile_set: true, logo_set: true, hours_set: true, first_item_added: true, staff_invited: true, modules_chosen: true };
  const open = (more: Partial<SetupState>) => setupSteps({ ...state, ...more }, ["membership"]).filter(step => !step.complete).map(step => step.label);
  expect(open({ contact_email_set: false, plan_created: false, waiver_published: false, public_page_published: false }))
    .toEqual(["Add a contact email", "Create a membership plan", "Publish your waiver", "Publish your public page"]);
  expect(open({ contact_email_set: true, plan_created: true, waiver_published: true, public_page_published: true })).toEqual([]);
  expect(open({ contact_email_set: true, plan_created: null, waiver_published: null, public_page_published: true })).toEqual([]);
  expect(open({})).toEqual([]);
});
