import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DeskPrintDialog } from "./DeskPrintDialog";
import { useDeskPrintQueue } from "./useDeskPrintQueue";

const { fetchFace, record, print } = vi.hoisted(() => ({ fetchFace: vi.fn(), record: vi.fn(), print: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...await importOriginal<typeof import("../../../lib/api")>(),
  staffRequestBlob: fetchFace, staffRequest: record }));
vi.mock("../../../components/card-print", () => ({ printNodes: print }));

afterEach(() => vi.unstubAllGlobals());

it("records a batch only after all faces arrive and retries recording with the same operation", async () => {
  const path = "/admin/member-cards/5/print-face";
  const onPrinted = vi.fn();
  vi.stubGlobal("URL", Object.assign(class extends URL {}, {
    createObjectURL: vi.fn().mockReturnValue("blob:face"), revokeObjectURL: vi.fn(),
  }));
  fetchFace.mockResolvedValueOnce(new Blob(["front"])).mockRejectedValueOnce(new Error("Back unavailable"))
    .mockResolvedValue(new Blob(["face"]));
  record.mockRejectedValueOnce(new Error("Lost record response")).mockResolvedValueOnce(undefined);
  print.mockResolvedValue("printed");
  function Harness() {
    return <DeskPrintDialog target={{ id: "member:5", label: "Member card", facePath: path }}
      queue={useDeskPrintQueue()} onClose={vi.fn()} onPrinted={onPrinted} />;
  }
  render(<Harness />);
  fireEvent.click(screen.getByRole("checkbox", { name: "Print the back as a second page" }));
  fireEvent.click(screen.getByRole("button", { name: "Print" }));
  await screen.findByText("Back unavailable");
  expect(record).not.toHaveBeenCalled();
  expect(print).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole("button", { name: "Print" }));
  await screen.findByText("Lost record response");
  fireEvent.click(screen.getByRole("button", { name: "Print" }));
  await waitFor(() => expect(print).toHaveBeenCalledTimes(1));
  expect(record).toHaveBeenCalledTimes(2);
  expect(record.mock.calls[0]).toEqual(record.mock.calls[1]);
  expect(JSON.parse(record.mock.calls[0][1].body)).toMatchObject({ card_ids: [5] });
  expect(onPrinted).toHaveBeenCalledTimes(1);
});
