import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactElement } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest } from "../../lib/api";
import { PublicPageSettings } from "../spaceDisplay/PublicPageSettings";
import { ClosedNoticeSettings } from "./ClosedNoticeSettings";
import { StaffNumbering } from "./panels/staffCards/StaffNumbering";

vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest: vi.fn() }));

// screens-04 L3: each form reset itself when the save's answer arrived, over the text typed in between.
type Row = Record<string, unknown>;
const forms: { name: string; ui: ReactElement; server: Row; field: string; save: string; key: string; first: string; later: string }[] = [
  { name: "a form that copied every answer", ui: <StaffNumbering makerspaceId={4} />, field: "Prefix", save: "Save numbering", key: "prefix", first: "ST", later: "STAFF",
    server: { prefix: "STF", pattern: "{PREFIX}-{SEQ:4}", preview: ["STF-0001"], auto_issue: true } },
  { name: "a form that was mounted again", ui: <PublicPageSettings makerspaceId={4} />, field: "Refresh every (seconds)", save: "Save page settings", key: "refresh_seconds",
    first: "30", later: "300", server: { sections: ["here_now"], privacy: "counts", refresh_seconds: 60 } },
  { name: "a form that dropped its draft", ui: <ClosedNoticeSettings makerspaceId={4} />, field: "Notice", save: "Save banner", key: "public_closed_notice",
    first: "Closed", later: "Closed until Monday", server: { public_closed_notice: "", public_reopens_on: null } },
];

beforeEach(() => { vi.mocked(staffRequest).mockReset(); });

it.each(forms)("keeps what is typed while the save runs: $name", async ({ ui, server, field, save, key, first, later }) => {
  let row = server;
  let finish!: () => void;
  const sent: Row[] = [];
  vi.mocked(staffRequest).mockImplementation(((_path: string, init?: RequestInit) => {
    if (!init?.method || init.method === "GET") return Promise.resolve(row);
    const body = JSON.parse(String(init.body)) as Row;
    sent.push(body);
    return new Promise(resolve => { finish = () => { row = { ...row, ...body }; resolve(row); }; });
  }) as never);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);
  fireEvent.change(await screen.findByLabelText(new RegExp(`^${field.replace(/[()]/g, "\\$&")}`)), { target: { value: first } });
  fireEvent.click(screen.getByRole("button", { name: save }));
  await waitFor(() => expect(sent).toHaveLength(1));
  const box = () => screen.getByLabelText(new RegExp(`^${field.replace(/[()]/g, "\\$&")}`));
  fireEvent.change(box(), { target: { value: later } });
  await act(async () => { finish(); await Promise.resolve(); });
  await waitFor(() => expect(screen.getByRole("button", { name: save })).toBeEnabled());
  expect(box()).toHaveValue(later);
  // The next save sends the later text; afterwards the form follows the server again.
  fireEvent.click(screen.getByRole("button", { name: save }));
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(String(sent[1][key])).toBe(later);
  await act(async () => { finish(); await Promise.resolve(); });
  await waitFor(() => expect(box()).toHaveValue(later));
});
