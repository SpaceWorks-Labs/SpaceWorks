import { act, renderHook, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { hookHarness } from "../../../test/machineHookHarness";
import { answers } from "../../../test/lostAnswers";
import { useIssueStep } from "./repairsApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

it("money-once: a used part leaves the stock once per key, and other steps send no key", async () => {
  const sent = answers(staffRequest, "/admin/issues/4/parts", ["lost", "repeat", {}]);
  const { wrapper, invalidated } = hookHarness();
  const { result } = renderHook(() => useIssueStep(4, 7), { wrapper });
  const use = () => act(async () => { await result.current.mutateAsync({ step: "parts", body: { kind: "used", product_id: 5, quantity: 1 } }).catch(() => undefined); });
  await use();
  await waitFor(() => expect(result.current.error?.message).toMatch(/^Your change may already be saved/));
  expect(invalidated()).not.toEqual([]);
  await use();
  await waitFor(() => expect(result.current.error?.message).toMatch(/Nothing was booked now/));
  await use();
  const [first, second, third] = sent.keys();
  expect(second).toBe(first);
  expect(third).not.toBe(first);
  await act(async () => { await result.current.mutateAsync({ step: "start" }); });
  expect(staffRequest.mock.calls.at(-1)![1].headers).toBeUndefined();
});
