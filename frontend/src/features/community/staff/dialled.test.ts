import { expect, it } from "vitest";

import { dialled } from "./dialled";
import spellings from "./phoneSpellings.test.json";

// screens-07 r8 F2: the server reads the same file (backend/tests/makerspaces/test_minor_change_table_unit.py).
it.each(spellings)("reads $typed as $digits", ({ typed, digits }) => {
  expect(dialled(typed)).toBe(digits);
});
