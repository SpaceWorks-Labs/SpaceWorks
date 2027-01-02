import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { act } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api";
import { supervisedErrorMessage, supervisedKeys, useSupervisedPeople, useSupervisedSteps } from "./api";

const api = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), memberRequest: api.memberRequest }));

const refusal = (status: number, body: Record<string, unknown>) => new StructuredApiError(status, body);

describe("supervisedErrorMessage", () => {
  it("turns each service code into a sentence the instructor can act on", () => {
    expect(supervisedErrorMessage(refusal(409, { code: "machine_in_use", detail: "x" }))).toBe("Someone is using this machine, or a supervised session is already open on it.");
    expect(supervisedErrorMessage(refusal(409, { code: "not_supervised" }))).toBe("Add this person to the session before recording their use.");
    expect(supervisedErrorMessage(refusal(409, { code: "instructor_must_be_adult" }))).toBe("Supervised sessions must be led by an adult instructor.");
  });

  it("explains a certification refusal, a missing record and a session the member does not lead", () => {
    expect(supervisedErrorMessage(refusal(403, { code: "instructor_required", detail: "Any language." })))
      .toBe("Only staff who run this machine, or someone trained on it, can open a supervised session.");
    expect(supervisedErrorMessage(refusal(404, { detail: "Not found." }))).toBe("That session, machine or account could not be found.");
    expect(supervisedErrorMessage(refusal(403, {}))).toBe("You don't lead this session.");
  });

  it("passes any other message through and never returns an empty string", () => {
    expect(supervisedErrorMessage(new Error("Network down"))).toBe("Network down");
    expect(supervisedErrorMessage(new Error(""))).toBe("Something went wrong. Try again.");
    expect(supervisedErrorMessage("boom")).toBe("Something went wrong. Try again.");
  });
});

describe("supervised session queries", () => {
  const wrapper = (client: QueryClient) => ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  beforeEach(() => { api.memberRequest.mockReset(); api.memberRequest.mockResolvedValue({ results: [] }); });

  it("keys lists by space, status, page and machine so one machine's sessions never mix with another's", () => {
    expect(supervisedKeys.list(1, "open", 1, 3)).not.toEqual(supervisedKeys.list(1, "open", 1, 4));
    expect(supervisedKeys.list(1, "open", 1)).toEqual(["supervised-sessions", "list", 1, "open", 1, null]);
  });

  it("does not search people until two characters are typed", async () => {
    const client = new QueryClient();
    const { rerender } = renderHook(({ q }) => useSupervisedPeople(5, q), { wrapper: wrapper(client), initialProps: { q: "m" } });
    expect(api.memberRequest).not.toHaveBeenCalled();
    rerender({ q: "mi" });
    await waitFor(() => expect(api.memberRequest).toHaveBeenCalledWith("/member/supervised-sessions/5/people?q=mi", expect.anything()));
  });

  it("sends each step to its own route", async () => {
    api.memberRequest.mockResolvedValue({ id: 5 });
    const client = new QueryClient();
    const { result } = renderHook(() => useSupervisedSteps(5), { wrapper: wrapper(client) });
    await act(async () => { await result.current.add.mutateAsync(21); });
    await act(async () => { await result.current.start.mutateAsync(21); });
    await act(async () => { await result.current.end.mutateAsync(77); });
    await act(async () => { await result.current.remove.mutateAsync(21); });
    await act(async () => { await result.current.close.mutateAsync(); });
    const seen = api.memberRequest.mock.calls.map(([path, init]) => `${init?.method ?? "GET"} ${path}`);
    expect(seen).toEqual([
      "POST /member/supervised-sessions/5/supervisees", "POST /member/supervised-sessions/5/uses",
      "POST /member/supervised-uses/77/end", "DELETE /member/supervised-sessions/5/supervisees/21",
      "POST /member/supervised-sessions/5/close",
    ]);
    expect(JSON.parse(api.memberRequest.mock.calls[0][1].body)).toEqual({ user_id: 21 });
  });
});
