import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { CardDesign } from "../../../components/card-designer/cardTypes";
import { BadgePublish } from "./BadgePublish";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: request }));

it("does not publish when flushing leaves unsaved edits", async () => {
  const client = new QueryClient();
  const design = { id: 7, published_at: null, needs_approval: false } as CardDesign;
  render(<QueryClientProvider client={client}>
    <BadgePublish design={design} canEdit flush={async () => undefined} isSaved={() => false} blocked={false} />
  </QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Publish badge" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Save your latest changes before publishing.");
  expect(request).not.toHaveBeenCalled();
});
