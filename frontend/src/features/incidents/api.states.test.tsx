import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { hookHarness } from "../../test/machineHookHarness";
import { incidentErrorMessage, incidentKeys, useIncidentChange, useRecordIncident, useReportIncident } from "./api";

const { staffRequest, memberRequest } = vi.hoisted(() => ({ staffRequest: vi.fn(), memberRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest, memberRequest }));
const lastStaff = () => staffRequest.mock.calls.at(-1) as [string, { method: string; body: string }];

describe("incident register mutations", () => {
  beforeEach(() => { staffRequest.mockReset(); memberRequest.mockReset(); staffRequest.mockResolvedValue({ id: 3 }); memberRequest.mockResolvedValue({ id: 3 }); });

  it("records a staff incident and refreshes the whole register", async () => {
    const { wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useRecordIncident(1), { wrapper });
    await act(() => result.current.mutateAsync({ kind: "near_miss", severity: "low", title: "Slip", area: "machines" }));
    expect(lastStaff()[0]).toBe("/admin/makerspaces/1/incidents");
    expect(invalidated()).toContain(JSON.stringify(incidentKeys.all));
  });

  it("triages with a patch, caches the incident, then adds and ticks off follow-up actions", async () => {
    const { client, wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useIncidentChange(3), { wrapper });
    await act(() => result.current.triage.mutateAsync({ status: "triaged", severity: "high" }));
    expect(lastStaff()).toEqual(["/admin/incidents/3", { method: "PATCH", body: JSON.stringify({ status: "triaged", severity: "high" }) }]);
    expect(client.getQueryData(incidentKeys.detail(3))).toEqual({ id: 3 });
    await act(() => result.current.addAction.mutateAsync({ description: "Fix guard", assignee_id: 9, due_date: "2026-12-05" }));
    expect(lastStaff()[0]).toBe("/admin/incidents/3/actions");
    await act(() => result.current.toggleAction.mutateAsync({ actionId: 11, done: true }));
    expect(lastStaff()).toEqual(["/admin/incident-actions/11", { method: "PATCH", body: JSON.stringify({ done: true }) }]);
    expect(invalidated().length).toBe(3);
  });

  it("lets a member report on the member route and refreshes only that member's reports", async () => {
    const { wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useReportIncident(1), { wrapper });
    await act(() => result.current.mutateAsync({ kind: "incident", severity: "medium", title: "Spill" }));
    expect(memberRequest.mock.calls[0][0]).toBe("/member/makerspaces/1/incidents");
    expect(invalidated()).toEqual([JSON.stringify(["incidents", "member", 1])]);
  });

  it("says the register is off, a record is missing, the member may not change it, or they are reporting too fast", async () => {
    expect(incidentErrorMessage(new StructuredApiError(404, { code: "feature_disabled", detail: "off" }))).toBe("The incident register is switched off for this space.");
    expect(incidentErrorMessage(new StructuredApiError(404, { detail: "nope" }))).toBe("That incident, or a record it links to, could not be found.");
    expect(incidentErrorMessage(new StructuredApiError(403, {}))).toBe("You can't change this incident.");
    expect(incidentErrorMessage(new StructuredApiError(429, {}))).toBe("Too many reports at once. Wait a moment and try again.");
    expect(incidentErrorMessage("boom")).toBe("Something went wrong. Try again.");
  });

  it("surfaces a refused triage and keeps the cached incident", async () => {
    const refusal = new StructuredApiError(404, { detail: "gone" });
    staffRequest.mockRejectedValue(refusal);
    const { client, wrapper } = hookHarness();
    client.setQueryData(incidentKeys.detail(3), { id: 3, status: "reported" });
    const { result } = renderHook(() => useIncidentChange(3), { wrapper });
    await act(async () => { await result.current.triage.mutateAsync({ status: "closed" }).catch(() => undefined); });
    await waitFor(() => expect(result.current.triage.error).toBe(refusal));
    expect(client.getQueryData(incidentKeys.detail(3))).toEqual({ id: 3, status: "reported" });
  });
});
