import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { expect } from "vitest";

import { hasUnsavedWork } from "../lib/unsavedWork";

type Label = string | RegExp;
/** `open`: buttons to press before the field is there. `typed`: a value the field accepts, when plain words are not one. */
export type UnsavedCase = [name: string, tree: ReactNode, label: Label, more?: { open?: Label[]; typed?: string }];

export function mountForm(tree: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<MemoryRouter><QueryClientProvider client={client}>{tree}</QueryClientProvider></MemoryRouter>);
}

/** Untouched: no question. Typed: one. Put back: none again. */
export async function provesUnsaved([, tree, label, { open = [], typed = "Typed words" } = {}]: UnsavedCase) {
  mountForm(tree);
  for (const name of open) fireEvent.click((await screen.findAllByRole("button", { name }))[0]);
  const field = (await screen.findAllByLabelText<HTMLInputElement>(label))[0];
  await act(() => new Promise(done => setTimeout(done, 30)));
  expect(hasUnsavedWork()).toBe(false);
  const before = field.value;
  fireEvent.change(field, { target: { value: typed } });
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.change(field, { target: { value: before } });
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
}
