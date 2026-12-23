import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import { useSendLoanReminder } from "./useSendLoanReminder";
import type { HardwareRequest } from "./Queues";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>;

it("sends one reminder for the row and is hidden without return_request (persona-fx-lending F9)", async () => {
  staffRequest.mockResolvedValue({ sent: [5], not_sent: [] });
  const { result } = renderHook(() => useSendLoanReminder(7, true), { wrapper });
  const [action] = result.current({ id: 5 } as HardwareRequest);
  expect(action.label).toBe("Send reminder");
  act(() => { action.onClick?.(); });
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/requests/send-reminders",
    { method: "POST", body: JSON.stringify({ request_ids: [5] }) }));
  const hidden = renderHook(() => useSendLoanReminder(7, false), { wrapper });
  expect(hidden.result.current({ id: 5 } as HardwareRequest)).toEqual([]);
});
