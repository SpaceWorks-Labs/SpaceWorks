import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, staffRequestBlob, StructuredApiError } from "../../../lib/api";
import { CsvMergeDialog } from "../CsvMergeDialog";
import type { CardDesign } from "../cardTypes";
import { saveBlob } from "../designerHistoryApi";

vi.mock("../designerHistoryApi", () => ({ saveBlob: vi.fn() }));

vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: vi.fn(), staffRequestBlob: vi.fn() }));
const request = vi.mocked(staffRequest);
beforeEach(() => { request.mockReset(); vi.mocked(staffRequestBlob).mockReset(); vi.mocked(saveBlob).mockReset(); });

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>), client, invalidate };
}

const csv = "name\nAsha Rao\n";
const path = "/admin/card-designs/9/csv-merge";
const report = { columns: ["name"], unknown_columns: [], rows: 1, preview: [{ name: "Asha Rao" }], published: true, images: [] };

function open() {
  const close = vi.fn();
  return { ...mount(<CsvMergeDialog design={{ id: 9 } as CardDesign} open onClose={close} />), close };
}

function choose(text = csv, size?: number) {
  const file = new File([size ? "x".repeat(size) : text], "cards.csv", { type: "text/csv" });
  Object.defineProperty(file, "text", { value: vi.fn().mockResolvedValue(text) });
  fireEvent.change(screen.getByLabelText("Choose a CSV file"), { target: { files: [file] } });
}

it("dry-runs the selected CSV then downloads one PDF while the print control is pending", async () => {
  request.mockResolvedValue(report);
  const blob = new Blob(["PDF"], { type: "application/pdf" });
  let finish!: (value: Blob) => void;
  vi.mocked(staffRequestBlob).mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const { client } = open();
  choose();
  const print = await screen.findByRole("button", { name: "Print 1 card" });
  expect(request).toHaveBeenCalledExactlyOnceWith(path, { method: "POST", body: JSON.stringify({ csv, dry_run: true }) });
  fireEvent.click(print);
  const pending = await screen.findByRole("button", { name: "Making the PDF…" });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(staffRequestBlob).toHaveBeenCalledExactlyOnceWith(path, { method: "POST",
    body: JSON.stringify({ csv, dry_run: false, paper: "a4", crop_marks: true }) });
  finish(blob);
  await waitFor(() => expect(saveBlob).toHaveBeenCalledExactlyOnceWith(blob, "card-design-9-csv.pdf"));
  expect(client.getQueryCache().getAll()).toEqual([]);
});

it("labels the print button for two CSV rows", async () => {
  request.mockResolvedValue({ ...report, rows: 2, preview: [...report.preview, { name: "Ben Ode" }] });
  open();
  choose(`${csv}Ben Ode\n`);
  expect(await screen.findByRole("button", { name: "Print 2 cards" })).toBeEnabled();
});

it("rejects an oversized CSV locally and closes without a request", () => {
  const { close } = open();
  choose(csv, 256 * 1024 + 1);
  expect(screen.getByText("A CSV merge takes at most 256 KB.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Print 0 cards" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(close).toHaveBeenCalledTimes(1);
  expect(request).not.toHaveBeenCalled();
  expect(staffRequestBlob).not.toHaveBeenCalled();
});

it.each([
  [400, "invalid", { csv: ["A CSV merge prints 1 to 200 cards."] }, "A CSV merge prints 1 to 200 cards."],
  [403, "permission_denied", { detail: "You cannot edit this card design." }, "You cannot edit this card design."],
  [404, "not_found", { detail: "Not found." }, "This item doesn't exist or you can't access it."],
] as const)("shows a %s %s CSV refusal with no print or retry available", async (status, code, body, message) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, ...body }));
  const { client } = open();
  choose();
  expect(await screen.findByText(message)).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(screen.getByRole("button", { name: "Print 0 cards" })).toBeDisabled();
  expect(screen.queryByRole("button", { name: /retry|try again/i })).not.toBeInTheDocument();
});

it("shows the singular row count and cannot close while the CSV check is pending", async () => {
  let finish!: (value: typeof report) => void;
  request.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  const { close } = open();
  choose();
  expect(await screen.findByText("Checking the file…")).toHaveAttribute("role", "status");
  expect(screen.getByRole("button", { name: "Close" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Close dialog" })).toBeDisabled();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(close).not.toHaveBeenCalled();
  await waitFor(() => expect(finish).toBeTypeOf("function"));
  finish(report);
  expect(await screen.findByText("1 card.")).toBeVisible();
  expect(screen.getByText("Fields filled: name.")).toBeVisible();
});
