import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DeskPrintDialog } from "./DeskPrintDialog";
import { deskStock, stockFamilies } from "./deskStocks";
import { useDeskPrintQueue } from "./useDeskPrintQueue";
import { ownStatus, ownStatuses } from "../../../test/announcer";
// Decision 2178: the always-mounted announcer region repeats status text; these queries read the screen's own node.

const { staffRequest, staffRequestBlob, printNodes } = vi.hoisted(() => ({ staffRequest: vi.fn(), staffRequestBlob: vi.fn(), printNodes: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...(await vi.importActual<object>("../../../lib/api")), staffRequest, staffRequestBlob }));
vi.mock("../../../components/card-print", () => ({ printNodes }));

beforeEach(() => {
  staffRequest.mockReset().mockResolvedValue(undefined);
  staffRequestBlob.mockReset(); printNodes.mockReset().mockResolvedValue("printed");
  URL.createObjectURL = vi.fn(() => "blob:face"); URL.revokeObjectURL = vi.fn();
});

describe("desk print stocks (decision 290)", () => {
  it("offers A6, 4x6, 3x4 and CR80 in both orientations", () => {
    expect(stockFamilies().map((family) => family.value)).toEqual(["a6", "4x6", "3x4", "cr80"]);
    expect(deskStock("a6", "portrait")).toMatchObject({ key: "a6-portrait", widthMm: 105, heightMm: 148 });
    expect(deskStock("4x6", "landscape")).toMatchObject({ key: "6x4", widthMm: 152.4, heightMm: 101.6 });
    expect(deskStock("3x4", "landscape").key).toBe("4x3");
    expect(deskStock("cr80", "landscape")).toMatchObject({ key: "cr80-landscape", widthMm: 85.6 });
  });
});

describe("desk print dialog", () => {
  const target = { id: "member:5", label: "Priya TNK-0042", facePath: "/admin/member-cards/5/print-face" };

  function Harness() {
    const queue = useDeskPrintQueue();
    return <DeskPrintDialog target={target} queue={queue} onClose={() => undefined} />;
  }

  it("prints again from memory after the network goes down", async () => {
    staffRequestBlob.mockResolvedValue(new Blob(["png"]));
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "Print" }));
    await waitFor(() => expect(printNodes).toHaveBeenCalledTimes(1));
    expect(staffRequestBlob).toHaveBeenCalledWith("/admin/member-cards/5/print-face?side=front&stock=cr80-landscape");
    staffRequestBlob.mockRejectedValue(new Error("offline"));
    fireEvent.click(await screen.findByRole("button", { name: "Print again" }));
    await waitFor(() => expect(printNodes).toHaveBeenCalledTimes(2));
    expect(staffRequestBlob).toHaveBeenCalledTimes(1);
    expect(staffRequest).toHaveBeenCalledTimes(1);
    const [nodes, stock] = printNodes.mock.calls[1];
    expect(nodes).toHaveLength(1);
    expect(stock).toEqual({ widthMm: 85.6, heightMm: 53.98 });
  });

  it("says so when the browser blocks the print window", async () => {
    staffRequestBlob.mockResolvedValue(new Blob(["png"]));
    printNodes.mockResolvedValue("blocked");
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "Print" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("blocked the print window");
  });

  it("keeps only the last five printed cards and frees the older faces", () => {
    const { result } = renderHook(() => useDeskPrintQueue());
    act(() => {
      for (let n = 0; n < 7; n += 1) result.current.remember({ id: `c${n}`, label: `c${n}`, stockKey: "4x6", widthMm: 1, heightMm: 1, faces: [`blob:${n}`] });
    });
    expect(result.current.queue).toHaveLength(5);
    expect(URL.revokeObjectURL).toHaveBeenCalledTimes(2);
  });
});

describe("desk print of several selected cards", () => {
  it("fetches every card face, records the batch once, and prints one page per card", async () => {
    staffRequestBlob.mockResolvedValue(new Blob(["png"]));
    const batch = { id: "batch", label: "2 member cards", facePaths: ["/admin/member-cards/5/print-face", "/admin/member-cards/6/print-face"] };
    function Batch() {
      const queue = useDeskPrintQueue();
      return <DeskPrintDialog target={batch} queue={queue} onClose={() => undefined} />;
    }
    render(<Batch />);
    fireEvent.click(screen.getByRole("button", { name: "Print" }));
    await waitFor(() => expect(printNodes).toHaveBeenCalledTimes(1));
    expect(staffRequestBlob).toHaveBeenCalledTimes(2);
    expect(staffRequestBlob).toHaveBeenCalledWith("/admin/member-cards/6/print-face?side=front&stock=cr80-landscape");
    const [path, init] = staffRequest.mock.calls[0];
    const { operation_id } = JSON.parse(init.body);
    expect(operation_id).toMatch(/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i);
    expect(staffRequest).toHaveBeenCalledExactlyOnceWith("/admin/member-cards/5/print-face", {
      method: "POST", body: JSON.stringify({ operation_id, card_ids: [5, 6] }),
    });
    expect(path).toBe(batch.facePaths[0]);
    expect(staffRequestBlob.mock.invocationCallOrder[1]).toBeLessThan(staffRequest.mock.invocationCallOrder[0]);
    expect(staffRequest.mock.invocationCallOrder[0]).toBeLessThan(printNodes.mock.invocationCallOrder[0]);
    expect(printNodes.mock.calls[0][0]).toHaveLength(2);
    expect(printNodes.mock.calls[0][2]).toMatchObject({ layout: "per_card" });
  });
});

it("reacts to offline and online events while desk print is open", () => {
  let online = true;
  const network = vi.spyOn(window.navigator, "onLine", "get").mockImplementation(() => online);
  function Harness() {
    const queue = useDeskPrintQueue();
    return <DeskPrintDialog target={{ id: "member:5", label: "Priya", facePath: "/admin/member-cards/5/print-face" }}
      queue={queue} onClose={() => undefined} />;
  }
  try {
    render(<Harness />);
    const print = screen.getByRole("button", { name: "Print" });
    expect(print).toBeEnabled();
    online = false;
    fireEvent(window, new Event("offline"));
    expect(ownStatus()).toHaveTextContent(/^You are offline. Cards already fetched can still be printed again below.$/);
    expect(print).toBeDisabled();
    online = true;
    fireEvent(window, new Event("online"));
    expect(ownStatuses()).toEqual([]);
    expect(print).toBeEnabled();
  } finally {
    network.mockRestore();
  }
});

it("keeps desk print open while it fetches the card faces", async () => {
  let finish!: (value: Blob) => void;
  staffRequestBlob.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  const close = vi.fn();
  function Harness() {
    const queue = useDeskPrintQueue();
    return <DeskPrintDialog target={{ id: "member:5", label: "Priya", facePath: "/admin/member-cards/5/print-face" }}
      queue={queue} onClose={close} />;
  }
  render(<Harness />);
  fireEvent.click(screen.getByRole("button", { name: "Print" }));
  expect(screen.getByRole("button", { name: "Preparing…" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Close" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Close dialog" })).toBeDisabled();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(close).not.toHaveBeenCalled();
  finish(new Blob(["PNG"]));
  await waitFor(() => expect(screen.getByRole("button", { name: "Close" })).toBeEnabled());
});
