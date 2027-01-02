import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it, vi } from "vitest";

import type { WhatsAppTemplate } from "./channelsApi";
import { WhatsAppTemplatesEditor } from "./WhatsAppTemplatesEditor";

it("lets a second variable be typed letter by letter (screens-08 F4)", () => {
  const changed = vi.fn();
  function Host() {
    const [rows, setRows] = useState<WhatsAppTemplate[]>([{ event: "due_soon", audience: "member", locale: "en", template_name: "due", variables: [] }]);
    return <WhatsAppTemplatesEditor templates={rows} disabled={false} onChange={next => { changed(next); setRows(next); }} />;
  }
  render(<Host />);
  const box = screen.getByLabelText<HTMLInputElement>("Variables (comma separated)");
  for (const letter of "name, due") fireEvent.change(box, { target: { value: box.value + letter } });
  expect(box).toHaveValue("name, due");
  expect(changed.mock.lastCall?.[0][0].variables).toEqual(["name", "due"]);
  fireEvent.change(box, { target: { value: "name,due ," } });
  fireEvent.blur(box);
  expect(box).toHaveValue("name, due");
});
