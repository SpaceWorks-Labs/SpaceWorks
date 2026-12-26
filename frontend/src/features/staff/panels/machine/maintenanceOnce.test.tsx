import { act, renderHook, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { hookHarness } from "../../../../test/machineHookHarness";
import { answers } from "../../../../test/lostAnswers";
import { useLogMaintenance } from "./maintenanceApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

it("money-once: the same log with a cost keeps its key after a lost answer, and the lists are loaded again", async () => {
  const sent = answers(staffRequest, "/admin/makerspaces/1/machines/4/maintenance/logs/", ["lost", "repeat", {}, {}]);
  const { wrapper, invalidated } = hookHarness();
  const { result } = renderHook(() => useLogMaintenance(1, 4), { wrapper });
  const log = (cost: string) => act(async () => { await result.current.mutateAsync({ summary: "New belt", cost }).catch(() => undefined); });
  await log("30");
  await waitFor(() => expect(result.current.error?.message).toMatch(/^Your change may already be saved/));
  expect(invalidated()).toContain(JSON.stringify(["maintenance", "logs", 4]));
  await log("30");
  await waitFor(() => expect(result.current.error?.message).toMatch(/Nothing was booked now/));
  await log("30");
  await log("31");
  const [first, second, third, fourth] = sent.keys();
  expect(second).toBe(first);
  expect(new Set([first, third, fourth]).size).toBe(3);
});
