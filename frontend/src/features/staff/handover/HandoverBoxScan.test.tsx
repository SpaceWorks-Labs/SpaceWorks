import { act, fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

const { staffRequest, scanner } = vi.hoisted(() => ({ staffRequest: vi.fn(), scanner: { onScan: (_payload: string): unknown => undefined } }));
vi.mock("../../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));
vi.mock("../../../components/ui/QrScanner", () => ({ default: ({ onScan }: { onScan: (payload: string) => unknown }) => { scanner.onScan = onScan; return null; } }));
import { HandoverBoxScan } from "./HandoverBoxScan";

it("tells the scanner that a box seen during a check was not taken (screens-06-r2 F3)", async () => {
  let refuse!: (error: Error) => void;
  staffRequest.mockReturnValueOnce(new Promise((_resolve, reject) => { refuse = reject; }));
  const onCode = vi.fn();
  render(<HandoverBoxScan code="" onCode={onCode} makerspaceId={3} />);
  fireEvent.click(screen.getByRole("button", { name: "Scan box QR" }));
  act(() => { expect(scanner.onScan("WRONG")).not.toBe(false); });
  act(() => { expect(scanner.onScan("BOX-1")).toBe(false); });
  expect(staffRequest).toHaveBeenCalledTimes(1);
  await act(async () => refuse(new Error("Unknown code.")));
  staffRequest.mockResolvedValueOnce({ qr: { makerspace: 3 }, target: { type: "box", code: "BOX-1" } });
  await act(async () => { expect(scanner.onScan("BOX-1")).not.toBe(false); });
  expect(onCode).toHaveBeenLastCalledWith("BOX-1", "camera");
});
