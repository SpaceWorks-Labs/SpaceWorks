import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import { useSendLoanReminder } from "./useSendLoanReminder";
import type { HardwareRequest } from "./Queues";

const { staffRequest, toast } = vi.hoisted(() => ({ staffRequest: vi.fn(), toast: vi.fn() }));
vi.mock("../../../components/ui/toastStore", () => ({ toast }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>;

it("sends one reminder for the row and is hidden without return_request (persona-fx-lending F9)", async () => {
  staffRequest.mockResolvedValue({ sent: [5], waiting: [], not_sent: [], reasons: {} });
  const { result } = renderHook(() => useSendLoanReminder(7, true), { wrapper });
  const [action] = result.current({ id: 5 } as HardwareRequest);
  expect(action.label).toBe("Send reminder");
  act(() => { action.onClick?.(); });
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/requests/send-reminders",
    { method: "POST", body: JSON.stringify({ request_ids: [5] }) }));
  const hidden = renderHook(() => useSendLoanReminder(7, false), { wrapper });
  expect(hidden.result.current({ id: 5 } as HardwareRequest)).toEqual([]);
});

it.each([
  [{ sent: [], waiting: [5], not_sent: [], reasons: {} }, "Reminder for request #5 is waiting to be sent."],
  [{ sent: [], waiting: [], not_sent: [5], reasons: { 5: "no_email" } },
    "Nobody could be reached for request #5. The borrower has no email address or other channel."],
])("says only what happened to the reminder (backend-B19-r2 F2)", async (answer, message) => {
  toast.mockClear();
  staffRequest.mockResolvedValue(answer);
  const { result } = renderHook(() => useSendLoanReminder(7, true), { wrapper });
  act(() => { result.current({ id: 5 } as HardwareRequest)[0].onClick?.(); });
  await waitFor(() => expect(toast).toHaveBeenCalledWith(message, expect.anything()));
});
