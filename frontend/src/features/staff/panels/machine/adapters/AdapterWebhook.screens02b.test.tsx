import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { createQueryClient } from "../../../../../lib/queryClient";
import { AdapterWebhook } from "./AdapterWebhook";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const never = () => new Promise(() => undefined);
const body = (init?: RequestInit) => JSON.parse(String(init?.body));
const puts = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "PUT").map(([, init]) => body(init));

it("a saved webhook address stays on screen, and is sent again, when the reload never answers (screens-02b-r3 F3)", async () => {
  let gets = 0;
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (String(path).includes("deliveries")) return { results: [] };
    if (init?.method === "PUT") return { url: body(init).url, enabled: true, include_data: body(init).include_data, secret_version: 1 };
    return ++gets > 1 ? never() : { url: "https://old.example/hook", enabled: true, include_data: false, secret_version: 1 };
  });
  render(<QueryClientProvider client={createQueryClient()}><AdapterWebhook makerspaceId={1} adapterId="a1" /></QueryClientProvider>);
  const box = await screen.findByDisplayValue("https://old.example/hook");
  fireEvent.change(box, { target: { value: "https://new.example/hook" } });
  fireEvent.submit(screen.getByRole("form", { name: "Webhook settings" }));
  await waitFor(() => expect(gets).toBe(2));
  expect(screen.getByDisplayValue("https://new.example/hook")).toBeInTheDocument();
  fireEvent.submit(screen.getByRole("form", { name: "Webhook settings" }));
  await waitFor(() => expect(puts()).toHaveLength(2));
  expect(puts()[1]).toMatchObject({ url: "https://new.example/hook" });
});
