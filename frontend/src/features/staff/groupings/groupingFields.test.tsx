import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api";
import { MyGroupings } from "../../members/MyGroupings";
import { MemberGroupingsField } from "./MemberGroupingsField";
import { StaffGroupingScopeField, scopeGroups, scopeSummary } from "./StaffGroupingScopeField";

const { staffRequest, memberRequest } = vi.hoisted(() => ({ staffRequest: vi.fn(), memberRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api");
  return { ...actual, staffRequest, memberRequest };
});

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider>);
const value = (id: number, dimension: number, name: string, path: string) => ({ id, dimension_id: dimension, parent_id: null, name, slug: name.toLowerCase(), path, sort_order: 0, archived: false });
const dimensions = { scoped_dimension_ids: [], dimensions: [
  { id: 1, name: "Region", slug: "region", kind: "list", ask_on_join: true, required_on_join: false, sort_order: 0, archived: false,
    values: [value(10, 1, "South", "/south/"), value(11, 1, "North", "/north/")] },
  { id: 2, name: "Level", slug: "level", kind: "list", ask_on_join: false, required_on_join: false, sort_order: 0, archived: false,
    values: [value(20, 2, "Novice", "/novice/")] }] };

beforeEach(() => { staffRequest.mockReset(); memberRequest.mockReset(); });

describe("scope summary", () => {
  it("says what the person sees", () => {
    expect(scopeSummary([], "Asha")).toMatch(/every member/);
    const groups = scopeGroups(dimensions.dimensions as never, [10, 11, 20]);
    expect(groups).toEqual([{ dimension: "Region", values: ["South", "North"] }, { dimension: "Level", values: ["Novice"] }]);
    const text = scopeSummary(groups, "Asha");
    expect(text).toContain("Region is South or North");
    expect(text).toContain("Level is Novice");
  });
});

describe("StaffGroupingScopeField", () => {
  it("is absent while grouping-scoped staff is off", async () => {
    staffRequest.mockImplementation(() => Promise.reject(new StructuredApiError(404, { code: "feature_disabled", detail: "off" })));
    const { container } = wrap(<StaffGroupingScopeField makerspaceId={4} membershipId={11} name="Asha" />);
    await waitFor(() => expect(container).toBeEmptyDOMElement());
  });

  it("picks values, shows the summary and saves the ids", async () => {
    staffRequest.mockImplementation((path: string, init?: RequestInit) => {
      if (path.endsWith("/grouping-scope") && init?.method === "PUT") return Promise.resolve({ membership_id: 11, value_ids: JSON.parse(String(init.body)).value_ids });
      if (path.endsWith("/grouping-scope")) return Promise.resolve({ membership_id: 11, value_ids: [] });
      return Promise.resolve(dimensions);
    });
    const client = new QueryClient();
    client.setQueryData(["modules", 4], { limited_staff: { units: [], groupings: [] } });
    render(<QueryClientProvider client={client}><StaffGroupingScopeField makerspaceId={4} membershipId={11} name="Asha" /></QueryClientProvider>);
    fireEvent.click(await screen.findByLabelText("South"));
    expect(screen.getByRole("status")).toHaveTextContent("Region is South");
    fireEvent.click(screen.getByRole("button", { name: "Save grouping limit" }));
    await waitFor(() => expect(staffRequest.mock.calls.some(([path, init]) => String(path).endsWith("/grouping-scope") && init?.method === "PUT"
      && JSON.parse(String(init.body)).value_ids.join() === "10")).toBe(true));
    await waitFor(() => expect(client.getQueryState(["modules", 4])?.isInvalidated).toBe(true)); // screens-04-r3 F3
  });
});

describe("MemberGroupingsField", () => {
  it("edits one dimension and sends only what changed", async () => {
    staffRequest.mockImplementation((path: string, init?: RequestInit) => {
      if (path.endsWith("/groupings") && init?.method === "PUT") return Promise.resolve({ membership_id: 7, values: {} });
      if (path.endsWith("/groupings")) return Promise.resolve({ membership_id: 7, values: { "1": value(10, 1, "South", "/south/") } });
      return Promise.resolve(dimensions);
    });
    wrap(<MemberGroupingsField makerspaceId={4} membershipId={7} />);
    const region = await screen.findByLabelText("Region");
    await waitFor(() => expect(region).toHaveValue("10"));
    fireEvent.change(region, { target: { value: "11" } });
    fireEvent.click(screen.getByRole("button", { name: "Save groupings" }));
    await waitFor(() => expect(staffRequest.mock.calls.some(([path, init]) => String(path).endsWith("/groupings") && init?.method === "PUT"
      && JSON.stringify(JSON.parse(String(init.body))) === JSON.stringify({ values: { "1": 11 } }))).toBe(true));
  });
});

describe("MyGroupings (member, read-only)", () => {
  it("lists what the member holds and nothing when empty or refused", async () => {
    memberRequest.mockResolvedValueOnce([{ dimension_id: 1, dimension: "Region", value_id: 10, value: "South" }]);
    wrap(<MyGroupings makerspaceId={4} />);
    expect(await screen.findByText("South")).toBeInTheDocument();
    expect(screen.queryByRole("combobox")).toBeNull();
  });
  it("renders nothing when the server refuses", async () => {
    memberRequest.mockRejectedValue(new StructuredApiError(404, { code: "not_found", detail: "x" }));
    const { container } = wrap(<MyGroupings makerspaceId={4} />);
    await waitFor(() => expect(memberRequest).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});

it("does not say that no limit applies when the grouping values could not be loaded", async () => {
  staffRequest.mockImplementation((path: string) => path.endsWith("/grouping-scope")
    ? Promise.resolve({ membership_id: 11, value_ids: [10] }) : Promise.reject(new StructuredApiError(503, { detail: "Service unavailable" })));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["modules", 4], { limited_staff: { units: [], groupings: [] } });
  render(<QueryClientProvider client={client}><StaffGroupingScopeField makerspaceId={4} membershipId={11} name="Asha" /></QueryClientProvider>);
  expect(await screen.findByText(/Couldn't load the grouping values/)).toBeVisible();
  expect(screen.getByRole("button", { name: "Retry" })).toBeVisible();
  expect(screen.queryByText(/Add grouping values first/)).toBeNull();
  expect(screen.queryByText(/every member/)).toBeNull();
});
