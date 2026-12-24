import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import type { GroupingDimension, SmartCondition } from "./groupingsApi";
import { SmartGroupsPanel } from "./SmartGroupsPanel";
import { smartRuleLines } from "./smartRuleText";

vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
const value = (id: number, name: string) => ({ id, dimension_id: 3, parent_id: null, name, slug: name, path: name, sort_order: 0, archived: false });
const dimensions: GroupingDimension[] = [{ id: 3, name: "Area", slug: "area", kind: "list", ask_on_join: false, required_on_join: false, sort_order: 0, archived: false,
  values: [value(10, "South"), value(11, "North")] }];
const names = { dimensions, question: (key: string) => key === "q_trade" ? "Your trade" : key };
const lines = (definition: SmartCondition) => smartRuleLines(definition, names).map(line => line.text);
const definition: SmartCondition = { all: [{ field: "grouping", dimension: 3, op: "in", value: [10, 11] }, { not: { field: "status", op: "in", value: ["revoked"] } },
  { field: "answer", key: "q_trade", op: "eq", value: "wood" }] };

beforeEach(() => { request.mockReset(); });

it("describes every kind of rule in words, never by id (screens-04 F26)", () => {
  expect(lines(definition)).toEqual(["All of these:", "Area is South, North", "Not: Status is Revoked", "The answer to “Your trade” is “wood”"]);
  expect(lines({ any: [{ field: "joined", op: "within_last_days", value: 1 }, { field: "expires", op: "within_next_days", value: 30 }, { field: "age", op: "gte", value: 18 }] }))
    .toEqual(["Any of these:", "Joined in the last 1 day", "Expires in the next 30 days", "Age is 18 or more"]);
  expect(lines({ all: [] })).toEqual(["Every member"]);
  expect(lines({ not: { any: [{ field: "plan", op: "in", value: [1] }, { field: "unit", op: "in", value: [1, 2] }] } }))
    .toEqual(["None of this:", "Any of these:", "Is on 1 chosen plan", "Is in one of 2 chosen units"]);
});

it("a saved group shows its rules, and a question is chosen by its wording", async () => {
  request.mockImplementation(async (path, init) => {
    if (init?.method === "POST") return {} as never;
    if (path.endsWith("/smart-groups/questions")) return [
      { id: "q_trade", label: "Your trade", options: [{ value: "wood", label: "wood" }, { value: "metal", label: "metal" }] }] as never;
    return [{ id: 5, name: "Locals", description: "", definition, archived: false, created_at: "x", updated_at: "x" }] as never;
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><SmartGroupsPanel makerspaceId={7} dimensions={dimensions} /></QueryClientProvider>);
  const rules = await screen.findByRole("list", { name: "Rules of Locals" });
  await waitFor(() => expect(within(rules).getByText("The answer to “Your trade” is “wood”")).toBeVisible());

  const form = within(screen.getByRole("form", { name: "New smart group" }));
  fireEvent.change(form.getByLabelText("Smart group name"), { target: { value: "Metal people" } });
  fireEvent.change(form.getByLabelText("Condition"), { target: { value: "answer" } });
  fireEvent.change(form.getByLabelText("Question"), { target: { value: "q_trade" } });
  fireEvent.change(form.getByLabelText("Answer"), { target: { value: "metal" } });
  fireEvent.click(form.getByRole("button", { name: "Save smart group" }));
  await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/makerspaces/7/smart-groups", { method: "POST",
    body: JSON.stringify({ name: "Metal people", definition: { all: [{ field: "answer", key: "q_trade", op: "eq", value: "metal" }] } }) }));
});

it.each([403, 500])("a %s on the questions is an error, not an empty form, and no rule shows a stored key (screens-04-r2 F3)", async status => {
  let answer = () => { throw new StructuredApiError(status, { detail: "Not now." }); };
  request.mockImplementation(async path => {
    if (path.endsWith("/smart-groups/questions")) return answer() as never;
    return [{ id: 5, name: "Locals", description: "", definition, archived: false, created_at: "x", updated_at: "x" }] as never;
  });
  const { container } = render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><SmartGroupsPanel makerspaceId={7} dimensions={dimensions} /></QueryClientProvider>);
  expect(await screen.findByText("The answer to a question you cannot see is “wood”")).toBeVisible();
  fireEvent.change(screen.getByLabelText("Condition"), { target: { value: "answer" } });
  expect(await screen.findByRole("option", { name: "The questions could not be loaded" })).toBeInTheDocument();
  expect(screen.queryByText("The application form has no question to match")).toBeNull();
  expect(container).not.toHaveTextContent("q_trade");
  if (status === 403) { expect(screen.queryByRole("button", { name: "Retry" })).toBeNull(); return; }
  answer = (() => [{ id: "q_trade", label: "Your trade", options: [] }]) as never;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("The answer to “Your trade” is “wood”")).toBeVisible();
});
