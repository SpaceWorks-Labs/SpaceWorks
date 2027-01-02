import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { DeskPrintDialog, type DeskPrintTarget } from "./DeskPrintDialog";
import { useDeskPrintQueue } from "./useDeskPrintQueue";

const { staffRequest, staffRequestBlob, printNodes } = vi.hoisted(() => ({ staffRequest: vi.fn(), staffRequestBlob: vi.fn(), printNodes: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...(await vi.importActual<object>("../../../lib/api")), staffRequest, staffRequestBlob }));
vi.mock("../../../components/card-print", () => ({ printNodes }));

beforeEach(() => {
  staffRequest.mockReset().mockResolvedValue(undefined);
  staffRequestBlob.mockReset().mockResolvedValue(new Blob(["png"]));
  printNodes.mockReset().mockResolvedValue("printed");
  URL.createObjectURL = vi.fn(() => "blob:face"); URL.revokeObjectURL = vi.fn();
});

const first: DeskPrintTarget = { id: "member:5", label: "Priya TNK-0042", facePath: "/admin/member-cards/5/print-face" };
const second: DeskPrintTarget = { id: "member:6", label: "Sam TNK-0043", facePath: "/admin/member-cards/6/print-face" };

function Harness({ target }: { target: DeskPrintTarget }) {
  const queue = useDeskPrintQueue();
  return <DeskPrintDialog target={target} queue={queue} onClose={() => undefined} />;
}

it("P1-F8 remounts the print dialog per target and names stock and orientation in the reprint list", async () => {
  const { rerender } = render(<Harness target={first} />);
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "a6" } });
  fireEvent.click(screen.getByRole("radio", { name: "Portrait" }));
  fireEvent.click(screen.getByRole("button", { name: "Print" }));
  await waitFor(() => expect(printNodes).toHaveBeenCalledTimes(1));
  expect(staffRequestBlob).toHaveBeenCalledWith(expect.stringContaining("stock=a6-portrait"));
  const row = (await screen.findByRole("button", { name: "Print again" })).closest("li") as HTMLElement;
  expect(row).toHaveTextContent(/A6.*portrait/);

  rerender(<Harness target={second} />);
  expect(screen.getByRole("combobox")).toHaveValue("cr80");
  expect(screen.getByRole("radio", { name: "Landscape" })).toBeChecked();
});
