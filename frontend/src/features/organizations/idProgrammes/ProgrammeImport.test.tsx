import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import type { Programme } from "./api";
import { ProgrammeImport } from "./ProgrammeImport";

vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: vi.fn() }));

it("checks the edited mapping before import and refreshes programme counts after the commit", async () => {
  const request = vi.mocked(staffRequest);
  let finish!: (data: unknown) => void;
  request.mockImplementation(async (path, init) => {
    if (path.endsWith("/preview")) return { headers: ["Name", "Email", "Alternate"], rows: [], rows_total: 2,
      mapping: { name: 0, email: 1 }, to_create: 2, skipped: [] };
    const body = JSON.parse(String(init?.body));
    if (body.dry_run) return new Promise(resolve => { finish = resolve; });
    return { created: 1, would_create: 1, skipped: [] };
  });
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const programme = { id: 9, form_schema: [] } as unknown as Programme;
  render(<QueryClientProvider client={client}><ProgrammeImport programme={programme} onDone={vi.fn()} /></QueryClientProvider>);
  const file = new File(["data"], "people.csv");
  Object.defineProperty(file, "text", { value: async () => "Name,Email,Alternate" });
  fireEvent.change(screen.getByLabelText(/CSV file/), { target: { files: [file] } });
  expect(await screen.findByRole("button", { name: "Add 2 people" })).toBeEnabled();
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "2" } });
  const button = screen.getByRole("button", { name: "Add people" });
  expect(button).toBeDisabled();
  await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
  expect(JSON.parse(String(request.mock.calls[1][1]?.body))).toMatchObject({ dry_run: true, mapping: { name: 0, email: 2 } });
  finish({ would_create: 1, created: 0, skipped: [{ row: 2, reason: "bad_email" }] });
  fireEvent.click(await screen.findByRole("button", { name: "Add 1 person" }));
  expect(await screen.findByText(/Added 1/)).toBeVisible();
  expect(screen.getByRole("button", { name: "Add 1 person" })).toBeDisabled();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["id-programmes"] });
});

it("rejects an oversized CSV before reading it and resets the picker", () => {
  const request = vi.mocked(staffRequest);
  request.mockClear();
  const programme = { id: 9, form_schema: [] } as unknown as Programme;
  render(<QueryClientProvider client={new QueryClient()}><ProgrammeImport programme={programme} onDone={vi.fn()} /></QueryClientProvider>);
  const input = screen.getByLabelText(/CSV file/);
  const file = new File(["name,email"], "people.csv");
  const read = vi.fn();
  Object.defineProperties(file, { size: { value: 2 * 1024 * 1024 + 1 }, text: { value: read } });
  fireEvent.change(input, { target: { files: [file] } });
  expect(screen.getByRole("alert")).toHaveTextContent("Choose a CSV file up to 2 MB.");
  expect(input).toHaveValue("");
  expect(read).not.toHaveBeenCalled();
  expect(request).not.toHaveBeenCalled();
});

it("says how many skipped rows are not listed (screens-08 F29)", async () => {
  vi.mocked(staffRequest).mockReset().mockResolvedValue({ headers: ["Name", "Email"], rows: [], rows_total: 60, mapping: { name: 0, email: 1 }, to_create: 0,
    skipped: Array.from({ length: 60 }, (_, index) => ({ row: index + 2, reason: "bad_email" })) });
  const programme = { id: 9, form_schema: [] } as unknown as Programme;
  render(<QueryClientProvider client={new QueryClient()}><ProgrammeImport programme={programme} onDone={vi.fn()} /></QueryClientProvider>);
  const file = new File(["data"], "people.csv");
  Object.defineProperty(file, "text", { value: async () => "Name,Email" });
  fireEvent.change(screen.getByLabelText(/CSV file/), { target: { files: [file] } });
  expect(await screen.findByText("and 10 more")).toBeVisible();
});
