import { expect, it } from "vitest";
// Every `Payment.SubjectType` value; `backend/tests/answer_contracts/test_small_answers.py` proves the list.
import subjects from "../../../../backend/tests/answer_contracts/fixtures/payment-subjects.json";
import { PAYMENT_SUBJECTS } from "./paymentsApi";

it("names every kind of payment the server can send, day passes included (api-contract F7)", () => {
  expect(PAYMENT_SUBJECTS.map(([value]) => value).sort()).toEqual([...subjects].sort());
});
